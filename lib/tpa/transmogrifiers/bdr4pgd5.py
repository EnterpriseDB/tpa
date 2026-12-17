#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# © Copyright EnterpriseDB UK Limited 2015-2026 - All rights reserved.

# This transmogrifier handles required transformations from BDR-Always-ON
# architecture i.e. bdr version 3/4 clusters to PGD-Always-ON architecture i.e.
# clusters with bdr version 5. The fundamental changes from 3 to 5 and 4 to 5
# are the same except for the presence of pglogical in bdr3 clusters and
# possible presence of haproxy (which is not handled in the transformation
# and upgrades yet). So in retrospect, perhaps the transmogrifier itself should
# be called BDRAOPGDAO instead of its current name i.e. BDR4PGD5 since that is
# the fundamental case it makes and addresses. Something to think about for
# later ...

from ..changedescription import ChangeDescription
from ..checkresult import CheckResult
from ..exceptions import ConfigureError
from ..transmogrifier import Transmogrifier
from .bdr_package_version import BdrPackageVersion
from .bdr_topology import (
    build_location_node_groups,
    convert_camo_pairs_to_commit_scopes,
)
from .repositories import Repositories


class BDR4PGD5(Transmogrifier):
    def __init__(self):
        self.require(Repositories(default_repos=["postgres_distributed"]))
        # BdrPackageVersion runs *after* us (it waits on cluster.architecture
        # becoming PGD-Always-ON, which we do in apply()). We require it so
        # it's included in the run; its own is_ready() handles the ordering.
        self.require(BdrPackageVersion())

    def is_applicable(self, cluster):
        return self.args.target_architecture == "PGD-Always-ON"

    def is_ready(self, cluster):
        # Wait for required transmogrifiers that genuinely need to apply
        # before we do (e.g. Repositories sets up edb_repositories). We
        # explicitly skip BdrPackageVersion here — it's listed in our
        # requires for inclusion in the run, but its work happens after
        # ours, gated on its own cluster-state check.
        return all(
            getattr(req, "_applied", False)
            for req in self.required
            if not isinstance(req, BdrPackageVersion)
        )

    def check(self, cluster):
        res = CheckResult()

        pgd_proxy_routing = self.args.pgd_proxy_routing
        source_arch = cluster.architecture
        if source_arch == "PGD-Always-ON":
            res.error("This is already a PGD-Always-ON cluster")
        elif source_arch != "BDR-Always-ON":
            res.error(
                f"Don't know how to convert architecture {source_arch} to PGD-Always-ON"
            )

        bdr_locations = [
            loc
            for loc in cluster.locations
            if len(cluster.instances.in_location(loc.name).with_role("bdr")) > 0
        ]

        for loc in bdr_locations:
            bdr_instances = len(
                cluster.instances.in_location(loc.name).with_role("bdr")
            )

            if bdr_instances <= 2:
                res.warning(
                    f"Location '{loc.name}' has 2 or less data nodes. "
                    "You might want to consider adding node(s) to this location."
                )
            if bdr_instances % 2 == 0:
                res.warning(
                    f"Location '{loc.name}' has an even number of data nodes. "
                    "This is not an optimal configuration for the consensus protocol."
                )

        if len(cluster.instances) > 1000:
            res.error("PGD-Always-ON does not support more than 1000 nodes per cluster")

        if len(bdr_locations) == 2:
            res.error(
                "PGD-Always-ON clusters with only two locations will "
                "lose global consensus entirely if any one location fails. "
                "Consider adding another location (which may be a --witness-only-location)."
            )

        if pgd_proxy_routing not in ("global", "local"):
            res.error(
                f"--pgd-proxy-routing must be 'global' or 'local', got '{pgd_proxy_routing}'"
            )

        return res

    def apply(self, cluster):
        bdr_version = cluster.vars.get("bdr_version")
        if bdr_version and int(bdr_version) not in [3, 4]:
            raise ConfigureError(
                f"Don't know how to convert bdr_version from {bdr_version} to 5"
            )
        self._bdr_3to5_changes(cluster)
        cluster.vars["bdr_version"] = "5"

        cluster._architecture = self.args.target_architecture

        cluster.vars["failover_manager"] = "pgd"

        # The subsequent 'tpaexec upgrade' must run the harp->pgd-proxy
        # migration and keep postgres, pgd-proxy and pgd-cli on the same
        # version: pgdcli in particular must move to the PGD 5 line, as the
        # v1 CLI shipped with BDR 4 lacks the subcommands TPA uses for
        # post-upgrade health checks. Default upgrade_components to those three
        # so the migration has the components it needs, without dragging in
        # unrelated components the way 'all' would. Don't override an explicit
        # operator setting.
        if "upgrade_components" not in cluster.vars:
            cluster.vars["upgrade_components"] = "postgres, pgd-proxy, pgdcli"

        # Change postgres_flavour from pgextended to edbpge.

        if cluster.vars.get("postgres_flavour") == "pgextended":
            cluster.vars["postgres_flavour"] = "edbpge"

        instances = cluster.instances

        if instances.with_role("harp-proxy").add_role("pgd-proxy"):
            cluster.vars["default_pgd_proxy_options"] = {"listen_port": 6432}

        # Node-group construction (and CAMOv1 -> commit-scope conversion
        # below) is shared with BDR4PGDX (the direct BDR-Always-ON -> PGD-X
        # path), which needs the same topology but writes the modern
        # 'enable_routing' key directly instead of the legacy
        # 'enable_proxy_routing' key used here. See bdr_topology.py.

        pgd_proxy_routing = self.args.pgd_proxy_routing
        build_location_node_groups(cluster, pgd_proxy_routing)
        convert_camo_pairs_to_commit_scopes(cluster)

    def _bdr_3to5_changes(self, cluster):
        """Specific changes for BDR3 to PGD5 upgrade."""

        # merged all conditions for now since no other changes were needed
        if (
            int(cluster.vars.get("bdr_version")) == 3
            and cluster.vars.get("extra_postgres_extensions")
            and "pglogical" in cluster.vars["extra_postgres_extensions"]
        ):
            cluster.vars["extra_postgres_extensions"].remove("pglogical")
            # remove the option completely if extra_postgres_extensions is
            # empty after removing pglogical.
            if not cluster.vars["extra_postgres_extensions"]:
                cluster.vars.pop("extra_postgres_extensions")

    def description(self, cluster):
        items = [
            "Change bdr_version",
            "Define bdr_node_groups",
            "Change harp-proxy instances to pgd-proxy",
            "Change failover_manager to pgd",
            "Define proxy routing local or global",
            "Default upgrade_components to postgres, pgd-proxy, pgdcli",
        ]

        if cluster.instances.with_hostvar("bdr_node_camo_partner"):
            items.append("Define a commit scope to enable CAMO")

        return ChangeDescription(
            title="Convert BDR-Always-ON to PGD-Always-ON",
            items=items,
        )
