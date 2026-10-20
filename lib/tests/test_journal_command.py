#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# © Copyright EnterpriseDB UK Limited 2015-2026 - All rights reserved.

"""Tests for the tpaexec journal pretty-print command.

The command script lives at architectures/lib/commands/journal and is
normally invoked via the tpaexec dispatcher.  We import its internal
functions directly using importlib so we can unit-test them without
needing a live cluster.
"""

import importlib.machinery
import importlib.util
import json
import os
import sys
from datetime import datetime, timezone

import pytest

# ---------------------------------------------------------------------------
# Import the journal command script as a module.
# It has no .py extension (it's an executable), so we use importlib
# to load it by file path.
# ---------------------------------------------------------------------------

# Resolve the absolute path to the journal command script.  We go up
# from lib/tests/ to the repo root, then into architectures/lib/commands/.
_SCRIPT_PATH = os.path.normpath(
    os.path.join(
        os.path.dirname(os.path.abspath(__file__)),
        "..",
        "..",
        "architectures",
        "lib",
        "commands",
        "journal",
    )
)

# The script has no .py extension, so we must use SourceFileLoader
# explicitly — spec_from_file_location returns None for extensionless
# files since it can't auto-detect the file type.
_loader = importlib.machinery.SourceFileLoader("journal_cmd", _SCRIPT_PATH)
_spec = importlib.util.spec_from_loader("journal_cmd", _loader, origin=_SCRIPT_PATH)
journal_cmd = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(journal_cmd)


# POSIX TZ strings rather than names like "Asia/Kolkata": they need no zone
# database, which minimal containers and some CI images do not have.
INDIA = "IST-5:30"  # UTC+05:30, no daylight saving


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


def _make_entry(
    command,
    exit_code=0,
    timestamp="2026-03-17T14:00:00+00:00",
    duration=1.0,
    config_hash="abcdef1234567890",
    tpa_version="v24.0",
    python="3.12.0",
):
    """Helper to build a journal command entry dict."""
    return {
        "timestamp": timestamp,
        "command": command,
        "argv": [],
        "tpa_version": tpa_version,
        "python": python,
        "config_yml_sha256": config_hash,
        "exit_code": exit_code,
        "duration_seconds": duration,
    }


def _write_journal(path, entries, cluster_name="test-cluster"):
    """Write a journal file with an init line and command entries."""
    with open(path, "w") as f:
        init = {
            "event": "init",
            "cluster_name": cluster_name,
            "timestamp": "2026-03-17T13:00:00+00:00",
        }
        f.write(json.dumps(init) + "\n")
        for entry in entries:
            f.write(json.dumps(entry) + "\n")


@pytest.fixture(autouse=True)
def utc_by_default(set_timezone):
    """Most tests here use fixed +00:00 timestamps and read --since in
    local time, so pin the zone to UTC rather than inherit the machine's.
    Tests that care about a particular zone set their own."""
    set_timezone("UTC")


@pytest.fixture
def cluster_dir(tmp_path):
    """Create a minimal cluster directory with config.yml."""
    config = tmp_path / "config.yml"
    config.write_text("cluster_name: test-cluster\n")
    return tmp_path


@pytest.fixture
def journal_with_entries(cluster_dir):
    """Create a journal file with a mix of success and failure entries."""
    entries = [
        _make_entry("configure", timestamp="2026-03-17T14:00:00+00:00"),
        _make_entry("provision", timestamp="2026-03-17T14:01:00+00:00", duration=30.0),
        _make_entry("deploy", timestamp="2026-03-17T14:02:00+00:00", duration=312.7),
        _make_entry(
            "deploy",
            exit_code=2,
            timestamp="2026-03-17T16:00:00+00:00",
            duration=187.4,
            config_hash="ffff0000aaaabbbb",
        ),
        _make_entry(
            "ping",
            timestamp="2026-03-17T16:05:00+00:00",
            config_hash="ffff0000aaaabbbb",
        ),
    ]
    jf = str(cluster_dir / "tpaexec.log")
    _write_journal(jf, entries)
    return cluster_dir


# ---------------------------------------------------------------------------
# Tests for helper functions
# ---------------------------------------------------------------------------


