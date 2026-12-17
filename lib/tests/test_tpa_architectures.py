#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# © Copyright EnterpriseDB UK Limited 2015-2026 - All rights reserved.

"""Tests for lib/tpa architecture module (PGD-X)."""

import shutil
import os
import re

import pytest
import yaml

from tpa.architectures.pgd_s import PGDS
from tpa.architectures.pgd_x import PGDX
from tpa.commands.configure import configure
from tpa.exceptions import PGDSDeprecatedError

CONFIG_PATH = {
    "PGDX": "lib/tests/config/cluster-PGDX",
}

# PGDS() raises before ever touching this path, so it's just a placeholder
# argument, not a real registered cluster config path like CONFIG_PATH.
PGDS_CLUSTER_PATH = "lib/tests/config/cluster-PGDS"


def cleanup(path):
    try:
        shutil.rmtree(path)
    except FileNotFoundError:
        pass


class ConfiguredCluster:
    """Wrapper that captures the Cluster object from configure() for testing."""

    def __init__(self, arch_class, argv, cluster_path):
        self.cluster_path = cluster_path
        self.argv = argv
        self.cluster = configure(argv, tpa_dir=".")

    @property
    def name(self):
        return self.cluster.architecture

    @property
    def instances(self):
        """Returns the Instances collection with filtering methods like with_role()."""
        return self.cluster.instances

    @property
    def cluster_vars(self):
        """Returns cluster_vars dict."""
        return self.cluster.vars

    @property
    def locations(self):
        """Returns the list of locations."""
        return self.cluster.locations

    @property
    def location_names(self):
        """Returns list of location names."""
        return [loc.name for loc in self.cluster.locations]

    def num_instances(self):
        """Return number of instances in the cluster."""
        return len(self.cluster.instances)

    def _extract_from_argv(self, flag):
        """Extract a flag value from argv (for values not in cluster object)."""
        try:
            idx = self.argv.index(flag)
            if idx + 1 < len(self.argv):
                return self.argv[idx + 1]
        except ValueError:
            pass
        return None


@pytest.fixture
def pgdx_cluster(argv):
    """Fixture for PGD-X architecture testing."""
    cluster_path = CONFIG_PATH["PGDX"]
    cleanup(cluster_path)  # Ensure clean state before test
    configured = ConfiguredCluster(PGDX, argv, cluster_path)
    yield configured
    cleanup(cluster_path)


