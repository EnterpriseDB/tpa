#!/usr/bin/env python3
#
# © Copyright EnterpriseDB UK Limited 2015-2026 - All rights reserved.

"""
TPA journal — records tpaexec command invocations in JSONL format.

Every time a tpaexec command runs against a cluster directory, the bash
dispatcher (bin/tpaexec) calls this module to append a single-line JSON
object to <cluster_dir>/tpaexec.log.  The resulting file is a JSONL log
that can be queried with tools like jq to answer questions such as:

  - When was this cluster last deployed, and did it succeed?
  - Did config.yml change between consecutive deploys?
  - What TPA version was used for a given operation?

This module is invoked in two ways:

  1. As a Python import — write_entry() is the main entry point.
  2. As a standalone script — bin/tpaexec shells out to main() so that
     journal writes happen in a separate process and cannot affect the
     exit code of the tpaexec command itself (its output is discarded
     and its failure ignored by the bash caller).

As a script it is run with the cluster directory as its working
directory and is given no path: it only ever touches ./tpaexec.log and
./config.yml.  There is deliberately no way to point it at another file.
"""

import hashlib
import json
import os
import re
import shlex
import sys
from datetime import datetime, timezone

# Name of the journal file, in the cluster directory.
JOURNAL_FILENAME = "tpaexec.log"

# Placeholder written in place of a value that may be a secret.
MASK = "***"

# A variable name that looks like it holds a secret.  Deliberately broad:
# masking a harmless value (e.g. "keyring_backend") costs a little
# troubleshooting detail, whereas leaking a credential into a file that
# people are encouraged to send to others is much worse.
_SECRET_KEY_RE = re.compile(r"pass|token|secret|key|credential|auth", re.IGNORECASE)


def _mask_json(value):
    """Return a copy of parsed JSON with secret-looking values masked.

    The value of any dict key matching _SECRET_KEY_RE is replaced
    entirely (whatever its type); other values are searched recursively.
    """
    if isinstance(value, dict):
        return {
            k: MASK if _SECRET_KEY_RE.search(str(k)) else _mask_json(v)
            for k, v in value.items()
        }
    if isinstance(value, list):
        return [_mask_json(v) for v in value]
    return value


def _redact_extra_vars(value):
    """Mask secrets in the value of an ansible -e/--extra-vars option.

    ansible accepts three forms, each handled differently:

      - "@file": only a path, left as is.
      - JSON ("{...}"): parsed and masked by key; masked entirely
        if it cannot be parsed.
      - "key=value key2=value2": values are masked where the key
        looks secret.  A word with no "=" cannot be attributed to a
        key, so it is masked.
    """
    if value.startswith("@"):
        return value

    if value.lstrip()[:1] in ("{", "["):
        try:
            return json.dumps(_mask_json(json.loads(value)))
        except ValueError:
            return MASK

    try:
        words = shlex.split(value)
    except ValueError:
        return MASK

    # Masked words are emitted bare (shlex would needlessly quote the
    # asterisks); kept words are re-quoted so spaces survive.
    redacted = []
    for word in words:
        key, sep, _ = word.partition("=")
        if not sep:
            redacted.append(MASK)
        elif _SECRET_KEY_RE.search(key):
            redacted.append(f"{shlex.quote(key)}={MASK}")
        else:
            redacted.append(shlex.quote(word))
    return " ".join(redacted)


# Options whose value is the next argument ("-e x=y").
_EXTRA_VARS_OPTIONS = ("-e", "--extra-vars")
_FREE_TEXT_OPTIONS = ("-a", "--args")

# The same options in their "--option=value" spelling.
_EXTRA_VARS_PREFIX = "--extra-vars="
_ARGS_PREFIX = "--args="


def _redact_joined(arg):
    """Mask the value in a joined spelling of an option, if arg is one.

    Handles "--extra-vars=x=y", "--args=...", "-ex=y" and "-a...".
    Returns the masked argument, or None if arg is not one of these.
    """
    if arg.startswith(_EXTRA_VARS_PREFIX):
        value = arg[len(_EXTRA_VARS_PREFIX) :]
        return _EXTRA_VARS_PREFIX + _redact_extra_vars(value)
    if arg.startswith(_ARGS_PREFIX):
        return _ARGS_PREFIX + MASK
    if arg.startswith("--") or len(arg) <= 2:
        return None
    if arg.startswith("-e"):
        return "-e" + _redact_extra_vars(arg[2:])
    if arg.startswith("-a"):
        return "-a" + MASK
    return None


def redact_argv(argv):
    """Return argv with values that may be secrets masked.

    tpaexec passes unrecognised options through to ansible-playbook, so
    a user can put a secret on the command line (-e db_password=...,
    or inside the free-form string given to "tpaexec cmd -a").  The
    journal would then store it in plaintext in a file that is meant
    to be shared when asking for help.  This is best-effort, by
    structure rather than by guessing at values:

      - -e / --extra-vars: variable names are kept; values are masked
        when the name looks secret (see _redact_extra_vars).
      - -a / --args: the whole value is masked, because it is
        free-form text that cannot be reliably parsed.

    Both the separate ("-e x=y") and joined ("--extra-vars=x=y",
    "-ex=y") spellings are handled.  Everything else is kept.
    """
    redacted = []
    remaining = iter(argv)
    for arg in remaining:
        if arg in _EXTRA_VARS_OPTIONS or arg in _FREE_TEXT_OPTIONS:
            redacted.append(arg)
            # The value is the next argument, if there is one.
            value = next(remaining, None)
            if value is not None:
                is_extra_vars = arg in _EXTRA_VARS_OPTIONS
                redacted.append(_redact_extra_vars(value) if is_extra_vars else MASK)
            continue
        joined = _redact_joined(arg)
        redacted.append(arg if joined is None else joined)
    return redacted


