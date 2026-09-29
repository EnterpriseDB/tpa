#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# © Copyright EnterpriseDB UK Limited 2015-2026 - All rights reserved.

from typing import Dict, List, Any


def bdr_node_kind(role: List[str]) -> str:
    """Return a BDR node_kind value for the given list of roles."""
    if "witness" in role:
        return "witness"
    elif "subscriber-only" in role:
        return "subscriber-only"
    elif "standby" in role:
        return "standby"
    elif "readonly" in role:
        # A bdr+readonly instance is a logical standby node. PGD's real
        # node_kind for it is "standby" (bdr.create_node only accepts
        # data/standby/witness/subscriber-only) -- "readonly" is only ever
        # a TPA role name, never a PGD node_kind value.
        return "standby"
    else:
        return "data"


def bdr_node_versions(hosts: List[str], hostvars: Dict[str, Any]) -> Dict[str, str]:
    """Return BDR major versions running on each of the given hostnames.

    Given hostvars, returns a list of BDR major versions running on each of
    the given hostnames, assumed to be BDR instances that have already run
    cluster_discovery.

    If it can't retrieve the version for any host, it just moves on to the next
    one. So if the result has fewer keys than the number of hosts you passed in,
    then you know something went wrong.
    """
    versions = {}
    for h in hosts:
        hv = hostvars[h]
        try:
            bdr_database = hv["bdr_database"]
            bdr_database_facts = hv["cluster_facts"]["databases"][bdr_database]
            versions[h] = bdr_database_facts["bdr"]["bdr_version"]
        except KeyError:
            continue

    return versions


def bdr_node_version_nums(hosts: List[str], hostvars: Dict[str, Any]) -> Dict[str, str]:
    """Return BDR major version numbers running on each of the given hostnames.

    Given hostvars, returns a list of BDR major numbers running on each of
    the given hostnames, assumed to be BDR instances that have already run
    cluster_discovery.

    If it can't retrieve the version for any host, it just moves on to the next
    one. So if the result has fewer keys than the number of hosts you passed in,
    then you know something went wrong.
    """
    versions = {}
    for h in hosts:
        hv = hostvars[h]
        try:
            bdr_database = hv["bdr_database"]
            bdr_database_facts = hv["cluster_facts"]["databases"][bdr_database]
            versions[h] = bdr_database_facts["bdr"]["bdr_version_num"]
        except KeyError:
            continue

    return versions


class FilterModule(object):
    def filters(self):
        return {
            "bdr_node_kind": bdr_node_kind,
            "bdr_node_versions": bdr_node_versions,
            "bdr_node_version_nums": bdr_node_version_nums,
        }
