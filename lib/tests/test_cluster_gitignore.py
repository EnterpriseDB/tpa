#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# © Copyright EnterpriseDB UK Limited 2015-2026 - All rights reserved.

"""Tests that a new cluster's git repository ignores the command journal.

`tpaexec configure` creates a git repository in the cluster directory.
The journal (tpaexec.log) is a local record of what was run there and
must not be committed or pushed, so configure writes a .gitignore for
it.  There are two Architecture classes (modern lib/tpa and legacy
lib/tpaexec) with their own setup_git_repository(), so both are covered.
"""

import shutil
import subprocess

import pytest

from tpa.architecture import Architecture as ModernArchitecture
from tpa.exceptions import ArchitectureError as ModernArchitectureError
from tpaexec.architecture import Architecture as LegacyArchitecture
from tpaexec.exceptions import ArchitectureError as LegacyArchitectureError

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="git not installed")

ENTRY = "tpaexec.log"


def _make(cls, cluster_dir):
    """Build an Architecture with just enough state for the git setup.

    Constructing a real one needs a whole configure run; the git code
    only uses the cluster directory, the cluster name and the list of
    links, so bypass __init__ and set the fields those come from.  The
    modern class keeps the directory in cluster_dir, the legacy one
    derives it from args["cluster"].
    """
    arch = cls.__new__(cls)
    arch._args = {"cluster_name": "speedy", "cluster": str(cluster_dir)}
    if cls is ModernArchitecture:
        arch.cluster_dir = str(cluster_dir)
    arch.links_to_create = lambda: []
    return arch


@pytest.fixture(params=[ModernArchitecture, LegacyArchitecture], ids=["tpa", "tpaexec"])
def arch_cls(request):
    return request.param


@pytest.fixture(autouse=True)
def git_identity(monkeypatch):
    """git commit and git notes need an identity, which CI may lack."""
    for who in ("AUTHOR", "COMMITTER"):
        monkeypatch.setenv(f"GIT_{who}_NAME", "Test")
        monkeypatch.setenv(f"GIT_{who}_EMAIL", "test@example.com")


def _git(cluster_dir, *args):
    return subprocess.run(
        ["git", *args], cwd=cluster_dir, check=True, capture_output=True, text=True
    ).stdout


class TestWriteGitIgnore:
    def test_creates_file(self, arch_cls, tmp_path):
        _make(arch_cls, tmp_path).write_git_ignore()
        lines = (tmp_path / ".gitignore").read_text().splitlines()
        assert ENTRY in lines

    def test_idempotent(self, arch_cls, tmp_path):
        arch = _make(arch_cls, tmp_path)
        arch.write_git_ignore()
        first = (tmp_path / ".gitignore").read_text()
        arch.write_git_ignore()
        assert (tmp_path / ".gitignore").read_text() == first

    def test_appends_to_existing_file(self, arch_cls, tmp_path):
        (tmp_path / ".gitignore").write_text("*.swp\n")
        _make(arch_cls, tmp_path).write_git_ignore()
        lines = (tmp_path / ".gitignore").read_text().splitlines()
        assert lines[0] == "*.swp"
        assert ENTRY in lines

    def test_existing_file_without_trailing_newline(self, arch_cls, tmp_path):
        """The existing last line must not be glued to our comment."""
        (tmp_path / ".gitignore").write_text("*.swp")
        _make(arch_cls, tmp_path).write_git_ignore()
        lines = (tmp_path / ".gitignore").read_text().splitlines()
        assert "*.swp" in lines
        assert ENTRY in lines

    def test_existing_entry_left_alone(self, arch_cls, tmp_path):
        original = f"# mine\n{ENTRY}\n"
        (tmp_path / ".gitignore").write_text(original)
        _make(arch_cls, tmp_path).write_git_ignore()
        assert (tmp_path / ".gitignore").read_text() == original

    def test_unwritable_location_is_reported(self, arch_cls, tmp_path):
        """A failure surfaces as an ArchitectureError, not a bare OSError."""
        missing = tmp_path / "no" / "such" / "dir"
        arch = _make(arch_cls, missing)
        with pytest.raises(
            (ModernArchitectureError, LegacyArchitectureError),
            match="Failed to write .gitignore",
        ):
            arch.write_git_ignore()


class TestSetupGitRepository:
    """Run the real git setup against a throwaway directory."""

    def _setup(self, arch_cls, tmp_path):
        (tmp_path / "config.yml").write_text("cluster_name: speedy\n")
        arch = _make(arch_cls, tmp_path)
        # The legacy class runs its git commands through run_external_command
        # with cwd=self.cluster; the modern one with cwd=self.cluster_dir.
        arch.setup_git_repository()
        return arch

    def test_gitignore_is_committed(self, arch_cls, tmp_path):
        self._setup(arch_cls, tmp_path)
        tracked = _git(tmp_path, "ls-files").split()
        assert "config.yml" in tracked
        assert ".gitignore" in tracked

    def test_journal_is_ignored(self, arch_cls, tmp_path):
        self._setup(arch_cls, tmp_path)
        (tmp_path / ENTRY).write_text('{"event": "init"}\n')
        assert _git(tmp_path, "check-ignore", ENTRY).strip() == ENTRY
        assert ENTRY not in _git(tmp_path, "status", "--porcelain")

    def test_add_all_does_not_pick_up_journal(self, arch_cls, tmp_path):
        """The scenario this guards against: a later "git add -A"."""
        self._setup(arch_cls, tmp_path)
        (tmp_path / ENTRY).write_text('{"event": "init"}\n')
        (tmp_path / "ansible.log").write_text("x\n")
        _git(tmp_path, "add", "-A")
        staged = _git(tmp_path, "diff", "--cached", "--name-only").split()
        assert ENTRY not in staged

    def test_ansible_log_behaviour_unchanged(self, arch_cls, tmp_path):
        """Only tpaexec.log is ignored; ansible.log is left as it was."""
        self._setup(arch_cls, tmp_path)
        (tmp_path / "ansible.log").write_text("x\n")
        assert "ansible.log" in _git(tmp_path, "status", "--porcelain")
