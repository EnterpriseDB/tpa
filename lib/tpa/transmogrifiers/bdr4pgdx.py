#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# © Copyright EnterpriseDB UK Limited 2015-2026 - All rights reserved.

"""
Owns the --architecture PGD-X target for the Architecture dispatcher.

Replaces PGD5PGDX as the registered specialist there (see
architecture.py).
"""

# --- Why a new class, rather than just extending PGD5PGDX itself ---
#
# Architecture._specialists maps each --architecture target to exactly
# one specialist class, and that choice is made in Architecture's own
# set_parsed_args() -- before any Cluster object exists, so the
# dispatcher itself cannot pick between two classes for the same target
# based on the cluster's actual starting shape.
#
# The two source shapes this class supports (already-PGD-Always-ON with
# Connection Manager enabled, and straight-from-BDR-Always-ON) can't be
# handled by simply require()-ing BDR4PGD5, PgdproxyCM and PGD5PGDX
# together in one apply-queue run, either: the framework runs every
# check() up front, against the cluster's *original* pre-transform
# state (see transmogrifier.py's apply()). PgdproxyCM.check() and
# PGD5PGDX.check() both hard-error unless the cluster is already
# PGD-Always-ON -- which it never is yet, at check() time, for a run
# that's supposed to convert it from BDR-Always-ON in the same
# invocation. That's why the existing
# BDR-Always-ON -> PGD-Always-ON -> Connection Manager -> PGD-X path
# only works today as three separate `tpaexec reconfigure` invocations,
# each reloading the already-mutated config.yml from disk.
#
# So this class becomes the sole owner of target "PGD-X" (see
# architecture.py's _specialists), and does the branching itself in
# check()/apply()/description(), which *do* receive the real, single,
# unmutated starting Cluster -- there's only one check()/apply() pair
# evaluated here, so the pre-transform-state problem above doesn't
# arise.
#
# - If the cluster is already PGD-Always-ON, this is exactly the case
#   PGD5PGDX already handles (and is already tested for); we delegate
#   check()/apply()/description() to a plain PGD5PGDX instance -- not
#   via require(), just an ordinary method call -- since nothing about
#   that case changes. PGD5PGDX itself, and its own tests, are
#   untouched.
# - If the cluster is still BDR-Always-ON (bdr_version 4), we reuse the
#   node-group/CAMO-conversion logic that BDR4PGD5 also uses (factored
#   out into bdr_topology.py so both classes share it verbatim -- see
#   that module for details) and set the same Connection-Manager GUC
#   that PgdproxyCM also sets, then finish with the same tail
#   PGD5PGDX.apply() always did (bdr_version 6, pgd_flavour expanded,
#   architecture PGD-X). We can't reuse BDR4PGD5.apply() or
#   PgdproxyCM.apply() wholesale for this branch: BDR4PGD5's also adds
#   the pgd-proxy role and defaults upgrade_components to include
#   pgd-proxy (wrong for a Connection-Manager-only path), and
#   PgdproxyCM's check() itself hard-errors on a non-PGD-Always-ON
#   source.
#
# harp-proxy's role is deliberately left alone by the direct path: it
# must still resolve to real inventory hosts (role_harp-proxy) for
# upgrade_major_4to6.yml's pre-upgrade health checks and its "Retire
# harp-proxy" step at the very end of the live-cluster upgrade -- unlike
# PgdproxyCM's pgd-proxy role removal, which is safe because pgd-proxy
# instances have no equivalent live-cluster teardown step depending on
# the role still being present in config.yml/inventory.

from ..changedescription import ChangeDescription
from ..checkresult import CheckResult
from ..exceptions import ConfigureError
from ..transmogrifier import Transmogrifier
from .bdr_package_version import BdrPackageVersion
from .bdr_topology import (
    build_location_node_groups,
    convert_camo_pairs_to_commit_scopes,
)
from .pgd5pgdx import PGD5PGDX
from .repositories import Repositories