class TestShortHash:
    """Verify hash truncation for display."""

    def test_truncates_to_8_chars(self):
        assert journal_cmd._short_hash("abcdef1234567890") == "abcdef12"

    def test_none_returns_dash(self):
        assert journal_cmd._short_hash(None) == "-"

    def test_short_hash_unchanged(self):
        """Hashes shorter than 8 chars are returned as-is."""
        assert journal_cmd._short_hash("abc") == "abc"


class TestFormatDuration:
    """Verify human-friendly duration formatting."""

    def test_seconds_only(self):
        assert journal_cmd._format_duration(1.2) == "1.2s"

    def test_zero(self):
        assert journal_cmd._format_duration(0) == "0.0s"

    def test_just_under_a_minute(self):
        assert journal_cmd._format_duration(59.9) == "59.9s"

    def test_exactly_one_minute(self):
        assert journal_cmd._format_duration(60) == "1m 00s"

    def test_minutes_and_seconds(self):
        assert journal_cmd._format_duration(312.7) == "5m 12s"


class TestBuildStatus:
    """Verify status string construction."""

    def test_success_no_change(self):
        assert journal_cmd._build_status(0, False) == ""

    def test_failed(self):
        assert journal_cmd._build_status(2, False) == "FAILED"

    def test_config_changed(self):
        assert journal_cmd._build_status(0, True) == "config changed"

    def test_failed_and_config_changed(self):
        """FAILED should come before config changed."""
        assert journal_cmd._build_status(2, True) == "FAILED, config changed"

    def test_interrupted(self):
        """-1 means tpaexec was killed before the command finished."""
        assert journal_cmd._build_status(-1, False) == "INTERRUPTED"

    def test_interrupted_is_not_also_failed(self):
        assert "FAILED" not in journal_cmd._build_status(-1, True)

    def test_tpa_version_changed(self):
        status = journal_cmd._build_status(0, False, ("v24.0", "v24.1"))
        assert status == "TPA v24.0 -> v24.1"

    def test_python_changed(self):
        status = journal_cmd._build_status(0, False, None, ("3.11.9", "3.12.1"))
        assert status == "Python 3.11.9 -> 3.12.1"

    def test_everything_at_once(self):
        status = journal_cmd._build_status(
            1, True, ("v24.0", "v24.1"), ("3.11.9", "3.12.1")
        )
        assert status == (
            "FAILED, config changed, TPA v24.0 -> v24.1, Python 3.11.9 -> 3.12.1"
        )


class TestFindChanges:
    """Verify change detection between consecutive entries."""

    def test_no_changes(self):
        entries = [_make_entry("a"), _make_entry("b")]
        changes = journal_cmd._find_changes(entries)
        assert all(v is None for e in entries for v in changes[id(e)].values())

    def test_first_entry_is_never_a_change(self):
        entries = [_make_entry("a", tpa_version="v1")]
        assert journal_cmd._find_changes(entries)[id(entries[0])]["tpa"] is None

    def test_tpa_and_python_changes_reported_once(self):
        a = _make_entry("a", tpa_version="v1", python="3.11.0")
        b = _make_entry("b", tpa_version="v2", python="3.12.0")
        c = _make_entry("c", tpa_version="v2", python="3.12.0")
        changes = journal_cmd._find_changes([a, b, c])
        assert changes[id(b)]["tpa"] == ("v1", "v2")
        assert changes[id(b)]["python"] == ("3.11.0", "3.12.0")
        assert changes[id(c)]["tpa"] is None
        assert changes[id(c)]["python"] is None

    def test_missing_value_is_not_a_change_and_keeps_previous(self):
        """An entry lacking a field must not hide a later real change."""
        a = _make_entry("a", tpa_version="v1")
        b = _make_entry("b")
        del b["tpa_version"]
        c = _make_entry("c", tpa_version="v1")
        d = _make_entry("d", tpa_version="v2")
        changes = journal_cmd._find_changes([a, b, c, d])
        assert changes[id(b)]["tpa"] is None
        assert changes[id(c)]["tpa"] is None
        assert changes[id(d)]["tpa"] == ("v1", "v2")


