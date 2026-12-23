"""Tests for cadlib.toolchain (lock, doctor checks, docs vendoring helpers)."""

from __future__ import annotations

import json
from pathlib import Path, PurePosixPath

import pytest

from cadlib import toolchain

LOCK_PYTHON = {"build123d": "0.13.0", "pyvista": "0.49.3"}


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A minimal fake repo; module paths point into it."""
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname = "x"\ndependencies = [\n'
        '    "build123d==0.13.0",\n    "pyvista == 0.49.3",\n    "unpinned>=1",\n]\n'
    )
    monkeypatch.setattr(toolchain, "ROOT", tmp_path)
    monkeypatch.setattr(toolchain, "SKILLS_DIR", tmp_path / ".claude" / "skills")
    monkeypatch.setattr(toolchain, "THIRD_PARTY_DIR", tmp_path / "toolchain" / "third_party")
    versions = dict(LOCK_PYTHON)
    monkeypatch.setattr(toolchain, "installed_version", lambda name: versions.get(name))
    return tmp_path


def statuses(checks: list[toolchain.Check]) -> list[str]:
    return [c.status for c in checks]


def test_pyproject_pins_reads_exact_pins_only(repo: Path) -> None:
    assert toolchain.pyproject_pins() == LOCK_PYTHON


def test_versions_ok_when_pins_lock_and_venv_agree(repo: Path) -> None:
    checks = toolchain.check_versions({"python": LOCK_PYTHON})
    assert statuses(checks) == ["ok", "ok"]


def test_hand_edited_pin_fails_with_fix(repo: Path) -> None:
    pyproject = repo / "pyproject.toml"
    pyproject.write_text(pyproject.read_text().replace("0.13.0", "0.14.0"))
    checks = toolchain.check_versions({"python": LOCK_PYTHON})
    failed = [c for c in checks if c.status == "FAIL"]
    assert len(failed) == 1
    assert "build123d==0.14.0" in failed[0].message and "0.13.0" in failed[0].message
    assert failed[0].fix


def test_drifted_venv_fails(repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        toolchain, "installed_version", lambda n: {"build123d": "0.12.0"}.get(n, "0.49.3")
    )
    checks = toolchain.check_versions({"python": LOCK_PYTHON})
    assert statuses(checks) == ["FAIL", "ok"]
    assert checks[0].fix == "uv sync --frozen"


def test_pin_unknown_to_lock_fails(repo: Path) -> None:
    checks = toolchain.check_versions({"python": {"build123d": "0.13.0"}})
    assert "FAIL" in statuses(checks)


def test_vendored_hash_change_and_extra_file_fail(repo: Path) -> None:
    skill = repo / ".claude" / "skills" / "b123d-edit" / "SKILL.md"
    skill.parent.mkdir(parents=True)
    skill.write_text("original")
    lock = {
        "vendored": {
            f.relative_to(repo).as_posix(): toolchain.sha256_file(f)
            for f in toolchain.vendored_files()
        }
    }
    assert statuses(toolchain.check_vendored(lock)) == ["ok"]

    skill.write_text("edited by hand")
    extra = repo / "toolchain" / "third_party" / "x" / "NEW.md"
    extra.parent.mkdir(parents=True)
    extra.write_text("new")
    checks = toolchain.check_vendored(lock)
    assert statuses(checks) == ["FAIL", "FAIL"]
    assert "changed" in checks[0].message and "not in the lock" in checks[1].message


def test_own_skills_are_not_vendored(repo: Path) -> None:
    own = repo / ".claude" / "skills" / "build123d-reference" / "SKILL.md"
    own.parent.mkdir(parents=True)
    own.write_text("own skill")
    assert toolchain.vendored_files() == []


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("build123d-0.13.0/docs/intro.rst", "docs/intro.rst"),
        ("build123d-0.13.0/README.md", "README.md"),
        ("build123d-0.13.0/../evil.rst", None),
        ("/abs/path.rst", None),
        ("toplevel-only", None),
    ],
)
def test_safe_member_path(name: str, expected: str | None) -> None:
    result = toolchain._safe_member_path(name)
    assert (result.as_posix() if result else None) == expected


@pytest.mark.parametrize(
    ("rel", "wanted"),
    [
        ("docs/cheat_sheet.rst", True),
        ("docs/assets/logo.png", False),
        ("examples/plate.py", True),
        ("LICENSE", True),
        ("src/build123d/topology.py", False),
    ],
)
def test_docs_filter_keeps_text_in_included_paths(rel: str, wanted: bool) -> None:
    include = ("README.md", "LICENSE", "docs/*", "examples/*")
    assert toolchain._wanted(PurePosixPath(rel), include) is wanted


def test_mcp_command_expands_env_defaults(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    config = tmp_path / ".mcp.json"
    config.write_text(
        json.dumps(
            {
                "mcpServers": {
                    "build123d-mcp": {
                        "command": "uv",
                        "args": ["run", "build123d-mcp"],
                        "env": {"A": "${UNSET_VAR_XYZ:-/opt/venv}", "B": "${SET_VAR_XYZ:-x}"},
                    }
                }
            }
        )
    )
    monkeypatch.setattr(toolchain, "MCP_CONFIG", config)
    monkeypatch.delenv("UNSET_VAR_XYZ", raising=False)
    monkeypatch.setenv("SET_VAR_XYZ", "from-env")
    command, args, env = toolchain.mcp_command()
    assert (command, args) == ("uv", ["run", "build123d-mcp"])
    assert env == {"A": "/opt/venv", "B": "from-env"}


def test_devcontainer_extension_pins_parse_jsonc(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    dc = tmp_path / "devcontainer.json"
    dc.write_text(
        '// comment\n{ "extensions": ["ms-python.python", "bernhard-42.ocp-cad-viewer@4.4.0"] }'
    )
    monkeypatch.setattr(toolchain, "DEVCONTAINER", dc)
    assert toolchain.devcontainer_extension_pins() == {"bernhard-42.ocp-cad-viewer": "4.4.0"}


def test_tree_hash_is_order_independent_and_content_sensitive(tmp_path: Path) -> None:
    (tmp_path / "b.md").write_text("b")
    (tmp_path / "a").mkdir()
    (tmp_path / "a" / "x.rst").write_text("x")
    count, first = toolchain.tree_hash(tmp_path)
    assert count == 2 and toolchain.tree_hash(tmp_path)[1] == first
    (tmp_path / "b.md").write_text("changed")
    assert toolchain.tree_hash(tmp_path)[1] != first


def test_repo_lock_matches_repo_pins() -> None:
    """The committed lock agrees with pyproject.toml and devcontainer.json."""
    lock = toolchain.read_lock()
    assert lock["python"] == toolchain.pyproject_pins()
    pins = toolchain.devcontainer_extension_pins()
    assert lock["vscode_extensions"] == {e: pins[e] for e in toolchain.TOOLCHAIN_EXTENSIONS}
    for ext, package in toolchain.TOOLCHAIN_EXTENSIONS.items():
        assert lock["vscode_extensions"][ext] == lock["python"][package]
    assert lock["mcp"]["version"] == lock["python"]["build123d-mcp"]
    assert lock["mcp"]["build123d"] == lock["python"]["build123d"]


def test_api_index_is_deterministic() -> None:
    from cadlib import apiindex

    first = apiindex.generate("build123d")
    assert first == apiindex.generate("build123d")
    assert "### Box(" in first and " at 0x" not in first


def test_vscode_activation_error_reads_newest_exthost_log(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(toolchain, "VSCODE_LOGS_DIR", tmp_path)
    ext = "bernhard-42.ocp-cad-viewer"
    assert toolchain.vscode_activation_error(ext) is None
    log = tmp_path / "20261218T154644" / "exthost1" / "remoteexthost.log"
    log.parent.mkdir(parents=True)
    log.write_text(
        f"2026-12-18 15:48:44.569 [error] Activating extension {ext} failed due to an error:\n"
        "2026-12-18 15:48:44.569 [error] Error [ERR_REQUIRE_ESM]: require() of ES Module x\n"
    )
    assert toolchain.vscode_activation_error(ext).startswith("Error [ERR_REQUIRE_ESM]")
    assert toolchain.vscode_activation_error("other.extension") is None


def test_check_extensions_matches_ocp_and_editor_pins(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    dc = tmp_path / "devcontainer.json"
    dc.write_text(
        '{ "extensions": ["bernhard-42.ocp-cad-viewer@4.4.0", "a.editor@1.0.0", "b.unpinned"] }'
    )
    monkeypatch.setattr(toolchain, "DEVCONTAINER", dc)
    monkeypatch.setattr(toolchain, "VSCODE_LOGS_DIR", tmp_path / "logs")
    ext_dir = tmp_path / "extensions"
    for name in ("bernhard-42.ocp-cad-viewer-4.4.0", "a.editor-0.9.0-linux-x64"):
        (ext_dir / name).mkdir(parents=True)
    monkeypatch.setattr(toolchain, "VSCODE_EXTENSIONS_DIR", ext_dir)
    monkeypatch.setattr(
        toolchain, "installed_version", lambda name: {"ocp-vscode": "4.4.1"}.get(name)
    )
    lock = {"vscode_extensions": {"bernhard-42.ocp-cad-viewer": "4.4.0"}}
    checks = {c.message: c.status for c in toolchain.check_extensions(lock)}
    assert checks["VS Code extension bernhard-42.ocp-cad-viewer 4.4.0"] == "ok"
    assert checks["bernhard-42.ocp-cad-viewer 4.4.0 does not match ocp-vscode 4.4.1"] == "FAIL"
    assert checks["VS Code extension a.editor 0.9.0 installed, devcontainer.json pins 1.0.0"] == (
        "FAIL"
    )
    assert not any("b.unpinned" in m for m in checks)


def test_installed_extension_ignores_versions_the_server_cannot_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Auto-update can put a version needing a newer VS Code on disk; VS Code keeps the old one."""
    server = tmp_path / ".vscode-server"
    (server / "bin" / "abc").mkdir(parents=True)
    (server / "bin" / "abc" / "package.json").write_text('{"version": "1.98.2"}')
    for version, engine in (("2025.4.1", "^1.98.0"), ("2026.4.1", "^1.107.0")):
        ext = server / "extensions" / f"ms-python.vscode-pylance-{version}"
        ext.mkdir(parents=True)
        (ext / "package.json").write_text(json.dumps({"engines": {"vscode": engine}}))
    monkeypatch.setattr(toolchain, "VSCODE_EXTENSIONS_DIR", server / "extensions")
    assert toolchain.vscode_server_version() == (1, 98, 2)
    assert toolchain.installed_vscode_extension("ms-python.vscode-pylance") == "2025.4.1"