class BDR4PGDX(Transmogrifier):
    """
    Upgrades a cluster straight to the PGD-X architecture (PGD 6).

    Accepts two source shapes:

    - An already-migrated PGD-Always-ON cluster (PGD 5, Connection
      Manager already enabled) -- delegates entirely to PGD5PGDX, which
      already handles this case.
    - A BDR-Always-ON cluster running bdr_version 4 -- converts it
      straight to PGD-X in one pass, skipping the intermediate PGD 5 /
      pgd-proxy-to-Connection-Manager stops that would otherwise take
      two more `tpaexec reconfigure` invocations.

    Registered as the sole specialist for --architecture PGD-X.
    """

    def __init__(self):
        self.require(Repositories(default_repos=["postgres_distributed"]))
        # BdrPackageVersion runs *after* us (it waits on cluster.architecture
        # becoming PGD-X, which we set in apply()). We require it so it's
        # included in the run and clears any stale package-version pin left
        # over from a previous major-version line by default -- exactly as
        # BDR4PGD5 does for the 4->5 hop; its own is_ready() handles the
        # ordering.
        self.require(BdrPackageVersion())

    def is_applicable(self, cluster):
        return self.args.target_architecture == "PGD-X"

    def is_ready(self, cluster):
        # Same reasoning as BDR4PGD5.is_ready(): wait for Repositories,
        # but not for BdrPackageVersion, which waits on us instead.
        return all(
            getattr(req, "_applied", False)
            for req in self.required
            if not isinstance(req, BdrPackageVersion)
        )

    def _is_direct_path(self, cluster):
        """Return True if the cluster needs the direct conversion.

        False if it's the already-migrated PGD-Always-ON case that
        PGD5PGDX already handles (or any other/unsupported source,
        which we also delegate to so PGD5PGDX's existing, already-
        tested error messages apply).
        """
        return cluster.architecture == "BDR-Always-ON"

    def _delegate(self):
        delegate = PGD5PGDX()
        delegate.set_parsed_args(self.args)
        return delegate

    def check(self, cluster):
        if not self._is_direct_path(cluster):
            return self._delegate().check(cluster)

        res = CheckResult()

        version_error = self._bdr_version_error(cluster.vars.get("bdr_version"))
        if version_error:
            res.error(version_error)

        pgd_proxy_routing = self.args.pgd_proxy_routing
        if pgd_proxy_routing not in ("global", "local"):
            res.error(
                f"--pgd-proxy-routing must be 'global' or 'local', got '{pgd_proxy_routing}'"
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
            res.error("PGD-X does not support more than 1000 nodes per cluster")

        if len(bdr_locations) == 2:
            res.error(
                "PGD-X clusters with only two locations will "
                "lose global consensus entirely if any one location fails. "
                "Consider adding another location (which may be a --witness-only-location)."
            )

        return res

    def apply(self, cluster):
        if not self._is_direct_path(cluster):
            self._delegate().apply(cluster)
            return

        version_error = self._bdr_version_error(cluster.vars.get("bdr_version"))
        if version_error:
            raise ConfigureError(version_error)

        # Same topology-building logic as BDR4PGD5's 4->5 hop, but writing
        # the modern 'enable_routing' key directly -- we're skipping the
        # PgdproxyCM rename step entirely.
        pgd_proxy_routing = self.args.pgd_proxy_routing
        build_location_node_groups(
            cluster, pgd_proxy_routing, routing_key="enable_routing"
        )
        self._finalize_routing_state(cluster, pgd_proxy_routing)
        self._migrate_http_options(cluster)
        convert_camo_pairs_to_commit_scopes(cluster)

        # Change postgres_flavour from pgextended to edbpge, the same
        # normalisation BDR4PGD5 applies.
        if cluster.vars.get("postgres_flavour") == "pgextended":
            cluster.vars["postgres_flavour"] = "edbpge"

        cluster.vars["failover_manager"] = "pgd"

        # Enable Connection Manager directly -- the one thing PgdproxyCM's
        # apply() also does that we still need. We don't need its
        # pgd-proxy role-removal step (a BDR-Always-ON cluster never had a
        # pgd-proxy role to begin with -- it uses harp-proxy, which we
        # leave alone so upgrade_major_4to6.yml can still find and retire
        # it at the end of the live-cluster upgrade) or its
        # enable_proxy_routing rename dance (we wrote 'enable_routing'
        # directly above).
        conf_settings = cluster.vars.setdefault("postgres_conf_settings", {})
        conf_settings["bdr.enable_builtin_connection_manager"] = "true"

        # This upgrade replaces harp-proxy with Connection Manager, not
        # pgd-proxy -- unlike BDR4PGD5's default, pgd-proxy has no place
        # in upgrade_components here.
        if "upgrade_components" not in cluster.vars:
            cluster.vars["upgrade_components"] = "postgres, pgdcli"

        cluster.vars["bdr_version"] = "6"
        cluster.vars["pgd_flavour"] = "expanded"
        cluster._architecture = self.args.target_architecture

    @staticmethod
    def _bdr_version_error(bdr_version):
        """Return an error message if bdr_version isn't the string "4".

        config.yml stores bdr_version as a quoted string; a bare YAML
        integer 4 is a hand-edit mistake, so say so instead of printing
        a confusing "bdr_version 4" in the message.
        """
        if bdr_version == "4":
            return None
        if bdr_version is None:
            return (
                "bdr_version is not set in cluster_vars; it must be the "
                "string '4' to convert a BDR-Always-ON cluster directly "
                "to PGD-X"
            )
        if not isinstance(bdr_version, str):
            return (
                f"bdr_version must be a quoted string ('4'), not "
                f"{type(bdr_version).__name__} {bdr_version!r}; fix it in "
                "config.yml"
            )
        return (
            "Don't know how to convert a BDR-Always-ON cluster running "
            f"bdr_version {bdr_version} directly to PGD-X "
            "(only bdr_version 4 is supported for the direct path)"
        )

    def _migrate_http_options(self, cluster):
        """Translate HARP's http settings to Connection Manager's.

        Connection Manager reads http_port and use_https from the group
        that has routing enabled (see CONNECTION_MANAGER_OPTIONS in
        lib/tpa/architectures/pgd.py), so harp_http_options' port and
        secure keys move there, as PgdproxyCM does for pgd_http_options.
        harp_http_options itself stays: the harp roles still run until
        upgrade_major_4to6.yml retires harp-proxy. pgd_http_options (copied
        from it by build_location_node_groups) is only read by pgd-proxy,
        which PGD-X doesn't use, so drop it.
        """
        http_options = cluster.vars.get("harp_http_options") or {}
        for group in cluster.vars["bdr_node_groups"]:
            options = group.get("options") or {}
            if str(options.get("enable_routing")).lower() != "true":
                continue
            if "port" in http_options:
                options["http_port"] = http_options["port"]
            if "secure" in http_options:
                options["use_https"] = http_options["secure"]
        cluster.vars.pop("pgd_http_options", None)

    def _finalize_routing_state(self, cluster, pgd_proxy_routing):
        """Make every group's routing state explicit for the requested mode.

        build_location_node_groups() only sets an explicit state for
        witness-only locations. For the non-witness-only side, it
        relies on a *second* pass to make the requested mode explicit
        everywhere else -- for the two-hop path that pass is
        PgdproxyCM.apply()'s _migrate_proxy_options() (global mode:
        force every subgroup to enable_routing=False; local mode: make
        the top-level group's enable_raft=True/enable_routing=False
        explicit). This path skips PgdproxyCM entirely, so without this
        method a global-routing subgroup would end up with no
        enable_routing key at all -- a different, untested shape from
        the explicit False that Connection Manager is actually
        documented and tested against (see the TPA-1568 diff that
        confirmed this shape by hand). Unlike PgdproxyCM, we don't need
        to *detect* the routing mode from existing options -- the
        caller already knows it via --pgd-proxy-routing -- so this is
        simpler than PgdproxyCM's equivalent pass.

        This applies --pgd-proxy-routing's local/global distinction
        unconditionally, even for a single-location cluster (e.g. the
        "bronze"/"silver" BDR-Always-ON layouts), where the two modes
        produce different bdr_node_groups shapes (global: the top-level
        group routes; local: the one subgroup routes) despite there
        being only one possible write leader either way. This is a
        deliberate choice, not an oversight we forgot to special-case:
        a single-location cluster today may grow more locations later,
        at which point the distinction starts to matter, and EDB's PGD
        docs don't say collapsing the two for a single location is
        required or even preferable. Checked against the Connection
        Manager overview/configuring/load-balancing pages, node
        groups & subgroups, node management, the deployment-patterns
        index, and the single-data-group pattern page specifically --
        none of them address this case.
        """
        groups = cluster.vars["bdr_node_groups"]

        if pgd_proxy_routing == "local":
            top_level_group = next(
                g for g in groups if g["name"] == cluster.vars["bdr_node_group"]
            )
            top_options = top_level_group.setdefault("options", {})
            top_options.setdefault("enable_raft", True)
            top_options.setdefault("enable_routing", False)

            # Location subgroups already get an explicit enable_routing key
            # from build_location_node_groups()'s own per-location loop. The
            # subscriber-only group, when present, is a separate, special
            # group created once up front that never goes through that loop
            # -- without this, it would have no options key at all under
            # local routing (the global branch below already covers it via
            # its blanket loop over every parent_group_name group), and
            # upgrade_major_4to6.yml's selectattr('options.enable_routing',
            # ...) would crash with AnsibleUndefinedVariable rather than
            # evaluating falsy.
            for group in groups:
                if group.get("node_group_type") == "subscriber-only":
                    options = group.setdefault("options", {})
                    options.setdefault("enable_raft", True)
                    options.setdefault("enable_routing", False)
        elif pgd_proxy_routing == "global":
            for group in groups:
                if "parent_group_name" not in group:
                    continue
                options = group.setdefault("options", {})
                options.setdefault("enable_raft", True)
                options["enable_routing"] = False

        # Corrective pass, as in PgdproxyCM: PGD 5.9+ rejects a group with
        # both routing and raft disabled (and raft can't be turned off again
        # once on), which is what a witness-only location's group gets from
        # build_location_node_groups().
        for group in groups:
            if "parent_group_name" not in group:
                continue
            options = group.setdefault("options", {})
            if (
                str(options.get("enable_routing", "false")).lower() == "false"
                and str(options.get("enable_raft", "false")).lower() == "false"
            ):
                options["enable_raft"] = True

    def description(self, cluster):
        if not self._is_direct_path(cluster):
            return self._delegate().description(cluster)

        # describe() (transmogrifier.py) never calls check() -- only
        # is_applicable()/description() -- so without this, --describe
        # would silently print a plausible-looking description even with
        # a missing/invalid --pgd-proxy-routing or a bad bdr_version.
        # Raise the same errors check()/apply() would.
        version_error = self._bdr_version_error(cluster.vars.get("bdr_version"))
        if version_error:
            raise ConfigureError(version_error)

        pgd_proxy_routing = self.args.pgd_proxy_routing
        if pgd_proxy_routing not in ("global", "local"):
            raise ConfigureError(
                f"--pgd-proxy-routing must be 'global' or 'local', got '{pgd_proxy_routing}'"
            )

        items = [
            "Define bdr_node_groups with Connection Manager routing",
            "Change failover_manager to pgd",
            "Enable Connection Manager via GUC",
            "Default upgrade_components to postgres, pgdcli",
            "Change bdr_version to 6",
            "Set pgd flavour to expanded",
            "Change architecture to PGD-X",
        ]

        if cluster.instances.with_hostvar("bdr_node_camo_partner"):
            items.append("Define a commit scope to enable CAMO")

        return ChangeDescription(
            title="Convert BDR-Always-ON directly to PGD-X",
            items=items,
        )