class TestParseSince:
    """Verify date parsing for the --since option."""

    def test_date_only(self):
        dt = journal_cmd._parse_since("2026-03-17")
        assert dt is not None
        assert dt.year == 2026
        assert dt.month == 3
        assert dt.day == 17
        assert dt.hour == 0
        assert dt.minute == 0

    def test_date_and_time(self):
        dt = journal_cmd._parse_since("2026-03-17T14:30")
        assert dt is not None
        assert dt.hour == 14
        assert dt.minute == 30

    def test_invalid_format(self):
        assert journal_cmd._parse_since("not-a-date") is None

    def test_partial_date(self):
        assert journal_cmd._parse_since("2026-03") is None

    def test_result_is_timezone_aware(self):
        assert journal_cmd._parse_since("2026-03-17").tzinfo is not None

    def test_read_as_local_time(self, set_timezone):
        """14:30 in India is 09:00 UTC, whatever the entries were written in."""
        set_timezone(INDIA)
        dt = journal_cmd._parse_since("2026-03-17T14:30")
        assert dt.utcoffset().total_seconds() == 5.5 * 3600
        assert dt.astimezone(timezone.utc) == datetime(
            2026, 3, 17, 9, 0, tzinfo=timezone.utc
        )


class TestEntryTime:
    """Verify how journal timestamps are turned into datetimes."""

    def test_offset_is_honoured(self):
        when = journal_cmd._entry_time({"timestamp": "2026-03-17T14:00:00+05:30"})
        assert when == datetime(2026, 3, 17, 8, 30, tzinfo=timezone.utc)

    def test_entry_with_a_zero_utc_offset_is_read(self):
        when = journal_cmd._entry_time({"timestamp": "2026-03-17T14:00:00+00:00"})
        assert when == datetime(2026, 3, 17, 14, 0, tzinfo=timezone.utc)

    def test_microseconds(self):
        when = journal_cmd._entry_time(
            {"timestamp": "2026-03-17T14:00:00.123456-08:00"}
        )
        assert when.microsecond == 123456

    def test_no_offset_means_local_time(self, set_timezone):
        set_timezone(INDIA)
        when = journal_cmd._entry_time({"timestamp": "2026-03-17T14:30:00"})
        assert when == datetime(2026, 3, 17, 9, 0, tzinfo=timezone.utc)

    @pytest.mark.parametrize(
        "entry",
        [
            {},
            {"timestamp": ""},
            {"timestamp": "garbage"},
            {"timestamp": None},
            {"timestamp": 5},
        ],
    )
    def test_unreadable_is_none(self, entry):
        assert journal_cmd._entry_time(entry) is None


# ---------------------------------------------------------------------------
# Tests for _print_journal output
# ---------------------------------------------------------------------------


