from __future__ import annotations

from pathlib import Path
from typing import Any, List, Dict

import tomllib  # Python 3.11+
import socket
import logging

from suisave.struct.context import (
    GlobalConfig,
    Drive,
    AbstractJob,
    BackupJob,
    CustomJob,
)
from suisave.core import (
    SuisaveConfigError,
    SuisaveDriveError,
    get_mountpoint,
)

LOCAL_VENV_EXCLUDE = "--exclude=.venv/"


def safe_string(text, replace):
    """
    Quickly replace a text if I got None or an empty string.
    """
    if (text is None) or (text == ""):
        text = replace
    return text


def safe_get_list(data: dict, key: str, msg, error=SuisaveConfigError):
    """
    Quickly verify the integrity of a list from the data dictionary
    """
    drives: List[str] = data.get(key, None)
    if (drives is None) or (not drives):
        raise error(msg)

    return drives


def ensure_local_rsync_excludes(flags: List[str]) -> List[str]:
    """
    Ensure local-drive backups skip Python virtualenv directories by default.
    """
    final_flags = list(flags)
    if not any(flag.startswith("--exclude=.venv") for flag in final_flags):
        final_flags.append(LOCAL_VENV_EXCLUDE)
    return final_flags


def check_sources(
    sources: List[Path], job_name: str, logger: logging.Logger
) -> List[Path]:
    """
    From a list of sources, check whether they exist or not.
    If something does not exist, it exits cleanly.
    """
    bad_sources: List[str] = []
    good_sources: List[Path] = []
    for s in sources:
        s = Path(s)
        if not s.is_dir():
            bad_sources.append(str(s))
        else:
            logger.debug(f"found source {s} for job {job_name}")
            good_sources.append(s)

    if bad_sources:
        raise SuisaveConfigError(f"Cannot find these source folders for {job_name}: {bad_sources}")

    return good_sources