# @patch.object(Architecture, "expand_template", expand_template)
class TestPGDXArchitecture:
    """Test suite for PGD-X Architecture class"""

    MINIMUM_PGDX_ARGV = [
        CONFIG_PATH["PGDX"],
        "--architecture",
        "PGD-X",
        "--no-git",
        "--pgd-routing",
        "local",
    ]

    STANDARD_PGDX_ARGV = MINIMUM_PGDX_ARGV + ["--postgresql", "16"]

    @pytest.mark.parametrize(
        "argv",
        [
            STANDARD_PGDX_ARGV,
        ],
    )
    def test_pgdx_basic_configure(self, argv, pgdx_cluster):
        """Test basic PGD-X configuration with minimal required args"""
        assert pgdx_cluster.name == "PGD-X"
        assert len(pgdx_cluster.instances) > 0

    @pytest.mark.parametrize(
        "argv",
        [
            STANDARD_PGDX_ARGV,
        ],
    )
    def test_pgdx_name(self, argv, pgdx_cluster):
        """Test that PGD-X architecture has correct name"""
        assert pgdx_cluster.name == "PGD-X"

    @pytest.mark.parametrize(
        "argv, expected_flavour",
        [
            (STANDARD_PGDX_ARGV, "expanded"),
        ],
    )
    def test_pgdx_flavour(self, argv, expected_flavour, pgdx_cluster):
        """Test that PGD-X sets pgd_flavour to 'expanded'"""
        assert pgdx_cluster.cluster_vars["pgd_flavour"] == expected_flavour

    @pytest.mark.parametrize(
        "argv, routing, expected_top, expected_sub",
        [
            (
                STANDARD_PGDX_ARGV + ["--pgd-routing", "global"],
                "global",
                {"enable_routing": True},
                {"enable_routing": False},
            ),
            (
                STANDARD_PGDX_ARGV + ["--pgd-routing", "local"],
                "local",
                {"enable_routing": False},
                {"enable_routing": True},
            ),
        ],
    )
    def test_pgdx_routing_options(
        self, argv, routing, expected_top, expected_sub, pgdx_cluster
    ):
        """Test PGD-X routing configuration (global vs local)"""
        bdr_node_groups = pgdx_cluster.cluster_vars.get("bdr_node_groups", [])
        assert len(bdr_node_groups) > 0

        # Check top-level group routing setting
        top_group = bdr_node_groups[0]
        assert top_group["options"]["enable_routing"] == expected_top["enable_routing"]

        # Check subgroup routing setting (if subgroups exist)
        if len(bdr_node_groups) > 1:
            sub_group = bdr_node_groups[1]
            assert (
                sub_group["options"]["enable_routing"] == expected_sub["enable_routing"]
            )

    @pytest.mark.parametrize(
        "argv",
        [
            STANDARD_PGDX_ARGV + ["--location-names", "dc1", "dc2", "dc3"],
        ],
    )
    def test_pgdx_multiple_locations(self, argv, pgdx_cluster):
        """Test PGD-X with multiple locations"""
        location_names = pgdx_cluster.location_names
        assert len(location_names) == 3
        assert location_names == ["dc1", "dc2", "dc3"]

        # Check that subgroups were created for each location
        bdr_node_groups = pgdx_cluster.cluster_vars.get("bdr_node_groups", [])
        # Should have 1 top group + 3 location subgroups
        assert len(bdr_node_groups) == 4

    @pytest.mark.parametrize(
        "argv, expected_repos",
        [
            (
                MINIMUM_PGDX_ARGV + ["--postgresql", "16"],
                ["standard", "postgres_distributed"],
            ),
            (
                MINIMUM_PGDX_ARGV + ["--edbpge", "16"],
                ["standard", "postgres_distributed"],
            ),
            (
                MINIMUM_PGDX_ARGV + ["--epas", "16", "--no-redwood"],
                ["enterprise", "postgres_distributed"],
            ),
        ],
    )
    def test_pgdx_repositories(self, argv, expected_repos, pgdx_cluster):
        """Test that PGD-X includes correct default repositories based on flavour.

        postgresql and edbpge flavours get standard + postgres_distributed.
        epas flavour gets enterprise + postgres_distributed.
        """
        edb_repos = pgdx_cluster.cluster_vars.get("edb_repositories", [])
        assert edb_repos == expected_repos

    @pytest.mark.parametrize(
        "argv",
        [STANDARD_PGDX_ARGV + ["--enable-pg-backup-api"]],
    )
    def test_pgdx_enable_pg_backup_api_keeps_repos(self, argv, pgdx_cluster):
        """PGD-X always requires EDB repos regardless of --enable-pg-backup-api
        (TPA-1633 companion check — PGD-X is excluded by name from the
        community-Postgres empty-repo shortcut, so this should never
        regress)."""
        edb_repos = pgdx_cluster.cluster_vars.get("edb_repositories", [])
        assert edb_repos != []

    @pytest.mark.parametrize(
        "argv, check_barman",
        [
            (STANDARD_PGDX_ARGV + ["--enable-pem"], False),
            (STANDARD_PGDX_ARGV + ["--enable-pem", "--enable-pg-backup-api"], True),
        ],
    )
    def test_pgdx_enable_pem(self, argv, check_barman, pgdx_cluster):
        """Test that --enable-pem adds pem-agent role to BDR instances and creates pemserver.

        With --enable-pg-backup-api, also adds pem-agent to barman instances.
        """
        instances = pgdx_cluster.instances

        # Check that BDR instances have pem-agent role
        bdr_instances = instances.with_role("bdr")
        assert len(bdr_instances) > 0, "Should have BDR instances"
        for instance in bdr_instances:
            assert (
                "pem-agent" in instance.roles
            ), f"BDR instance {instance.name} should have pem-agent role"

        # Check that pemserver instance was created
        pemserver_instances = instances.with_role("pem-server")
        assert (
            len(pemserver_instances) == 1
        ), "Should have exactly one pemserver instance"

        # Check barman instances when --enable-pg-backup-api is specified
        if check_barman:
            barman_instances = instances.with_role("barman")
            for instance in barman_instances:
                assert (
                    "pem-agent" in instance.roles
                ), f"Barman instance {instance.name} should have pem-agent role"

    @pytest.mark.parametrize(
        "argv, expected_project_id",
        [
            (STANDARD_PGDX_ARGV + ["--enable-beacon-agent"], None),
            (
                STANDARD_PGDX_ARGV
                + ["--enable-beacon-agent", "--beacon-agent-project-id", "prj_test123"],
                "prj_test123",
            ),
        ],
    )
    def test_pgdx_enable_beacon_agent(self, argv, expected_project_id, pgdx_cluster):
        """Test that --enable-beacon-agent adds beacon-agent role to BDR instances.

        With --beacon-agent-project-id, also sets beacon_agent_project_id in cluster_vars.
        """
        # Check that BDR instances have beacon-agent role
        bdr_instances = pgdx_cluster.instances.with_role("bdr")
        assert len(bdr_instances) > 0, "Should have BDR instances"
        for instance in bdr_instances:
            assert (
                "beacon-agent" in instance.roles
            ), f"BDR instance {instance.name} should have beacon-agent role"

        # Check project_id when specified
        if expected_project_id:
            assert (
                pgdx_cluster.cluster_vars.get("beacon_agent_project_id")
                == expected_project_id
            )

    # Connection Manager reads these options from whichever group has routing
    # enabled, so --pgd-routing decides where they must land: the top-level
    # group under global routing, each location subgroup under local routing.
    @pytest.mark.parametrize(
        "argv, routing, option_name, expected_value",
        [
            (
                STANDARD_PGDX_ARGV
                + ["--pgd-routing", "global", "--read-write-port", "7432"],
                "global",
                "read_write_port",
                7432,
            ),
            (
                STANDARD_PGDX_ARGV
                + ["--pgd-routing", "local", "--read-write-port", "7432"],
                "local",
                "read_write_port",
                7432,
            ),
            (
                STANDARD_PGDX_ARGV
                + ["--pgd-routing", "global", "--read-only-port", "7433"],
                "global",
                "read_only_port",
                7433,
            ),
            (
                STANDARD_PGDX_ARGV
                + ["--pgd-routing", "local", "--read-only-port", "7433"],
                "local",
                "read_only_port",
                7433,
            ),
            (
                STANDARD_PGDX_ARGV + ["--pgd-routing", "global", "--http-port", "8080"],
                "global",
                "http_port",
                8080,
            ),
            (
                STANDARD_PGDX_ARGV + ["--pgd-routing", "local", "--http-port", "8080"],
                "local",
                "http_port",
                8080,
            ),
            (
                STANDARD_PGDX_ARGV + ["--pgd-routing", "global", "--use-https"],
                "global",
                "use_https",
                True,
            ),
            (
                STANDARD_PGDX_ARGV + ["--pgd-routing", "local", "--use-https"],
                "local",
                "use_https",
                True,
            ),
        ],
    )
    def test_pgdx_cm_options(
        self, argv, routing, option_name, expected_value, pgdx_cluster
    ):
        """CM options are set on the group that has routing enabled, and only there"""
        groups = pgdx_cluster.cluster_vars.get("bdr_node_groups", [])
        top = [g for g in groups if not g.get("parent_group_name")]
        subs = [g for g in groups if g.get("parent_group_name")]

        assert len(top) == 1, "Should have exactly one top-level group"
        assert subs, "Should have at least one location subgroup"

        routed, unrouted = (top, subs) if routing == "global" else (subs, top)

        for group in routed:
            assert group["options"].get(option_name) == expected_value
        for group in unrouted:
            assert option_name not in group["options"]

    @pytest.mark.parametrize(
        "argv, routing",
        [
            (
                STANDARD_PGDX_ARGV
                + [
                    "--pgd-routing",
                    "global",
                    "--read-write-port",
                    "7432",
                    "--http-port",
                    "8080",
                    "--use-https",
                ],
                "global",
            ),
            (
                STANDARD_PGDX_ARGV
                + [
                    "--pgd-routing",
                    "local",
                    "--read-write-port",
                    "7432",
                    "--http-port",
                    "8080",
                    "--use-https",
                ],
                "local",
            ),
        ],
    )
    def test_pgdx_combined_cm_ports(self, argv, routing, pgdx_cluster):
        """Multiple CM options move together, without disturbing enable_routing"""
        groups = pgdx_cluster.cluster_vars.get("bdr_node_groups", [])

        # Should only have one top-level group (not duplicates)
        top_level_groups = [g for g in groups if not g.get("parent_group_name")]
        assert len(top_level_groups) == 1, "Should have exactly one top-level group"

        if routing == "global":
            routed = top_level_groups
        else:
            routed = [g for g in groups if g.get("parent_group_name")]

        for group in routed:
            options = group["options"]
            assert options.get("read_write_port") == 7432
            assert options.get("http_port") == 8080
            assert options.get("use_https") is True
            # enable_routing must survive the move
            assert options.get("enable_routing") is True

    @pytest.mark.parametrize(
        "argv",
        [
            STANDARD_PGDX_ARGV + ["--pgd-routing", "global"],
            STANDARD_PGDX_ARGV + ["--pgd-routing", "local"],
        ],
    )
    def test_pgdx_no_cm_options_when_flags_omitted(self, argv, pgdx_cluster):
        """Omitting the port flags must leave the keys out altogether, so that
        Connection Manager applies its own postgres_port+1000/+1001 defaults"""
        groups = pgdx_cluster.cluster_vars.get("bdr_node_groups", [])
        assert groups, "Should still generate bdr_node_groups for enable_routing"
        for group in groups:
            for option_name in ("read_write_port", "read_only_port", "http_port"):
                assert option_name not in group.get("options", {})

    @pytest.mark.parametrize(
        "argv, expected_witness_count",
        [
            # Even data nodes: witness automatically added per location
            (STANDARD_PGDX_ARGV + ["--data-nodes-per-location", "2"], 1),
            # Even data nodes with explicit flag: same result
            (
                STANDARD_PGDX_ARGV
                + ["--data-nodes-per-location", "2", "--add-witness-node-per-location"],
                1,
            ),
            # Odd data nodes (default 3): no witness
            (STANDARD_PGDX_ARGV, 0),
            # Even data nodes, multiple locations: one witness per location
            (
                STANDARD_PGDX_ARGV
                + ["--data-nodes-per-location", "2", "--location-names", "dc1", "dc2"],
                2,
            ),
        ],
    )
    def test_pgdx_witness_auto_added(self, argv, expected_witness_count, pgdx_cluster):
        """Test that witness nodes are automatically added with even data nodes per location."""
        instances = pgdx_cluster.instances
        witness_instances = instances.with_role("bdr").with_role("witness")
        assert (
            len(witness_instances) == expected_witness_count
        ), f"Expected {expected_witness_count} witness node(s), got {len(witness_instances)}"

        # Verify witness nodes have correct roles
        for witness in witness_instances:
            assert "bdr" in witness.roles
            assert "witness" in witness.roles

    def test_pgdx_witness_rejected_with_odd_data_nodes(self):
        """Test that --add-witness-node-per-location with odd data nodes raises error."""
        from tpa.exceptions import PGDXArchitectureError

        cleanup(CONFIG_PATH["PGDX"])
        argv = self.STANDARD_PGDX_ARGV + [
            "--data-nodes-per-location",
            "3",
            "--add-witness-node-per-location",
        ]

        try:
            with pytest.raises(
                PGDXArchitectureError, match="even number of data nodes"
            ):
                ConfiguredCluster(PGDX, argv, CONFIG_PATH["PGDX"])
        finally:
            cleanup(CONFIG_PATH["PGDX"])

    def test_pgdx_rejects_fewer_than_two_data_nodes(self):
        """Test that --data-nodes-per-location below 2 raises an error."""
        from tpa.exceptions import PGDXArchitectureError

        cleanup(CONFIG_PATH["PGDX"])
        argv = self.STANDARD_PGDX_ARGV + ["--data-nodes-per-location", "1"]

        try:
            with pytest.raises(PGDXArchitectureError, match="cannot be less than 2"):
                ConfiguredCluster(PGDX, argv, CONFIG_PATH["PGDX"])
        finally:
            cleanup(CONFIG_PATH["PGDX"])

    def test_pgdx_rejects_postgres_19(self):
        """PGD-X rejects Postgres 19 and names the supported versions.

        Postgres 19 is accepted by the option parser (it is in
        POSTGRESQL_SUPPORTED_VERSIONS) but PGD-X has no (19, <bdr>) entry in
        supported_versions(), so configure must stop with an error that
        names the unsupported Postgres version and lists the supported ones,
        rather than silently producing a cluster for a Postgres/PGD
        combination that does not exist.
        """
        from tpa.exceptions import PGDArchitectureError

        cleanup(CONFIG_PATH["PGDX"])
        argv = self.MINIMUM_PGDX_ARGV + ["--postgresql", "19"]

        try:
            with pytest.raises(
                PGDArchitectureError,
                match=(
                    "Postgres 19 is not supported by this architecture; "
                    "supported Postgres versions are 14, 15, 16, 17, 18"
                ),
            ) as excinfo:
                ConfiguredCluster(PGDX, argv, CONFIG_PATH["PGDX"])
            # The message must not leak the internal "BDR None" placeholder.
            assert "None" not in str(excinfo.value)
        finally:
            cleanup(CONFIG_PATH["PGDX"])

    def test_pgdx_rejects_unsupported_postgres_bdr_combination(self):
        """An unsupported Postgres/BDR pair names both versions.

        Postgres 13 has a default BDR version (6) but the pair is not in
        PGD-X's supported_versions(). Because a BDR version was found, the
        message names both versions rather than the "unsupported Postgres
        version" wording used when no BDR version could be inferred.
        """
        from tpa.exceptions import PGDArchitectureError

        cleanup(CONFIG_PATH["PGDX"])
        argv = self.MINIMUM_PGDX_ARGV + ["--postgresql", "13"]

        try:
            with pytest.raises(
                PGDArchitectureError, match="Postgres 13 with BDR 6 is not supported"
            ):
                ConfiguredCluster(PGDX, argv, CONFIG_PATH["PGDX"])
        finally:
            cleanup(CONFIG_PATH["PGDX"])

    @pytest.mark.parametrize(
        "argv, expected_repos",
        [
            (STANDARD_PGDX_ARGV + ["--edb-repositories", "test_repo"], ["test_repo"]),
            (
                STANDARD_PGDX_ARGV + ["--edb-repositories", "test_repo1", "test_repo2"],
                ["test_repo1", "test_repo2"],
            ),
            (STANDARD_PGDX_ARGV + ["--edb-repositories", "none"], []),
        ],
    )
    def test_pgdx_custom_repositories(self, argv, expected_repos, pgdx_cluster):
        """Test that --edb-repositories allows custom repository lists.

        The special value 'none' results in an empty repository list.
        """
        edb_repos = pgdx_cluster.cluster_vars.get("edb_repositories", [])
        assert edb_repos == expected_repos

    @pytest.mark.parametrize(
        "argv, expected_total",
        [
            # default: 1 location, 3 data + 1 barman
            (STANDARD_PGDX_ARGV, 4),
            # 3 locations, 3 data + 1 barman each
            (STANDARD_PGDX_ARGV + ["--location-names", "dc1", "dc2", "dc3"], 12),
            # 2 locations with a per-location witness node: (2 + 1 + 1) per location
            (
                STANDARD_PGDX_ARGV
                + [
                    "--location-names",
                    "dc1",
                    "dc2",
                    "--add-witness-node-per-location",
                    "--data-nodes-per-location",
                    "2",
                ],
                8,
            ),
            # 3 locations with the third designated witness-only: 2 * 4 + 1
            (
                STANDARD_PGDX_ARGV
                + [
                    "--location-names",
                    "dc1",
                    "dc2",
                    "dc3",
                    "--witness-only-location",
                    "dc3",
                ],
                9,
            ),
            # --enable-pem adds a single pemserver instance
            (STANDARD_PGDX_ARGV + ["--enable-pem"], 5),
            # custom data-nodes-per-location
            (STANDARD_PGDX_ARGV + ["--data-nodes-per-location", "5"], 6),
            # combo: 3 locations (one witness-only) + per-location witness + pem
            (
                STANDARD_PGDX_ARGV
                + [
                    "--location-names",
                    "dc1",
                    "dc2",
                    "dc3",
                    "--witness-only-location",
                    "dc3",
                    "--data-nodes-per-location",
                    "2",
                    "--add-witness-node-per-location",
                    "--enable-pem",
                ],
                10,
            ),
        ],
    )
    def test_pgdx_instance_count(self, argv, expected_total, pgdx_cluster):
        """Pin the instance count produced by each PGD-X configuration.

        Documents the topology and flags surprises if the template changes.
        The num_instances()-vs-len(instances) invariant is enforced
        separately, inside process_arguments().
        """
        assert len(pgdx_cluster.instances) == expected_total

    PGDX_BASE_ARGV = [
        CONFIG_PATH["PGDX"],
        "--architecture",
        "PGD-X",
        "--no-git",
        "--pgd-routing",
        "local",
    ]

    @pytest.mark.parametrize(
        "argv, expected",
        [
            (PGDX_BASE_ARGV + ["--pgextended", "16"], "edbpge"),
            (PGDX_BASE_ARGV + ["--edbpge", "16"], "edbpge"),
            (PGDX_BASE_ARGV + ["--edb-postgres-extended", "16"], "edbpge"),
            (
                PGDX_BASE_ARGV
                + ["--postgres-flavour", "edbpge", "--postgres-version", "16"],
                "edbpge",
            ),
            (
                PGDX_BASE_ARGV
                + ["--postgres-flavour", "pgextended", "--postgres-version", "16"],
                "edbpge",
            ),
        ],
    )
    def test_pgdx_normalises_to_edbpge(self, argv, expected):
        """Verify that all ways of requesting Postgres Extended produce 'edbpge'
        for non-BDR-Always-ON architectures (PGD-X)."""
        cleanup(CONFIG_PATH["PGDX"])
        cluster_path = CONFIG_PATH["PGDX"]
        try:
            configured = ConfiguredCluster(PGDX, argv, cluster_path)
            assert configured.cluster_vars["postgres_flavour"] == expected
        finally:
            cleanup(cluster_path)

    @pytest.mark.parametrize(
        "extra_argv, override_options, expected_options",
        [
            # Connection Manager flag + override with only an extra group
            (["--read-write-port", "6432"], None, {"read_write_port": 6432}),
            # Override options on the top group are kept next to the flag's
            (
                ["--read-write-port", "6432"],
                {"default_commit_scope": "local"},
                {"read_write_port": 6432, "default_commit_scope": "local"},
            ),
            # The explicit flag wins over the same key in the override
            (
                ["--read-write-port", "6432"],
                {"read_write_port": 1111},
                {"read_write_port": 6432},
            ),
            # No Connection Manager flag: override entries are still kept
            ([], None, {}),
        ],
    )
    def test_pgdx_overrides_from_keeps_bdr_node_groups(
        self, tmp_path, extra_argv, override_options, expected_options
    ):
        """Regression test for TPA-1590: PGD.update_cluster_vars() replaced the
        whole bdr_node_groups list, dropping entries from --overrides-from."""
        cluster_path = CONFIG_PATH["PGDX"]
        cluster_name = os.path.basename(cluster_path)
        top_name = re.sub("[^a-z0-9_-]", "_", cluster_name.lower())
        groups = [{"name": "tpa1590_extra_group"}]
        if override_options:
            groups.insert(0, {"name": top_name, "options": override_options})
        override_file = tmp_path / "overrides.yml"
        override_file.write_text(
            yaml.safe_dump({"cluster_vars": {"bdr_node_groups": groups}})
        )
        argv = (
            self.STANDARD_PGDX_ARGV
            # global routing keeps Connection Manager options on the top group
            + ["--pgd-routing", "global"]
            + extra_argv
            + ["--overrides-from", str(override_file)]
        )
        cleanup(cluster_path)
        try:
            configured = ConfiguredCluster(PGDX, argv, cluster_path)
            result = configured.cluster_vars["bdr_node_groups"]
            names = [g["name"] for g in result]
            assert "tpa1590_extra_group" in names
            assert names.count(top_name) == 1
            top = next(g for g in result if g["name"] == top_name)
            for key, value in expected_options.items():
                assert top["options"][key] == value
        finally:
            cleanup(cluster_path)

    @pytest.mark.parametrize("routing", ["local", "global"])
    def test_pgdx_overrides_from_merges_subgroups(self, tmp_path, routing):
        """TPA-1590: override subgroups are kept, and one with the same name as
        a generated location subgroup is merged, not duplicated."""
        cluster_path = CONFIG_PATH["PGDX"]
        top_name = re.sub("[^a-z0-9_-]", "_", os.path.basename(cluster_path).lower())
        override_file = tmp_path / "overrides.yml"
        override_file.write_text(
            yaml.safe_dump(
                {
                    "cluster_vars": {
                        "bdr_node_groups": [
                            {"name": "tpa1590_custom_sub"},
                            {
                                "name": "first_subgroup",
                                "options": {
                                    "check_constraints": False,
                                    "read_only_port": 7000,
                                },
                            },
                        ]
                    }
                }
            )
        )
        argv = self.STANDARD_PGDX_ARGV + [
            "--pgd-routing",
            routing,
            "--read-write-port",
            "6432",
            "--overrides-from",
            str(override_file),
        ]
        cleanup(cluster_path)
        try:
            configured = ConfiguredCluster(PGDX, argv, cluster_path)
            groups = configured.cluster_vars["bdr_node_groups"]
            names = [g["name"] for g in groups]
            assert "tpa1590_custom_sub" in names
            assert names.count("first_subgroup") == 1
            assert names.count(top_name) == 1
            sub = next(g for g in groups if g["name"] == "first_subgroup")
            # override keys survive, generated keys are added
            assert sub["options"]["check_constraints"] is False
            assert sub["options"]["read_only_port"] == 7000
            assert sub["options"]["location"] == "first"
            assert sub["parent_group_name"] == top_name
            target = (
                sub
                if routing == "local"
                else next(g for g in groups if g["name"] == top_name)
            )
            assert target["options"]["read_write_port"] == 6432
        finally:
            cleanup(cluster_path)

    def test_pgdx_overrides_from_merges_into_cluster(self, tmp_path):
        """Regression test for TPA-1462: --overrides-from must not crash and
        the override values must be merged into the cluster configuration.

        Before commit 67c31f29b, lib/tpa/architecture.py was missing imports
        for `reduce` (functools) and `merge_hash` (ansible.utils.vars), so
        configuring any cluster with --overrides-from raised
        `NameError: name 'reduce' is not defined`.
        """
        override_file = tmp_path / "overrides.yml"
        override_file.write_text("cluster_tags:\n  tpa_1462_marker: regression\n")
        argv = self.STANDARD_PGDX_ARGV + [
            "--overrides-from",
            str(override_file),
        ]
        cleanup(CONFIG_PATH["PGDX"])
        cluster_path = CONFIG_PATH["PGDX"]
        try:
            configured = ConfiguredCluster(PGDX, argv, cluster_path)
            assert (
                configured.cluster.settings["cluster_tags"]["tpa_1462_marker"]
                == "regression"
            )
        finally:
            cleanup(cluster_path)

    @pytest.mark.parametrize(
        "argv",
        [
            STANDARD_PGDX_ARGV + ["--data-nodes-per-location", "2"],
            STANDARD_PGDX_ARGV
            + [
                "--data-nodes-per-location",
                "2",
                "--location-names",
                "west",
                "east",
            ],
            STANDARD_PGDX_ARGV
            + [
                "--data-nodes-per-location",
                "2",
                "--location-names",
                "west",
                "mid",
                "east",
                "--witness-only-location",
                "mid",
            ],
        ],
    )
    def test_pgdx_two_data_nodes_without_camo(self, argv, pgdx_cluster):
        """Test that --data-nodes-per-location 2 without --enable-camo does NOT
        enable CAMO. No instance should have bdr_node_camo_partner set, and no
        bdr_commit_scopes should be created.

        This is a regression test: previously _update_instance_camo() was called
        unconditionally, causing CAMO to be configured whenever a location had
        exactly 2 data nodes.
        """
        for instance in pgdx_cluster.instances:
            assert (
                "bdr_node_camo_partner" not in instance.host_vars
            ), f"Instance {instance.name} should not have bdr_node_camo_partner without --enable-camo"

        assert (
            "bdr_commit_scopes" not in pgdx_cluster.cluster_vars
        ), "bdr_commit_scopes should not be set without --enable-camo"

    @pytest.mark.parametrize(
        "argv",
        [
            MINIMUM_PGDX_ARGV
            + [
                "--edbpge",
                "16",
                "--data-nodes-per-location",
                "2",
                "--enable-camo",
            ],
        ],
    )
    def test_pgdx_camo_enabled(self, argv, pgdx_cluster):
        """Test that --enable-camo with --data-nodes-per-location 2 and a
        compatible flavour correctly configures CAMO partners and commit scopes.
        """
        bdr_instances = pgdx_cluster.instances.with_role("bdr")
        data_instances = bdr_instances.with_bdr_node_kind("data")

        # Each data instance should have a CAMO partner
        for instance in data_instances:
            assert (
                "bdr_node_camo_partner" in instance.host_vars
            ), f"Data instance {instance.name} should have bdr_node_camo_partner"

        # Commit scopes should be created
        commit_scopes = pgdx_cluster.cluster_vars.get("bdr_commit_scopes", [])
        assert (
            len(commit_scopes) > 0
        ), "bdr_commit_scopes should be set with --enable-camo"
        assert commit_scopes[0]["name"] == "camo"

    def test_pgdx_camo_requires_compatible_flavour(self):
        """Test that --enable-camo with postgresql flavour raises an error."""
        from tpa.exceptions import PGDXArchitectureError

        cleanup(CONFIG_PATH["PGDX"])
        argv = self.STANDARD_PGDX_ARGV + [
            "--data-nodes-per-location",
            "2",
            "--enable-camo",
        ]

        try:
            with pytest.raises(
                PGDXArchitectureError, match="Postgres Extended or EPAS"
            ):
                ConfiguredCluster(PGDX, argv, CONFIG_PATH["PGDX"])
        finally:
            cleanup(CONFIG_PATH["PGDX"])

    def test_pgdx_camo_requires_two_data_nodes(self):
        """Test that --enable-camo with data-nodes-per-location != 2 raises an error."""
        from tpa.exceptions import PGDXArchitectureError

        cleanup(CONFIG_PATH["PGDX"])
        argv = self.MINIMUM_PGDX_ARGV + [
            "--edbpge",
            "16",
            "--data-nodes-per-location",
            "3",
            "--enable-camo",
        ]

        try:
            with pytest.raises(
                PGDXArchitectureError, match="different than 2 data nodes"
            ):
                ConfiguredCluster(PGDX, argv, CONFIG_PATH["PGDX"])
        finally:
            cleanup(CONFIG_PATH["PGDX"])


