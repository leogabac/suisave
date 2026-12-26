# suisave

![suisave logo](assets/suisave-logo.svg)

`suisave` is a small Linux-only CLI that wraps `rsync` with declarative TOML config files.

It exists for one reason: turn repetitive backup and sync commands into a config you can trust and run without thinking too much every time.

`suisave` does not try to be a universal backup platform, a cloud sync service, or a full orchestration software. There are better tools to do that. It focuses on a small set of `rsync`-driven tasks that are common enough to be annoying to write by hand.

## Features

`suisave` currently supports two main modes:

- mounted-drive backups for local external disks identified by UUID
- remote sync over SSH with a project-local config file

## Start here

- [Install SuiSave](guide/installation.md) with `rpy tool` or `uv tool`.
- Read [Concepts](guide/concepts.md) for the mental model behind local backups and remote sync.
- Go to [Local Backup Overview](local/overview.md) if your target is a mounted external drive.
- Go to [Remote Sync Overview](remote/overview.md) if your target is a remote SSH host.
- Read [Local Backup Commands](local/commands.md) if you want the new `config init`, `config show`, and drive-management workflow first.

## Quick examples

Local backup with a mounted drive:

```bash
suisave config init
# Edit ~/.config/suisave/comet.toml to add your drive UUID and backup jobs.
suisave config validate
suisave run --dry-run --no-interactive
```

Remote push preview:

```bash
suisave remote sync --config ./suisave.remote.toml --list-jobs
suisave remote sync --config ./suisave.remote.toml --push --dry-run
```

Remote pull:

```bash
suisave remote sync --config ./suisave.remote.toml --pull
```

## Docs organization

The site is split into four parts:

- `Guide` explains the overall model and the intended usage.
- `Local Backups` covers the original mounted-drive backup path.
- `Remote Sync` covers the project-local SSH path.
- `Reference` collects templates, edge cases, and troubleshooting notes.

If you are new to the project, the best reading order is:

1. [Installation](guide/installation.md)
2. [Concepts](guide/concepts.md)
3. [10-Minute Tutorial](guide/tutorial.md)
4. either [Local Backup Overview](local/overview.md) or [Remote Sync Overview](remote/overview.md)

## Docs development

From the repository root, start the local documentation server with the docs dependencies.

```bash
uv run --extra docs mkdocs serve
```