class TestPrintJournal:
    """Verify the formatted table output of _print_journal.

    Uses capsys to capture stdout and check the output content.
    """

    def _run(self, cluster_dir, argv=None):
        """Helper to run _print_journal with given args."""
        args = journal_cmd._parse_args(argv or [])
        journal_cmd._print_journal(str(cluster_dir), args)

    def test_basic_output(self, journal_with_entries, capsys):
        """Default output should show cluster name and all entries."""
        self._run(journal_with_entries)
        out = capsys.readouterr().out
        assert "Cluster: test-cluster" in out
        assert "configure" in out
        assert "provision" in out
        assert "deploy" in out
        assert "ping" in out

    def test_failed_filter(self, journal_with_entries, capsys):
        """--failed should show only the failed deploy entry."""
        self._run(journal_with_entries, ["--failed"])
        out = capsys.readouterr().out
        assert "FAILED" in out
        assert "configure" not in out
        assert "ping" not in out
        # The failed deploy should be present.
        lines = [l for l in out.splitlines() if "deploy" in l]
        assert len(lines) == 1

    def test_command_filter(self, journal_with_entries, capsys):
        """--command should show only matching entries."""
        self._run(journal_with_entries, ["--command", "deploy"])
        out = capsys.readouterr().out
        # Two deploy entries (one success, one failure).
        lines = [l for l in out.splitlines() if "deploy" in l]
        assert len(lines) == 2
        # No configure or ping entries in the output.
        assert "configure" not in out
        assert "ping" not in out

    def test_since_filter(self, journal_with_entries, capsys):
        """--since should exclude entries before the given time."""
        self._run(journal_with_entries, ["--since", "2026-03-17T16:00"])
        out = capsys.readouterr().out
        # Only the 16:00 deploy and 16:05 ping should appear.
        assert "configure" not in out
        assert "provision" not in out
        lines = [l for l in out.splitlines() if "deploy" in l or "ping" in l]
        assert len(lines) == 2

    def test_since_is_read_in_local_time(
        self, journal_with_entries, capsys, set_timezone
    ):
        """21:30 in India is 16:00 UTC, so this keeps the same two entries
        that '--since 2026-03-17T16:00' keeps when the zone is UTC."""
        set_timezone(INDIA)
        self._run(journal_with_entries, ["--since", "2026-03-17T21:30"])
        out = capsys.readouterr().out
        lines = [l for l in out.splitlines() if "deploy" in l or "ping" in l]
        assert len(lines) == 2
        assert "configure" not in out
        assert "provision" not in out

    def test_since_compares_instants_not_strings(self, cluster_dir, capsys):
        """Entries with different offsets must be compared as instants.

        The first entry (01:30 at +02:00) is 23:30 UTC on the 24th. The
        second (01:10 at +01:00) is 00:10 UTC on the 25th, so it is the
        later one although its text sorts earlier.  --since 00:00 UTC on
        the 25th must keep only the second.  Comparing the first 16
        characters as strings would keep both.
        """
        jf = str(cluster_dir / "tpaexec.log")
        _write_journal(
            jf,
            [
                _make_entry("first", timestamp="2026-10-25T01:30:00+02:00"),
                _make_entry("second", timestamp="2026-10-25T01:10:00+01:00"),
            ],
        )
        self._run(cluster_dir, ["--since", "2026-10-25T00:00"])
        out = capsys.readouterr().out
        assert "second" in out
        assert "first" not in out

    def test_date_column_is_the_entries_own_local_time(self, cluster_dir, capsys):
        """The table shows the time as written, so it lines up with the
        ansible.log of the machine that ran the command."""
        jf = str(cluster_dir / "tpaexec.log")
        _write_journal(
            jf, [_make_entry("deploy", timestamp="2026-03-17T14:00:00+05:30")]
        )
        self._run(cluster_dir)
        assert "2026-03-17 14:00" in capsys.readouterr().out

    def test_since_drops_entries_with_unreadable_timestamps(self, cluster_dir, capsys):
        jf = str(cluster_dir / "tpaexec.log")
        _write_journal(
            jf,
            [
                _make_entry("readable", timestamp="2026-03-17T14:00:00+00:00"),
                _make_entry("garbled", timestamp="not-a-time"),
            ],
        )
        self._run(cluster_dir, ["--since", "2026-03-01"])
        out = capsys.readouterr().out
        assert "readable" in out
        assert "garbled" not in out

    def test_last_filter(self, journal_with_entries, capsys):
        """--last N should show only the last N entries."""
        self._run(journal_with_entries, ["--last", "2"])
        out = capsys.readouterr().out
        # Last two entries are the failed deploy and ping.
        assert "configure" not in out
        assert "provision" not in out

    def test_combined_filters(self, journal_with_entries, capsys):
        """Filters should compose: --command deploy --failed --last 1."""
        self._run(
            journal_with_entries, ["--command", "deploy", "--failed", "--last", "1"]
        )
        out = capsys.readouterr().out
        lines = [l for l in out.splitlines() if "deploy" in l]
        assert len(lines) == 1
        assert "FAILED" in out

    def test_json_output(self, journal_with_entries, capsys):
        """--json should output raw JSONL, one object per line."""
        self._run(journal_with_entries, ["--json"])
        out = capsys.readouterr().out
        lines = [l for l in out.strip().splitlines() if l.strip()]
        # 5 command entries (no init line in output).
        assert len(lines) == 5
        # Each line should be valid JSON with a "command" key.
        for line in lines:
            entry = json.loads(line)
            assert "command" in entry

    def test_json_with_filter(self, journal_with_entries, capsys):
        """--json combined with --failed should output filtered JSONL."""
        self._run(journal_with_entries, ["--json", "--failed"])
        out = capsys.readouterr().out
        lines = [l for l in out.strip().splitlines() if l.strip()]
        assert len(lines) == 1
        entry = json.loads(lines[0])
        assert entry["exit_code"] == 2

    def test_config_change_detection(self, journal_with_entries, capsys):
        """When config hash changes, 'config changed' should appear."""
        self._run(journal_with_entries)
        out = capsys.readouterr().out
        assert "config changed" in out
        # Should appear only once — on the first entry with the new hash.
        assert out.count("config changed") == 1

    def test_tpa_and_python_change_shown_in_table(self, cluster_dir, capsys):
        jf = str(cluster_dir / "tpaexec.log")
        _write_journal(
            jf,
            [
                _make_entry("provision", tpa_version="v24.0", python="3.11.9"),
                _make_entry("deploy", tpa_version="v24.1", python="3.12.1"),
                _make_entry("deploy", tpa_version="v24.1", python="3.12.1"),
            ],
        )
        self._run(cluster_dir)
        out = capsys.readouterr().out
        assert out.count("TPA v24.0 -> v24.1") == 1
        assert out.count("Python 3.11.9 -> 3.12.1") == 1

    def test_change_attributed_correctly_under_filter(self, cluster_dir, capsys):
        """A filter must neither hide a change nor pin it on another entry.

        The upgrade happens on the provision between two deploys.  With
        --command deploy only the second deploy is the first run on the
        new version, but the change was recorded at the provision, so it
        is not reported against a deploy.  --last 1 must still not
        invent a change for an entry whose predecessor was hidden.
        """
        jf = str(cluster_dir / "tpaexec.log")
        _write_journal(
            jf,
            [
                _make_entry("deploy", tpa_version="v24.0"),
                _make_entry("provision", tpa_version="v24.1"),
                _make_entry("deploy", tpa_version="v24.1"),
            ],
        )
        self._run(cluster_dir, ["--command", "deploy"])
        assert "TPA v24.0" not in capsys.readouterr().out
        self._run(cluster_dir, ["--last", "1"])
        assert "TPA v24.0" not in capsys.readouterr().out
        self._run(cluster_dir, ["--last", "2"])
        assert "TPA v24.0 -> v24.1" in capsys.readouterr().out

    def test_json_output_has_no_change_annotations(self, cluster_dir, capsys):
        """--json must stay the raw entries, with no extra keys."""
        jf = str(cluster_dir / "tpaexec.log")
        _write_journal(
            jf,
            [_make_entry("a", tpa_version="v1"), _make_entry("b", tpa_version="v2")],
        )
        self._run(cluster_dir, ["--json"])
        for line in capsys.readouterr().out.strip().splitlines():
            assert set(json.loads(line)) == set(_make_entry("x"))

    def test_interrupted_entry_in_table_and_failed_filter(self, cluster_dir, capsys):
        jf = str(cluster_dir / "tpaexec.log")
        _write_journal(jf, [_make_entry("deploy", exit_code=-1), _make_entry("deploy")])
        self._run(cluster_dir)
        out = capsys.readouterr().out
        assert "INTERRUPTED" in out
        assert "FAILED" not in out
        self._run(cluster_dir, ["--failed"])
        out = capsys.readouterr().out
        assert out.count("deploy") == 1
        assert "INTERRUPTED" in out

    def test_missing_journal(self, cluster_dir, capsys):
        """Missing tpaexec.log should print a helpful message and exit."""
        with pytest.raises(SystemExit) as exc_info:
            self._run(cluster_dir)
        assert exc_info.value.code == 1
        out = capsys.readouterr().out
        assert "No journal found" in out
        assert "test-cluster" in out

    def test_no_commands(self, cluster_dir, capsys):
        """A journal with only an init line should say no commands."""
        jf = str(cluster_dir / "tpaexec.log")
        _write_journal(jf, [])
        self._run(cluster_dir)
        out = capsys.readouterr().out
        assert "No commands recorded" in out

    def test_no_init_line_uses_config(self, cluster_dir, capsys):
        """A journal without an init line should fall back to config.yml
        for the cluster name."""
        jf = str(cluster_dir / "tpaexec.log")
        # Write entries directly without an init line.
        with open(jf, "w") as f:
            f.write(json.dumps(_make_entry("deploy")) + "\n")
        self._run(cluster_dir)
        out = capsys.readouterr().out
        # Should use cluster_name from config.yml.
        assert "test-cluster" in out

    def test_failed_no_results(self, cluster_dir, capsys):
        """--failed with no failures should show 'No failed commands'."""
        jf = str(cluster_dir / "tpaexec.log")
        _write_journal(jf, [_make_entry("deploy")])
        self._run(cluster_dir, ["--failed"])
        out = capsys.readouterr().out
        assert "No failed commands recorded" in out

    def test_damaged_lines_are_skipped(self, cluster_dir, capsys):
        """A cut-off or non-object line must not hide the rest.

        The journal may be rotated or trimmed by hand, and a write can
        be interrupted, so a bad line is skipped with a warning rather
        than aborting with a traceback.
        """
        jf = str(cluster_dir / "tpaexec.log")
        _write_journal(jf, [_make_entry("provision")])
        with open(jf, "a") as f:
            f.write('{"timestamp": "2026-03-17T14:0\n')
            f.write("42\n")
            f.write(json.dumps(_make_entry("deploy")) + "\n")
        self._run(cluster_dir)
        captured = capsys.readouterr()
        assert "provision" in captured.out
        assert "deploy" in captured.out
        assert "skipped 2 unreadable line(s)" in captured.err


