#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# © Copyright EnterpriseDB UK Limited 2015-2026 - All rights reserved.

import json
import os
import subprocess
import sys
import time

import pytest

from tpaexec.journal import (
    MASK,
    compute_config_hash,
    read_cluster_name,
    redact_argv,
    write_entry,
)

# POSIX TZ strings rather than names like "Asia/Kolkata": they need no zone
# database, which minimal containers and some CI images do not have.
INDIA = "IST-5:30"  # UTC+05:30, no daylight saving
PACIFIC_STANDARD = "PST8"  # UTC-08:00
LONDON = "GMT0BST,M3.5.0/1,M10.5.0/2"  # UTC+00:00, +01:00 in summer


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
def cluster_dir(tmp_path):
    """Create a minimal cluster directory with a config.yml.

    Most tests need a directory that looks enough like a real cluster
    for compute_config_hash() and read_cluster_name() to work.
    """
    config = tmp_path / "config.yml"
    config.write_text("architecture: PGD-S\ncluster_name: test\n")
    return tmp_path


@pytest.fixture
def journal_file(cluster_dir):
    """Return the path where the journal would be written.

    The file does not exist yet — write_entry() creates it on first use.
    """
    return str(cluster_dir / "tpaexec.log")


def _read_command_entries(journal_file):
    """Read all command entries from a journal, skipping the init line.

    Helper used by tests that only care about command entries and
    don't want to account for the init line offset in every assertion.
    """
    with open(journal_file) as f:
        lines = f.readlines()
    return [json.loads(line) for line in lines if '"event"' not in line]


# ---------------------------------------------------------------------------
# Tests for read_cluster_name()
# ---------------------------------------------------------------------------


class TestReadClusterName:
    """Verify extraction of cluster_name from config.yml."""

    def test_reads_cluster_name(self, cluster_dir):
        """Should extract the cluster_name value from config.yml."""
        assert read_cluster_name(str(cluster_dir)) == "test"

    def test_returns_none_when_missing(self, tmp_path):
        """No config.yml means no cluster name — should return None."""
        assert read_cluster_name(str(tmp_path)) is None

    def test_returns_none_when_no_cluster_name_key(self, tmp_path):
        """config.yml exists but has no cluster_name key."""
        config = tmp_path / "config.yml"
        config.write_text("architecture: PGD-S\n")
        assert read_cluster_name(str(tmp_path)) is None

    def test_handles_quoted_values(self, tmp_path):
        """cluster_name may be quoted in YAML — quotes should be stripped."""
        config = tmp_path / "config.yml"
        config.write_text("cluster_name: 'my-cluster'\n")
        assert read_cluster_name(str(tmp_path)) == "my-cluster"

    def test_handles_double_quoted_values(self, tmp_path):
        """Double-quoted cluster_name should also be stripped."""
        config = tmp_path / "config.yml"
        config.write_text('cluster_name: "my-cluster"\n')
        assert read_cluster_name(str(tmp_path)) == "my-cluster"


# ---------------------------------------------------------------------------
# Tests for compute_config_hash()
# ---------------------------------------------------------------------------


class TestComputeConfigHash:
    """Verify that config.yml hashing produces stable, correct results."""

    def test_returns_sha256_hex(self, cluster_dir):
        """Hash should be a 64-character lowercase hex string."""
        h = compute_config_hash(str(cluster_dir))
        assert h is not None
        assert len(h) == 64
        assert all(c in "0123456789abcdef" for c in h)

    def test_returns_none_when_missing(self, tmp_path):
        """No config.yml means no hash — should return None, not raise."""
        assert compute_config_hash(str(tmp_path)) is None

    def test_hash_changes_on_edit(self, cluster_dir):
        """Modifying config.yml must produce a different hash."""
        h1 = compute_config_hash(str(cluster_dir))
        config = cluster_dir / "config.yml"
        config.write_text("architecture: M1\ncluster_name: changed\n")
        h2 = compute_config_hash(str(cluster_dir))
        assert h1 != h2

    def test_hash_stable_for_same_content(self, cluster_dir):
        """Repeated reads of the same file must produce identical hashes."""
        h1 = compute_config_hash(str(cluster_dir))
        h2 = compute_config_hash(str(cluster_dir))
        assert h1 == h2


