from __future__ import annotations

from pathlib import Path
from typing import List

from dataclasses import dataclass
import logging
import os
import signal
import subprocess
import threading
import time

from rich.table import Table

from suisave.core import (
    acquire_run_lock,
    SuisaveRunCancelled,
    SuisaveRunError,
    get_config_path,
    notify,
)
from suisave.struct.comet import Comet
from suisave.struct.context import AbstractJob
from suisave.struct.logger import console
from suisave.struct.stats import DirStats
from suisave.ui.events import RunEvent
from suisave.ui.rich_run import run_with_rich_ui
from suisave.ui.textual_run import run_with_textual_ui


@dataclass
class PairResult:
    source_stats: DirStats
    target_stats: DirStats
    rsync_output: str


class LocalBackupRunner:
    def __init__(
        self,
        logger: logging.Logger,
        jobs: list[AbstractJob],
        dry_run: bool = False,
    ):
        self.logger = logger
        self.jobs = jobs
        self.dry_run = dry_run
        self.offline_drives: list[str] = []
        self.event_sink = lambda event: None
        self.cancel_event = threading.Event()
        self._process_lock = threading.Lock()
        self._active_process: subprocess.Popen[str] | None = None

    def emit(self, kind: str, **payload) -> None:
        self.event_sink(RunEvent(kind=kind, payload=payload))

    def cancel(self) -> None:
        self.cancel_event.set()
        self.emit("run_cancelled")
        with self._process_lock:
            process = self._active_process
        if process is None:
            return
        self._terminate_process(process)

    def _set_active_process(self, process: subprocess.Popen[str] | None) -> None:
        with self._process_lock:
            self._active_process = process

    def _terminate_process(self, process: subprocess.Popen[str]) -> None:
        if process.poll() is not None:
            return
        try:
            os.killpg(process.pid, signal.SIGTERM)
        except ProcessLookupError:
            return
        except OSError:
            process.terminate()

    def _raise_if_cancelled(self) -> None:
        if self.cancel_event.is_set():
            raise SuisaveRunCancelled("Backup run cancelled by user.")

    def run(self) -> list[PairResult]:
        results: list[PairResult] = []
        total_pairs = sum(len(job.drives) * len(job.sources) for job in self.jobs)

        self.emit(
            "run_started",
            total_jobs=len(self.jobs),
            total_pairs=total_pairs,
        )

        global_pair_index = 0
        for job_index, job in enumerate(self.jobs, start=1):
            self._raise_if_cancelled()
            self.logger.debug("Starting job: %s", job.name)
            pairs = get_st_pairs(job, create_targets=not self.dry_run)

            self.emit(
                "job_started",
                job_name=job.name,
                job_index=job_index,
                total_jobs=len(self.jobs),
                pair_count=len(pairs),
            )

            for pair_index, (source, target) in enumerate(pairs, start=1):
                self._raise_if_cancelled()
                global_pair_index += 1
                self.logger.debug("Working: %s -> %s", source, target)

                src_stats = DirStats(source, job)
                src_stats.compute()

                self.emit(
                    "pair_started",
                    job_name=job.name,
                    source=str(source),
                    target=str(target),
                    pair_index=pair_index,
                    pair_count=len(pairs),
                    global_pair_index=global_pair_index,
                    total_pairs=total_pairs,
                    source_size_human=src_stats.size_human,
                    source_files=src_stats.files,
                )

                try:
                    rsync_out = self._run_pair(job, source, target)
                except SuisaveRunCancelled:
                    raise
                except subprocess.CalledProcessError as exc:
                    self.emit(
                        "pair_failed",
                        job_name=job.name,
                        source=str(source),
                        target=str(target),
                        exit_code=exc.returncode,
                        output=exc.output or "",
                    )
                    raise

                finish_stat = _compute_existing_dir_stats(target, job)
                result = PairResult(
                    source_stats=src_stats,
                    target_stats=finish_stat,
                    rsync_output=rsync_out,
                )
                results.append(result)

                self.emit(
                    "pair_finished",
                    job_name=job.name,
                    source=str(source),
                    target=str(target),
                    global_pair_index=global_pair_index,
                    total_pairs=total_pairs,
                    target_size_human=finish_stat.size_human,
                    target_files=finish_stat.files,
                )

            self.emit(
                "job_finished",
                job_name=job.name,
                job_index=job_index,
                total_jobs=len(self.jobs),
            )

        self.emit("run_finished")
        return results

    def _run_pair(self, job: AbstractJob, source: Path, target: Path) -> str:
        self._raise_if_cancelled()
        cmd = _build_rsync_cmd(job, source, target, dry_run=self.dry_run)
        stop_event = threading.Event()
        output_lines: list[str] = []

        monitor: threading.Thread | None = None
        if not self.dry_run:
            monitor = threading.Thread(
                target=_monitor_target_snapshot,
                args=(self, job, target, stop_event),
                kwargs={"interval": 2.0},
                daemon=True,
            )
            monitor.start()

        try:
            process = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                bufsize=1,
                start_new_session=True,
            )
            self._set_active_process(process)

            if process.stdout is None:
                raise RuntimeError("Failed to open rsync output stream.")

            reader = threading.Thread(
                target=_read_rsync_output,
                args=(self, process.stdout, output_lines),
                daemon=True,
            )
            reader.start()
            while process.poll() is None:
                if self.cancel_event.wait(0.2):
                    self._terminate_process(process)
                    process.wait()
                    break

            reader.join()
            self._raise_if_cancelled()

            rsync_out = "".join(output_lines)
            if process.returncode != 0:
                self.logger.error("rsync failed with exit code %s", process.returncode)
                if rsync_out:
                    self.logger.error("rsync output:\n%s", rsync_out.strip())
                raise subprocess.CalledProcessError(
                    process.returncode,
                    cmd,
                    output=rsync_out,
                    stderr="",
                )

            return rsync_out
        finally:
            self._set_active_process(None)
            stop_event.set()
            if monitor is not None:
                monitor.join()


