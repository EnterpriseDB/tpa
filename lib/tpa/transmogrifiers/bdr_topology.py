#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# © Copyright EnterpriseDB UK Limited 2015-2026 - All rights reserved.

"""
Shared cluster-mutation helpers for BDR-Always-ON -> PGD conversions.

Builds a PGD-shaped bdr_node_groups hierarchy (and converts legacy
CAMO pairings) for a BDR-Always-ON (bdr_version 4) cluster's topology.

This logic was originally written for, and lives conceptually inside,
BDR4PGD5 (the BDR-Always-ON -> PGD-Always-ON specialist). It's factored
out here so that BDR4PGDX (the direct BDR-Always-ON -> PGD-X specialist,
see bdr4pgdx.py) can reuse the exact same node-group construction and
CAMO-pair conversion without going through BDR4PGD5's apply() as a
whole -- that method also does things specific to the pgd-proxy hop
(adding the pgd-proxy role, defaulting upgrade_components to include
pgd-proxy, setting cluster._architecture to the BDR4PGD5-specific
target) that must not happen when skipping straight to PGD-X's
Connection Manager instead.

BDR4PGD5.apply() itself calls these same functions, so this is a pure
refactor from BDR4PGD5's point of view -- its own behaviour and tests
are unaffected.
"""

from ..exceptions import ConfigureError


def build_location_node_groups(
    cluster, pgd_proxy_routing, routing_key="enable_proxy_routing"
):
    """Build a bdr_node_groups hierarchy for a cluster that lacks one.

    One top-level group plus one subgroup per location with BDR
    instances, plus bdr_child_group / bdr_node_options (route_priority)
    host vars assigned accordingly.

    routing_key selects which options key carries the true/false routing
    flag: BDR4PGD5 uses the legacy 'enable_proxy_routing' (later renamed
    to 'enable_routing' by the PgdproxyCM transmogrifier, for backward
    compatibility during that migration phase); BDR4PGDX, which skips
    that intermediate migration entirely, writes the modern
    'enable_routing' key directly.

    Mutates cluster.vars["bdr_node_groups"] (and, if a subscriber-only
    group is needed, cluster.vars["pgd_http_options"]) plus per-instance
    host_vars. Raises ConfigureError if bdr_node_groups is already
    defined, or if subscriber-only instances use non-default groups.
    """
    instances = cluster.instances

    # Initialise bdr_node_groups (which is not expected to be set in a BDR4
    # cluster—it was supported in theory, but in practice it wouldn't have
    # worked properly).

    if cluster.vars.get("bdr_node_groups"):
        raise ConfigureError(
            "Can't reconfigure BDR4 clusters with bdr_node_groups defined"
        )

    # We define an entry for the top group (which must always exist), and
    # create one additional BDR group per location.
    #
    # If the old cluster had subscriber-only instances, we would have added
    # a subscriber-only group for them by default. If we find this to be the
    # case, we make this explicit in the new configuration.

    top = cluster.vars["bdr_node_group"]
    bdr_node_groups = [{"name": top}]

    if pgd_proxy_routing == "global":
        bdr_node_groups[0]["options"] = {routing_key: True}

    subscribers = instances.with_roles(["bdr", "subscriber-only"])
    if subscribers:
        if subscribers.with_hostvar("bdr_child_group"):
            raise ConfigureError(
                "Can't reconfigure clusters with subscriber-only "
                "instances that use non-default groups"
            )

        # Now we know that there were subscriber-only nodes that would have
        # been in the default subscriber-only group (added automatically by
        # postgres/bdr:bdr3/init.yml), which looks like this:

        bdr_node_groups.append(
            {
                "name": "subscriber-only",
                "node_group_type": "subscriber-only",
                "parent_group_name": top,
            }
        )

        subscribers.set_hostvar("bdr_child_group", "subscriber-only")

    for loc in cluster.locations:
        loc_instances = instances.in_location(loc.name)

        if len(loc_instances.with_role("bdr")) > 0:
            group = {
                "name": loc.sub_group_name,
                "parent_group_name": top,
                "options": {"location": loc.name},
            }

            # Local routing enables subgroup RAFT and proxy routing,
            # and witness-only locations have both disabled.

            loc_witnesses = loc_instances.with_role("witness")

            for instance in loc_instances:
                if instance in instances.with_role("bdr") + instances.with_role(
                    "pgd-proxy"
                ):
                    if "bdr_child_group" not in instance.host_vars:
                        instance.host_vars["bdr_child_group"] = group["name"]

                # Add route_priority to bdr data nodes that pgd-proxy
                # nodes can route to. Merge into any bdr_node_options
                # dict the instance already has (e.g. a hand-set custom
                # key in config.yml) instead of replacing it outright.
                if instance in instances.with_role("bdr").without_roles(
                    ["witness", "subscriber-only", "readonly"]
                ):
                    existing_bdr_node_options = (
                        instance.get_hostvar("bdr_node_options") or {}
                    )
                    if not isinstance(existing_bdr_node_options, dict):
                        raise ConfigureError(
                            f"{instance.name}: bdr_node_options must be a "
                            f"mapping, got "
                            f"{type(existing_bdr_node_options).__name__}"
                        )
                    instance.host_vars["bdr_node_options"] = {
                        **existing_bdr_node_options,
                        "route_priority": 100,
                    }

            if set(loc_witnesses.get_names()) == set(loc_instances.get_names()):
                loc._witness_only = True
            if loc.witness_only:
                group["options"].update(
                    {
                        "enable_raft": False,
                        routing_key: False,
                    }
                )

            elif pgd_proxy_routing == "local":
                # Applied even for a cluster with only one location
                # (e.g. the "bronze"/"silver" BDR-Always-ON layouts),
                # where this makes local routing produce a different
                # shape from global despite there being only one
                # possible write leader either way. Deliberate, not an
                # oversight -- see BDR4PGDX._finalize_routing_state()'s
                # docstring for the reasoning (a single-location
                # cluster may grow more locations later, and EDB's PGD
                # docs don't address collapsing the two for one
                # location).
                group["options"].update(
                    {
                        "enable_raft": True,
                        routing_key: True,
                    }
                )
            bdr_node_groups.append(group)

    cluster.vars.update({"bdr_node_groups": bdr_node_groups})

    if "harp_http_options" in cluster.vars:
        cluster.vars["pgd_http_options"] = cluster.vars["harp_http_options"].copy()


