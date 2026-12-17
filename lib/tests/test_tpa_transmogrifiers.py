#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# © Copyright EnterpriseDB UK Limited 2015-2026 - All rights reserved.

"""Tests for transmogrifier implementation object."""

from argparse import ArgumentParser, Namespace
import pytest

from tpa.cluster import Cluster
from tpa.exceptions import ConfigureError
from tpa.transmogrifier import apply as apply_queue
from tpa.transmogrifiers import (
    BDR4PGD5,
    BDR4PGDX,
    PGD5PGDX,
    BdrPackageVersion,
    Repositories,
    Replace2qRepositories,
    Common,
    Architecture,
    transmogrifiers_from_args,
    add_all_transmogrifier_options,
)
from tpa.transmogrifiers.bdr_package_version import (
    BDR_WITH_READ_LISTEN_PORT,
    DEFAULT_READ_LISTEN_PORT,
    _package_version_at_least,
)


class TestTransmogrifiers:
    """test suite for Transmogrifiers"""

    @pytest.mark.parametrize(
        "args, error, expected",
        [
            (
                ["--architecture", "PGD-Always-ON", "--pgd-proxy-routing", "local"],
                None,
                [Common, Architecture],
            ),
            (["--edb-repositories", "dev"], None, [Common, Repositories]),
            (
                # --pgd-proxy-routing is only required for the BDR4->PGD5
                # path: --architecture PGD-X must dispatch fine without it.
                ["--architecture", "PGD-X"],
                None,
                [Common, Architecture],
            ),
            (
                [
                    "--architecture",
                    "PGD-Always-ON",
                    "--pgd-proxy-routing",
                    "local",
                    "--edb-repositories",
                    "dev",
                ],
                None,
                [Common, Architecture],
            ),
            (
                ["--bdr-package-version", "5.5.0"],
                None,
                [Common, BdrPackageVersion],
            ),
            (
                # A bare flag (no value) still selects the transmogrifier.
                ["--bdr-package-version"],
                None,
                [Common, BdrPackageVersion],
            ),
            (
                [
                    "--architecture",
                    "PGD-Always-ON",
                    "--pgd-proxy-routing",
                    "local",
                    "--bdr-package-version",
                    "5.5.0",
                ],
                None,
                # BdrPackageVersion is required by BDR4PGD5 (via Architecture),
                # so it dedups out of the top-level list — its parsed args
                # still reach the required instance via set_parsed_args.
                [Common, Architecture],
            ),
            ([], None, []),
        ],
    )
    def test_transmogrifiers_from_args(self, args, error, expected):
        """test transmogrifiers_from_args function"""
        if error:
            with pytest.raises(error):
                assert transmogrifiers_from_args(args)
        else:
            assert [type(x) for x in transmogrifiers_from_args(args)] == expected

    def test_transmogirfiers_add_all_transmogrifier_options(self):
        """test add_all_transmogrifier_options function"""
        p = ArgumentParser()
        add_all_transmogrifier_options(p)

    def test_transmogrifiers_from_args_specialist_owns_its_repositories(self):
        """Architecture's specialist owns its Repositories dependency

        This verifies the structural invariant the dedup relies on: when the
        user requests both --architecture and --edb-repositories, the
        specialist's Repositories instance (which carries PGD-specific
        default_repos) appears in Architecture's all_required() after dedup.
        The user's --edb-repositories value still reaches this instance
        through set_parsed_args, so it is NOT dropped — it's applied by the
        specialist's Repositories rather than by a separate standalone one.
        """
        result = transmogrifiers_from_args(
            [
                "--architecture",
                "PGD-Always-ON",
                "--pgd-proxy-routing",
                "local",
                "--edb-repositories",
                "dev",
            ]
        )
        # Architecture is in the list and owns a Repositories in its
        # dependency chain (via the specialist).
        architecture = next(t for t in result if isinstance(t, Architecture))
        required_classes = [type(t) for t in architecture.all_required()]
        assert Repositories in required_classes
        # The owning Repositories instance has received the user's
        # --edb-repositories value through set_parsed_args propagation.
        repos = next(
            t for t in architecture.all_required() if isinstance(t, Repositories)
        )
        assert repos.args.edb_repositories == ["dev"]

    def test_transmogrifiers_from_args_standalone_repositories_preserved(self):
        """Repositories is preserved when no other transmogrifier requires it

        When --edb-repositories is passed without --architecture, there's no
        Architecture dispatcher to claim ownership of Repositories, so the
        dedup must not filter it out — otherwise the user's input would
        have nowhere to land.
        """
        result = transmogrifiers_from_args(["--edb-repositories", "dev"])
        assert [type(t) for t in result] == [Common, Repositories]


class TestApplyQueue:
    """test suite for the framework apply queue behaviour"""

    def test_apply_queue_marks_transmogrifiers_as_applied(self, basic_bdr_cluster):
        """apply() sets _applied = True on each transmogrifier after it runs

        This is the mechanism that lets is_ready() checks tell whether a
        dependency has already been processed. Without this flag being set,
        specialists that rely on `getattr(req, "_applied", False)` would
        never see their dependencies as ready, and the queue would fail
        with "no Transmogrifier ready to apply".
        """
        # A minimal applicable scenario: --edb-repositories applies
        # Repositories against a cluster with postgres_flavour set (required
        # by Repositories._unified_repos when no edb_repositories is in vars).
        basic_bdr_cluster.vars["postgres_flavour"] = "postgresql"
        tlist = transmogrifiers_from_args(["--edb-repositories", "standard"])
        apply_queue(basic_bdr_cluster, tlist)
        # After applying, every transmogrifier in the queue must have
        # _applied set so downstream is_ready() checks can rely on it.
        for t in tlist:
            assert (
                getattr(t, "_applied", False) is True
            ), f"{type(t).__name__} was not marked as applied"


@pytest.fixture
def basic_bdr_cluster():
    return Cluster("basic", "BDR-Always-ON", "docker")


@pytest.fixture
def basic_pgd_cluster():
    return Cluster("basic", "PGD-Always-ON", "docker")


@pytest.fixture
def basic_m1_cluster():
    return Cluster("basic", "M1", "docker")


class TestReplace2qRepositories:
    """tests for Replace2qRepositories transmogrifier"""

    @pytest.mark.parametrize(
        "tpa_2q_repositories, edb_repositories, extra_repositories, postgres_flavour, expected",
        [
            (None, ["standard"], None, "epas", False),
            ([], None, None, "edbpge", False),
            (None, None, None, "epas", True),
            (None, None, ["myrepo"], "postgresql", False),
            (None, None, None, "invalid_flavour", False),
        ],
    )
    def test_replace2qrepositories_is_applicable(
        self,
        tpa_2q_repositories,
        edb_repositories,
        extra_repositories,
        postgres_flavour,
        expected,
    ):
        """test is_applicable function"""
        x = Replace2qRepositories()
        cls = Cluster("test", "BDR-Always-ON", "docker")
        if tpa_2q_repositories is not None:
            cls.vars["tpa_2q_repositories"] = tpa_2q_repositories
        if edb_repositories is not None:
            cls.vars["edb_repositories"] = edb_repositories
        if extra_repositories is not None:
            cls.vars["yum_repository_list"] = extra_repositories
        cls.vars["postgres_flavour"] = postgres_flavour

        assert x.is_applicable(cls) == expected

    def test_replace2qrepositories_check(self):
        """test check function"""
        x = Replace2qRepositories()
        cls = Cluster("test", "PGD-Always-ON", "docker")
        cls.vars["bdr_version"] = "5"

        assert len(x.check(cls).errors) == 1

    @pytest.mark.parametrize(
        "bdr_version, postgres_flavour, tpa_2q_repositories, expected",
        [
            (
                "3",
                "pgextended",
                None,
                ["bdr_3_7_postgres_extended", "standard", "postgres_extended"],
            ),
            (
                "3",
                "epas",
                None,
                ["bdr_3_7_postgres_advanced", "enterprise"],
            ),
            (
                "3",
                "postgresql",
                ["products/bdr/release"],
                ["bdr_3_7_postgres", "standard"],
            ),
            (
                None,
                "postgresql",
                ["products/dl/release"],
                ["standard"],
            ),
            (
                "4",
                "pgextended",
                ["products/bdr4/release"],
                ["postgres_distributed_4", "standard", "postgres_extended"],
            ),
            ("4", "epas", None, ["postgres_distributed_4", "enterprise"]),
            (None, "postgresql", None, None),
        ],
    )
    def test_replace2q_repositories_apply(
        self, bdr_version, postgres_flavour, tpa_2q_repositories, expected
    ):
        """test apply function"""
        x = Replace2qRepositories()
        cls = Cluster("test", "test", "docker")
        if bdr_version is not None:
            cls.vars["bdr_version"] = bdr_version
        cls.vars["postgres_flavour"] = postgres_flavour
        if tpa_2q_repositories is not None:
            cls.vars["tpa_2q_repositories"] = tpa_2q_repositories

        x.apply(cls)

        assert ("edb_repositories" not in cls.vars and expected is None) or (
            (cls.vars.get("edb_repositories") is None)
            or set(cls.vars.get("edb_repositories")) == set(expected)
        )