class TestPGDSDeprecated:
    """Test suite confirming PGD-S is rejected at configure time"""

    def test_pgds_construction_raises(self):
        """Test that constructing PGDS always raises, regardless of args"""
        with pytest.raises(PGDSDeprecatedError):
            PGDS(directory=None, lib=None, argv=[])

    def test_pgds_configure_raises(self):
        """Test that configure() rejects --architecture PGD-S end-to-end"""
        cleanup(PGDS_CLUSTER_PATH)
        argv = [
            PGDS_CLUSTER_PATH,
            "--architecture",
            "PGD-S",
            "--no-git",
            "--postgresql",
            "16",
        ]
        try:
            with pytest.raises(PGDSDeprecatedError):
                configure(argv, tpa_dir=".")
            assert not os.path.exists(PGDS_CLUSTER_PATH)
        finally:
            cleanup(PGDS_CLUSTER_PATH)


# @patch.object(Architecture, "expand_template", expand_template)


# @patch.object(Architecture, "expand_template", expand_template)
class TestPGDCommon:
    """Test suite for common PGD functionality"""

    def test_supported_versions(self):
        """Test that PGD-X supports Postgres 14-18 with BDR 6"""
        argv = [
            CONFIG_PATH["PGDX"],
            "--architecture",
            "PGD-X",
            "--no-git",
            "--postgresql",
            "16",
            "--pgd-routing",
            "local",
        ]
        arch = PGDX(directory="architectures/PGD-X", lib="architectures/lib", argv=argv)

        supported = arch.supported_versions()

        # Should support at least Postgres 14-18 with BDR 6
        # (architectures may report additional versions, but we only check for officially supported ones)
        required_versions = [
            ("14", "6"),
            ("15", "6"),
            ("16", "6"),
            ("17", "6"),
            ("18", "6"),
        ]

        for version in required_versions:
            assert (
                version in supported
            ), f"Expected {version} to be in supported versions"

    def test_postgresql_supported_versions_includes_19(self):
        """Postgres 19 is a valid --postgres-version choice.

        The configure option parsers take their --postgres-version choices
        from this constant, so 19 must be listed for `--postgresql 19`,
        `--epas 19`, `--edbpge 19`, `--pgextended 19` and
        `--postgres-version 19` to be accepted.
        """
        from tpa import constants

        assert "19" in constants.POSTGRESQL_SUPPORTED_VERSIONS

    @pytest.mark.parametrize("postgres_version", ["13", "14", "16", "18"])
    def test_pgds_construction_raises_regardless_of_postgres_version(
        self, postgres_version
    ):
        """PGD-S is rejected before postgres/BDR version inference ever runs"""
        cleanup(PGDS_CLUSTER_PATH)
        argv = [
            PGDS_CLUSTER_PATH,
            "--architecture",
            "PGD-S",
            "--no-git",
            "--postgresql",
            postgres_version,
        ]
        try:
            with pytest.raises(PGDSDeprecatedError):
                ConfiguredCluster(PGDS, argv, PGDS_CLUSTER_PATH)
        finally:
            cleanup(PGDS_CLUSTER_PATH)

    @pytest.mark.parametrize(
        "name, expected",
        [
            ("MyCluster", "mycluster"),
            ("Test_Cluster", "test_cluster"),
            ("test-cluster", "test-cluster"),
            ("Test Cluster!", "test_cluster_"),
            ("UPPERCASE", "uppercase"),
        ],
    )
    def test_bdr_safe_name(self, name, expected):
        """Test bdr_safe_name transformation"""
        arch = PGDX(
            directory="architectures/PGD-X",
            lib="architectures/lib",
            argv=[
                CONFIG_PATH["PGDX"],
                "--architecture",
                "PGD-X",
                "--no-git",
                "--postgresql",
                "16",
                "--pgd-routing",
                "local",
            ],
        )

        assert arch.bdr_safe_name(name) == expected


class TestClusterNameValidation:
    def test_invalid_cluster_name_rejected(self):
        from tpa.exceptions import ArchitectureError

        bad_path = "lib/tests/config/cluster.bad"
        argv = [
            bad_path,
            "--architecture",
            "PGD-X",
            "--no-git",
            "--pgd-routing",
            "local",
            "--postgresql",
            "16",
        ]
        try:
            with pytest.raises(ArchitectureError, match="Invalid cluster_name"):
                configure(argv, tpa_dir=".")
        finally:
            cleanup(bad_path)