def _ensure_dry_run_flag(flags: list[str], dry_run: bool) -> list[str]:
    final_flags = list(flags)
    if dry_run and not any(flag in {"-n", "--dry-run"} for flag in final_flags):
        final_flags.append("--dry-run")
    return final_flags


def _build_rsync_cmd(
    job: AbstractJob,
    source: Path,
    target: Path,
    dry_run: bool = False,
) -> list[str]:
    flags = _ensure_dry_run_flag(job.rsync_flags, dry_run)
    cmd = ["rsync", *flags]

    if "--outbuf=L" not in flags:
        cmd.append("--outbuf=L")
    if "--info=progress2" not in flags:
        cmd.append("--info=progress2")

    cmd.extend([f"{source}/", f"{target}/"])
    return cmd


def _read_rsync_output(
    runner: LocalBackupRunner,
    stream,
    output_lines: list[str],
) -> None:
    buffer = ""
    while True:
        chunk = stream.read(1)
        if chunk == "":
            break

        buffer += chunk
        if chunk not in {"\r", "\n"}:
            continue

        line = buffer.rstrip("\r\n")
        output_lines.append(buffer)
        _emit_rsync_line(runner, line)
        buffer = ""

    if buffer:
        output_lines.append(buffer)
        _emit_rsync_line(runner, buffer)


def _emit_rsync_line(runner: LocalBackupRunner, line: str) -> None:
    stripped = line.strip()
    if not stripped:
        return

    progress = parse_rsync_progress(stripped)
    if progress is not None:
        runner.emit("rsync_progress", **progress)
        return

    if stripped != "sending incremental file list":
        runner.emit("rsync_item", item=stripped)


def _monitor_target_snapshot(
    runner: LocalBackupRunner,
    job: AbstractJob,
    target: Path,
    stop_event: threading.Event,
    interval: float,
) -> None:
    while not stop_event.is_set():
        runner.emit("scan_started")
        try:
            stats = DirStats(target, job)
            stats.compute()
            runner.emit(
                "scan_completed",
                target_size_human=stats.size_human,
                target_files=stats.files,
            )
        except Exception as exc:
            runner.emit("scan_error", message=str(exc))

        if stop_event.wait(interval):
            break


def parse_rsync_progress(line: str) -> dict[str, str] | None:
    parts = line.split()
    if len(parts) < 4:
        return None

    bytes_done = parts[0].rstrip(",")
    percent = parts[1]
    rate = parts[2]
    eta = parts[3]
    if not percent.endswith("%") or "/s" not in rate:
        return None

    extra = " ".join(parts[4:]).strip()
    return {
        "bytes_done": bytes_done,
        "percent": percent.rstrip("%"),
        "rate": rate,
        "eta": eta,
        "extra": extra.strip("()") if extra else "",
    }


