#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# © Copyright EnterpriseDB UK Limited 2015-2026 - All rights reserved.

"""Regression tests for the EFM auto.reconfigure and promotable settings.

These are the settings that roles/efm/config/templates/efm.properties.j2
writes (TPA-1677).

Whether a standby is a cascading replica must come only from the topology
declared in config.yml, and must not change after a switchover. Two things
used to break that:

- the template compared `upstream` with `upstream_primary`, which a switchover
  sets to the new primary, so standbys attached to the original primary were
  marked as cascading;
- after a switchover, `init` overrides `upstream` with the instance each
  standby is streaming from, and the overridden values can form a cycle (the
  new primary keeps its configured upstream), so walking `upstream` hangs.

The real template is rendered with Ansible's own templating engine.
"""

import signal
from pathlib import Path

import pytest
from ansible.parsing.dataloader import DataLoader
from ansible.template import Templar

TEMPLATE = Path(__file__).parents[2] / "roles/efm/config/templates/efm.properties.j2"

_loader = DataLoader()

# Declared in config.yml: keyhole is the primary, uniform and untried stream
# from it, and unfurl cascades from untried. quake is the EFM witness.
CONFIGURED = {
    "keyhole": {"role": ["primary", "postgres", "efm"]},
    "uniform": {"role": ["replica", "postgres", "efm"], "upstream": "keyhole"},
    "untried": {"role": ["replica", "postgres", "efm"], "upstream": "keyhole"},
    "unfurl": {"role": ["replica", "postgres", "efm"], "upstream": "untried"},
    "quake": {"role": ["witness", "efm-witness", "efm"]},
}

# auto.reconfigure and promotable, as `tpaexec deploy` first writes them.
EXPECTED = {
    "keyhole": ("true", "true"),
    "uniform": ("true", "true"),
    "untried": ("true", "true"),
    "unfurl": ("false", "false"),
}


class _Hang(Exception):
    pass


@pytest.fixture(autouse=True)
def _fail_instead_of_hanging():
    def handler(signum, frame):
        raise _Hang("rendering efm.properties.j2 did not finish")

    old = signal.signal(signal.SIGALRM, handler)
    signal.alarm(20)
    yield
    signal.alarm(0)
    signal.signal(signal.SIGALRM, old)


def _hostvars(live_upstream=None, record_configured=False, upstream_primary=None):
    """Build hostvars for the test cluster.

    `live_upstream` overrides `upstream` the way postgres/facts does after a
    switchover; `record_configured` adds the configured_upstream that
    postgres/facts saves first; `upstream_primary` is set the way init sets it
    (the root of the declared tree), or to the current primary the way TPA
    used to set it after a switchover.
    """
    hostvars = {}
    for name, conf in CONFIGURED.items():
        v = dict(conf)
        if record_configured and name != "quake":
            v["configured_upstream"] = conf.get("upstream", "")
        if live_upstream and name in live_upstream:
            v["upstream"] = live_upstream[name]
        if upstream_primary and name != "quake":
            v["upstream_primary"] = upstream_primary
        hostvars[name] = v
    return hostvars


def _render(host, hostvars, **extra):
    variables = {
        "cluster_name": "c",
        "efm_autostart_db": False,
        "efm_bind_by_hostname": False,
        "efm_bind_port": 5430,
        "efm_conf_dir": "/etc/edb/efm-5.1",
        "efm_conf_settings": {},
        "efm_encrypted_pass": "x",
        "efm_version": "5.1",
        "ip_address": "10.0.0.1",
        "postgres_bin_dir": "/usr/pgsql/bin",
        "postgres_data_dir": "/data",
        "postgres_port": 5432,
        "postgres_user": "postgres",
        "postgres_version": "16",
        "privilege_escalation_command": "sudo",
    }
    variables.update(hostvars[host])
    variables.update(extra)
    variables["inventory_hostname"] = host
    variables["hostvars"] = hostvars
    out = Templar(loader=_loader, variables=variables).template(TEMPLATE.read_text())
    return dict(
        line.split("=", 1)
        for line in out.splitlines()
        if "=" in line and not line.startswith("#")
    )


def _flags(host, hostvars):
    props = _render(host, hostvars)
    return props["auto.reconfigure"].lower(), props["promotable"].lower()


@pytest.mark.parametrize("host", EXPECTED)
def test_first_deploy(host):
    """Nothing has been overridden yet: the declared topology is used."""
    hostvars = _hostvars(upstream_primary="keyhole")
    assert _flags(host, hostvars) == EXPECTED[host]


@pytest.mark.parametrize("target", ["uniform", "untried", "unfurl"])
@pytest.mark.parametrize("host", EXPECTED)
def test_after_switchover_in_the_same_run(host, target):
    """Render with upstream_primary set to the new primary.

    TPA used to do this after a switchover, with `upstream` still the declared
    value. The settings must not depend on upstream_primary, so they stay the
    same.
    """
    hostvars = _hostvars(record_configured=True, upstream_primary=target)
    assert _flags(host, hostvars) == EXPECTED[host]


@pytest.mark.parametrize("host", EXPECTED)
def test_redeploy_after_switchover(host):
    """Redeploy after a switchover to uniform.

    A deploy then sees the live upstreams: keyhole and untried stream from
    uniform, while uniform keeps its configured upstream (keyhole), a cycle.
    The result must be the same as at first deploy, and rendering must not
    hang.
    """
    live = {"keyhole": "uniform", "untried": "uniform", "unfurl": "untried"}
    hostvars = _hostvars(
        live_upstream=live, record_configured=True, upstream_primary="uniform"
    )
    assert _flags(host, hostvars) == EXPECTED[host]


def test_cycle_without_configured_upstream_is_not_walked():
    """Even if configured_upstream were missing, no chain is followed."""
    live = {"keyhole": "uniform", "untried": "uniform", "unfurl": "untried"}
    hostvars = _hostvars(live_upstream=live, upstream_primary="uniform")
    # Must return, not hang (the autouse fixture turns a hang into a failure).
    assert _flags("unfurl", hostvars) == ("false", "false")


def test_witness_and_not_promotable_role():
    hostvars = _hostvars(upstream_primary="keyhole")
    assert _render("quake", hostvars)["promotable"].lower() == "false"

    hostvars["uniform"]["role"] = hostvars["uniform"]["role"] + ["efm-not-promotable"]
    assert _flags("uniform", hostvars) == ("true", "false")
