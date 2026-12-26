# Installation

SuiSave runs on Linux with Python 3.11 or newer and `rsync`. Interactive drive discovery uses `lsblk`. Remote sync also requires an SSH client.

Choose **one** tool manager, [rpy](https://github.com/reiko-studio/rpy) or [uv](https://docs.astral.sh/uv/). Both install `suisave` and `suidesk` in an isolated environment.

## Install 0.3.3 from this checkout

Run these commands from the repository root. The full-screen dashboard is included.

**With rpy**

```bash
rpy build
rpy tool install ./dist/suisave-0.3.3-py3-none-any.whl
```

**With uv**

```bash
uv tool install .
```

## Install the published release

**Check the version before backing up.** The published 0.3.1 release can delete files that exist only on the backup drive. The safer defaults and launcher fixes described here are in 0.3.3.

With rpy, run `rpy tool install suisave`. With uv, run `uv tool install suisave`.

## Verify the installation

```bash
suisave --version
```

If the shell cannot find `suisave`, check that `~/.local/bin` is on your `PATH` for rpy. For uv, run `uv tool update-shell`. Open a new terminal and try again.

## Add the desktop launcher

Run this once as the person who will use the backup drive.

```bash
suidesk
```

After setup, open **SuiSave Backup** from the application menu to start a local backup. Run `suidesk` again after reinstalling or moving the tool.

## Next steps

Follow the [tutorial](tutorial.md#2-create-a-local-backup-config) to configure your drive and preview the first backup.

## Docs development

From the repository root, start the local documentation server with the docs dependencies.

```bash
uv run --extra docs mkdocs serve
```