def convert_camo_pairs_to_commit_scopes(cluster):
    """Convert legacy CAMOv1 pairings into commit-scope CAMO.

    One bdr_commit_scopes entry per subgroup containing a CAMO pair
    (bdr_node_camo_partner host vars), set as that subgroup's default
    commit scope. No-op if the cluster has no CAMO pairs.

    Requires bdr_child_group to already be set on every instance (i.e.
    build_location_node_groups(), or equivalent, must run first).
    """
    instances = cluster.instances

    # To configure CAMO, we need to define one commit scope per subgroup
    # containing CAMO pairs, and set it as the default commit scope for the
    # corresponding subgroup. (Note that it's possible, albeit unlikely, for
    # a BDR4 cluster to have bdr_commit_scopes defined.)

    bdr_commit_scopes = cluster.vars.get("bdr_commit_scopes", [])

    camo_instances = instances.with_hostvar("bdr_node_camo_partner")
    for instance in camo_instances:
        partner_name = instance.host_vars.get("bdr_node_camo_partner")
        partner = camo_instances.with_name(partner_name).maybe()
        if not partner:
            raise ConfigureError(
                f"Can't find CAMO partner named {partner_name} for "
                f"instance {instance.name}"
            )

        # To enable CAMO, the partners must be in the same subgroup, and the
        # group must comprise 2 data nodes, or 2 data nodes and 1 witness.
        # Nothing else will work.

        subgroup = instance.host_vars.get("bdr_child_group")
        partner_group = partner.host_vars.get("bdr_child_group")
        if subgroup != partner_group:
            raise ConfigureError(
                f"Instances {instance.name} (group: {subgroup}) and "
                f"{partner_name} (group: {partner_group}) must be in the "
                "same node group to enable CAMO"
            )

        # Read-only (logical standby) nodes may legitimately share a
        # subgroup with a CAMO pair, but they take no part in CAMO's
        # synchronous commit protocol, so they must be excluded here --
        # otherwise they get miscounted as a third "data" node (or as an
        # unexplained extra member) and trip the check below.
        members = (
            instances.with_role("bdr")
            .with_hostvar("bdr_child_group", value=subgroup)
            .without_role("readonly")
        )

        data_nodes = members.with_bdr_node_kind("data")
        witness_nodes = members.with_bdr_node_kind("witness")

        if (
            len(data_nodes) != 2
            or len(witness_nodes) not in [0, 1]
            or len(members) > len(data_nodes) + len(witness_nodes)
        ):
            raise ConfigureError(
                f"Cannot enable CAMO for subgroup {subgroup}. Group must "
                "contain exactly 2 data nodes + 1 optional witness only."
            )

        # Generate an appropriate scope for the partners
        # by checking for bdr4 or bdr3 equivalent config
        # already defined in the cluster.
        # get postgres_conf_settings
        pg_conf_settings = instance.get_hostvar("postgres_conf_settings", {})
        # get existing synchronous_replication_availability value or default to ASYNC
        sra = pg_conf_settings.get("synchronous_replication_availability", "ASYNC")
        timeout = pg_conf_settings.get("bdr.global_commit_timeout", 60)

        if sra.casefold() in ["WAIT".casefold(), "OFF".casefold()]:
            rule = f"ALL ({subgroup}) ON durable CAMO"
        else:
            rule = f"ALL ({subgroup}) ON durable CAMO DEGRADE ON (timeout = {timeout}s, require_write_lead = true) TO {sra.upper()}"

        scope = {
            "name": "camo",
            "origin": subgroup,
            "rule": rule,
        }

        # Do nothing if the first partner already defined the scope.
        if [
            s
            for s in bdr_commit_scopes
            if s["name"] == scope["name"] and s["origin"] == scope["origin"]
        ]:
            continue

        bdr_commit_scopes.append(scope)

    if bdr_commit_scopes:
        cluster.vars["bdr_commit_scopes"] = bdr_commit_scopes
        for instance in cluster.instances:
            _remove_unwanted_nested_var(
                instance,
                "postgres_conf_settings",
                "synchronous_replication_availability",
            )
            _remove_unwanted_nested_var(
                instance, "postgres_conf_settings", "bdr.global_commit_timeout"
            )


def _remove_unwanted_nested_var(instance, var_name, nested_var):
    for x in instance.effective_vars().maps:
        try:
            del x[var_name][nested_var]
            if not x[var_name]:
                del x[var_name]
        except KeyError:
            continue
