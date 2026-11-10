#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# © Copyright EnterpriseDB UK Limited 2015-2026 - All rights reserved.

"""Tests for the monitoring profile options passed to pemworker.

The agent and server registration commands in roles/pem/agent/config/final
accept an optional profile name and ID. The agent uses
monitoring_agent_profile_name/id and the server uses
monitoring_profile_name/id. Each flag must appear only when its variable is
set, so that existing clusters register exactly as before.

The command text is taken from the real tasks and rendered with Ansible's own
templating engine.
"""

import re
from pathlib import Path

import pytest
import yaml
from ansible.parsing.dataloader import DataLoader
from ansible.template import Templar

TASKS = Path(__file__).parents[2] / "roles/pem/agent/config/final/tasks"

_loader = DataLoader()

AGENT = ("main.yml", "Register PEM agent", "monitoring_agent_profile")
SERVER = (
    "register-server.yml",
    "Register database server for monitoring and configuration",
    "monitoring_profile",
)


def _render(filename, task_name, **extra):
    tasks = yaml.safe_load((TASKS / filename).read_text())
    command = next(t["command"] for t in tasks if t.get("name") == task_name)
    variables = {
        "pem_agent_base_dir": "/usr/edb/pem/agent",
        "pem_agent_config_path": "/usr/edb/pem/agent/etc/agent.cfg",
        "pem_agent_certificate_directory": "/root/.pem",
        "pem_postgres_user": "postgres",
        "pem_server": "pemserver",
        "pem_server_group": "PEM Server Directory",
        "agent_group": "g",
        "registration_options": ["--extra-opt"],
        "role": ["postgres"],
        "inventory_hostname": "kennel",
        "postgres_port": 5432,
        "postgres_user": "postgres",
        "cluster_name": "c",
        "efm_options": [],
        "hostvars": {
            "pemserver": {
                "postgres_port": 5432,
                "pem_server_group": "PEM Server Directory",
            }
        },
    }
    variables.update(extra)
    out = Templar(loader=_loader, variables=variables).template(command)
    # Backslash continuations and blank lines are only layout.
    return re.sub(r"\s+", " ", out.replace("\\", " ")).strip()


@pytest.mark.parametrize("target", [AGENT, SERVER], ids=["agent", "server"])
class TestProfileOpts:
    def test_unset_adds_no_profile_flags(self, target):
        filename, name, _ = target
        cmd = _render(filename, name)
        assert "--profile-name" not in cmd
        assert "--profile-id" not in cmd

    def test_name_only(self, target):
        filename, name, prefix = target
        cmd = _render(filename, name, **{f"{prefix}_name": "Gold"})
        assert '--profile-name "Gold"' in cmd
        assert "--profile-id" not in cmd

    def test_id_only(self, target):
        filename, name, prefix = target
        cmd = _render(filename, name, **{f"{prefix}_id": 42})
        assert '--profile-id "42"' in cmd
        assert "--profile-name" not in cmd

    def test_both(self, target):
        filename, name, prefix = target
        cmd = _render(filename, name, **{f"{prefix}_name": "Gold", f"{prefix}_id": 42})
        assert '--profile-name "Gold" --profile-id "42"' in cmd

    def test_flags_stay_before_trailing_options(self, target):
        filename, name, prefix = target
        cmd = _render(
            filename,
            name,
            role=["postgres", "efm"],
            efm_options=["--efm-opt"],
            **{f"{prefix}_name": "Gold", f"{prefix}_id": 42},
        )
        trailing = "--extra-opt" if target is AGENT else "--config-dir"
        assert cmd.index("--profile-id") < cmd.index(trailing)


def test_agent_ignores_server_prefix():
    cmd = _render(*AGENT[:2], monitoring_profile_name="Gold", monitoring_profile_id=1)
    assert "--profile-" not in cmd


def test_server_ignores_agent_prefix():
    cmd = _render(
        *SERVER[:2], monitoring_agent_profile_name="Gold", monitoring_agent_profile_id=1
    )
    assert "--profile-" not in cmd