def test_check_image_says_whether_a_rebuild_is_needed(tmp_path: Path) -> None:
    """The image records the .devcontainer files it was built from (D-063)."""
    root, record, deps = tmp_path / "repo", tmp_path / "etc", tmp_path / "deps"
    (root / ".devcontainer").mkdir(parents=True)
    for name in ("Dockerfile", "devcontainer.json"):
        (root / ".devcontainer" / name).write_text(f"{name} v1\n")
    (root / "uv.lock").write_text("lock v2\n")

    (missing,) = toolchain.check_image(record, deps, root)
    assert missing.status == "skip" and "record missing" in missing.message

    record.mkdir()
    deps.mkdir()
    for name in ("Dockerfile", "devcontainer.json"):
        (record / name).write_text(f"{name} v1\n")
    (deps / "uv.lock").write_text("lock v1\n")
    same, lock = toolchain.check_image(record, deps, root)
    assert same.status == "ok" and "no rebuild needed" in same.message
    assert lock.status == "ok" and "older uv.lock" in lock.message

    (root / ".devcontainer" / "devcontainer.json").write_text("devcontainer.json v2\n")
    changed, _ = toolchain.check_image(record, deps, root)
    assert changed.status == "FAIL" and changed.message.startswith(
        ".devcontainer/devcontainer.json changed after this container was built"
    )
    assert "rebuild" in changed.fix.lower()


def test_venv_sync_and_analysis_checks_pass_in_this_venv() -> None:
    """The real venv matches uv.lock and the photo/mesh analysis stack imports and works."""
    (sync,) = toolchain.check_venv_sync()
    assert sync.status in ("ok", "skip"), sync.line()
    (analysis,) = toolchain.check_analysis()
    assert analysis.status == "ok", analysis.line()