# ---------------------------------------------------------------------------
# Tests for terminal truncation
# ---------------------------------------------------------------------------


class TestTerminalLimit:
    """Verify the default terminal limit behaviour.

    When stdout is a terminal and no filters are specified, output
    is capped at DEFAULT_TERMINAL_LIMIT entries with a message.
    """

    def test_truncation_when_over_limit(self, cluster_dir, capsys, monkeypatch):
        """More than DEFAULT_TERMINAL_LIMIT entries should be truncated
        when stdout is a terminal and no filters are active."""
        # Create a journal with more entries than the limit.
        count = journal_cmd.DEFAULT_TERMINAL_LIMIT + 10
        entries = [
            _make_entry(
                "ping", timestamp=f"2026-03-17T{14 + i // 60:02d}:{i % 60:02d}:00+00:00"
            )
            for i in range(count)
        ]
        jf = str(cluster_dir / "tpaexec.log")
        _write_journal(jf, entries)

        # Pretend stdout is a terminal.
        monkeypatch.setattr(sys.stdout, "isatty", lambda: True)

        args = journal_cmd._parse_args([])
        journal_cmd._print_journal(str(cluster_dir), args)
        out = capsys.readouterr().out

        assert f"Showing last {journal_cmd.DEFAULT_TERMINAL_LIMIT}" in out
        assert f"of {count} entries" in out
        # Verify exactly DEFAULT_TERMINAL_LIMIT data rows were printed.
        ping_lines = [l for l in out.splitlines() if "ping" in l and "---" not in l]
        assert len(ping_lines) == journal_cmd.DEFAULT_TERMINAL_LIMIT

    def test_no_truncation_with_filter(self, cluster_dir, capsys, monkeypatch):
        """When a filter is active, no truncation should occur even
        if stdout is a terminal."""
        count = journal_cmd.DEFAULT_TERMINAL_LIMIT + 10
        entries = [
            _make_entry(
                "ping", timestamp=f"2026-03-17T{14 + i // 60:02d}:{i % 60:02d}:00+00:00"
            )
            for i in range(count)
        ]
        jf = str(cluster_dir / "tpaexec.log")
        _write_journal(jf, entries)

        monkeypatch.setattr(sys.stdout, "isatty", lambda: True)

        # --command is a filter, so no truncation.
        args = journal_cmd._parse_args(["--command", "ping"])
        journal_cmd._print_journal(str(cluster_dir), args)
        out = capsys.readouterr().out

        assert "Showing last" not in out
        # All entries should be present (count lines with "ping").
        ping_lines = [l for l in out.splitlines() if "ping" in l and "---" not in l]
        assert len(ping_lines) == count

    def test_no_truncation_when_piped(self, cluster_dir, capsys, monkeypatch):
        """When stdout is not a terminal (piped), no truncation should
        occur regardless of entry count."""
        count = journal_cmd.DEFAULT_TERMINAL_LIMIT + 10
        entries = [
            _make_entry(
                "ping", timestamp=f"2026-03-17T{14 + i // 60:02d}:{i % 60:02d}:00+00:00"
            )
            for i in range(count)
        ]
        jf = str(cluster_dir / "tpaexec.log")
        _write_journal(jf, entries)

        # stdout is not a terminal (default in pytest).
        monkeypatch.setattr(sys.stdout, "isatty", lambda: False)

        args = journal_cmd._parse_args([])
        journal_cmd._print_journal(str(cluster_dir), args)
        out = capsys.readouterr().out

        assert "Showing last" not in out
        ping_lines = [l for l in out.splitlines() if "ping" in l and "---" not in l]
        assert len(ping_lines) == count