class TestArchitecture:
    """test suite for Architecture class"""

    def test_architecture_options(self):
        """Architecture owns both --architecture and --pgd-proxy-routing flags

        These must be defined centrally in the dispatcher to avoid conflicts
        between specialists that would otherwise each declare their own
        --architecture option.
        """
        assert "--architecture" in Architecture.options()
        assert "--pgd-proxy-routing" in Architecture.options()

    def test_architecture_options_choices_match_specialists(self):
        """--architecture choices are derived from the _specialists map

        Adding a new specialist to _specialists should automatically expose
        its target architecture as a valid --architecture choice, without
        needing to update the option definition separately.
        """
        choices = Architecture.options()["--architecture"]["choices"]
        assert set(choices) == set(Architecture._specialists.keys())

    def test_architecture_set_parsed_args_no_target(self):
        """No specialist is registered when --architecture is not passed

        If the user doesn't request an architecture change, set_parsed_args
        should not create or register any specialist. Architecture.required
        must remain empty so the transmogrifier is effectively inert.
        """
        x = Architecture()
        x.set_parsed_args(Namespace(target_architecture=None))
        assert x.required == []

    @pytest.mark.parametrize(
        "target, specialist_class",
        [
            ("PGD-Always-ON", BDR4PGD5),
            # BDR4PGDX is registered for "PGD-X" rather than PGD5PGDX: it
            # handles both the already-migrated PGD-Always-ON source (by
            # delegating to PGD5PGDX internally) and a direct
            # BDR-Always-ON source in one class, since the dispatcher can
            # only bind one specialist per target (see bdr4pgdx.py).
            ("PGD-X", BDR4PGDX),
        ],
    )
    def test_architecture_set_parsed_args_registers_specialist(
        self, target, specialist_class
    ):
        """The correct specialist is registered based on target architecture

        This is the core dispatch behaviour: set_parsed_args must instantiate
        the specialist class matching the --architecture target and register
        it via require() so the framework sees it in the dependency tree.
        """
        x = Architecture()
        x.set_parsed_args(
            Namespace(target_architecture=target, pgd_proxy_routing="local")
        )
        assert len(x.required) == 1
        assert isinstance(x.required[0], specialist_class)

    def test_architecture_set_parsed_args_propagates_to_specialist(self):
        """Specialist and its transitive dependencies receive parsed args

        When Architecture registers a specialist, it must also propagate the
        parsed args down the dependency chain so that the specialist and its
        own required transmogrifiers (e.g. Repositories) can access the same
        command-line values via self.args.
        """
        x = Architecture()
        args = Namespace(
            target_architecture="PGD-Always-ON",
            pgd_proxy_routing="local",
            edb_repositories=None,
        )
        x.set_parsed_args(args)
        specialist = x.required[0]
        assert specialist.args is args
        # The specialist's own required (Repositories) should also have args set.
        assert specialist.required[0].args is args

    def test_architecture_set_parsed_args_all_required_includes_transitive(self):
        """all_required() surfaces the specialist and its transitive deps

        The fix's primary goal: after dispatch, Architecture.all_required()
        must expose the full dependency tree (specialist + Repositories +
        anything deeper) so the framework's check/apply/describe queues and
        the deduplication logic in transmogrifiers_from_args() can see them.
        """
        x = Architecture()
        x.set_parsed_args(
            Namespace(target_architecture="PGD-Always-ON", pgd_proxy_routing="local")
        )
        required_classes = [type(t) for t in x.all_required()]
        assert BDR4PGD5 in required_classes
        assert Repositories in required_classes

    def test_architecture_is_applicable(self, basic_bdr_cluster):
        """is_applicable returns True only when --architecture is passed

        Architecture should be inert (is_applicable=False) when the user
        hasn't requested an architecture change, so the framework skips it
        during check/apply/describe.
        """
        x = Architecture()
        x._args = Namespace(target_architecture=None)
        assert x.is_applicable(basic_bdr_cluster) is False
        x._args = Namespace(target_architecture="PGD-Always-ON")
        assert x.is_applicable(basic_bdr_cluster) is True

    def test_architecture_check_returns_empty(self, basic_bdr_cluster):
        """Architecture.check() defers to the framework via required chain

        Architecture is a pure dispatcher — it has nothing to validate on
        its own. The framework's top-level check() processes the specialist
        (and its Repositories) through Architecture.required, so
        Architecture.check() itself must return an empty CheckResult to
        avoid either double-processing or adding spurious findings.
        """
        x = Architecture()
        x.set_parsed_args(
            Namespace(target_architecture="PGD-Always-ON", pgd_proxy_routing="local")
        )
        result = x.check(basic_bdr_cluster)
        assert len(result.errors) == 0
        assert len(result.warnings) == 0

    def test_architecture_apply_is_noop(self, basic_bdr_cluster):
        """Architecture.apply() is a no-op; specialist handled by framework queue

        The framework's apply queue expands all_required() and processes the
        specialist and Repositories directly. Architecture.apply() must not
        also apply them manually, or they would run twice. This verifies
        that Architecture.apply() makes no changes to the cluster.
        """
        x = Architecture()
        x.set_parsed_args(
            Namespace(target_architecture="PGD-Always-ON", pgd_proxy_routing="local")
        )
        before = dict(basic_bdr_cluster.vars)
        x.apply(basic_bdr_cluster)
        # No direct mutations from Architecture itself.
        assert dict(basic_bdr_cluster.vars) == before

    def test_architecture_description_empty(self, basic_bdr_cluster):
        """Architecture.description() returns title-less empty description

        The framework's describe() prepends descriptions from t.required to
        the parent's _items. If Architecture.description() returned the
        specialist's description directly, it would appear twice in the
        output. The empty, title-less description lets the specialist's
        output surface at the correct nesting level via t.required.
        """
        x = Architecture()
        x.set_parsed_args(
            Namespace(target_architecture="PGD-Always-ON", pgd_proxy_routing="local")
        )
        desc = x.description(basic_bdr_cluster)
        assert desc._items == []
        assert desc._title is None


