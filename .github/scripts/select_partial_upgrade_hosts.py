#!/usr/bin/env python3

# © Copyright EnterpriseDB UK Limited 2015-2026 - All rights reserved.

"""Split a cluster's instances into two `update_hosts` batches.

Used by the 4to6 integration test to exercise a partial upgrade
(TPA-1501). The first batch holds every BDR instance except one chosen
data node, so that the node TPA treats as first_bdr_primary is NOT part
of the first `update_hosts` run. The second batch holds that data node
plus every non-BDR instance (barman, pem, ...).

The chosen data node is printed as `primary` and must be passed to
`tpaexec upgrade` as `-e preferred_first_bdr_primary=<primary>` on both
runs, so that TPA's choice of first_bdr_primary is not left to chance.

Output is `key=value` lines, ready to append to $GITHUB_OUTPUT. It also
prints `bdr_hosts` and `harp_hosts`: `tpaexec cmd` cannot match the
`role_*` groups, so later steps address instances by name.

Needs PyYAML: run it with the TPA virtualenv's python (tpa-venv/bin/python3),
not the runner's system python.
"""

import sys

import yaml

# Roles that make an instance ineligible to be first_bdr_primary.
NON_PRIMARY_ROLES = {"witness", "readonly", "subscriber-only", "logical-standby"}


def roles(instance):
    value = instance.get("role") or []
    return [value] if isinstance(value, str) else list(value)


def split_hosts(config):
    instances = config["instances"]
    bdr = [i for i in instances if "bdr" in roles(i)]
    data = [i for i in bdr if not NON_PRIMARY_ROLES & set(roles(i))]
    if len(data) < 2:
        raise SystemExit(
            f"need at least 2 BDR data nodes for a partial upgrade, found {len(data)}"
        )

    primary = data[0]["Name"]
    batch1 = [i["Name"] for i in bdr if i["Name"] != primary]
    batch2 = [i["Name"] for i in instances if i["Name"] not in batch1]
    return primary, batch1, batch2


def hosts_with_role(config, role):
    return [i["Name"] for i in config["instances"] if role in roles(i)]


def main(path):
    with open(path, encoding="utf-8") as f:
        config = yaml.safe_load(f)
    primary, batch1, batch2 = split_hosts(config)
    print(f"primary={primary}")
    print(f"batch1={','.join(batch1)}")
    print(f"batch2={','.join(batch2)}")
    print(f"bdr_hosts={','.join(hosts_with_role(config, 'bdr'))}")
    print(f"harp_hosts={','.join(hosts_with_role(config, 'harp-proxy'))}")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(f"usage: {sys.argv[0]} <config.yml>")
    main(sys.argv[1])
