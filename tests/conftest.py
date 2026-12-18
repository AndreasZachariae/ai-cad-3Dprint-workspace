"""Shared fixtures: an isolated projects/ and inbox/ for every test that needs them."""

from __future__ import annotations

from pathlib import Path

import pytest


@pytest.fixture
def workspace(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """`$CAD_PROJECTS_DIR` and `$CAD_INBOX_DIR` inside tmp_path (inherited by the worker)."""
    projects = tmp_path / "projects"
    inbox = tmp_path / "inbox"
    projects.mkdir()
    inbox.mkdir()
    monkeypatch.setenv("CAD_PROJECTS_DIR", str(projects))
    monkeypatch.setenv("CAD_INBOX_DIR", str(inbox))
    return tmp_path