class TestBDR4PGD5:
    """test suite for BDR4PGD5 class"""

    @pytest.mark.parametrize(
        "input, error, expected",
        [
            ({"target_architecture": "PGD-Always-ON"}, None, True),
            ({"target_architecture": "other"}, None, False),
            ({}, AttributeError, False),
        ],
    )
    def test_bdr4pgd5_is_applicable(self, input, error, expected):
        """test is_applicable function"""
        x = BDR4PGD5()
        x._args = Namespace(**input)
        if error:
            with pytest.raises(error):
                assert x.is_applicable("cluster") == expected
        else:
            assert x.is_applicable("cluster") == expected

    def test_bdr4pgd5_check(
        self, basic_bdr_cluster, basic_pgd_cluster, basic_m1_cluster
    ):
        """test check function"""
        x = BDR4PGD5()
        x._args = Namespace(pgd_proxy_routing="local")
        assert len(x.check(basic_bdr_cluster).errors) == 0
        assert len(x.check(basic_bdr_cluster).warnings) == 0

        assert len(x.check(basic_m1_cluster).errors) == 1
        assert len(x.check(basic_m1_cluster).warnings) == 0

        assert len(x.check(basic_pgd_cluster).errors) == 1
        assert len(x.check(basic_bdr_cluster).warnings) == 0

        # add instances 'a' and 'b' with role 'bdr' in 'known' location
        basic_bdr_cluster.add_location("known")
        basic_bdr_cluster.add_instance("a", location_name="known")
        basic_bdr_cluster.instances.with_name("a").add_role("bdr")
        basic_bdr_cluster.add_instance("b", location_name="known")
        basic_bdr_cluster.instances.with_name("b").add_role("bdr")

        assert len(x.check(basic_bdr_cluster).errors) == 0
        assert len(x.check(basic_bdr_cluster).warnings) == 2

        # add instances 'c' and 'd' with role 'bdr' in 'reknown' location
        basic_bdr_cluster.add_location("reknown")
        basic_bdr_cluster.add_instance("c", location_name="reknown")
        basic_bdr_cluster.instances.with_name("c").add_role("bdr")
        basic_bdr_cluster.add_instance("d", location_name="reknown")
        basic_bdr_cluster.instances.with_name("d").add_role("bdr")

        assert len(x.check(basic_bdr_cluster).errors) == 1
        assert len(x.check(basic_bdr_cluster).warnings) == 4

    @pytest.mark.parametrize(
        "pgd_proxy_routing, error",
        [
            ("local", None),
            ("global", None),
            (None, "--pgd-proxy-routing must be 'global' or 'local', got 'None'"),
            (
                "invalid",
                "--pgd-proxy-routing must be 'global' or 'local', got 'invalid'",
            ),
        ],
    )
    def test_bdr4pgd5_check_pgd_proxy_routing(
        self, pgd_proxy_routing, error, basic_bdr_cluster
    ):
        """check() rejects a missing or invalid --pgd-proxy-routing value"""
        x = BDR4PGD5()
        x._args = Namespace(pgd_proxy_routing=pgd_proxy_routing)
        errors = x.check(basic_bdr_cluster).errors
        if error:
            assert error in errors
        else:
            assert not [e for e in errors if "pgd-proxy-routing" in e]

    @pytest.mark.parametrize(
        "args, vars, error",
        [
            (
                {"target_architecture": "PGD-Always-ON", "pgd_proxy_routing": "local"},
                {"bdr_node_group": "basic", "bdr_version": "4"},
                None,
            ),
            (
                {"target_architecture": "PGD-Always-ON", "pgd_proxy_routing": "global"},
                {"bdr_node_group": "basic", "bdr_version": "4"},
                None,
            ),
            (
                {"target_architecture": "PGD-Always-ON", "pgd_proxy_routing": "global"},
                {
                    "bdr_node_group": "basic",
                    "bdr_version": "4",
                    "bdr_node_groups": "not_allowed",
                },
                "Can't reconfigure BDR4 clusters with bdr_node_groups defined",
            ),
            (
                {"target_architecture": "PGD-Always-ON", "pgd_proxy_routing": "global"},
                {
                    "bdr_node_group": "basic",
                    "bdr_version": "5",
                    "bdr_node_groups": "not_allowed",
                },
                "Don't know how to convert bdr_version from 5 to 5",
            ),
        ],
    )
    def test_bdr4pgd5_apply(self, args, vars, error, basic_bdr_cluster):
        """test apply function"""
        x = BDR4PGD5()
        x._args = Namespace(**args)

        basic_bdr_cluster.vars.update(vars)
        if error:
            with pytest.raises(ConfigureError) as e:
                x.apply(basic_bdr_cluster)
            assert e.value.args[0] == error
        else:
            x.apply(basic_bdr_cluster)

    def test_bdr4pgd5_apply_defaults_upgrade_components(self, basic_bdr_cluster):
        """apply() defaults upgrade_components to the migration triple.

        A BDR 4 -> PGD 5 reconfigure defaults upgrade_components to
        'postgres, pgd-proxy, pgdcli' so the subsequent 'tpaexec upgrade'
        runs the harp->pgd-proxy migration and moves pgdcli onto the PGD 5
        line, rather than refusing to start or leaving the v1 CLI in place.
        """
        x = BDR4PGD5()
        x._args = Namespace(
            target_architecture="PGD-Always-ON", pgd_proxy_routing="local"
        )
        basic_bdr_cluster.vars.update({"bdr_node_group": "basic", "bdr_version": "4"})
        x.apply(basic_bdr_cluster)
        assert (
            basic_bdr_cluster.vars["upgrade_components"]
            == "postgres, pgd-proxy, pgdcli"
        )

    def test_bdr4pgd5_apply_preserves_explicit_upgrade_components(
        self, basic_bdr_cluster
    ):
        """An operator's explicit upgrade_components is not overridden."""
        x = BDR4PGD5()
        x._args = Namespace(
            target_architecture="PGD-Always-ON", pgd_proxy_routing="local"
        )
        basic_bdr_cluster.vars.update(
            {
                "bdr_node_group": "basic",
                "bdr_version": "4",
                "upgrade_components": "postgres",
            }
        )
        x.apply(basic_bdr_cluster)
        assert basic_bdr_cluster.vars["upgrade_components"] == "postgres"

    def test_bdr4pgd5_description(self, basic_bdr_cluster):
        """test description function"""
        x = BDR4PGD5()
        camo_msg = "Define a commit scope to enable CAMO"
        assert camo_msg not in x.description(basic_bdr_cluster)._items
        assert (
            "Default upgrade_components to postgres, pgd-proxy, pgdcli"
            in x.description(basic_bdr_cluster)._items
        )

        basic_bdr_cluster.add_location("known")
        basic_bdr_cluster.add_instance(
            "a", location_name="known", host_vars={"bdr_node_camo_partner": "random"}
        )
        assert camo_msg in x.description(basic_bdr_cluster)._items

    def test_bdr4pgd5_is_ready_waits_for_repositories(self, basic_bdr_cluster):
        """is_ready returns False until its Repositories dep has been applied

        Because all_required() places a parent before its children, the
        framework's apply queue would otherwise run BDR4PGD5 before its own
        Repositories dependency. is_ready() must return False when the
        required Repositories hasn't been applied yet so the queue defers
        this transmogrifier until Repositories runs.
        """
        x = BDR4PGD5()
        # Fresh instance: Repositories exists in self.required but has no
        # _applied attribute yet, so is_ready must be False.
        assert x.is_ready(basic_bdr_cluster) is False

    def test_bdr4pgd5_is_ready_after_repositories_applied(self, basic_bdr_cluster):
        """is_ready returns True once every gating requirement is applied.

        The framework sets `_applied = True` on each transmogrifier after
        calling its apply(). Once that flag is present on the specialist's
        gating dependencies, is_ready must return True so the queue can
        finally apply BDR4PGD5.
        """
        x = BDR4PGD5()
        # Simulate the framework marking the requirement as applied.
        for req in x.required:
            req._applied = True
        assert x.is_ready(basic_bdr_cluster) is True

    def test_bdr4pgd5_is_ready_excludes_bdr_package_version(self, basic_bdr_cluster):
        """is_ready ignores BdrPackageVersion in its requires gate.

        BdrPackageVersion runs *after* BDR4PGD5 (it waits on cluster.
        architecture becoming PGD-Always-ON, which BDR4PGD5 does in its
        apply()). It's listed in our requires for inclusion in the run,
        not for ordering. If we waited for it to be _applied, the two
        transmogrifiers would deadlock waiting for each other.
        """
        x = BDR4PGD5()
        # Mark only Repositories applied; leave BdrPackageVersion unapplied.
        for req in x.required:
            if not isinstance(req, BdrPackageVersion):
                req._applied = True
        assert x.is_ready(basic_bdr_cluster) is True

    def test_bdr4pgd5_apply_camo_with_coexisting_readonly_node(self, basic_bdr_cluster):
        """A bdr+readonly node sharing a CAMO pair's subgroup must not be
        miscounted as a third 'data' node (TPA-1663).

        with_bdr_node_kind() had no case for 'readonly', so a readonly
        instance fell through to the 'data' branch. The CAMO-to-commit-scope
        conversion below then saw 3 'data' nodes (the 2 CAMO primaries plus
        the readonly node) in the subgroup and raised ConfigureError, even
        though the CAMO pair itself is perfectly valid.
        """
        basic_bdr_cluster.add_location("known")
        basic_bdr_cluster.add_instance("a", location_name="known")
        basic_bdr_cluster.instances.with_name("a").add_role("bdr")
        basic_bdr_cluster.add_instance("b", location_name="known")
        basic_bdr_cluster.instances.with_name("b").add_role("bdr")
        basic_bdr_cluster.add_instance("ro", location_name="known")
        basic_bdr_cluster.instances.with_name("ro").add_role("bdr")
        basic_bdr_cluster.instances.with_name("ro").add_role("readonly")

        a = basic_bdr_cluster.instances.with_name("a")[0]
        b = basic_bdr_cluster.instances.with_name("b")[0]
        a.set_hostvar("bdr_node_camo_partner", "b")
        b.set_hostvar("bdr_node_camo_partner", "a")

        basic_bdr_cluster.vars.update({"bdr_node_group": "basic", "bdr_version": "4"})

        x = BDR4PGD5()
        x._args = Namespace(
            target_architecture="PGD-Always-ON", pgd_proxy_routing="global"
        )
        x.apply(basic_bdr_cluster)

        scopes = basic_bdr_cluster.vars["bdr_commit_scopes"]
        assert len(scopes) == 1
        assert scopes[0]["name"] == "camo"

    def test_bdr4pgd5_apply_merges_preexisting_bdr_node_options(
        self, basic_bdr_cluster
    ):
        """route_priority is merged into an existing bdr_node_options dict,
        not replacing it outright (TPA-1664).

        Before the fix, BDR4PGD5 assigned a brand new
        {"route_priority": 100} dict to instance.host_vars["bdr_node_options"],
        silently dropping any other key the operator had already set there
        by hand (e.g. a custom weight) before reconfigure.
        """
        basic_bdr_cluster.add_location("known")
        basic_bdr_cluster.add_instance("a", location_name="known")
        basic_bdr_cluster.instances.with_name("a").add_role("bdr")
        a = basic_bdr_cluster.instances.with_name("a")[0]
        a.set_hostvar(
            "bdr_node_options", {"some_custom_key": "keep me", "route_priority": 50}
        )

        basic_bdr_cluster.vars.update({"bdr_node_group": "basic", "bdr_version": "4"})

        x = BDR4PGD5()
        x._args = Namespace(
            target_architecture="PGD-Always-ON", pgd_proxy_routing="global"
        )
        x.apply(basic_bdr_cluster)

        assert a.host_vars["bdr_node_options"] == {
            "some_custom_key": "keep me",
            "route_priority": 100,
        }

    def test_bdr4pgd5_apply_merges_cluster_level_bdr_node_options(
        self, basic_bdr_cluster
    ):
        """route_priority is merged into a bdr_node_options dict inherited
        from cluster_vars, not just one set directly on the instance
        (TPA-1664 follow-up).
        """
        basic_bdr_cluster.add_location("known")
        basic_bdr_cluster.add_instance("a", location_name="known")
        basic_bdr_cluster.instances.with_name("a").add_role("bdr")
        a = basic_bdr_cluster.instances.with_name("a")[0]
        basic_bdr_cluster.set_var("bdr_node_options", {"weight": 50})

        basic_bdr_cluster.vars.update({"bdr_node_group": "basic", "bdr_version": "4"})

        x = BDR4PGD5()
        x._args = Namespace(
            target_architecture="PGD-Always-ON", pgd_proxy_routing="global"
        )
        x.apply(basic_bdr_cluster)

        assert a.host_vars["bdr_node_options"] == {
            "weight": 50,
            "route_priority": 100,
        }

    def test_bdr4pgd5_apply_rejects_non_dict_bdr_node_options(self, basic_bdr_cluster):
        """A non-mapping bdr_node_options raises a clear ConfigureError
        instead of crashing with a raw TypeError (TPA-1664 follow-up).
        """
        basic_bdr_cluster.add_location("known")
        basic_bdr_cluster.add_instance("a", location_name="known")
        basic_bdr_cluster.instances.with_name("a").add_role("bdr")
        a = basic_bdr_cluster.instances.with_name("a")[0]
        a.set_hostvar("bdr_node_options", "not-a-dict")

        basic_bdr_cluster.vars.update({"bdr_node_group": "basic", "bdr_version": "4"})

        x = BDR4PGD5()
        x._args = Namespace(
            target_architecture="PGD-Always-ON", pgd_proxy_routing="global"
        )
        with pytest.raises(ConfigureError, match="must be a mapping"):
            x.apply(basic_bdr_cluster)


class TestPGD5PGDX:
    """test suite for PGD5PGDX class"""

    @pytest.mark.parametrize(
        "input, expected",
        [
            ({"target_architecture": "PGD-X"}, True),
            ({"target_architecture": "PGD-Always-ON"}, False),
            ({"target_architecture": "other"}, False),
        ],
    )
    def test_pgd5pgdx_is_applicable(self, input, expected):
        """is_applicable returns True only when target_architecture is PGD-X

        PGD5PGDX handles the PGD-Always-ON → PGD-X migration. It must
        activate only for --architecture PGD-X so it doesn't interfere
        with other upgrade paths dispatched by Architecture.
        """
        x = PGD5PGDX()
        x._args = Namespace(**input)
        assert x.is_applicable("cluster") == expected

    def test_pgd5pgdx_is_ready_waits_for_repositories(self, basic_pgd_cluster):
        """is_ready returns False until its Repositories dep has been applied

        Same ordering constraint as BDR4PGD5: the framework's all_required()
        places the specialist before its Repositories, so is_ready() must
        defer PGD5PGDX until Repositories has run first.
        """
        x = PGD5PGDX()
        assert x.is_ready(basic_pgd_cluster) is False

    def test_pgd5pgdx_is_ready_after_repositories_applied(self, basic_pgd_cluster):
        """is_ready returns True once every gating requirement is applied.

        Once the framework marks the required Repositories with
        `_applied = True`, PGD5PGDX must signal ready so the queue can
        apply it.
        """
        x = PGD5PGDX()
        for req in x.required:
            req._applied = True
        assert x.is_ready(basic_pgd_cluster) is True