class Comet:
    """
    Base config class parser and loader of globals, drives and jobs.

    It is called Comet because of Hoshimachi Suisei :)
    No renaming.
    """

    def __init__(self, path: Path, logger: logging.Logger):
        self.offline_drives: set[str] = set()
        self.path = path
        self.logger = logger

        self.global_config: GlobalConfig = None
        self.drives: List[Drive] = None
        self.jobs: List[AbstractJob] = None

    def load(self, jobs_to_run: list[str], **kwargs) -> None:
        """
        Parse the configuration file according to the jobs that
        are actually going to be run.

        Initializes instance fields.

        Parameters:
        ----------
        * jobs_to_run: list[str]

        Returns:
        ----------
        * None
        """
        toml_file = self._read()

        # parse the global options and return a config object
        global_data = toml_file.get("global", None)
        if global_data is None:
            global_data = dict()
        self.global_config = self._parse_global(global_data)

        drives_data = toml_file.get("drives", None)
        if not drives_data:
            raise SuisaveConfigError("Drive table is empty! Try setting up a drive.")

        self.drives = self._parse_drives(drives_data, **kwargs)

        jobs_data = toml_file.get("jobs", {})
        self.jobs = self._parse_jobs(jobs_data, jobs_to_run, set(drives_data))

    def _read(self) -> Dict[str, Any]:
        """
        Read the TOML file from the config directory.

        Returns:
        ----------
        * config_dict: Dict[str, Any]
        """
        try:
            with self.path.open("rb") as f:
                return tomllib.load(f)
        except FileNotFoundError:
            raise SuisaveConfigError(f"Config file not found: {self.path}")
        except tomllib.TOMLDecodeError as e:
            raise SuisaveConfigError(f"TOML parse error: {e}") from e

    def _parse_global(self, data: Dict[str, Any]) -> GlobalConfig:
        """
        Parse the configuration file according to the jobs that
        are actually going to be run.

        Initializes instance fields.

        Parameters:
        ----------
        * jobs_to_run: list[str]

        Returns:
        ----------
        * None
        """
        pc_name = data.get("pc_name", None)
        if pc_name is None or pc_name == "":
            hostname = socket.gethostname()
            machine_id = Path("/etc/machine-id").read_text().strip()[:6]
            pc_name = f"{hostname}-{machine_id}"

        tg_base = data.get("default_target_base", None)
        if tg_base is None or tg_base == "":
            tg_base = Path("backups")
        else:
            tg_base = Path(tg_base)

        rsync_flags = data.get("default_rsync_flags", None)
        if (rsync_flags is None) or (rsync_flags == "") or (not rsync_flags):
            rsync_flags = ["-avh"]
        rsync_flags = ensure_local_rsync_excludes(rsync_flags)

        self.logger.debug("loaded global options file")

        return GlobalConfig(
            pc_name=pc_name,
            default_tg_base=tg_base,
            default_rsync_flags=rsync_flags,
        )

    def _parse_drives(self, data: dict[str, Any], **kwargs) -> list[Drive]:
        """
        Parse and get the information of all mounted drives.
        """
        drives = []

        skip_drive_mnt_check = kwargs.get("skip_drive_mnt_check", False)
        for name, value in data.items():
            uuid = value.get("uuid", None)
            if uuid is None or uuid == "":
                raise SuisaveDriveError(
                    f"Not a valid UUID for drive f{name}, got {uuid=}."
                )
            mountpoint = get_mountpoint(uuid)
            if (mountpoint is None) and not skip_drive_mnt_check:
                continue

            self.logger.debug(f"found drive {name} with {uuid} at {mountpoint}")
            drives.append(Drive(name, uuid, mountpoint))

        self.logger.debug("loaded drive information")
        return drives

    def _parse_jobs(
        self,
        data: Dict[str, Any],
        jobs_to_run: List[str],
        configured_drives: set[str],
    ) -> List[AbstractJob]:
        """
        Parse the jobs to run

        Throws an error for invalid sources.
        Skips jobs without mounted drives.
        """
        final_jobs: List[AbstractJob] = []
        self.offline_drives.clear()
        available = {drive.name for drive in self.drives}

        # first go through all of the types of backups
        for jobtype, jobdata in data.items():
            # and first compute some of the shared logic that they have
            for i, raw_job in enumerate(jobdata):
                # determine and error handle the job name
                name = safe_string(raw_job.get("name", None), f"unnamed-{i}")

                if (jobs_to_run is not None) and (name not in jobs_to_run):
                    self.logger.debug(f"skipping job {name} as per user's instruction")
                    continue

                drives_in_job = safe_get_list(
                    raw_job, "drives", msg=f"There are no drives for job: {name}"
                )
                unknown = set(drives_in_job) - configured_drives
                if unknown:
                    raise SuisaveConfigError(
                        f"Unknown drive(s) for job {name}: {', '.join(sorted(unknown))}"
                    )

                todo_drives = [drive for drive in self.drives if drive.name in drives_in_job]
                missing = set(drives_in_job) - available
                if missing:
                    self.offline_drives.update(missing)
                    labels = ", ".join(sorted(missing))
                    if not todo_drives:
                        self.logger.warning("Skipping job %s. No mounted drives among %s.", name, labels)
                        continue
                    self.logger.warning("Job %s is skipping unmounted drives: %s.", name, labels)

                sources = safe_get_list(
                    raw_job, "sources", msg=f"There are no sources for job: {name}"
                )
                good_src = check_sources(sources, name, self.logger)

                # here there is no elegant way other than just go one by one
                if jobtype == "backup":
                    final_jobs.append(
                        BackupJob(
                            name,
                            good_src,
                            todo_drives,
                            global_config=self.global_config,
                        )
                    )

                elif jobtype == "custom":
                    # finally, the rsync flags
                    flags: List[str] = raw_job.get("flags", None)
                    if (flags is None) or (not flags):
                        flags = self.global_config.default_rsync_flags
                    else:
                        flags = ensure_local_rsync_excludes(flags)

                    tg_base: Path = raw_job.get("target_base", None)
                    if tg_base is None:
                        tg_base = self.global_config.default_tg_base
                    tg_base = Path(tg_base)

                    final_jobs.append(
                        CustomJob(
                            name,
                            good_src,
                            todo_drives,
                            tg_base=tg_base,
                            rsync_flags=flags,
                        )
                    )

        if not final_jobs and self.offline_drives:
            labels = ", ".join(sorted(self.offline_drives))
            raise SuisaveDriveError(f"Connect and open a backup drive ({labels}), then try again.")
        if not final_jobs:
            raise SuisaveConfigError("No matching backup jobs. Check the job names in your config.")
        return final_jobs
