"""Real rsync transfers confined to temporary folders."""
import logging
import os
from pathlib import Path
import subprocess
import sys

import pytest

from suisave.cli import desktop_entry
from suisave.cmds.remote import (
    _apply_delete_override, _build_push_cmd, _resolve_delete,
)
from suisave.cmds.run import LocalBackupRunner, get_st_pairs
from suisave.core import SuisaveRunError
from suisave.struct.comet import Comet
from suisave.struct.remote import RemoteDefinition, RemoteJob

logger = logging.getLogger(__name__)


@pytest.fixture
def backup(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    drive = tmp_path / "drive"
    drive.mkdir()
    source = tmp_path / "Family photos"
    source.mkdir()
    (source / "café.jpg").write_bytes(b"original")
    config = tmp_path / "comet.toml"
    config.write_text(f"""
[global]
pc_name = "home"
[drives.archive]
uuid = "test"
[[jobs.backup]]
name = "photos"
sources = ["{source}"]
drives = ["archive"]
""")
    monkeypatch.setattr("suisave.struct.comet.get_mountpoint", lambda uuid: drive)
    comet = Comet(config, logger)
    comet.load(None)
    return comet.jobs[0], source, drive / "backups/home/Family photos"


def test_local_preview_copy_update_and_explicit_mirror(backup):
    job, source, target = backup
    LocalBackupRunner(logger, [job], dry_run=True).run()
    assert not target.exists()
    LocalBackupRunner(logger, [job]).run()
    assert (target / "café.jpg").read_bytes() == b"original"
    old = target / "only copy.jpg"
    old.write_bytes(b"keep")
    (source / "café.jpg").write_bytes(b"new")
    LocalBackupRunner(logger, [job]).run()
    assert old.read_bytes() == b"keep"
    assert (target / "café.jpg").read_bytes() == b"new"
    job.rsync_flags.append("--delete")
    LocalBackupRunner(logger, [job], dry_run=True).run()
    assert old.exists()
    LocalBackupRunner(logger, [job]).run()
    assert not old.exists()


def test_reject_destination_outside_drive_or_inside_source(backup):
    job, source, target = backup
    job.tg_base = Path("../escaped")
    with pytest.raises(SuisaveRunError, match="outside"):
        get_st_pairs(job)
    assert not (source.parent / "escaped").exists()
    job.tg_base = Path("backups")
    job.sources = [source.parent]
    with pytest.raises(SuisaveRunError, match="overlap"):
        get_st_pairs(job)


@pytest.mark.parametrize("cli, delete, removed", [
    (None, None, False), (None, True, True), (False, True, False), (True, False, True),
])
def test_remote_push_with_local_transport(tmp_path, monkeypatch, cli, delete, removed):
    # Run the real rsync server locally in place of an SSH connection.
    ssh = tmp_path / "ssh"
    ssh.write_text('#!/bin/sh\n[ "$1" = testhost ] || exit 1\nshift\nexec "$@"\n')
    ssh.chmod(0o700)
    monkeypatch.setenv("PATH", f"{tmp_path}:{os.environ['PATH']}")
    source = tmp_path / "photos"
    source.mkdir()
    (source / "new").write_text("photo")
    target = tmp_path / "archive"
    target.mkdir()
    old = target / "old"
    old.touch()
    remote = RemoteDefinition(name="test", host="testhost", user=None, port=None,
                              identity_file=None, ssh_options=[], base_path=target)
    job = RemoteJob(name="photos", sources=[source], remotes=["test"],
                    rsync_flags=["-a"], default_mode="push", delete=delete)
    flags = _apply_delete_override(job.rsync_flags, _resolve_delete(job, "push", cli))
    subprocess.run(_build_push_cmd(remote, source, target, flags, False, False), check=True)
    assert (target / "new").read_text() == "photo"
    assert old.exists() is not removed


def test_desktop_launcher(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr(sys, "argv", [str(tmp_path / "my tools/suidesk")])
    desktop_entry()
    launcher = tmp_path / ".local/share/applications/suisave.desktop"
    assert f'Exec="{tmp_path}/my tools/suisave" run --desktop' in launcher.read_text()


def test_default_dashboard_finishes_backup(backup, monkeypatch):
    import asyncio
    from textual.app import App
    from textual.widgets import Static
    from suisave.ui.textual_run import run_with_textual_ui

    job, source, target = backup

    async def interact(app):
        async with app.run_test(size=(120, 45)) as pilot:
            for _ in range(50):
                await pilot.pause(0.1)
                if app.query_one("#completion", Static).display:
                    break
            assert app.query_one("#completion", Static).display
            await pilot.press("q")

    monkeypatch.setattr(App, "run", lambda app: asyncio.run(interact(app)))
    assert len(run_with_textual_ui(LocalBackupRunner(logger, [job]))) == 1
    assert (target / "café.jpg").read_bytes() == b"original"


def test_desktop_waits_when_drive_missing(backup, monkeypatch, capsys):
    from suisave.cli import main

    job, source, target = backup
    monkeypatch.setenv("SUISAVE_CONFIG_PATH", str(source.parent / "comet.toml"))
    monkeypatch.setattr("suisave.struct.comet.get_mountpoint", lambda uuid: None)
    monkeypatch.setattr(sys, "argv", ["suisave", "run", "--desktop"])
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True)
    prompts = []
    monkeypatch.setattr("builtins.input", prompts.append)
    with pytest.raises(SystemExit) as error:
        main()
    assert error.value.code == 1
    assert "Connect and open a backup drive" in capsys.readouterr().err
    assert prompts == ["Press Enter to close."]
    assert not target.exists()


def test_unknown_job_cannot_report_success(backup):
    from suisave.core import SuisaveConfigError

    job, source, target = backup
    with pytest.raises(SuisaveConfigError, match="No matching backup jobs"):
        Comet(source.parent / "comet.toml", logger).load(["typo"])
    assert not target.exists()


def test_offline_backup_does_not_block_custom_transfer(backup, monkeypatch, caplog):
    from suisave.core import SuisaveDriveError
    from suisave.cmds.run import run_jobs

    _, source, target = backup
    drive = source.parent / "second"
    drive.mkdir()
    config = source.parent / "comet.toml"
    with config.open("a") as stream:
        stream.write(f"""
[drives.local]
uuid = "second"
[[jobs.custom]]
name = "export"
sources = ["{source}"]
drives = ["local"]
target_base = "exports"
""")
    monkeypatch.setattr("suisave.struct.comet.get_mountpoint",
                        lambda uuid: drive if uuid == "second" else None)
    comet = Comet(config, logger)
    comet.load(None)
    assert [job.name for job in comet.jobs] == ["export"]
    assert "Skipping job photos" in caplog.text
    assert "archive" in caplog.text
    messages = []
    monkeypatch.setenv("SUISAVE_CONFIG_PATH", str(config))
    monkeypatch.setattr("suisave.cmds.run.notify",
                        lambda title, body, timeout: messages.append((title, body)))
    run_jobs(logger, interactive=False)
    assert messages == [("Backup partially complete", "Skipped drives: archive")]
    assert (drive / "exports/Family photos/café.jpg").read_bytes() == b"original"
    assert not target.exists()

    with pytest.raises(SuisaveDriveError, match="Connect and open"):
        comet.load(["photos"])
    comet.load(None, skip_drive_mnt_check=True)
    assert [job.name for job in comet.jobs] == ["photos", "export"]