class TestBDR4PGDX:
    """test suite for BDR4PGDX class

    BDR4PGDX is the sole specialist registered for --architecture PGD-X.
    It supports two source shapes: an already-migrated PGD-Always-ON
    cluster (delegated to PGD5PGDX, unchanged) and a direct
    BDR-Always-ON / bdr_version 4 source (converted in one pass). See
    bdr4pgdx.py for why dispatch can't simply pick between two classes.
    """

    @pytest.mark.parametrize(
        "input, expected",
        [
            ({"target_architecture": "PGD-X"}, True),
            ({"target_architecture": "PGD-Always-ON"}, False),
            ({"target_architecture": "other"}, False),
        ],
    )
    def test_is_applicable(self, input, expected):
        x = BDR4PGDX()
        x._args = Namespace(**input)
        assert x.is_applicable("cluster") == expected

    def test_is_ready_waits_for_repositories(self, basic_bdr_cluster):
        x = BDR4PGDX()
        assert x.is_ready(basic_bdr_cluster) is False

    def test_is_ready_after_repositories_applied(self, basic_bdr_cluster):
        x = BDR4PGDX()
        for req in x.required:
            req._applied = True
        assert x.is_ready(basic_bdr_cluster) is True

    def test_is_ready_excludes_bdr_package_version(self, basic_bdr_cluster):
        """Mirrors BDR4PGD5: BdrPackageVersion waits on us (via
        cluster.architecture becoming PGD-X), so it must not gate our own
        readiness or the two would deadlock."""
        x = BDR4PGDX()
        for req in x.required:
            if not isinstance(req, BdrPackageVersion):
                req._applied = True
        assert x.is_ready(basic_bdr_cluster) is True

    def test_check_delegates_for_non_bdr_source(
        self, basic_pgd_cluster, basic_m1_cluster
    ):
        """A non-BDR-Always-ON source is exactly PGD5PGDX's own territory
        (already migrated, already PGD-X, or unsupported) -- check()
        must produce the same result PGD5PGDX itself would, not a
        second, divergent opinion."""
        x = BDR4PGDX()
        x._args = Namespace(pgd_proxy_routing="global")

        delegate = PGD5PGDX()
        delegate._args = x._args

        for cluster in (basic_pgd_cluster, basic_m1_cluster):
            assert x.check(cluster).errors == delegate.check(cluster).errors

    def test_check_direct_path_requires_bdr_version_4(self, basic_bdr_cluster):
        x = BDR4PGDX()
        x._args = Namespace(pgd_proxy_routing="global")
        basic_bdr_cluster.vars["bdr_version"] = "3"
        errors = x.check(basic_bdr_cluster).errors
        assert any("bdr_version 3" in e for e in errors)

    @pytest.mark.parametrize(
        "pgd_proxy_routing, error",
        [
            ("local", None),
            ("global", None),
            (None, "--pgd-proxy-routing must be 'global' or 'local', got 'None'"),
            (
                "invalid",
                "--pgd-proxy-routing must be 'global' or 'local', got 'invalid'",
            ),
        ],
    )
    def test_check_direct_path_pgd_proxy_routing(
        self, pgd_proxy_routing, error, basic_bdr_cluster
    ):
        x = BDR4PGDX()
        x._args = Namespace(pgd_proxy_routing=pgd_proxy_routing)
        basic_bdr_cluster.vars["bdr_version"] = "4"
        errors = x.check(basic_bdr_cluster).errors
        if error:
            assert error in errors
        else:
            assert not [e for e in errors if "pgd-proxy-routing" in e]

    def test_check_direct_path_topology_warnings(self, basic_bdr_cluster):
        """Same topology warnings/errors as BDR4PGD5's check() -- the
        resulting node-group shape is identical either way."""
        x = BDR4PGDX()
        x._args = Namespace(pgd_proxy_routing="local")
        basic_bdr_cluster.vars["bdr_version"] = "4"

        basic_bdr_cluster.add_location("known")
        basic_bdr_cluster.add_instance("a", location_name="known")
        basic_bdr_cluster.instances.with_name("a").add_role("bdr")
        basic_bdr_cluster.add_instance("b", location_name="known")
        basic_bdr_cluster.instances.with_name("b").add_role("bdr")

        result = x.check(basic_bdr_cluster)
        assert len(result.errors) == 0
        assert len(result.warnings) == 2

    def test_apply_direct_path(self, basic_bdr_cluster):
        """Converts a BDR-Always-ON / bdr_version 4 cluster straight to
        PGD-X: modern 'enable_routing' key (not the legacy
        'enable_proxy_routing'), Connection Manager enabled, no pgd-proxy
        role added (harp-proxy is left alone for
        upgrade_major_4to6.yml's own retirement step), and
        upgrade_components defaults to postgres+pgdcli only."""
        x = BDR4PGDX()
        x._args = Namespace(
            target_architecture="PGD-X",
            pgd_proxy_routing="global",
        )

        basic_bdr_cluster.add_location("known")
        basic_bdr_cluster.add_instance("hp", location_name="known")
        basic_bdr_cluster.instances.with_name("hp").add_role("harp-proxy")
        basic_bdr_cluster.add_instance("a", location_name="known")
        basic_bdr_cluster.instances.with_name("a").add_role("bdr")
        basic_bdr_cluster.add_instance("b", location_name="known")
        basic_bdr_cluster.instances.with_name("b").add_role("bdr")

        basic_bdr_cluster.vars.update(
            {
                "bdr_node_group": "basic",
                "bdr_version": "4",
                "postgres_flavour": "postgresql",
            }
        )

        x.apply(basic_bdr_cluster)

        top_group = next(
            g for g in basic_bdr_cluster.vars["bdr_node_groups"] if g["name"] == "basic"
        )
        assert top_group["options"]["enable_routing"] is True
        assert "enable_proxy_routing" not in top_group["options"]

        assert (
            basic_bdr_cluster.vars["postgres_conf_settings"][
                "bdr.enable_builtin_connection_manager"
            ]
            == "true"
        )
        assert "pgd-proxy" not in basic_bdr_cluster.instances.with_name("hp")[0].roles
        assert basic_bdr_cluster.vars["upgrade_components"] == "postgres, pgdcli"
        assert basic_bdr_cluster.vars["bdr_version"] == "6"
        assert basic_bdr_cluster.vars["pgd_flavour"] == "expanded"
        assert basic_bdr_cluster.vars["failover_manager"] == "pgd"
        assert basic_bdr_cluster.architecture == "PGD-X"

    def test_apply_direct_path_rejects_non_bdr4(self, basic_bdr_cluster):
        x = BDR4PGDX()
        x._args = Namespace(target_architecture="PGD-X", pgd_proxy_routing="global")
        basic_bdr_cluster.vars["bdr_version"] = "3"
        with pytest.raises(ConfigureError):
            x.apply(basic_bdr_cluster)

    def test_apply_delegates_for_non_bdr_source(self, basic_pgd_cluster):
        """For an already-migrated source, apply() must produce exactly
        what PGD5PGDX.apply() would -- verified here via its
        prerequisite guard, which fires identically either way."""
        x = BDR4PGDX()
        x._args = Namespace(target_architecture="PGD-X")
        basic_pgd_cluster.vars["bdr_version"] = "5"

        with pytest.raises(ConfigureError, match="postgres_conf_settings"):
            x.apply(basic_pgd_cluster)

    def test_description_direct_path(self, basic_bdr_cluster):
        x = BDR4PGDX()
        x._args = Namespace(target_architecture="PGD-X", pgd_proxy_routing="global")
        basic_bdr_cluster.vars["bdr_version"] = "4"
        desc = x.description(basic_bdr_cluster)
        assert desc._title == "Convert BDR-Always-ON directly to PGD-X"
        assert any("Connection Manager" in item for item in desc._items)

    def test_description_direct_path_rejects_non_bdr4(self, basic_bdr_cluster):
        """--describe never calls check(), so description() must validate
        bdr_version itself -- otherwise a bad value would silently print a
        plausible-looking description instead of failing fast."""
        x = BDR4PGDX()
        x._args = Namespace(target_architecture="PGD-X", pgd_proxy_routing="global")
        basic_bdr_cluster.vars["bdr_version"] = "3"
        with pytest.raises(ConfigureError, match="bdr_version 3"):
            x.description(basic_bdr_cluster)

    @pytest.mark.parametrize(
        "pgd_proxy_routing",
        [None, "invalid"],
    )
    def test_description_direct_path_rejects_bad_pgd_proxy_routing(
        self, pgd_proxy_routing, basic_bdr_cluster
    ):
        """Same rationale as test_description_direct_path_rejects_non_bdr4,
        for the other precondition check() enforces."""
        x = BDR4PGDX()
        x._args = Namespace(
            target_architecture="PGD-X", pgd_proxy_routing=pgd_proxy_routing
        )
        basic_bdr_cluster.vars["bdr_version"] = "4"
        with pytest.raises(ConfigureError, match="--pgd-proxy-routing"):
            x.description(basic_bdr_cluster)

    def test_description_delegates_for_non_bdr_source(self, basic_pgd_cluster):
        x = BDR4PGDX()
        x._args = Namespace(target_architecture="PGD-X")

        delegate = PGD5PGDX()
        delegate._args = x._args

        assert str(x.description(basic_pgd_cluster)) == str(
            delegate.description(basic_pgd_cluster)
        )


# The four topology shapes actually exercised for BDR-Always-ON clusters
# today (architectures/BDR-Always-ON/templates/layouts/*.yml.j2, and see
# "tpa_layout" in .github/config/upgrade_matrix.yml, which runs every one
# of these across every postgres_flavour and both proxy-routing modes).
# Reproduced here as (location -> list of role-lists) so BDR4PGDX can be
# exercised against the same real-world shapes, not just a synthetic
# single-location/two-instance cluster.
_BDR_ALWAYS_ON_LAYOUTS = {
    # Single location: 3 plain bdr data nodes + 2 harp-proxy in location
    # 0, a barman-only location with no bdr instances at all (must be
    # skipped by build_location_node_groups, not crash on it).
    "silver": {
        "known": [["bdr"], ["bdr"], ["bdr"], ["harp-proxy"], ["harp-proxy"]],
        "backup": [["barman"]],
    },
    # Single bdr location, but one of the 3 bdr nodes is also a witness
    # (co-located with data, NOT a witness-only location).
    "bronze": {
        "known": [["bdr"], ["bdr"], ["bdr", "witness"], ["harp-proxy"], ["harp-proxy"]],
        "backup": [["barman"]],
    },
    # Three locations: two normal (2 bdr + barman + 2 harp-proxy each),
    # plus a genuine witness-only location (single bdr+witness instance,
    # no barman/proxy at all).
    "gold": {
        "known": [["bdr"], ["bdr"], ["barman"], ["harp-proxy"], ["harp-proxy"]],
        "reknown": [["bdr"], ["bdr"], ["barman"], ["harp-proxy"], ["harp-proxy"]],
        "farknown": [["bdr", "witness"]],
    },
    # Same shape as gold, but each normal location also has a bdr+readonly
    # node alongside its two primaries.
    "platinum": {
        "known": [
            ["bdr"],
            ["bdr"],
            ["bdr", "readonly"],
            ["barman"],
            ["harp-proxy"],
            ["harp-proxy"],
        ],
        "reknown": [
            ["bdr"],
            ["bdr"],
            ["bdr", "readonly"],
            ["barman"],
            ["harp-proxy"],
            ["harp-proxy"],
        ],
        "farknown": [["bdr", "witness"]],
    },
}


