#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# © Copyright EnterpriseDB UK Limited 2015-2026 - All rights reserved.

import pytest
from ..filter_plugins.bdr import bdr_node_kind


@pytest.mark.parametrize(
    "role,expected",
    [
        (["bdr"], "data"),
        (["bdr", "witness"], "witness"),
        (["bdr", "subscriber-only"], "subscriber-only"),
        (["bdr", "readonly"], "standby"),
        (["bdr", "readonly", "subscriber-only"], "subscriber-only"),
    ],
)
def test_bdr_node_kind(role, expected):
    """
    Test that bdr_node_kind returns the real PGD node_kind value for each
    combination of roles, in particular that a bdr+readonly (logical
    standby) instance yields "standby", not "data" -- this is the value
    passed as-is to bdr.create_node()/bdr.alter_node_kind() at deploy time.
    """

    assert bdr_node_kind(role) == expected
