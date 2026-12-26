# 10-Minute Tutorial

This page is the quickest path from zero to a working `suisave` setup.

The goal is to get one local backup and one remote sync command running so the rest of the docs have some concrete context.

## What you will do

In about ten minutes, you will:

1. install `suisave`
2. create a minimal local backup config
3. run one local backup job
4. create a minimal remote sync config
5. run one remote push job

If you only care about one side, you can stop halfway through.

## 1. Install `suisave`

Follow the [installation guide](installation.md) to install the 0.3.3 checkout with `rpy tool` or `uv tool`. This tutorial uses commands and backup defaults from that version.

Check your installation before connecting the drive.

```bash
suisave --version
rsync --version
```

For the remote section, make sure SSH access to the target machine already works.

## 2. Create a local backup config

Start by creating the local config file:

```bash
suisave config init
```

If you want to confirm the exact path that local-drive backups use:

```bash
suisave config path
```

Then edit `~/.config/suisave/comet.toml` so it looks like:

If you want a different local config path, export `SUISAVE_CONFIG_PATH` before running the local-mode commands.

```toml
[drives.MYDRIVE]
uuid = "PUT-YOUR-DRIVE-UUID-HERE"

[[jobs.backup]]
name = "documents"
sources = ["/home/YOURUSER/Documents"]
drives = ["MYDRIVE"]
```

If you do not know the UUID yet, either list block devices with `lsblk`:

```bash
lsblk -o NAME,LABEL,UUID,MOUNTPOINT
```

Or use the built-in helper:

```bash
suisave config drive detect
```

You can also use the interactive picker:

```bash
suisave config drive select
```

Pick the UUID of the mounted backup drive you want to use, then either edit the file directly or register it with:

```bash
suisave config drive add MYDRIVE PUT-YOUR-DRIVE-UUID-HERE
```

## 3. Run the local backup

With the drive mounted, check the configuration and preview the files first.

```bash
suisave config validate
suisave run --dry-run --no-interactive
```

If the source and destination look right, open **SuiSave Backup** or start the dashboard from a terminal.

```bash
suisave run
```

For a terminal summary instead:

```bash
suisave run --no-interactive
```

If the config is correct, `suisave` will:

- load the active local config path (`~/.config/suisave/comet.toml` by default, or `SUISAVE_CONFIG_PATH` when set)
- resolve the drive mountpoint from the UUID
- build the destination path
- execute `rsync`

The only difference is the presentation layer. Both commands run the same local
backup jobs.

If you want to inspect the effective local config before you run anything:

```bash
suisave config show
```

If you want to validate the file or list the configured local jobs first:

```bash
suisave config validate
suisave config jobs
```

That is the core local-disk case working end to end.

## 4. Create a remote sync config

Move to a project directory:

```bash
cd /path/to/your/project
```

Create `suisave.remote.toml`:

```toml
[global]
default_rsync_flags = ["-azvh"]
default_mode = "push"

[remotes.home_server]
host = "your-server.example.com"
user = "your-user"
port = 22
base_path = "backups/projects"
identity_file = "./.secrets/suisave_ed25519"

[[jobs.sync]]
name = "project"
sources = ["./"]
remotes = ["home_server"]
```

This config says:

- connect to the named remote target over SSH
- treat the current directory as the source
- sync it into `backups/projects/...` on the remote side

## 5. Run the remote sync

Push the project to the remote host:

```bash
suisave remote sync --config ./suisave.remote.toml --push
```

If you want to inspect the configured remote jobs first:

```bash
suisave remote sync --config ./suisave.remote.toml --list-jobs
```

This makes the local side the "source of truth". If you later want to restore from the remote copy instead, use:

```bash
suisave remote sync --config ./suisave.remote.toml --pull
```

## 6. Understand the three direction modes

Remote sync is directional. That is the most important thing to understand before you rely on it.

- `--push`: local wins
- `--pull`: remote wins
- `--most-recent`: `suisave` compares mtimes and chooses

If you are unsure, prefer `--push` or `--pull` explicitly. `--most-recent` is useful, but it is still a "suisave doing its best, don't trust".

## 7. Know what to read next

If the local example worked, continue with:

- [Local Backup Overview](../local/overview.md)
- [Local Backup Config](../local/config.md)
- [Local Backup Commands](../local/commands.md)

If the remote example worked, continue with:

- [Remote Sync Overview](../remote/overview.md)
- [Remote Sync Config](../remote/config.md)
- [Remote Sync Modes](../remote/modes.md)
- [Remote Sync Commands](../remote/commands.md)

## Common first mistakes

(Most will try to exit cleanly with a readable error)

- using an unmounted drive in the local config
- typing the wrong UUID
- forgetting that remote sync always requires `--config`
- assuming remote sync is bidirectional by default
- expecting `--most-recent` to resolve

If something goes wrong, check [Troubleshooting](../reference/troubleshooting.md).