def _build_layout(cluster, layout_name):
    """Populate the given (empty) Cluster with one of the real-world
    BDR-Always-ON topology shapes named in _BDR_ALWAYS_ON_LAYOUTS."""
    n = 0
    for location_name, node_role_lists in _BDR_ALWAYS_ON_LAYOUTS[layout_name].items():
        cluster.add_location(location_name)
        for roles in node_role_lists:
            n += 1
            name = f"n{n}"
            cluster.add_instance(name, location_name=location_name)
            for role in roles:
                cluster.instances.with_name(name).add_role(role)
    return cluster


class TestBDR4PGDXRealWorldLayouts:
    """Exercises BDR4PGDX's direct-conversion path against every
    topology shape the repo's own BDR-Always-ON layout templates and CI
    upgrade matrix already produce (bronze/silver/gold/platinum), plus
    the CAMO and pre-existing-hostvar-override corner cases those
    layouts can combine with in practice (--enable-camo,
    bdr_child_group / bdr_node_options already set by hand).
    """

    @pytest.mark.parametrize("layout_name", sorted(_BDR_ALWAYS_ON_LAYOUTS))
    @pytest.mark.parametrize("pgd_proxy_routing", ["global", "local"])
    def test_check_clean_for_every_layout_and_routing_mode(
        self, layout_name, pgd_proxy_routing
    ):
        cluster = _build_layout(
            Cluster("basic", "BDR-Always-ON", "docker"), layout_name
        )
        cluster.vars["bdr_version"] = "4"
        x = BDR4PGDX()
        x._args = Namespace(pgd_proxy_routing=pgd_proxy_routing)
        assert x.check(cluster).errors == []

    def test_apply_silver_single_location_global_routing(self):
        """Single-location cluster, global routing: routing lands on the
        top-level group; the one subgroup is explicitly routing=False.
        The barman-only 'backup' location (no bdr instances) gets no
        subgroup at all."""
        cluster = _build_layout(Cluster("basic", "BDR-Always-ON", "docker"), "silver")
        cluster.vars.update({"bdr_node_group": "basic", "bdr_version": "4"})
        x = BDR4PGDX()
        x._args = Namespace(target_architecture="PGD-X", pgd_proxy_routing="global")
        x.apply(cluster)

        groups = {g["name"]: g for g in cluster.vars["bdr_node_groups"]}
        assert groups["basic"]["options"]["enable_routing"] is True
        assert len(groups) == 2  # top group + the one "known" subgroup
        [sub] = [g for g in groups.values() if "parent_group_name" in g]
        assert sub["options"]["enable_routing"] is False

    def test_apply_silver_single_location_local_routing(self):
        """Single-location cluster, local routing: the top-level group's
        state is made explicit (enable_raft=True, enable_routing=False,
        via _finalize_routing_state -- mirroring what PgdproxyCM's
        equivalent pass produces for the two-hop path), and the one
        subgroup carries enable_routing=True instead -- functionally
        there's only one possible write leader either way, but the two
        routing modes still produce a different config.yml shape.
        Whether PGD's Connection Manager treats these as equivalent for
        a single-location cluster is a runtime question this test
        can't answer -- flagged back rather than assumed."""
        cluster = _build_layout(Cluster("basic", "BDR-Always-ON", "docker"), "silver")
        cluster.vars.update({"bdr_node_group": "basic", "bdr_version": "4"})
        x = BDR4PGDX()
        x._args = Namespace(target_architecture="PGD-X", pgd_proxy_routing="local")
        x.apply(cluster)

        groups = {g["name"]: g for g in cluster.vars["bdr_node_groups"]}
        assert groups["basic"]["options"]["enable_raft"] is True
        assert groups["basic"]["options"]["enable_routing"] is False
        [sub] = [g for g in groups.values() if "parent_group_name" in g]
        assert sub["options"]["enable_routing"] is True
        assert sub["options"]["enable_raft"] is True

    def test_apply_bronze_coexisting_witness_not_witness_only(self):
        """bronze's witness node shares its location with plain data
        nodes (not a dedicated witness-only location), so the subgroup
        must NOT get the witness-only enable_raft=False/routing=False
        treatment, and the witness node itself must not get
        bdr_node_options (route_priority)."""
        cluster = _build_layout(Cluster("basic", "BDR-Always-ON", "docker"), "bronze")
        cluster.vars.update({"bdr_node_group": "basic", "bdr_version": "4"})
        x = BDR4PGDX()
        x._args = Namespace(target_architecture="PGD-X", pgd_proxy_routing="global")
        x.apply(cluster)

        [sub] = [g for g in cluster.vars["bdr_node_groups"] if "parent_group_name" in g]
        assert sub["options"]["enable_routing"] is False
        # Not witness-only, so enable_raft is explicitly True (via
        # _finalize_routing_state), not the witness-only False.
        assert sub["options"]["enable_raft"] is True

        witness = cluster.instances.with_role("witness")[0]
        assert "bdr_node_options" not in witness.host_vars
        assert witness.host_vars["bdr_child_group"] == sub["name"]

    def test_apply_gold_three_locations_with_witness_only(self):
        """gold has 3 locations, one of them witness-only: that
        subgroup must get routing disabled and raft enabled (never both
        off, which PGD 5.9+ rejects) regardless of the requested routing
        mode, while the two normal locations follow the requested mode."""
        cluster = _build_layout(Cluster("basic", "BDR-Always-ON", "docker"), "gold")
        cluster.vars.update({"bdr_node_group": "basic", "bdr_version": "4"})
        x = BDR4PGDX()
        x._args = Namespace(target_architecture="PGD-X", pgd_proxy_routing="local")
        x.apply(cluster)

        subgroups = {
            g["options"]["location"]: g
            for g in cluster.vars["bdr_node_groups"]
            if "parent_group_name" in g
        }
        assert len(subgroups) == 3
        witness_only_sub = subgroups["farknown"]
        assert witness_only_sub["options"]["enable_raft"] is True
        assert witness_only_sub["options"]["enable_routing"] is False

        for loc_name in ("known", "reknown"):
            assert subgroups[loc_name]["options"]["enable_routing"] is True
            assert subgroups[loc_name]["options"]["enable_raft"] is True

    def test_apply_platinum_readonly_nodes_get_no_route_priority(self):
        """platinum's bdr+readonly nodes get a bdr_child_group (they're
        still part of the subgroup) but must not get bdr_node_options
        (route_priority), same as witness nodes."""
        cluster = _build_layout(Cluster("basic", "BDR-Always-ON", "docker"), "platinum")
        cluster.vars.update({"bdr_node_group": "basic", "bdr_version": "4"})
        x = BDR4PGDX()
        x._args = Namespace(target_architecture="PGD-X", pgd_proxy_routing="global")
        x.apply(cluster)

        for readonly in cluster.instances.with_role("readonly"):
            assert "bdr_node_options" not in readonly.host_vars
            assert "bdr_child_group" in readonly.host_vars

        # The two primaries per non-witness-only location still get it.
        primaries = cluster.instances.with_role("bdr").without_roles(
            ["witness", "readonly", "subscriber-only"]
        )
        for primary in primaries:
            assert primary.host_vars["bdr_node_options"]["route_priority"] == 100

    def test_apply_no_camo_pairs_is_clean_noop(self):
        """None of the four layouts use CAMO by default; confirm
        convert_camo_pairs_to_commit_scopes() leaves the cluster
        untouched (no bdr_commit_scopes key added) in that case."""
        cluster = _build_layout(Cluster("basic", "BDR-Always-ON", "docker"), "gold")
        cluster.vars.update({"bdr_node_group": "basic", "bdr_version": "4"})
        x = BDR4PGDX()
        x._args = Namespace(target_architecture="PGD-X", pgd_proxy_routing="global")
        x.apply(cluster)
        assert "bdr_commit_scopes" not in cluster.vars

    def test_apply_camo_pair_two_data_nodes_no_witness(self):
        """A CAMO pair between the two plain primaries in a location
        with no witness (gold's 'known' location) converts cleanly to a
        commit scope, and both partners still get the normal
        route_priority treatment -- CAMO doesn't interact with which
        nodes get routing priority, every non-witness/readonly/
        subscriber-only data node in the subgroup gets it regardless."""
        cluster = _build_layout(Cluster("basic", "BDR-Always-ON", "docker"), "gold")
        cluster.vars.update({"bdr_node_group": "basic", "bdr_version": "4"})

        primaries = cluster.instances.in_location("known").with_role("bdr")
        a, b = primaries[0], primaries[1]
        a.set_hostvar("bdr_node_camo_partner", b.name)
        b.set_hostvar("bdr_node_camo_partner", a.name)

        x = BDR4PGDX()
        x._args = Namespace(target_architecture="PGD-X", pgd_proxy_routing="global")
        x.apply(cluster)

        scopes = cluster.vars["bdr_commit_scopes"]
        assert len(scopes) == 1
        assert scopes[0]["name"] == "camo"
        assert scopes[0]["origin"] == a.host_vars["bdr_child_group"]
        assert a.host_vars["bdr_node_options"]["route_priority"] == 100
        assert b.host_vars["bdr_node_options"]["route_priority"] == 100

    def test_apply_camo_pair_with_coexisting_witness_in_same_subgroup(self):
        """A CAMO pair plus a witness sharing the same subgroup (2 data
        + 1 witness, the documented CAMO-with-witness shape) converts
        cleanly -- distinct from bronze/gold's witness nodes, which
        don't share a subgroup with any CAMO pair."""
        cluster = Cluster("basic", "BDR-Always-ON", "docker")
        cluster.add_location("known")
        cluster.add_instance("a", location_name="known")
        cluster.instances.with_name("a").add_role("bdr")
        cluster.add_instance("b", location_name="known")
        cluster.instances.with_name("b").add_role("bdr")
        cluster.add_instance("w", location_name="known")
        cluster.instances.with_name("w").add_role("bdr")
        cluster.instances.with_name("w").add_role("witness")
        cluster.vars.update({"bdr_node_group": "basic", "bdr_version": "4"})

        a = cluster.instances.with_name("a")[0]
        b = cluster.instances.with_name("b")[0]
        a.set_hostvar("bdr_node_camo_partner", "b")
        b.set_hostvar("bdr_node_camo_partner", "a")

        x = BDR4PGDX()
        x._args = Namespace(target_architecture="PGD-X", pgd_proxy_routing="global")
        x.apply(cluster)

        assert len(cluster.vars["bdr_commit_scopes"]) == 1

    def test_apply_camo_pair_with_coexisting_readonly_node(self):
        """platinum-shaped locations have a bdr+readonly node sharing
        the same subgroup as the two CAMO-eligible primaries.
        with_bdr_node_kind() excludes readonly nodes from the subgroup's
        CAMO-eligible members (TPA-1663), so the readonly node is no
        longer miscounted as a third 'data' node -- the CAMO pair itself
        (the 2 primaries) converts cleanly, same as the plain
        witness-coexistence case above."""
        cluster = _build_layout(Cluster("basic", "BDR-Always-ON", "docker"), "platinum")
        cluster.vars.update({"bdr_node_group": "basic", "bdr_version": "4"})

        primaries = (
            cluster.instances.in_location("known")
            .with_role("bdr")
            .without_role("readonly")
        )
        a, b = primaries[0], primaries[1]
        a.set_hostvar("bdr_node_camo_partner", b.name)
        b.set_hostvar("bdr_node_camo_partner", a.name)

        x = BDR4PGDX()
        x._args = Namespace(target_architecture="PGD-X", pgd_proxy_routing="global")
        x.apply(cluster)

        assert len(cluster.vars["bdr_commit_scopes"]) == 1

    def test_apply_preserves_preexisting_bdr_child_group_override(self):
        """A bdr_child_group already set by hand before reconfigure
        (e.g. a previously-customised config.yml) is preserved, not
        overwritten -- build_location_node_groups only fills it in when
        absent."""
        cluster = _build_layout(Cluster("basic", "BDR-Always-ON", "docker"), "silver")
        cluster.vars.update({"bdr_node_group": "basic", "bdr_version": "4"})
        first_bdr = cluster.instances.with_role("bdr")[0]
        first_bdr.set_hostvar("bdr_child_group", "custom_group_name")

        x = BDR4PGDX()
        x._args = Namespace(target_architecture="PGD-X", pgd_proxy_routing="global")
        x.apply(cluster)

        assert first_bdr.host_vars["bdr_child_group"] == "custom_group_name"

    def test_apply_merges_preexisting_bdr_node_options(self):
        """Like bdr_child_group, an existing bdr_node_options dict is
        merged into, not replaced outright: route_priority is added/
        updated but any other key a user had set there by hand (e.g. a
        custom weight) survives (TPA-1664)."""
        cluster = _build_layout(Cluster("basic", "BDR-Always-ON", "docker"), "silver")
        cluster.vars.update({"bdr_node_group": "basic", "bdr_version": "4"})
        first_bdr = cluster.instances.with_role("bdr")[0]
        first_bdr.set_hostvar(
            "bdr_node_options", {"some_custom_key": "keep me", "route_priority": 50}
        )

        x = BDR4PGDX()
        x._args = Namespace(target_architecture="PGD-X", pgd_proxy_routing="global")
        x.apply(cluster)

        assert first_bdr.host_vars["bdr_node_options"] == {
            "some_custom_key": "keep me",
            "route_priority": 100,
        }

    def test_apply_normalises_pgextended_postgres_flavour(self):
        """The CI upgrade matrix explicitly notes that pgextended
        clusters get changed to edbpge 'during reconfigure' -- confirm
        BDR4PGDX's own direct path does this normalisation too (it's
        not part of the shared bdr_topology.py helpers)."""
        cluster = _build_layout(Cluster("basic", "BDR-Always-ON", "docker"), "silver")
        cluster.vars.update(
            {
                "bdr_node_group": "basic",
                "bdr_version": "4",
                "postgres_flavour": "pgextended",
            }
        )
        x = BDR4PGDX()
        x._args = Namespace(target_architecture="PGD-X", pgd_proxy_routing="global")
        x.apply(cluster)
        assert cluster.vars["postgres_flavour"] == "edbpge"


