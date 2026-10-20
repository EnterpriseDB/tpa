---
description: Display the command journal for a TPA cluster.
---

# Cluster command journal

Every time you run a tpaexec command against a cluster,
TPA appends an entry to `tpaexec.log` in the cluster
directory. The journal is automatic and requires no
configuration.

Commands that do not target a cluster (`help`, `info`,
`version`, `setup`, `selftest`) are not recorded, and
neither is `tpaexec journal` itself, so reading the
journal never changes it. Failed commands are recorded
like any other, with their exit code.

## Location

```text
<cluster-dir>/tpaexec.log
```

The file is created on the first command that targets
the cluster directory (typically `tpaexec configure`).

## Format

The journal uses [JSONL](https://jsonlines.org/) format
(one JSON object per line). There are two types of entry.

### Init entry

The first line in every journal is an init entry,
written automatically when the file is created. It
identifies the cluster so the journal is meaningful
even when sent to someone without the surrounding
cluster directory.

| Field | Description |
|-------|-------------|
| `event` | Always `"init"` |
| `cluster_name` | The `cluster_name` from `config.yml`, or `null` if the file does not exist |
| `timestamp` | ISO 8601 timestamp in local time, with its UTC offset (see [Timestamps](#timestamps)) |

### Command entries

All subsequent lines are command entries, one per
tpaexec invocation:

| Field | Description |
|-------|-------------|
| `timestamp` | ISO 8601 timestamp in local time, with its UTC offset (see [Timestamps](#timestamps)) |
| `command` | The tpaexec subcommand (`configure`, `deploy`, etc.) |
| `argv` | Additional command-line arguments, with possible secrets masked (see [Secrets on the command line](#secrets-on-the-command-line)) |
| `tpa_version` | TPA version string |
| `python` | Python version used |
| `config_yml_sha256` | SHA-256 hash of `config.yml` at the time of the command, or `null` if the file does not exist |
| `exit_code` | Process exit code (0 = success), or -1 if tpaexec was terminated by a signal (such as Ctrl-C or `kill`) before the command finished |
| `duration_seconds` | Wall-clock duration of the command |

## Example

After running configure, provision, and deploy on a
cluster, `tpaexec.log` might contain:

```json
{"event": "init", "cluster_name": "speedy", "timestamp": "2026-03-10T14:02:01+01:00"}
{"timestamp": "2026-03-10T14:02:01+01:00", "command": "configure", "argv": ["~/clusters/speedy", "--architecture", "PGD-S", "--postgresql", "16"], "tpa_version": "v24.1", "python": "3.12.8", "config_yml_sha256": "a3f8e1...", "exit_code": 0, "duration_seconds": 1.2}
{"timestamp": "2026-03-10T14:02:15+01:00", "command": "provision", "argv": [], "tpa_version": "v24.1", "python": "3.12.8", "config_yml_sha256": "a3f8e1...", "exit_code": 0, "duration_seconds": 45.3}
{"timestamp": "2026-03-10T14:03:02+01:00", "command": "deploy", "argv": [], "tpa_version": "v24.1", "python": "3.12.8", "config_yml_sha256": "a3f8e1...", "exit_code": 0, "duration_seconds": 312.7}
```

## Viewing the journal

Use `tpaexec journal` to display a formatted summary:

```shell
tpaexec journal <cluster-dir>
```

```output
Cluster: speedy
  Date               Command         Exit  Duration  Config    Status
  -----------------  --------------  ----  --------  --------  --------------------
  2026-03-10 14:02   configure          0      0.9s  a3f8e1da
  2026-03-10 14:02   provision          0     45.3s  a3f8e1da
  2026-03-10 14:03   deploy             0   5m 12s   a3f8e1da
  2026-03-10 16:20   deploy             2   3m 07s   b7c1a3f0  FAILED, config changed
  2026-03-12 09:41   deploy             0   4m 58s   b7c1a3f0  TPA v24.1 -> v24.2, Python 3.12.8 -> 3.12.9
```

The Date column shows each entry's time as it was recorded (see
[Timestamps](#timestamps)). The Config column shows
the first 8 characters of the `config.yml` hash. The
Status column flags what is different from the previous
entry:

- `FAILED` when the exit code is greater than zero.
- `INTERRUPTED` when the exit code is -1: tpaexec was terminated
  before the command finished. The journal cannot tell which
  signal it was.
- `config changed` when the `config.yml` hash differs.
- `TPA <old> -> <new>` when a different TPA version ran the
  command, for example after an upgrade.
- `Python <old> -> <new>` when a different Python ran it,
  which usually means the TPA virtualenv was rebuilt.

The version fields are stored on every entry, but only
shown when they change, so the table stays readable. A
change is reported on the entry where it happened, even
if you filter the output, and entries without a recorded
value are skipped rather than counted as a change.

These flags cannot reveal a virtualenv that was rebuilt with
the same TPA and Python versions.

When the output is a terminal and no filter is given, only
the last 50 entries are shown, followed by a note giving
the total. Use `--last`, `--since`, or any other filter to
see more, or `--json`, which is never truncated.

### Options

Show only failed commands:

```shell
tpaexec journal <cluster-dir> --failed
```

Show only deploy commands:

```shell
tpaexec journal <cluster-dir> --command deploy
```

Show entries since a given date or time, read in local time:

```shell
tpaexec journal <cluster-dir> --since 2026-03-10
tpaexec journal <cluster-dir> --since 2026-03-10T14:00
```

Show the last N entries:

```shell
tpaexec journal <cluster-dir> --last 5
```

Output raw JSONL instead of a table (useful for
piping to `jq` or other tools):

```shell
tpaexec journal <cluster-dir> --json
```

Options can be combined. For example, show the last
3 failed deploys:

```shell
tpaexec journal <cluster-dir> --command deploy --failed --last 3
```

### Querying with jq

Because the file is JSONL, each line can also be
parsed directly with
[`jq`](https://jqlang.github.io/jq/):

Show the last five commands:

```shell
tail -5 ~/clusters/speedy/tpaexec.log | jq .
```

List all failed commands:

```shell
jq 'select(.exit_code != 0)' tpaexec.log
```

Show deployment history with duration:

```shell
jq 'select(.command == "deploy")
    | {timestamp, duration_seconds, exit_code}' \
    tpaexec.log
```

Detect whether `config.yml` changed between deploys:

```shell
jq 'select(.command == "deploy")
    | {timestamp, config_yml_sha256}' \
    tpaexec.log
```

## Notes

- The journal is append-only. TPA never rotates, truncates,
  or rewrites the file. It survives `tpaexec deprovision`,
  so the command history remains available even after
  the cluster infrastructure is torn down. See
  [Log rotation](#log-rotation) below.
- Journal writes are best-effort. A failure to write
  an entry (for example, due to a read-only filesystem)
  will not affect the tpaexec command itself: its exit
  status and output are unchanged, and nothing the journal
  code prints is shown. If the write is stuck, tpaexec waits
  for it for about ten seconds and then exits without the
  entry rather than hang.
- The `config_yml_sha256` field records a hash of the
  file contents, not the contents themselves. A change
  in hash between consecutive entries indicates that
  `config.yml` was modified.
- If `tpaexec configure` fails before creating the
  cluster directory, the failure is not journaled
  (there is nowhere to write it). Once the directory
  exists, all subsequent commands — including failed
  ones — are recorded.

## Timestamps

Timestamps are recorded in the local time of the machine that ran
the command, with the UTC offset, for example
`2026-03-10T14:02:15+01:00`. This is the same clock as
`ansible.log`, which also uses local time (without the offset), so
an entry's date and time match what you see in `ansible.log` when
you investigate the same run.

Because the offset is part of each entry, a timestamp is
unambiguous even when clocks go back and a local time occurs
twice. It does not record the name of the time zone, only its
offset.

The journal lives on the control host, so its entries normally
share one offset. It can still hold more than one: the offset
changes when daylight saving starts or ends, and again if the host's
time zone is changed or the cluster directory is moved to another
control host. To compare entries across such a change, compare them
as points in time, as `tpaexec journal` does; sorting the text only
works while the offset is the same. The Date column shows each
entry's own recorded time, and `--since` is read in the local time
of the machine where you run `tpaexec journal`.

## Secrets on the command line

tpaexec passes options it does not recognise through to
`ansible-playbook`, so a secret can end up in the command
line, for example `-e db_password=...`. Because the journal
is meant to be easy to share, TPA masks the following in
the recorded `argv`, replacing the value with `***`:

- `-e` / `--extra-vars`: variable names are kept, and the
  value is masked when the name contains `pass`, `token`,
  `secret`, `key`, `credential` or `auth`
  (case-insensitive). JSON values are masked by key in the
  same way. A value that cannot be parsed is masked
  entirely, and `@file` is left as is, since it only
  names a file.
- `-a` / `--args` (for `tpaexec cmd`): always masked,
  because it is free-form text.

Other values, such as `-e deploy_hosts=keeper`, are kept
because they are useful when troubleshooting.

This is a best-effort safeguard, not a guarantee: a secret
stored under a variable name that does not look like one
(or passed in some other option) is not recognised. Prefer
to keep secrets out of the command line altogether, using
the vault, an environment variable such as
`EDB_SUBSCRIPTION_TOKEN`, or `-e @file`, and review a
journal before you share it.

## Git

If the cluster directory is a git repository (the default for
`tpaexec configure`, unless you use `--no-git`, and always for
Ansible Tower clusters), `tpaexec.log` is listed in its
`.gitignore`. The journal records what was run on your machine, and
is not part of the cluster definition, so it should not be
committed or pushed to a Tower remote. TPA itself never adds it,
the ignore entry just keeps it out of a later `git add -A`.

The entry is added when `tpaexec configure` creates the repository,
and by `tpaexec provision` for Ansible Tower clusters. A repository
that does not have it is not changed otherwise. To get the same
protection, add the line `tpaexec.log` to the `.gitignore` in the
cluster directory.

## Log rotation

TPA does not rotate `tpaexec.log`, and this is deliberate.

- The journal exists to answer "what was run against this
  cluster, and when?" for as long as the cluster exists.
  Automatic rotation would discard or hide the older
  entries, which are often the ones needed when
  investigating a problem that took a while to show up.
- The file grows slowly. Each tpaexec invocation adds one
  line of about 270 bytes, and invocations are triggered by
  people or by their automation, not by the cluster
  itself. Ten thousand commands come to less than 3 MB.
- Keeping the writer to a single append keeps it simple
  and safe. TPA does not rename, lock, or rewrite
  the file while a command is finishing, so there is
  nothing in the journal code that could interfere with
  a concurrent tpaexec command or leave the file half
  rotated.

If you do want to rotate or archive the journal, for
example because the cluster directory is backed up and
you want to keep the live file small, you can do so
yourself at any time. Either renaming the file or
truncating it in place is safe:

```shell
mv tpaexec.log tpaexec.log.2026-03
```

The next tpaexec command that targets the cluster
creates a new `tpaexec.log` that starts with a fresh init
entry, so the new file is still self-identifying.

`tpaexec journal` only reads the current `tpaexec.log`.
To query an archived file, use `jq` on it directly (see
[Querying with jq](#querying-with-jq)). If a line in the
journal is damaged, for example because a write was cut
off, `tpaexec journal` skips it and prints a warning
rather than failing.