# ---------------------------------------------------------------------------
# Tests for write_entry()
# ---------------------------------------------------------------------------


class TestInitEntry:
    """Verify the automatic init line written on first journal use."""

    def test_first_write_creates_init_line(self, journal_file):
        """The very first line in a new journal should be an init entry."""
        write_entry(
            journal_file,
            "deploy",
            [],
            "v24.0",
            "3.12.0",
            0,
            1000.0,
            1060.0,
        )
        with open(journal_file) as f:
            init = json.loads(f.readline())
        assert init["event"] == "init"
        assert init["cluster_name"] == "test"
        assert "timestamp" in init

    def test_init_line_written_only_once(self, journal_file):
        """Subsequent writes must not add another init line."""
        for i in range(3):
            write_entry(
                journal_file,
                f"cmd{i}",
                [],
                "v24.0",
                "3.12.0",
                0,
                1000.0 + i,
                1001.0 + i,
            )
        with open(journal_file) as f:
            lines = f.readlines()
        # 1 init + 3 commands = 4 lines total.
        init_lines = [l for l in lines if '"event"' in l]
        assert len(init_lines) == 1

    def test_init_cluster_name_none_without_config(self, tmp_path):
        """If config.yml is missing, init should still be written
        with cluster_name set to null."""
        jf = str(tmp_path / "tpaexec.log")
        write_entry(
            jf,
            "configure",
            ["--help"],
            "v24.0",
            "3.12.0",
            0,
            1000.0,
            1000.5,
        )
        with open(jf) as f:
            init = json.loads(f.readline())
        assert init["event"] == "init"
        assert init["cluster_name"] is None


# ---------------------------------------------------------------------------
# Tests for write_entry()
# ---------------------------------------------------------------------------