class TestCommon:
    """test suite for Common transmogrifier"""

    def test_common_check(self, basic_bdr_cluster):
        "test test check function"

        x = Common()
        assert len(x.check(basic_bdr_cluster).errors) == 0
        assert len(x.check(basic_bdr_cluster).warnings) == 0

    @pytest.mark.parametrize(
        "vars, expected",
        [
            ({"postgres_flavour": "postgresql"}, {"postgres_flavour": "postgresql"}),
            (
                {
                    "postgresql_flavour": "postgresql",
                },
                {"postgres_flavour": "postgresql"},
            ),
            ({"postgres_flavour": "2q"}, {"postgres_flavour": "pgextended"}),
            ({}, {}),
        ],
    )
    def test_common_apply(self, vars, expected, basic_bdr_cluster):
        "test test apply function"

        x = Common()
        basic_bdr_cluster.vars.update(vars)
        x.apply(basic_bdr_cluster)
        assert basic_bdr_cluster.vars == expected

    def test_common_description(self, basic_bdr_cluster):
        "test apply function"
        x = Common()
        assert x.description(basic_bdr_cluster)._items == ["No changes"]
        assert x.description(basic_bdr_cluster)._title is None


class TestRepositories:
    """test suite for Repositories transmogrifier"""

    def test_repositories_check(self, basic_bdr_cluster):
        "test test check function"

        x = Repositories()
        assert len(x.check(basic_bdr_cluster).errors) == 0
        assert len(x.check(basic_bdr_cluster).warnings) == 0

    @pytest.mark.parametrize(
        "vars, expected",
        [
            (
                {"postgres_flavour": "postgresql", "edb_repositories": []},
                {"postgres_flavour": "postgresql", "edb_repositories": ["standard"]},
            ),
            (
                {"postgres_flavour": "pgextended", "edb_repositories": []},
                {"postgres_flavour": "pgextended", "edb_repositories": ["standard"]},
            ),
            (
                {"postgres_flavour": "epas", "edb_repositories": []},
                {"postgres_flavour": "epas", "edb_repositories": ["enterprise"]},
            ),
            (
                {"postgres_flavour": "edbpge", "edb_repositories": []},
                {"postgres_flavour": "edbpge", "edb_repositories": ["standard"]},
            ),
        ],
    )
    def test_repositories_apply(self, vars, expected, basic_bdr_cluster):
        "test test apply function"

        x = Repositories()
        x._args = Namespace(edb_repositories=[])
        basic_bdr_cluster.vars.update(vars)
        x.apply(basic_bdr_cluster)
        assert basic_bdr_cluster.vars == expected

    def test_repositories_description(self, basic_bdr_cluster):
        "test apply function"
        x = Repositories()
        x._args = Namespace(edb_repositories=[])
        basic_bdr_cluster.vars.update(
            {"postgres_flavour": "postgresql", "edb_repositories": []}
        )
        assert x.description(basic_bdr_cluster)._items == [
            "Set edb_repositories to ['standard']"
        ]
        assert x.description(basic_bdr_cluster)._title is None


