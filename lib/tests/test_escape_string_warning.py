#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# © Copyright EnterpriseDB UK Limited 2015-2026 - All rights reserved.

"""Tests for the version gating of escape_string_warning (TPA-1716).

PostgreSQL 19 removed the escape_string_warning GUC, and a server refuses
to start when its configuration mentions an unknown parameter. TPA must
therefore write the setting only for versions below 19.

The real tpa.conf.j2 is rendered with Ansible's own templating engine.
The same setting also reaches Patroni via the postgres_config fact, which
is built from conf_tpa.yml plus a version-gated task in set_tpa_facts.yml;
those are checked structurally.
"""

from pathlib import Path

import pytest
import yaml
from ansible.parsing.dataloader import DataLoader
from ansible.template import Templar

CONFIG_ROLE = Path(__file__).parents[2] / "roles/postgres/config"
TEMPLATE = CONFIG_ROLE / "templates/tpa.conf.j2"


def _render(postgres_version, **extra):
    variables = {
        "postgres_version": postgres_version,
        "postgres_flavour": "postgresql",
        "password_encryption": "scram-sha-256",
        "role": ["primary", "postgres"],
        "log_destination": "stderr",
        "effective_cache_size_mb": 1024,
        "postgres_log_file": "/var/log/postgres/postgres.log",
        "postgres_log_file_mode": "0640",
    }
    variables.update(extra)
    out = Templar(loader=DataLoader(), variables=variables).template(
        TEMPLATE.read_text()
    )
    return [line for line in out.splitlines() if not line.startswith("#")]


@pytest.mark.parametrize("version", ["12", "17", "18", "18.4"])
def test_written_before_19(version):
    assert "escape_string_warning = on" in _render(version)


@pytest.mark.parametrize("version", ["19", "19.0", "20"])
def test_not_written_from_19(version):
    assert not [l for l in _render(version) if "escape_string_warning" in l]


def test_user_value_honoured_before_19_and_ignored_from_19():
    assert "escape_string_warning = off" in _render("18", escape_string_warning="off")
    assert not [
        l
        for l in _render("19", escape_string_warning="off")
        if "escape_string_warning" in l
    ]


def test_not_set_unconditionally_in_conf_tpa_yml():
    """conf_tpa.yml has no version conditions, so it must not carry the key."""
    conf = yaml.safe_load((CONFIG_ROLE / "vars/conf_tpa.yml").read_text())
    assert "escape_string_warning" not in conf


def test_set_tpa_facts_gates_on_version():
    tasks = yaml.safe_load((CONFIG_ROLE / "tasks/set_tpa_facts.yml").read_text())
    gated = [
        t
        for t in tasks
        if "escape_string_warning" in str(t.get("vars", {}).get("object_contents", {}))
    ]
    assert len(gated) == 1
    assert "version('19', '<')" in gated[0]["when"]