class TestWriteEntry:
    """Verify the structure and behaviour of journal command entries.

    These tests use _read_command_entries() to skip the init line
    and focus on the command entries themselves.
    """

    def test_creates_journal_file(self, journal_file):
        """First write_entry() call should create the file."""
        assert not os.path.exists(journal_file)
        write_entry(
            journal_file,
            "configure",
            ["--architecture", "PGD-S"],
            "v24.0",
            "3.12.0",
            0,
            1000.0,
            1002.5,
        )
        assert os.path.exists(journal_file)

    def test_entry_is_valid_jsonl(self, journal_file):
        """Each line must be a self-contained JSON object."""
        write_entry(
            journal_file,
            "deploy",
            [],
            "v24.0",
            "3.12.0",
            0,
            1000.0,
            1060.0,
        )
        entries = _read_command_entries(journal_file)
        assert len(entries) == 1
        assert isinstance(entries[0], dict)

    def test_entry_fields(self, journal_file):
        """Verify all expected fields are present with correct values."""
        write_entry(
            journal_file,
            "provision",
            ["-vv"],
            "v24.0-5-gabcdef",
            "3.13.0",
            0,
            1709000000.0,
            1709000030.0,
        )
        entry = _read_command_entries(journal_file)[0]

        assert entry["command"] == "provision"
        assert entry["argv"] == ["-vv"]
        assert entry["tpa_version"] == "v24.0-5-gabcdef"
        assert entry["python"] == "3.13.0"
        assert entry["exit_code"] == 0
        assert entry["duration_seconds"] == pytest.approx(30.0)
        assert entry["config_yml_sha256"] is not None
        assert "timestamp" in entry

    def test_timestamp_is_iso_format(self, journal_file, set_timezone):
        """Timestamp must be ISO 8601, in local time, with its UTC offset."""
        set_timezone(INDIA)
        write_entry(
            journal_file,
            "deploy",
            [],
            "v24.0",
            "3.12.0",
            0,
            1709000000.0,
            1709000001.0,
        )
        entry = _read_command_entries(journal_file)[0]
        # 1709000000 is 2024-02-27 02:13:20 UTC, which is 07:43:20 in India.
        assert entry["timestamp"] == "2024-02-27T07:43:20+05:30"

    def test_timestamp_with_negative_offset(self, journal_file, set_timezone):
        set_timezone(PACIFIC_STANDARD)
        write_entry(
            journal_file, "deploy", [], "v24.0", "3.12.0", 0, 1709000000.0, 1709000001.0
        )
        entry = _read_command_entries(journal_file)[0]
        assert entry["timestamp"] == "2024-02-26T18:13:20-08:00"

    def test_timestamp_is_unambiguous_across_dst_change(
        self, journal_file, set_timezone
    ):
        """The repeated hour when clocks go back must stay distinguishable.

        Europe/London leaves summer time on 2026-10-25 at 02:00 BST, so
        01:30 happens twice.  The two instants below are an hour apart
        and must carry different offsets.
        """
        set_timezone(LONDON)
        first = 1792888200.0  # 2026-10-25 00:30:00 UTC = 01:30 BST (+01:00)
        second = first + 3600  # 2026-10-25 01:30:00 UTC = 01:30 GMT (+00:00)
        for start in (first, second):
            write_entry(
                journal_file, "deploy", [], "v24.0", "3.12.0", 0, start, start + 1
            )
        stamps = [e["timestamp"] for e in _read_command_entries(journal_file)]
        assert stamps == ["2026-10-25T01:30:00+01:00", "2026-10-25T01:30:00+00:00"]

    def test_init_entry_has_offset(self, journal_file, set_timezone):
        set_timezone(INDIA)
        write_entry(
            journal_file, "deploy", [], "v24.0", "3.12.0", 0, 1709000000.0, 1709000001.0
        )
        with open(journal_file) as f:
            init = json.loads(f.readline())
        assert init["event"] == "init"
        assert init["timestamp"].endswith("+05:30")

    def test_nonzero_exit_code(self, journal_file):
        """Failed commands should record their non-zero exit code."""
        write_entry(
            journal_file,
            "deploy",
            [],
            "v24.0",
            "3.12.0",
            2,
            1000.0,
            1500.0,
        )
        entry = _read_command_entries(journal_file)[0]
        assert entry["exit_code"] == 2

    def test_duration_rounds_to_one_decimal(self, journal_file):
        """Duration should be rounded to one decimal place to avoid
        false precision from floating-point arithmetic."""
        write_entry(
            journal_file,
            "ping",
            [],
            "v24.0",
            "3.12.0",
            0,
            1000.0,
            1001.1234,
        )
        entry = _read_command_entries(journal_file)[0]
        assert entry["duration_seconds"] == pytest.approx(1.1)

    def test_appends_multiple_entries(self, journal_file):
        """Successive writes must append, not overwrite — one command
        entry per write_entry() call."""
        for i in range(3):
            write_entry(
                journal_file,
                f"cmd{i}",
                [],
                "v24.0",
                "3.12.0",
                0,
                1000.0 + i,
                1001.0 + i,
            )
        entries = _read_command_entries(journal_file)
        assert len(entries) == 3
        for i, entry in enumerate(entries):
            assert entry["command"] == f"cmd{i}"

    def test_config_hash_none_without_config(self, tmp_path):
        """When there's no config.yml, the hash field should be null."""
        jf = str(tmp_path / "tpaexec.log")
        write_entry(
            jf,
            "configure",
            ["--help"],
            "v24.0",
            "3.12.0",
            0,
            1000.0,
            1000.5,
        )
        entry = _read_command_entries(jf)[0]
        assert entry["config_yml_sha256"] is None

    def test_config_hash_reflects_change(self, cluster_dir, journal_file):
        """If config.yml is modified between two writes, the recorded
        hashes must differ — this is the key change-detection mechanism."""
        write_entry(
            journal_file,
            "deploy",
            [],
            "v24.0",
            "3.12.0",
            0,
            1000.0,
            1060.0,
        )
        # Modify config.yml between the two journal writes.
        config = cluster_dir / "config.yml"
        config.write_text("architecture: M1\ncluster_name: changed\n")
        write_entry(
            journal_file,
            "deploy",
            [],
            "v24.0",
            "3.12.0",
            0,
            2000.0,
            2060.0,
        )
        entries = _read_command_entries(journal_file)
        assert entries[0]["config_yml_sha256"] != entries[1]["config_yml_sha256"]