class TestBdrPackageVersion:
    """test suite for BdrPackageVersion transmogrifier"""

    def test_options(self):
        """--bdr-package-version is the option owned by this transmogrifier."""
        assert "--bdr-package-version" in BdrPackageVersion.options()

    @pytest.mark.parametrize(
        "version_string, expected",
        [
            ("*5.8*", True),
            ("*6.1.1*", True),
            ("5.5*", True),
            ("5.5.1", True),
            ("6.1.1", True),
            ("4:5.5.1", True),
            ("4:5.8.0", True),
            ("*5.3*", False),
            ("5.1.0", False),
            ("5.4.2", False),
            ("4:5.4.2", False),
        ],
    )
    def test_package_version_at_least(self, version_string, expected):
        """The lib/tpa-local copy of _package_version_at_least handles the
        same set of cases as the configure-side helper it mirrors."""
        assert (
            _package_version_at_least(version_string, BDR_WITH_READ_LISTEN_PORT)
            is expected
        )

    @pytest.mark.parametrize(
        "version_string",
        ["latest", "abc", "not-a-version", None, ""],
    )
    def test_package_version_at_least_malformed_raises(self, version_string):
        """Malformed version strings raise ConfigureError from tpa.exceptions
        (not ArchitectureError, which belongs to lib/tpaexec)."""
        with pytest.raises(ConfigureError):
            _package_version_at_least(version_string, BDR_WITH_READ_LISTEN_PORT)

    def test_is_applicable_always_true(self, basic_pgd_cluster):
        """is_applicable defaults to True. Selection upstream (options_match
        for standalone use, require() for the BDR4PGD5 path) is what
        determines whether we run at all."""
        x = BdrPackageVersion()
        x._args = Namespace(bdr_package_version=None, target_architecture=None)
        assert x.is_applicable(basic_pgd_cluster) is True

    @pytest.mark.parametrize(
        "architecture, target, expected",
        [
            # Standalone use on a supported architecture: ready
            # immediately.
            ("PGD-Always-ON", None, True),
            ("PGD-X", None, True),
            ("BDR-Always-ON", None, True),
            # Architecture-driven change in flight: wait for the
            # specialist to flip cluster.architecture to the target.
            ("BDR-Always-ON", "PGD-Always-ON", False),
            ("PGD-Always-ON", "PGD-X", False),
            # Once the flip has happened (cluster.architecture matches
            # target), we're ready.
            ("PGD-Always-ON", "PGD-Always-ON", True),
            ("PGD-X", "PGD-X", True),
            # Cluster shape we don't support and no target either:
            # never ready (caught by check()).
            ("M1", None, False),
        ],
    )
    def test_is_ready(self, architecture, target, expected):
        """is_ready is target-aware: when --architecture is being
        changed, wait for the flip; otherwise the cluster's current
        shape decides."""
        x = BdrPackageVersion()
        x._args = Namespace(bdr_package_version=None, target_architecture=target)
        cluster = Cluster("c", architecture, "docker")
        assert x.is_ready(cluster) is expected

    @pytest.mark.parametrize(
        "architecture, target, expected_errors",
        [
            # Standalone use on a supported architecture (incl.
            # BDR-Always-ON for BDR 3.x / 4.x minor upgrades).
            ("PGD-Always-ON", None, 0),
            ("PGD-X", None, 0),
            ("BDR-Always-ON", None, 0),
            # Architecture-driven changes: the specialist will validate
            # whether the source→target transition is supported; we
            # accept any (source, supported-target) pair so we don't
            # block legitimate flows.
            ("BDR-Always-ON", "PGD-Always-ON", 0),
            ("PGD-Always-ON", "PGD-X", 0),
            # Cluster shape we don't support and no target either:
            # we'd deadlock at is_ready, so reject early.
            ("M1", None, 1),
        ],
    )
    def test_check_architecture(self, architecture, target, expected_errors):
        """check() permits the architectures we can run against and
        rejects those that would stall the apply queue."""
        x = BdrPackageVersion()
        x._args = Namespace(
            bdr_package_version="5.5.0",
            target_architecture=target,
        )
        cluster = Cluster("c", architecture, "docker")
        assert len(x.check(cluster).errors) == expected_errors

    def test_check_rejects_malformed_arg(self, basic_pgd_cluster):
        """A bad --bdr-package-version surfaces as a check() error so the
        user sees a clean message before apply runs."""
        x = BdrPackageVersion()
        x._args = Namespace(
            bdr_package_version="not-a-version",
            target_architecture=None,
        )
        result = x.check(basic_pgd_cluster)
        assert any("Cannot parse package version" in e for e in result.errors)

    def test_check_doesnt_validate_existing_cluster_vars_when_arg_given(
        self, basic_pgd_cluster
    ):
        """check() validates the user-supplied --bdr-package-version,
        but doesn't pre-validate a stale value already in cluster.vars
        — apply() will overwrite it with the (validated) arg anyway, so
        check() has nothing to flag."""
        x = BdrPackageVersion()
        x._args = Namespace(
            bdr_package_version="5.5.0",
            target_architecture=None,
        )
        basic_pgd_cluster.vars["bdr_package_version"] = "completely-bogus"
        assert len(x.check(basic_pgd_cluster).errors) == 0

    def test_description_discards_unparseable_stale_value_when_no_arg(
        self, basic_pgd_cluster
    ):
        """If cluster.vars["bdr_package_version"] is unparseable and no
        --bdr-package-version arg was supplied, apply() is going to drop
        the stale value outright (see apply()'s no-arg branch) rather
        than try to interpret it — so description() must predict that
        same outcome instead of raising on the old, soon-to-be-discarded
        value."""
        x = BdrPackageVersion()
        x._args = Namespace(bdr_package_version=None, target_architecture=None)
        basic_pgd_cluster.vars["bdr_package_version"] = "not-a-version"
        basic_pgd_cluster.vars["default_pgd_proxy_options"] = {"listen_port": 6432}
        items = x.description(basic_pgd_cluster)._items
        assert any("Remove bdr_package_version" in item for item in items)

    def test_apply_discards_unparseable_stale_value_when_no_arg(
        self, basic_pgd_cluster
    ):
        """Apply mirrors description: a malformed *existing* value with
        no arg to override it is simply dropped, not parsed."""
        x = BdrPackageVersion()
        x._args = Namespace(bdr_package_version=None, target_architecture=None)
        basic_pgd_cluster.vars["bdr_package_version"] = "not-a-version"
        basic_pgd_cluster.vars["default_pgd_proxy_options"] = {"listen_port": 6432}
        x.apply(basic_pgd_cluster)
        assert "bdr_package_version" not in basic_pgd_cluster.vars

    def test_apply_removes_stale_bdr_package_version_when_no_arg(
        self, basic_pgd_cluster
    ):
        """No --bdr-package-version arg: a pin left over from a previous
        major-version line is dropped so the next `tpaexec upgrade`
        installs the latest available version, rather than silently
        becoming a no-op against a pin for the wrong line (see
        docs/src/tpaexec-upgrade.md's package-version pinning warning)."""
        x = BdrPackageVersion()
        x._args = Namespace(bdr_package_version=None, target_architecture=None)
        basic_pgd_cluster.vars["bdr_package_version"] = "4:4.4.1*"
        x.apply(basic_pgd_cluster)
        assert "bdr_package_version" not in basic_pgd_cluster.vars

    def test_bare_flag_drops_pin_and_adds_read_listen_port(self, basic_pgd_cluster):
        """A bare --bdr-package-version (parsed from the command line, as
        `reconfigure` does for a minor upgrade) drops a pin below 5.5 and
        adds the read_listen_port that the unpinned (latest) version needs."""
        (x,) = [
            t
            for t in transmogrifiers_from_args(["--bdr-package-version"])
            if isinstance(t, BdrPackageVersion)
        ]
        basic_pgd_cluster.vars["bdr_package_version"] = "*5.3*"
        basic_pgd_cluster.vars["default_pgd_proxy_options"] = {"listen_port": 6432}
        x.apply(basic_pgd_cluster)
        assert "bdr_package_version" not in basic_pgd_cluster.vars
        assert (
            basic_pgd_cluster.vars["default_pgd_proxy_options"]["read_listen_port"]
            == DEFAULT_READ_LISTEN_PORT
        )

    def test_apply_overwrites_stale_bdr_package_version_when_arg_given(
        self, basic_pgd_cluster
    ):
        """An explicit --bdr-package-version replaces any existing pin
        rather than merely coexisting with it."""
        x = BdrPackageVersion()
        x._args = Namespace(bdr_package_version="5.9.0", target_architecture=None)
        basic_pgd_cluster.vars["bdr_package_version"] = "4:4.4.1*"
        x.apply(basic_pgd_cluster)
        assert basic_pgd_cluster.vars["bdr_package_version"] == "5.9.0"

    def test_apply_records_version_arg(self, basic_pgd_cluster):
        """Supplying --bdr-package-version writes it into cluster.vars
        and then runs the version-gated rules."""
        x = BdrPackageVersion()
        x._args = Namespace(
            bdr_package_version="5.5.0",
            target_architecture=None,
        )
        basic_pgd_cluster.vars["default_pgd_proxy_options"] = {"listen_port": 6432}
        x.apply(basic_pgd_cluster)
        assert basic_pgd_cluster.vars["bdr_package_version"] == "5.5.0"
        assert (
            basic_pgd_cluster.vars["default_pgd_proxy_options"]["read_listen_port"]
            == DEFAULT_READ_LISTEN_PORT
        )

    def test_apply_skips_read_listen_port_for_old_version(self, basic_pgd_cluster):
        """Version < 5.5 → read_listen_port stays absent."""
        x = BdrPackageVersion()
        x._args = Namespace(
            bdr_package_version="5.4.2",
            target_architecture=None,
        )
        basic_pgd_cluster.vars["default_pgd_proxy_options"] = {"listen_port": 6432}
        x.apply(basic_pgd_cluster)
        assert basic_pgd_cluster.vars["default_pgd_proxy_options"] == {
            "listen_port": 6432,
        }

    def test_apply_no_version_assumes_latest(self, basic_pgd_cluster):
        """No --bdr-package-version arg, no existing cluster_vars setting:
        assume 'latest' and apply every rule. This is the no-arg BDR4PGD5
        path (where we're pulled in by require but the user didn't pass
        --bdr-package-version)."""
        x = BdrPackageVersion()
        x._args = Namespace(bdr_package_version=None, target_architecture=None)
        basic_pgd_cluster.vars["default_pgd_proxy_options"] = {"listen_port": 6432}
        x.apply(basic_pgd_cluster)
        assert (
            basic_pgd_cluster.vars["default_pgd_proxy_options"]["read_listen_port"]
            == DEFAULT_READ_LISTEN_PORT
        )

    def test_apply_no_proxy_options_is_noop(self, basic_pgd_cluster):
        """If default_pgd_proxy_options doesn't exist (e.g. no harp-proxy
        instances in the source cluster), the rule is silently skipped
        rather than synthesising the dict."""
        x = BdrPackageVersion()
        x._args = Namespace(
            bdr_package_version="5.5.0",
            target_architecture=None,
        )
        x.apply(basic_pgd_cluster)
        assert "default_pgd_proxy_options" not in basic_pgd_cluster.vars

    def test_apply_preserves_existing_read_listen_port(self, basic_pgd_cluster):
        """A read_listen_port already set in config.yml is not overwritten
        by the default — the user's chosen value wins."""
        x = BdrPackageVersion()
        x._args = Namespace(
            bdr_package_version="5.5.0",
            target_architecture=None,
        )
        basic_pgd_cluster.vars["default_pgd_proxy_options"] = {
            "listen_port": 6432,
            "read_listen_port": 7777,
        }
        x.apply(basic_pgd_cluster)
        assert (
            basic_pgd_cluster.vars["default_pgd_proxy_options"]["read_listen_port"]
            == 7777
        )

    def test_description_modern_version(self, basic_pgd_cluster):
        """description() lists the version assignment and the gated option."""
        x = BdrPackageVersion()
        x._args = Namespace(
            bdr_package_version="5.5.0",
            target_architecture=None,
        )
        basic_pgd_cluster.vars["default_pgd_proxy_options"] = {"listen_port": 6432}
        items = x.description(basic_pgd_cluster)._items
        assert any("bdr_package_version" in item for item in items)
        assert any("read_listen_port" in item for item in items)

    def test_description_old_version(self, basic_pgd_cluster):
        """description() omits the gated option when the version is too old."""
        x = BdrPackageVersion()
        x._args = Namespace(
            bdr_package_version="5.4.2",
            target_architecture=None,
        )
        basic_pgd_cluster.vars["default_pgd_proxy_options"] = {"listen_port": 6432}
        items = x.description(basic_pgd_cluster)._items
        assert not any("read_listen_port" in item for item in items)

    @pytest.mark.parametrize(
        "architecture",
        ["PGD-X", "BDR-Always-ON"],
    )
    def test_description_omits_read_listen_port_on_non_pgd_proxy_arch(
        self, architecture
    ):
        """description() must not promise to add read_listen_port on
        clusters that don't (and won't) use pgd-proxy — connection-
        manager and harp-proxy clusters never gain the option."""
        x = BdrPackageVersion()
        x._args = Namespace(
            bdr_package_version="5.5.0",
            target_architecture=None,
        )
        cluster = Cluster("c", architecture, "docker")
        items = x.description(cluster)._items
        assert not any("read_listen_port" in item for item in items)

    def test_description_omits_read_listen_port_for_pgd_x_target(
        self, basic_pgd_cluster
    ):
        """When --architecture PGD-X is in flight, the cluster ends up on
        connection manager (PgdproxyCM removes default_pgd_proxy_options
        before PGD5PGDX runs), so description must not promise to add
        read_listen_port even when the source cluster is PGD-Always-ON."""
        x = BdrPackageVersion()
        x._args = Namespace(
            bdr_package_version="6.0.0",
            target_architecture="PGD-X",
        )
        basic_pgd_cluster.vars["default_pgd_proxy_options"] = {"listen_port": 6432}
        items = x.description(basic_pgd_cluster)._items
        assert not any("read_listen_port" in item for item in items)

    def test_description_omits_read_listen_port_when_cm_enabled(
        self, basic_pgd_cluster
    ):
        """A PGD-Always-ON cluster that has been migrated to connection
        manager (bdr.enable_builtin_connection_manager: true in
        postgres_conf_settings) is no longer a pgd-proxy cluster, even if
        it still has a default_pgd_proxy_options dict lingering in
        cluster_vars. The conf setting is the source of truth."""
        x = BdrPackageVersion()
        x._args = Namespace(
            bdr_package_version="5.9.0",
            target_architecture=None,
        )
        basic_pgd_cluster.vars["postgres_conf_settings"] = {
            "bdr.enable_builtin_connection_manager": "true",
        }
        basic_pgd_cluster.vars["default_pgd_proxy_options"] = {"listen_port": 6432}
        items = x.description(basic_pgd_cluster)._items
        assert not any("read_listen_port" in item for item in items)

    def test_apply_skips_read_listen_port_when_cm_enabled(self, basic_pgd_cluster):
        """And apply() agrees with description(): no read_listen_port
        added when CM is enabled on a PGD-Always-ON cluster."""
        x = BdrPackageVersion()
        x._args = Namespace(
            bdr_package_version="5.9.0",
            target_architecture=None,
        )
        basic_pgd_cluster.vars["postgres_conf_settings"] = {
            "bdr.enable_builtin_connection_manager": "true",
        }
        basic_pgd_cluster.vars["default_pgd_proxy_options"] = {"listen_port": 6432}
        x.apply(basic_pgd_cluster)
        assert basic_pgd_cluster.vars["default_pgd_proxy_options"] == {
            "listen_port": 6432,
        }


