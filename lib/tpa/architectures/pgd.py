#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# © Copyright EnterpriseDB UK Limited 2015-2026 - All rights reserved.

from ..architecture import Architecture
from ..exceptions import PGDArchitectureError
from typing import List, Tuple
import re

# Connection Manager reads these node group options from whichever group has
# routing enabled, so they must be set on that group and nowhere else.
CONNECTION_MANAGER_OPTIONS = (
    "read_write_port",
    "read_only_port",
    "http_port",
    "use_https",
)


class PGD(Architecture):
    def supported_versions(self) -> List[Tuple[str, str]]:
        """
        Returns a list of (postgres_version, bdr_version) tuples that this
        architecture supports. Meant to be implemented by subclasses.
        """
        return []

    def bdr_major_versions(self) -> List[str]:
        """
        Returns a list of BDR major versions supported by this architecture.

        """
        return list(set(map(lambda t: t[1], self.supported_versions())))

    def add_architecture_options(self, p, g):
        g.add_argument(
            "--bdr-version",
            metavar="VER",
            help="major version of BDR required",
            dest="bdr_version",
            choices=self.bdr_major_versions(),
        )
        g.add_argument(
            "--bdr-database",
            metavar="NAME",
            help="name of BDR-enabled database",
            default="bdrdb",
        )
        g.add_argument(
            "--use-https",
            action="store_const",
            const=True,
            default=None,
            help="enable https for Connection Manager's REST API",
        )
        g.add_argument(
            "--read-write-port",
            type=int,
            dest="read_write_port",
            help="read-write port for Connection Manager",
        )
        g.add_argument(
            "--read-only-port",
            type=int,
            dest="read_only_port",
            help="read-only port for Connection Manager",
        )
        g.add_argument(
            "--http-port",
            type=int,
            dest="http_port",
            help="http port for Connection Manager",
        )

    def cluster_vars_args(self):
        return super().cluster_vars_args() + [
            "bdr_version",
            "bdr_database",
        ]

    def update_cluster_vars(self, cluster_vars):
        # We must decide which version of Postgres to install, which version
        # of BDR to install, and which repositories and extensions must be
        # enabled for the combination to work.
        #
        # If --postgres-version is specified, we infer the correct BDR
        # version. If --bdr-version is specified, we infer the correct
        # Postgres version. If both are specified, we check that the
        # combination makes sense.
        #

        edb_repositories = self.args.get("edb_repositories") or []
        postgres_flavour = self.args.get("postgres_flavour")
        postgres_version = self.args.get("postgres_version")
        bdr_version = self.args.get("bdr_version")

        default_bdr_versions = {
            "13": "6",
            "14": "6",
            "15": "6",
            "16": "6",
            "17": "6",
            "18": "6",
            None: "6",
        }

        if bdr_version is None:
            bdr_version = default_bdr_versions.get(postgres_version)

        if bdr_version is None:
            # default_bdr_versions has no entry for this Postgres version,
            # which means this architecture does not support it at all (as
            # opposed to supporting it only with a different BDR version).
            # Say so, and list what is supported, instead of reporting an
            # unhelpful "BDR None".
            supported_postgres = sorted(
                {pg for pg, _ in self.supported_versions()}, key=int
            )
            raise PGDArchitectureError(
                f"Postgres {postgres_version} is not supported by this "
                "architecture; supported Postgres versions are "
                f"{', '.join(supported_postgres)}"
            )

        if (postgres_version, bdr_version) not in self.supported_versions():
            raise PGDArchitectureError(
                f"Postgres {postgres_version} with BDR {bdr_version} is not supported"
            )

        extensions = []

        cluster_vars.update(
            {
                "postgres_coredump_filter": "0xff",
                "bdr_version": bdr_version,
                "postgres_version": postgres_version,
                "postgres_flavour": postgres_flavour,
            }
        )

        if edb_repositories:
            cluster_vars.update(
                {
                    "edb_repositories": edb_repositories,
                }
            )

        if extensions:
            cluster_vars.update({"extra_postgres_extensions": extensions})

        if self.args.get("enable_camo", False):
            if "postgres_conf_settings" not in cluster_vars:
                cluster_vars["postgres_conf_settings"] = {}
            cluster_vars["postgres_conf_settings"].update(
                {"bdr.default_streaming_mode": "off"}
            )

        # The node group name used to be configurable, but it's now hardcoded to
        # match the cluster name, because harp/pgdcli/pgd-proxy depend on their
        # cluster name setting matching the node group name.
        self.args["bdr_node_group"] = self.bdr_safe_name(self.cluster_name())
        cluster_vars.update({"bdr_node_group": self.args["bdr_node_group"]})

        bdr_node_group_options = {}
        for opt in CONNECTION_MANAGER_OPTIONS:
            if self.args[opt] is not None:
                bdr_node_group_options[opt] = self.args[opt]

        # we only need to populate bdr_node_groups if there are any options
        # to put in it. Merge into any list already present (e.g. from
        # --overrides-from) instead of replacing it.
        if bdr_node_group_options != {}:
            top_name = self.bdr_safe_name(self.cluster_name())
            groups = cluster_vars.setdefault("bdr_node_groups", [])
            top = next((g for g in groups if g.get("name") == top_name), None)
            if top is None:
                top = {"name": top_name}
                groups.append(top)
            top.setdefault("options", {}).update(bdr_node_group_options)

    def bdr_safe_name(self, name):
        """
        Return a string containing the given name with all uppercase characters
        transformed to lowercase, and any other characters outside [a-z0-9_-]
        transformed to _, for use as the name of a BDR node, group, etc.

        See bdr_functions.c:is_valid_bdr_name()
        """
        return re.sub("[^a-z0-9_-]", "_", name.lower())

    def _sub_group_name(self, loc):
        """
        Returns a name for the BDR subgroup in the given location.

        """
        loc = re.sub("[^a-z0-9_]", "_", loc.lower())
        return f"{loc}_subgroup"

    def update_instances(self, cluster):
        self._update_instance_pem(cluster)
        self._update_instance_beacon(cluster)
        self._update_instance_barman(cluster)

    def validate_arguments(self, args, platform):
        super().validate_arguments(args, platform)

    def _instance_roles(self, instance):
        """
        Returns a set of role names for the given instance, which includes roles
        set directly on the instance, as well as any roles in instance_defaults.
        """
        ins_defs = self.args["instance_defaults"]
        default_roles = ins_defs.get("role", [])
        roles = instance.roles if len(instance.roles) > 0 else default_roles
        return set(roles)

    def _instance_location(self, instance):
        """
        Returns the location setting for the given instance, which may be
        inherited from instance_defaults instead of being set on the instance.
        """
        ins_defs = self.args["instance_defaults"]
        return instance.get("location", ins_defs.get("location"))

    @property
    def _readonly_bdr_roles(self):
        """
        Returns a set of role names, any of which, if present on a BDR instance,
        indicate that it is not a primary instance.
        """
        return {
            "replica",
            "readonly",
            "subscriber-only",
            "witness",
        }

    def _is_bdr_primary(self, instance):
        """
        Returns true if the given instance is a BDR primary, false otherwise.

        At this stage, a BDR primary would not have "primary" in its role, so it
        is a BDR instance that has none of the roles that would identify it as a
        not-primary instance.

        """
        roles = self._instance_roles(instance)
        return "bdr" in roles and not roles & self._readonly_bdr_roles

    def _update_instance_pem(self, cluster):
        """
        Add pem-agent to instance roles where applicable.

        If --enable-pem is specified, we add the 'pem-agent' role to BDR and
        Barman instances, and add a dedicated 'pemserver' instance to host the
        PEM server.

        """
        if self.args.get("enable_pem", False):
            for instance in cluster.instances:
                if "bdr" in instance.roles or (
                    "barman" in instance.roles
                    and self.args.get("enable_pg_backup_api", False)
                ):
                    instance.add_role("pem-agent")

    def _update_instance_beacon(self, cluster):
        """
        Add beacon-agent to instance roles where applicable.

        """
        if self.args.get("enable_beacon_agent"):
            for instance in cluster.instances:
                if "bdr" in instance.roles:
                    instance.add_role("beacon-agent")

    def _update_instance_barman(self, cluster):
        """
        Ensure that barman nodes always points to a 'non-backed-up' node
        on their region.
        """
        for location in cluster.locations:

            # Data nodes for the given location
            data_nodes = cluster.instances.with_bdr_node_kind("data").in_location(
                location.name
            )
            # Barman nodes for the given location
            barman = cluster.instances.with_role("barman").in_location(location.name)

            # If we have data_nodes and barman nodes in location
            # add the 1st barman node of the location as backup of the 1 data node
            if barman and data_nodes:
                data_nodes[0].set_settings({"backup": barman[0].name})

    def default_edb_repos(self, cluster_vars) -> List[str]:
        return super().default_edb_repos(cluster_vars)