def _extract_failure_details(output: str, max_lines: int = 12) -> str:
    lines = [line.strip() for line in output.splitlines() if line.strip()]
    if not lines:
        return "rsync exited without additional output."

    interesting = [
        line
        for line in lines
        if "rsync error" in line.lower()
        or "error" in line.lower()
        or "failed" in line.lower()
        or "io" in line.lower()
    ]
    selected = interesting[-max_lines:] if interesting else lines[-max_lines:]
    return "\n".join(selected)


def _format_run_failure(exc: subprocess.CalledProcessError) -> str:
    details = _extract_failure_details(exc.output or "")
    return (
        f"Local backup failed with rsync exit code {exc.returncode}.\n"
        f"Command: {' '.join(exc.cmd)}\n"
        f"Relevant rsync output:\n{details}"
    )


def _compute_existing_dir_stats(path: Path, job: AbstractJob) -> DirStats:
    stats = DirStats(path, job)
    if path.exists():
        stats.compute()
    else:
        stats.size_bytes = 0
        stats.size_human = "0.00 B"
        stats.files = 0
        stats.directories = 0
        stats.is_computed = True
    return stats


def _local_source_suffix(source: Path, home: Path | None = None) -> Path:
    home = home or Path.home()
    try:
        return source.relative_to(home)
    except ValueError:
        resolved = source.resolve()
        parts = resolved.parts[1:] if resolved.is_absolute() else resolved.parts
        return Path("__outside_home__", *parts)


def get_st_pairs(
    job: AbstractJob,
    create_targets: bool = True,
) -> list[tuple[Path, Path]]:
    pairs: list[tuple[Path, Path]] = []

    for drive in job.drives:
        drive_dir = drive.mountpoint / job.tg_base
        for source in job.sources:
            target = drive_dir / _local_source_suffix(source)
            resolved_target = target.resolve()
            if not resolved_target.is_relative_to(drive.mountpoint.resolve()):
                raise SuisaveRunError(f"Backup destination is outside {drive.name}: {target}")
            resolved_source = source.resolve()
            if (resolved_target.is_relative_to(resolved_source)
                    or resolved_source.is_relative_to(resolved_target)):
                raise SuisaveRunError(f"Source and backup folders overlap: {source} and {target}")
            if create_targets:
                target.mkdir(parents=True, exist_ok=True)
            pairs.append((source, target))

    return pairs


def _print_summary(all_stats: list[PairResult]) -> None:
    table = Table(title="Summary")
    table.add_column("", justify="right")
    table.add_column("source", justify="left")
    table.add_column("target", justify="left")

    for result in all_stats:
        src = result.source_stats
        tg = result.target_stats
        table.add_row("name", src.name, tg.name)
        table.add_row("path", src.path._str, tg.path._str)
        table.add_row("size", src.size_human, tg.size_human)
        table.add_row("files", str(src.files), str(tg.files))
        table.add_section()

    console.print(table)


def _print_dry_run_output(all_stats: list[PairResult]) -> None:
    for result in all_stats:
        if not result.rsync_output.strip():
            continue
        print(result.rsync_output, end="")


def run_jobs(
    logger: logging.Logger,
    jobs_to_run: List[str] | None = None,
    interactive: bool = True,
    dry_run: bool = False,
):
    with acquire_run_lock("local"):
        comet = Comet(get_config_path(), logger=logger)
        comet.load(jobs_to_run)

        if dry_run:
            logger.info("Local dry run enabled; rsync will preview changes without writing.")

        runner = LocalBackupRunner(logger, comet.jobs, dry_run=dry_run)
        runner.offline_drives = sorted(comet.offline_drives)
        try:
            results = run_with_textual_ui(runner) if interactive else run_with_rich_ui(runner)
        except KeyboardInterrupt:
            runner.cancel()
            raise
        except SuisaveRunCancelled:
            raise
        except subprocess.CalledProcessError as exc:
            raise SuisaveRunError(_format_run_failure(exc)) from exc

        if dry_run:
            _print_dry_run_output(results)

        if not interactive:
            _print_summary(results)
        if not dry_run:
            try:
                if runner.offline_drives:
                    notify("Backup partially complete", "Skipped drives: " + ", ".join(runner.offline_drives), timeout=5)
                else:
                    notify("Backup complete", "Finished copying files.", timeout=5)
            except Exception as exc:
                logger.warning("Backup finished, but the notification failed: %s", exc)