# ---------------------------------------------------------------------------
# Tests for the CLI entry point (main)
# ---------------------------------------------------------------------------


class TestCLI:
    """Test journal.py when invoked as a standalone script.

    This mirrors how bin/tpaexec calls journal.py — as a subprocess
    run in the cluster directory, so that failures are isolated from
    the main tpaexec process.  The script takes no path: it writes
    ./tpaexec.log in its working directory.
    """

    SCRIPT = os.path.join(os.path.dirname(__file__), "..", "tpaexec", "journal.py")

    def _run(self, cwd, *args, **kwargs):
        return subprocess.run(
            [sys.executable, self.SCRIPT, *args], cwd=cwd, capture_output=True, **kwargs
        )

    def test_cli_creates_entry(self, cluster_dir, journal_file):
        """Running journal.py with valid args should create an init line
        followed by a valid command entry."""
        self._run(
            cluster_dir,
            "deploy",
            "0",
            "1000.0",
            "1060.0",
            "v24.0",
            "3.12.0",
            "--some-arg",
            check=True,
        )
        # First line should be the init entry.
        with open(journal_file) as f:
            init = json.loads(f.readline())
        assert init["event"] == "init"
        assert init["cluster_name"] == "test"
        # Command entry follows the init line.
        entry = _read_command_entries(journal_file)[0]
        assert entry["command"] == "deploy"
        assert entry["argv"] == ["--some-arg"]
        assert entry["exit_code"] == 0
        # config.yml in the working directory was hashed.
        assert entry["config_yml_sha256"] == compute_config_hash(str(cluster_dir))

    def test_cli_missing_args_fails(self, cluster_dir):
        """Calling journal.py with no arguments should exit non-zero."""
        assert self._run(cluster_dir).returncode != 0

    def test_cli_too_few_args_fails(self, cluster_dir, journal_file):
        """Dropping any of the fixed arguments is an error, not a guess."""
        result = self._run(cluster_dir, "deploy", "0", "1000.0", "1060.0", "v24.0")
        assert result.returncode != 0
        assert not os.path.exists(journal_file)

    def test_cli_writes_only_into_its_working_directory(self, cluster_dir, tmp_path):
        """The journal goes in the cwd, whatever else is lying around."""
        elsewhere = tmp_path / "elsewhere"
        elsewhere.mkdir()
        self._run(
            elsewhere,
            "deploy",
            "0",
            "1000.0",
            "1060.0",
            "v24.0",
            "3.12.0",
            check=True,
        )
        assert (elsewhere / "tpaexec.log").exists()
        assert not (cluster_dir / "tpaexec.log").exists()
        # No config.yml there, so no hash and no cluster name.
        entry = _read_command_entries(str(elsewhere / "tpaexec.log"))[0]
        assert entry["config_yml_sha256"] is None

    def test_cli_cannot_be_pointed_at_another_file(self, cluster_dir, tmp_path):
        """A path on the command line is not a way to choose the file.

        The first argument is the command name, so a path given there
        makes the arguments that follow fail to parse, and nothing is
        written at the path that was named.
        """
        target = tmp_path / "victim.txt"
        result = self._run(
            cluster_dir,
            str(target),
            "deploy",
            "0",
            "1000.0",
            "1060.0",
            "v24.0",
            "3.12.0",
        )
        assert result.returncode != 0
        assert not target.exists()


