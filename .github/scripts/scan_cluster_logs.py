#!/usr/bin/env python3

# © Copyright EnterpriseDB UK Limited 2015-2026 - All rights reserved.

"""Scan postgres and HARP logs on every node for errors.

Used by the 4to6 integration test (TPA-1501) so that a step is judged by
what the logs say as well as by whether the playbook finished.

Usage: scan_cluster_logs.py <cluster-dir> <label> [<previous-label>]

Needs PyYAML: run it with the TPA virtualenv python (tpa-venv/bin/python3).

For each BDR and harp-proxy node the script collects ERROR/FATAL/PANIC
lines from the postgres log and error-priority lines from the harp
journal. It saves the raw lines to <cluster-dir>/logscan-<label>.json,
prints a per-node count, and prints the distinct messages that were not
present in the scan named by <previous-label>. A message is "distinct"
once timestamps, process ids and numbers are removed, so a repeating
error counts once.

The script always exits 0. The caller decides what to do with the
report; the first run of a new test needs to see everything.
"""

import collections
import json
import os
import re
import subprocess
import sys

import yaml

POSTGRES_LOG = "/var/log/postgres/postgres.log"
PG_LEVELS = r"(ERROR|FATAL|PANIC):"
REMOTE = (
    f"grep -aE '{PG_LEVELS}' {POSTGRES_LOG} | sed 's/^/PG: /'; "
    "journalctl -u harp-proxy -u harp-manager --no-pager -p err -o cat "
    "2>/dev/null | sed 's/^/HARP: /'; true"
)
HOST_LINE = re.compile(r"^(\S+) \| \S+ \|.*>>\s*$")


def log_hosts(cluster):
    """Names of the BDR and harp-proxy instances, from config.yml.

    `tpaexec cmd` cannot match the role_* groups (they only exist inside
    playbooks), so instances are addressed by name.
    """
    with open(os.path.join(cluster, "config.yml"), encoding="utf-8") as f:
        instances = yaml.safe_load(f)["instances"]
    names = []
    for instance in instances:
        role = instance.get("role") or []
        role = [role] if isinstance(role, str) else role
        if {"bdr", "harp-proxy"} & set(role):
            names.append(instance["Name"])
    return ",".join(names)


def collect(cluster):
    """Return {host: [lines]} from `tpaexec cmd` on all log-bearing nodes."""
    tpaexec = os.path.join(os.environ.get("GITHUB_WORKSPACE", "."), "bin", "tpaexec")
    pattern = log_hosts(cluster)
    out = subprocess.run(
        [tpaexec, "cmd", cluster, pattern, "-m", "shell", "-a", REMOTE],
        capture_output=True,
        text=True,
        check=False,
    ).stdout
    hosts, current = collections.defaultdict(list), None
    for line in out.splitlines():
        match = HOST_LINE.match(line)
        if match:
            current = match.group(1)
            hosts[current]  # nodes without errors must still be listed
        elif current and line.startswith(("PG: ", "HARP: ")):
            hosts[current].append(line)
    return hosts


def normalise(line):
    """Strip what changes between repeats of the same message."""
    source, _, rest = line.partition(": ")
    match = re.search(PG_LEVELS, rest)
    if match:
        rest = rest[match.start() :]
    rest = re.sub(r"\d{4}-\d\d-\d\d[ T][\d:.]+( \w+)?", "", rest)
    rest = re.sub(r"\d+", "N", rest)
    return f"{source}: {rest.strip()}"


def main(cluster, label, previous=None):
    hosts = collect(cluster)
    path = os.path.join(cluster, f"logscan-{label}.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(hosts, f, indent=1)

    seen_before = set()
    if previous:
        try:
            with open(
                os.path.join(cluster, f"logscan-{previous}.json"), encoding="utf-8"
            ) as f:
                seen_before = {
                    normalise(line) for lines in json.load(f).values() for line in lines
                }
        except FileNotFoundError:
            print(f"(no earlier scan named {previous!r})")

    print(f"== Log scan: {label} ==")
    new = collections.defaultdict(collections.Counter)
    for host in sorted(hosts):
        counts = collections.Counter()
        for line in hosts[host]:
            kind = "HARP" if line.startswith("HARP:") else re.search(PG_LEVELS, line)
            counts[kind if isinstance(kind, str) else kind.group(1)] += 1
            key = normalise(line)
            if key not in seen_before:
                new[key][host] += 1
        print(
            f"{host}: " + (", ".join(f"{k}={v}" for k, v in counts.items()) or "clean")
        )

    if not hosts:
        print("::warning::log scan found no output from any node")
    since = f" since {previous}" if previous else ""
    print(f"-- distinct messages{since}: {len(new)}")
    for key, per_host in sorted(new.items()):
        where = ", ".join(f"{h}x{n}" for h, n in sorted(per_host.items()))
        print(f"NEW [{where}] {key}")
        print(f"::warning title=log {label}::{key[:200]}")


if __name__ == "__main__":
    if len(sys.argv) not in (3, 4):
        raise SystemExit(f"usage: {sys.argv[0]} <cluster-dir> <label> [<previous>]")
    main(*sys.argv[1:])