class TestBDR4PGD5ReadListenPort:
    """Integration: BDR4PGD5 + BdrPackageVersion produces a complete
    default_pgd_proxy_options entry on conversion to PGD-Always-ON."""

    def test_apply_queue_adds_both_ports(self, basic_bdr_cluster):
        """Running the full apply queue against a BDR-Always-ON cluster
        with a harp-proxy instance should produce a PGD-Always-ON config
        in which default_pgd_proxy_options has listen_port (set by
        BDR4PGD5) and read_listen_port (layered on by BdrPackageVersion)."""
        basic_bdr_cluster.add_location("known")
        basic_bdr_cluster.add_instance("hp", location_name="known")
        basic_bdr_cluster.instances.with_name("hp").add_role("harp-proxy")
        basic_bdr_cluster.add_instance("b", location_name="known")
        basic_bdr_cluster.instances.with_name("b").add_role("bdr")

        basic_bdr_cluster.vars.update(
            {
                "bdr_node_group": "basic",
                "bdr_version": "4",
                "postgres_flavour": "postgresql",
                "edb_repositories": [],
            }
        )

        tlist = transmogrifiers_from_args(
            ["--architecture", "PGD-Always-ON", "--pgd-proxy-routing", "local"]
        )
        apply_queue(basic_bdr_cluster, tlist)

        proxy_options = basic_bdr_cluster.vars["default_pgd_proxy_options"]
        assert proxy_options["listen_port"] == 6432
        assert proxy_options["read_listen_port"] == DEFAULT_READ_LISTEN_PORT


class TestBDR4PGDXFollowUps:
    """Direct-path behaviour for witness-only groups, HARP http options,
    bdr_version validation and CAMO error messages."""

    @staticmethod
    def _apply(layout_name, pgd_proxy_routing, **cluster_vars):
        cluster = _build_layout(
            Cluster("basic", "BDR-Always-ON", "docker"), layout_name
        )
        cluster.vars.update({"bdr_node_group": "basic", "bdr_version": "4"})
        cluster.vars.update(cluster_vars)
        x = BDR4PGDX()
        x._args = Namespace(
            target_architecture="PGD-X", pgd_proxy_routing=pgd_proxy_routing
        )
        x.apply(cluster)
        return cluster

    @pytest.mark.parametrize("layout_name", sorted(_BDR_ALWAYS_ON_LAYOUTS))
    @pytest.mark.parametrize("pgd_proxy_routing", ["global", "local"])
    def test_no_subgroup_has_routing_and_raft_both_disabled(
        self, layout_name, pgd_proxy_routing
    ):
        cluster = self._apply(layout_name, pgd_proxy_routing)
        for group in cluster.vars["bdr_node_groups"]:
            if "parent_group_name" not in group:
                continue
            options = group["options"]
            assert options.get("enable_routing") or options.get("enable_raft")

    @pytest.mark.parametrize("pgd_proxy_routing", ["global", "local"])
    def test_subscriber_only_group_always_has_options(self, pgd_proxy_routing):
        """build_location_node_groups() creates the subscriber-only group
        (when subscriber-only instances exist) up front, outside the
        per-location loop that gives every other subgroup an explicit
        options dict -- under local routing specifically, _finalize_
        routing_state() used to only touch the top-level group by name,
        leaving subscriber-only with no options key at all. That shape
        crashes upgrade_major_4to6.yml's
        selectattr('options.enable_routing', 'equalto', true) with
        AnsibleUndefinedVariable instead of evaluating falsy."""
        cluster = Cluster("basic", "BDR-Always-ON", "docker")
        cluster.add_location("known")
        cluster.add_instance("a", location_name="known")
        cluster.instances.with_name("a").add_role("bdr")
        cluster.add_instance("b", location_name="known")
        cluster.instances.with_name("b").add_role("bdr")
        cluster.add_instance("s", location_name="known")
        cluster.instances.with_name("s").add_role("bdr")
        cluster.instances.with_name("s").add_role("subscriber-only")
        cluster.vars.update({"bdr_node_group": "basic", "bdr_version": "4"})

        x = BDR4PGDX()
        x._args = Namespace(
            target_architecture="PGD-X", pgd_proxy_routing=pgd_proxy_routing
        )
        x.apply(cluster)

        subscriber_group = next(
            g
            for g in cluster.vars["bdr_node_groups"]
            if g.get("node_group_type") == "subscriber-only"
        )
        assert "enable_routing" in subscriber_group["options"]
        assert subscriber_group["options"]["enable_routing"] is False

    @pytest.mark.parametrize(
        "pgd_proxy_routing, routing_group",
        [("global", "basic"), ("local", None)],
    )
    def test_harp_http_options_move_to_routing_group(
        self, pgd_proxy_routing, routing_group
    ):
        cluster = self._apply(
            "gold",
            pgd_proxy_routing,
            harp_http_options={"enable": True, "secure": True, "port": 9090},
        )
        routing = [
            g
            for g in cluster.vars["bdr_node_groups"]
            if str(g.get("options", {}).get("enable_routing")).lower() == "true"
        ]
        assert routing
        if routing_group:
            assert [g["name"] for g in routing] == [routing_group]
        for group in cluster.vars["bdr_node_groups"]:
            options = group.get("options", {})
            if group in routing:
                assert options["http_port"] == 9090
                assert options["use_https"] is True
            else:
                assert "http_port" not in options
                assert "use_https" not in options
        assert "pgd_http_options" not in cluster.vars
        # harp roles still run until harp-proxy is retired
        assert cluster.vars["harp_http_options"]["port"] == 9090

    def test_harp_http_options_without_port_only_sets_use_https(self):
        cluster = self._apply(
            "silver", "global", harp_http_options={"enable": True, "secure": True}
        )
        options = cluster.vars["bdr_node_groups"][0]["options"]
        assert options["use_https"] is True
        assert "http_port" not in options

    @pytest.mark.parametrize(
        "value, message",
        [
            (4, "quoted string"),
            (None, "is not set"),
            ("3", "only bdr_version 4 is supported"),
        ],
    )
    def test_check_rejects_bad_bdr_version(self, value, message):
        cluster = _build_layout(Cluster("basic", "BDR-Always-ON", "docker"), "silver")
        cluster.vars["bdr_version"] = value
        x = BDR4PGDX()
        x._args = Namespace(pgd_proxy_routing="global")
        errors = x.check(cluster).errors
        assert any(message in e for e in errors)

    def test_camo_error_messages_name_the_instances(self):
        def apply_with(setup):
            cluster = _build_layout(
                Cluster("basic", "BDR-Always-ON", "docker"), "silver"
            )
            cluster.vars.update({"bdr_node_group": "basic", "bdr_version": "4"})
            setup(cluster.instances)
            x = BDR4PGDX()
            x._args = Namespace(target_architecture="PGD-X", pgd_proxy_routing="global")
            with pytest.raises(ConfigureError) as exc:
                x.apply(cluster)
            return str(exc.value)

        message = apply_with(
            lambda i: i.with_name("n1").set_hostvar("bdr_node_camo_partner", "nope")
        )
        assert "nope" in message and "n1" in message and "{" not in message

        def mismatched_groups(i):
            i.with_name("n1").set_hostvar("bdr_node_camo_partner", "n2")
            i.with_name("n2").set_hostvar("bdr_node_camo_partner", "n1")
            i.with_name("n2").set_hostvar("bdr_child_group", "elsewhere")

        message = apply_with(mismatched_groups)
        assert "n2" in message and "elsewhere" in message and "{" not in message