# ---------------------------------------------------------------------------
# Tests for redacting secrets from argv
# ---------------------------------------------------------------------------


class TestRedactArgv:
    """Secrets passed through to ansible-playbook must not be journaled."""

    def test_plain_args_unchanged(self):
        argv = ["-vv", "--included-tasks=ssh", "some-dir"]
        assert redact_argv(argv) == argv

    def test_empty(self):
        assert redact_argv([]) == []

    def test_non_secret_extra_var_kept(self):
        """Useful troubleshooting values like deploy_hosts survive."""
        argv = ["-e", "deploy_hosts=keeper,quaver"]
        assert redact_argv(argv) == argv

    @pytest.mark.parametrize(
        "key",
        [
            "db_password",
            "edb_repo_token",
            "api_SECRET",
            "ssh_key",
            "auth",
            "credential",
        ],
    )
    def test_secret_looking_key_masked(self, key):
        assert redact_argv(["-e", f"{key}=hunter2"]) == ["-e", f"{key}={MASK}"]

    def test_only_secret_pairs_masked_in_multi_pair_value(self):
        out = redact_argv(["-e", "a=1 db_password=hunter2 b=2"])
        assert out == ["-e", f"a=1 db_password={MASK} b=2"]

    def test_quoted_value_with_spaces(self):
        out = redact_argv(["-e", "x_password='two words' ok=yes"])
        assert out == ["-e", f"x_password={MASK} ok=yes"]
        assert "two" not in " ".join(out)

    def test_bare_word_masked(self):
        """A word with no key cannot be attributed, so it is masked."""
        assert redact_argv(["-e", "hunter2"]) == ["-e", MASK]

    def test_at_file_kept(self):
        argv = ["-e", "@secrets.yml"]
        assert redact_argv(argv) == argv

    def test_joined_spellings(self):
        assert redact_argv(["--extra-vars=pw_token=abc"]) == [
            f"--extra-vars=pw_token={MASK}"
        ]
        assert redact_argv(["-epw_token=abc"]) == [f"-epw_token={MASK}"]
        assert redact_argv(["--extra-vars", "pw_token=abc"]) == [
            "--extra-vars",
            f"pw_token={MASK}",
        ]

    def test_json_masked_by_key_recursively(self):
        raw = '{"deploy_hosts": "a", "db": {"password": "x", "port": 5432}, "l": [{"token": "t"}]}'
        out = redact_argv(["-e", raw])
        assert json.loads(out[1]) == {
            "deploy_hosts": "a",
            "db": {"password": MASK, "port": 5432},
            "l": [{"token": MASK}],
        }

    def test_unparseable_json_masked_entirely(self):
        assert redact_argv(["-e", '{"password": "x"']) == ["-e", MASK]

    def test_unbalanced_quotes_masked_entirely(self):
        assert redact_argv(["-e", "x_password='oops"]) == ["-e", MASK]

    def test_ad_hoc_args_always_masked(self):
        assert redact_argv(["all", "-a", "mysql -pSECRET"]) == ["all", "-a", MASK]
        assert redact_argv(["--args=mysql -pSECRET"]) == [f"--args={MASK}"]
        assert redact_argv(["-ashell SECRET"]) == [f"-a{MASK}"]

    def test_option_at_end_without_value(self):
        assert redact_argv(["-e"]) == ["-e"]

    def test_does_not_mutate_input(self):
        argv = ["-e", "db_password=x"]
        redact_argv(argv)
        assert argv == ["-e", "db_password=x"]

    def test_write_entry_stores_masked_argv(self, journal_file):
        """What lands in the file must be the masked form."""
        write_entry(
            journal_file,
            "deploy",
            ["-e", "db_password=hunter2", "-vv"],
            "v1",
            "3.12",
            0,
            1000.0,
            1001.0,
        )
        with open(journal_file) as f:
            text = f.read()
        assert "hunter2" not in text
        assert json.loads(text.splitlines()[-1])["argv"] == [
            "-e",
            f"db_password={MASK}",
            "-vv",
        ]