def read_cluster_name(cluster_dir):
    """Extract the cluster_name value from config.yml.

    Uses simple line scanning rather than a full YAML parser to
    avoid adding a pyyaml dependency — this module is intentionally
    stdlib-only.  This is safe because config.yml is machine-generated
    by TPA and cluster_name is always a simple top-level scalar.

    Returns None if config.yml is missing or doesn't contain cluster_name.
    """
    config_path = os.path.join(cluster_dir, "config.yml")
    if not os.path.isfile(config_path):
        return None
    with open(config_path, "r") as f:
        for line in f:
            if line.startswith("cluster_name:"):
                # Strip the key, any surrounding whitespace, and
                # optional YAML quotes (single or double).
                value = line.split(":", 1)[1].strip().strip("'\"")
                return value if value else None
    return None


def compute_config_hash(cluster_dir):
    """Return SHA256 hex digest of config.yml, or None if not found.

    The hash allows consumers of the journal to detect whether
    config.yml was modified between two commands without storing
    the full file contents in the log.
    """
    config_path = os.path.join(cluster_dir, "config.yml")
    if os.path.isfile(config_path):
        # Read in binary mode to get a stable hash regardless of
        # platform line-ending conventions.
        with open(config_path, "rb") as f:
            return hashlib.sha256(f.read()).hexdigest()
    return None


def _local_timestamp(instant):
    """Format an instant as ISO 8601 in the machine's local time zone.

    The result carries its UTC offset (for example
    2026-10-20T10:24:51+01:00), so it is unambiguous and can be compared
    as an instant, while its date and time read the same as the local
    timestamps in ansible.log.  The conversion starts from an aware
    instant rather than a naive local time so that the hour that
    repeats when daylight saving ends cannot be mistaken for another.
    """
    return instant.astimezone().isoformat()


def _write_init_entry(journal_file, cluster_dir):
    """Write a one-time init line as the first entry in a new journal.

    The init entry identifies which cluster this journal belongs to,
    so that the file is self-describing even when sent to someone
    without the surrounding cluster directory.  It is written lazily
    on the first command that journals to the cluster — not only on
    configure — so that existing clusters pick it up after a TPA
    upgrade.
    """
    entry = {
        "event": "init",
        "cluster_name": read_cluster_name(cluster_dir),
        "timestamp": _local_timestamp(datetime.now(tz=timezone.utc)),
    }
    with open(journal_file, "a") as f:
        f.write(json.dumps(entry) + "\n")


def write_entry(
    journal_file,
    command,
    argv,
    tpa_version,
    python_version,
    exit_code,
    start_time,
    end_time,
):
    """Append a single JSONL entry to the journal file.

    Each entry captures enough context to reconstruct what happened:
    which command ran, whether it succeeded, how long it took, what
    versions of TPA and Python were in use, and whether config.yml
    had changed since the previous entry.

    On the very first write to a new journal file, an init entry is
    prepended automatically to record the cluster name.

    The file is opened in append mode so concurrent invocations
    (unlikely but possible) are unlikely to clobber each other —
    POSIX guarantees atomic appends up to PIPE_BUF (typically
    4096 bytes), which a typical entry stays well within.
    """
    # Derive the cluster directory from the journal file path so
    # that we can hash config.yml without needing an extra argument.
    cluster_dir = os.path.dirname(journal_file)

    # If this is a brand-new journal, write the init entry first
    # so the file is self-identifying.
    if not os.path.exists(journal_file) or os.path.getsize(journal_file) == 0:
        _write_init_entry(journal_file, cluster_dir)

    entry = {
        # ISO 8601 timestamp in local time with its UTC offset, derived
        # from the start epoch passed in by the bash caller.
        "timestamp": _local_timestamp(
            datetime.fromtimestamp(start_time, tz=timezone.utc)
        ),
        "command": command,
        # Secrets passed on the command line are masked; see redact_argv.
        "argv": redact_argv(argv),
        "tpa_version": tpa_version,
        "python": python_version,
        # Hash of config.yml at the time of this command, or null
        # if the file doesn't exist yet (e.g. before configure).
        "config_yml_sha256": compute_config_hash(cluster_dir),
        "exit_code": exit_code,
        # Wall-clock duration rounded to one decimal place.
        "duration_seconds": round(end_time - start_time, 1),
    }

    with open(journal_file, "a") as f:
        f.write(json.dumps(entry) + "\n")


def main():
    """CLI entry point — called by bin/tpaexec via subprocess.

    Arguments are positional to keep the bash call site simple.
    Any arguments beyond the first six are treated as the original
    argv that was passed to the tpaexec command.

    The cluster directory is the working directory (bin/tpaexec changes
    into it first), and the journal is always <cwd>/tpaexec.log.  No
    path is taken from the command line, so this script cannot be made
    to write anywhere else.
    """
    if len(sys.argv) < 7:
        print(
            "Usage: journal.py <command> <exit_code>"
            " <start_epoch> <end_epoch> <tpa_version> <python_version>"
            " [argv...]",
            file=sys.stderr,
        )
        sys.exit(1)

    command = sys.argv[1]
    exit_code = int(sys.argv[2])
    start_time = float(sys.argv[3])
    end_time = float(sys.argv[4])
    tpa_version = sys.argv[5]
    python_version = sys.argv[6]
    # Everything after the fixed positional args is the original
    # command-line arguments the user passed to tpaexec.
    argv = sys.argv[7:]

    write_entry(
        os.path.join(os.getcwd(), JOURNAL_FILENAME),
        command,
        argv,
        tpa_version,
        python_version,
        exit_code,
        start_time,
        end_time,
    )


if __name__ == "__main__":
    main()
