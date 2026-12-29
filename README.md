# suisave

![Repository](https://img.shields.io/badge/repo-suisave-blue?logo=github) ![Development Status](https://img.shields.io/badge/status-alpha-green?logo=github)

![PyPI - Version](https://img.shields.io/pypi/v/suisave)

![logo](./assets/suisave-logo.svg)

A simple, declarative backup tool. An automated frontend for [rsync](https://github.com/RsyncProject/rsync).

> [!WARNING]
> This project was completely rewritten on v.0.3.0 with many breaking changes. To recompile the previous version, refer to the alternative branches.

suisave automates the process of making backups of your files to external storage, in a _declarative_ way. That is, given a static configuration file `comet.toml`, `suisave` will parse it and make all of your backups to their corresponding devices exactly how you wrote it. Being just a set of files, or your whole PC.

**Why choose `suisave`?**

If you...

* are in the niche of being constantly tired of having to think about managing your backups properly into physical, external devices, adding redundancy, and copying and pasting multiple times.

* like to only execute one single command to execute all of your backups from a single, static configuration file.

Then suisave is for you. Additionally, suisave is simple enough that even my mom uses it.

> [!NOTE]
> The name _suisave_.
> I am obsessed with VTubers, and put references everywhere I can. This is a reference to my kamioshi [Hoshimachi Suisei](https://www.youtube.com/channel/UC5CwaMl1eIgY8h02uZw7u8A).

## Requirements

SuiSave runs on Linux with Python 3.11 or newer and `rsync`. Interactive drive discovery uses `lsblk`. Remote sync also requires an SSH client.

## Quick start

Choose **one** tool manager, [rpy](https://github.com/reiko-studio/rpy) or [uv](https://docs.astral.sh/uv/). Both install `suisave` and `suidesk` in an isolated environment.

### Install 0.3.3 from this checkout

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

### Install the published release

**Check the version before backing up.** The published 0.3.1 release can delete files that exist only on the backup drive. The safer defaults and launcher fixes described here are in 0.3.3.

With rpy, run `rpy tool install suisave`. With uv, run `uv tool install suisave`.

### Verify the installation

```bash
suisave --version
```

### Add the desktop launcher

Run this once as the person who will use the backup drive.

```bash
suidesk
```

After setup, open **SuiSave Backup** from the application menu to start a local backup. Run `suidesk` again after reinstalling or moving the tool.

### Minimal configuration file

Initialize the local config file with:

```bash
suisave config init
```

Then edit `~/.config/suisave/comet.toml` and add the following information.
If you want a different local config path, set `SUISAVE_CONFIG_PATH` before running `suisave`:

```bash
export SUISAVE_CONFIG_PATH=/path/to/comet.toml
```

Then use:

```toml
[drives.MYLABEL]
uuid = "XXXXXXXXXXXXXXX"


[[jobs.backup]]
name = "general"
sources = ["/home/USERNAME"]
drives = ["MYLABEL"]
```
> [!NOTE]
> You can retrieve the UUID of your disk with
> ```
> lsblk -o NAME,LABEL,UUID
> ```

### Everyday backups

After setup, run `suisave config validate` and preview the first run with `suisave run --dry-run --no-interactive`.

1. Plug in the backup drive and open it in the file manager.
2. Open **SuiSave Backup** from the application menu.
3. Wait for **Backup complete**. Press **Q** to close, then eject the drive in the file manager before unplugging it.

If the backup fails, leave the drive connected and check the message. After your first backup, open a few files on the drive to check the copies.

**Upgrading to 0.3.3** — Local backups and remote pushes now keep destination-only files by default. Check existing configs for explicit `--delete` flags or `delete = true` before running. Changed files can still overwrite older copies. SuiSave does not keep version history.

### Running

SuiSave warns about disconnected drives and continues with all mounted destinations, including custom jobs. If no selected job has a mounted destination, the run stops with an error.

Connect and mount the registered drive in the configuration file, and run

```bash
suisave run
```

For the non-TUI terminal dashboard plus shell summary table:

```bash
suisave run --no-interactive
```

To preview local changes without writing them:

```bash
suisave run --dry-run --no-interactive
```

Your files will be synced to `/path_to_disk/backups/hostname-machine-id/`

## Detailed Configuration and Usage

The backups are configured through a `.toml` file under `~/.config/suisave/comet.toml` by default. If `SUISAVE_CONFIG_PATH` is set, local-mode commands use that path instead. See the [commented example template](./templates/comet.toml).

The local config workflow now has a small dedicated command family:

```bash
suisave config init
suisave config path
suisave config show
suisave config validate
suisave config jobs
```

And for drive management:

```bash
suisave config drive ls
suisave config drive detect
suisave config drive select
```

For a safe preview before a real run:

```bash
suisave run --dry-run --no-interactive
suisave remote sync --config ./suisave.remote.toml --push --dry-run
```

To inspect configured jobs before choosing names or modes:

```bash
suisave config jobs
suisave remote sync --config ./suisave.remote.toml --list-jobs
```

In summary, suisave requires two things
1. A table of drives that you can use, each identified by their UUID
2. Rsync jobs to do

once that is set up, simply run
```
suisave run
```

The default local runner uses the Textual TUI.
If you want the non-interactive terminal dashboard and shell summary output instead, run `suisave run --no-interactive`.

If you want to inspect the effective local config before running a backup, use:

```bash
suisave config show
```

### Registering drives

Drives are registered by a `LABEL` and their `UUID`. You can manually get them via `lsblk`, and either edit the config file or run
```
suisave config drive add LABEL UUID
```
A better way is to connect and mount the desired drives and inspect them with:
```
suisave config drive detect
```

If you prefer an interactive picker for adding or removing drives, run:

```
suisave config drive select
```

To inspect the configured labels and whether they are currently mounted, run:

```
suisave config drive ls
```

> [!NOTE]
> To remove a drive, run
> ```
> suisave config drive rm LABEL # the registered label
> ```
> No need for UUID here. Or simply do it via `suisave config drive select`.


### Jobs

Any rsync job requires
1. A name
2. A `target_base` directory (relative to drive mountpoint)
3. A list of `sources`
4. A list of `drives`
5. A list of `flags`

Then rsync runs
```
rsync flags /path/to/source /mountpoint/target_base/relative/path/to/source
```

For local-drive backups, `suisave` automatically adds `--exclude=.venv/` unless
that exclude is already present in the job flags.

There are two types of jobs: backups and custom. 

**Backup Jobs:**

Backup jobs are a subset of the custom jobs where some defaults are assumed

1. The target base is by default `backups/hostname-machine-id`. 
The main idea is to have an identical copy of your home directory with redundancy backed up. This way you can have multiple computer backed up to the same drive.

These options can be changed via `default_target_base` and `pc_name` in the `[global]` table.

2. The rsync flags are taken from the `[global]` table.
By default local backups also skip `.venv/` directories.

**Custom Jobs:**

These are general and require you to provide all fields. They exist just in case you need more flexibility.
Local custom jobs also get the `.venv/` exclude added automatically.

## Remote Sync

Remote sync is separate from the mounted-drive backup flow. Use it when you want to sync a project-local directory to a remote machine over SSH without storing that config in `~/.config/suisave/comet.toml`.

Use a local config file instead. See [templates/suisave.remote.toml](./templates/suisave.remote.toml).

### Remote config example

```toml
[global]
default_rsync_flags = ["-azvh"]
default_mode = "push"

[remotes.home_server]
host = "storage.example.com"
user = "backup"
port = 22
base_path = "backups/projects"
identity_file = "./.secrets/suisave_ed25519"
ssh_options = ["StrictHostKeyChecking=accept-new"]

[remotes.home_server.jump_host]
host = "jump.example.com"
user = "relay"
port = 22
identity_file = "./.secrets/suisave_jump_ed25519"
ssh_options = ["StrictHostKeyChecking=accept-new"]

[remotes.workstation]
host = "10.96.5.90"
user = "reiko"
base_path = "/home/reiko/Documents/experiment-code"

[remotes.workstation.alternate_host]
host = "100.64.12.34"
user = "reiko"

[remotes.offsite_box]
host = "offsite.example.com"
user = "backup"
port = 22
base_path = "mirror/projects"
identity_file = "./.secrets/suisave_ed25519"

[[jobs.sync]]
name = "project"
sources = ["./"]
remotes = ["home_server", "offsite_box"]
mode = "push"
delete = false
```

### Remote usage

Push local files to the remote host:

```bash
suisave remote sync --config ./suisave.remote.toml --push
```

Pull remote files into the current machine:

```bash
suisave remote sync --config ./suisave.remote.toml --pull
```

Let `suisave` choose the direction from the newest local or remote mtime:

```bash
suisave remote sync --config ./suisave.remote.toml --most-recent
```

Aliases are also supported:

```bash
suisave remote sync --config ./suisave.remote.toml --local
suisave remote sync --config ./suisave.remote.toml --remote
```

Run only one named job:

```bash
suisave remote sync --config ./suisave.remote.toml --name project --push
```

Run an ad hoc sync from the current directory without using `[[jobs.sync]]`:

```bash
suisave remote sync --config ./suisave.remote.toml --source "$PWD" --push
```

Choose one remote target explicitly:

```bash
suisave remote sync --config ./suisave.remote.toml --pull --target home_server
```

### Remote config notes

* `[remotes.<label>]` replaces `[drives]` for this mode.
* A remote can optionally include a nested `jump_host` table to mirror `ProxyJump` / bastion SSH setups.
* A remote can optionally include a nested `alternate_host` table for tailscale/zerotier/private-network addresses.
* `identity_file` is resolved relative to the remote config file.
* Relative job `sources` are resolved from the current working directory.
* `base_path` belongs to each remote target and defines the remote-side root path.
* `jump_host` is opt-in at runtime. Pass `--use-jump-host` to route that run through the configured bastion.
* `alternate_host` is opt-in at runtime. Pass `--use-alternate-host` to use the alternate endpoint when configured.
* `--jump-and-alt-host` is a shorthand for using both routing choices in one run.
* The jump host can have its own `host`, `user`, `port`, `identity_file`, and `ssh_options`.
* `jump_host` can itself contain another `jump_host` if you need multiple SSH hops.
* The alternate host can also have its own `jump_host` if its route still needs a bastion.
* Jobs reference one or more remotes with `remotes = ["label"]`.
* `default_mode` can be `push`, `pull`, or `most_recent`.
* `--most-recent` compares the newest local and remote mtimes for each source pair.
* If `--most-recent` sees effectively equal mtimes, it aborts and asks for an explicit direction.
* Remote deletion requires `delete = true` or `--delete`. Use `--no-delete` to disable it for one run.
* `push` can fan out to several remotes, but `pull` and `--most-recent` require a single selected remote when a job references many.
* The remote host needs standard shell tools for `--most-recent`: `sh`, `find`, `sort`, `head`, and `stat`.
