#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# © Copyright EnterpriseDB UK Limited 2015-2026 - All rights reserved.

"""Shared test fixtures."""

import time

import pytest


@pytest.fixture
def set_timezone(monkeypatch):
    """Return a function that switches the process's local time zone.

    The command journal records and reads local time, so tests that
    depend on a particular zone must pin it instead of inheriting the
    machine's.  The previous setting is restored afterwards.
    """
    if not hasattr(time, "tzset"):
        pytest.skip("time.tzset() is not available on this platform")

    def _set(name):
        monkeypatch.setenv("TZ", name)
        time.tzset()

    yield _set

    monkeypatch.undo()
    time.tzset()
