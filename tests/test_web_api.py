"""Web backend API (spec §13.4, milestone M6): every endpoint, traversal attacks, uploads,
requirement edits with their trace (project.yaml + requirements.md + request), builds,
headless Claude runs (with a fake `claude`), the local-only guards and live SSE events."""

from __future__ import annotations

import io
import json
import os
import shutil
import socket
import sys
import threading
import time
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from cadlib import config
from cadlib.project import new_project
from webapp.backend import create_app

FAKE_CLAUDE = Path(__file__).parent / "fixtures" / "fake_claude.py"
HOSTS = ("testserver", "localhost", "127.0.0.1")


# --- fixtures -------------------------------------------------------------------------


def copy_example(slug: str, projects: Path) -> Path:
    target = projects / slug
    shutil.copytree(config.EXAMPLES_DIR / slug, target, ignore=shutil.ignore_patterns("output"))
    return target


@pytest.fixture
def projects(workspace: Path) -> Path:
    root = workspace / "projects"
    copy_example("mounting-plate", root)
    copy_example("box-with-lid", root)
    return root


def make_app(projects: Path, tmp_path: Path, **kwargs):
    kwargs.setdefault("watch", False)
    kwargs.setdefault("claude_cmd", [sys.executable, str(FAKE_CLAUDE)])
    kwargs.setdefault("repo_root", config.ROOT)
    kwargs.setdefault("allowed_hosts", HOSTS)
    kwargs.setdefault("frontend_dist", tmp_path / "no-dist")
    kwargs.setdefault("cancel_grace_s", 1.0)
    return create_app(projects_root=projects, **kwargs)


@pytest.fixture
def client(projects: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("FAKE_CLAUDE_RECORD", str(tmp_path / "fake-claude.json"))
    with TestClient(make_app(projects, tmp_path)) as c:
        yield c


def png_bytes(size=(64, 48), color=(200, 30, 30)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, "PNG")
    return buf.getvalue()


STEP_BYTES = b"ISO-10303-21;\nHEADER;\nENDSEC;\nDATA;\nENDSEC;\nEND-ISO-10303-21;\n"


def binary_stl(triangles: int = 1) -> bytes:
    return b"\0" * 80 + triangles.to_bytes(4, "little") + b"\0" * 50 * triangles


def wait_run(client: TestClient, slug: str, run_id: str, timeout: float = 30) -> dict:
    deadline = time.time() + timeout
    while time.time() < deadline:
        data = client.get(f"/api/projects/{slug}/claude-runs/{run_id}").json()
        if data["status"] != "running":
            return data
        time.sleep(0.1)
    raise AssertionError(f"run {run_id} did not finish")


def tree(root: Path) -> set[str]:
    return {p.relative_to(root).as_posix() for p in root.rglob("*")}


# --- meta -----------------------------------------------------------------------------


def test_health_config_claude(client: TestClient, projects: Path):
    health = client.get("/api/health").json()
    assert health["ok"] and health["projects_dir"] == str(projects.resolve())
    cfg = client.get("/api/config").json()
    assert {p["id"] for p in cfg["printers"]} >= {"a1-mini", "x1c", "h2s"}
    assert {m["id"] for m in cfg["materials"]} == {"PLA", "PETG", "ASA/ABS"}
    assert "face:-Z" in cfg["orientations"] and "auto" in cfg["orientations"]
    info = client.get("/api/claude").json()
    assert info["available"] is True and info["billing"] in ("plan", "api_key") and info["note"]


def test_frontend_placeholder_and_dist(projects: Path, tmp_path: Path):
    with TestClient(make_app(projects, tmp_path)) as c:
        page = c.get("/")
        assert page.status_code == 200 and "backend running" in page.text
        assert c.get("/api/nope").status_code == 404
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<html>app</html>")
    (dist / "assets" / "app.js").write_text("console.log(1)")
    (tmp_path / "secret.txt").write_text("secret")
    with TestClient(make_app(projects, tmp_path, frontend_dist=dist)) as c:
        assert c.get("/").text == "<html>app</html>"
        assert c.get("/assets/app.js").text == "console.log(1)"
        assert c.get("/projects/mounting-plate").text == "<html>app</html>"  # SPA route
        assert c.get("/%2e%2e/secret.txt").text == "<html>app</html>"  # not the file


# --- guards ---------------------------------------------------------------------------


def test_host_and_origin_guards(client: TestClient):
    assert client.get("/api/health", headers={"Host": "evil.example"}).status_code == 403
    assert client.get("/api/health", headers={"Host": "localhost:8765"}).status_code == 200
    r = client.post(
        "/api/projects/mounting-plate/requests",
        json={"summary": "x"},
        headers={"Origin": "http://evil.example"},
    )
    assert r.status_code == 403
    r = client.post(
        "/api/projects/mounting-plate/requests", json={"summary": "x"}, headers={"Origin": "null"}
    )
    assert r.status_code == 403
    r = client.post(
        "/api/projects/mounting-plate/requests",
        json={"summary": "from the UI"},
        headers={"Origin": "http://localhost:8765"},
    )
    assert r.status_code == 201
    # reading is allowed from anywhere local (no Origin check on GET)
    assert client.get("/api/projects", headers={"Origin": "http://evil.example"}).status_code == 200


# --- projects -------------------------------------------------------------------------


def test_list_and_get(client: TestClient):
    listing = client.get("/api/projects").json()
    assert [p["slug"] for p in listing] == ["box-with-lid", "mounting-plate"]
    assert listing[0]["build"] == "never" and listing[0]["claude_running"] is False
    d = client.get("/api/projects/mounting-plate").json()
    assert d["project"]["slug"] == "mounting-plate"
    assert d["claude_command"] == "/cad-apply mounting-plate"
    assert d["report"] is None and d["outputs"] == [] and d["stale"] == []
    assert {"inputs", "requests", "params", "warnings", "summary"} <= set(d)
    assert client.get("/api/projects/nope").status_code == 404
    assert client.get("/api/projects/Bad_Slug").status_code == 400


def test_create_project_matches_cad_new(client: TestClient, projects: Path, workspace: Path):
    r = client.post(
        "/api/projects",
        data={"name": "Cable clip", "purpose": "Holds a 6 mm cable.", "first_request": "false"},
    )
    assert r.status_code == 201, r.text
    assert r.json()["slug"] == "cable-clip" and r.json()["request"] is None
    reference = workspace / "reference"
    new_project("cable-clip", name="Cable clip", purpose="Holds a 6 mm cable.", root=reference)
    assert tree(projects / "cable-clip") == tree(reference / "cable-clip")
    for name in ("project.yaml", "requirements.md", "model.py", "changelog.md"):
        assert (projects / "cable-clip" / name).read_text() == (
            reference / "cable-clip" / name
        ).read_text()


def test_create_project_with_requirements_files_and_first_request(
    client: TestClient, projects: Path
):
    reqs = [
        {"text": "Holds a 6 mm cable", "kind": "fit"},
        {
            "text": "Two holes",
            "kind": "feature",
            "check": {"type": "hole", "part": "clip", "diameter_mm": 4.5, "count": 2},
        },
    ]
    r = client.post(
        "/api/projects",
        data={
            "name": "Cable clip",
            "slug": "clip-2",
            "purpose": "Holds cables on a desk.",
            "material": "PETG",
            "requirements": json.dumps(reqs),
        },
        files=[
            ("files", ("photo one.png", png_bytes(), "image/png")),
            ("files", ("desk.step", STEP_BYTES, "application/octet-stream")),
        ],
    )
    assert r.status_code == 201, r.text
    body = r.json()
    d = projects / "clip-2"
    pf = body["detail"]["project"]
    assert pf["print"]["material"] == "PETG"
    assert [(q["id"], q["kind"], q["source"]) for q in pf["requirements"]] == [
        ("R1", "fit", "user"),
        ("R2", "feature", "user"),
    ]
    assert pf["requirements"][1]["check"]["diameter_mm"] == 4.5
    assert (d / "input/images/photo-one.png").is_file()
    assert (d / "input/images/.thumbs/photo-one.png.png").is_file()
    assert (d / "input/refs/desk.step").is_file()
    req_md = (d / "requirements.md").read_text()
    assert "— web UI" in req_md and '- R1 (fit): "Holds a 6 mm cable"' in req_md
    assert body["request"]["summary"] == "Create the first model"
    assert body["request"]["source"] == "web" and body["request"]["status"] == "pending"
    assert "R2 (feature): Two holes" in body["request"]["body"]
    assert "check:" in (d / "project.yaml").read_text()


def test_create_project_errors(client: TestClient, projects: Path):
    r = client.post("/api/projects", data={"name": "Mounting plate"})
    assert r.status_code == 409  # slug exists; nothing overwritten
    assert client.post("/api/projects", data={"name": "x", "slug": "../evil"}).status_code == 400
    assert client.post("/api/projects", data={"name": "x", "material": "Nylon"}).status_code == 400
    r = client.post("/api/projects", data={"name": "x", "requirements": "not json"})
    assert r.status_code == 400
    r = client.post(
        "/api/projects",
        data={"name": "x", "requirements": json.dumps([{"text": "t", "check": {"type": "?"}}])},
    )
    assert r.status_code == 400
    r = client.post(
        "/api/projects",
        data={"name": "Bad upload"},
        files=[("files", ("fake.png", b"not an image", "image/png"))],
    )
    assert r.status_code == 415
    assert not (projects / "bad-upload").exists()  # uploads are checked before creating
    assert not (projects / "x").exists()


# --- project settings -----------------------------------------------------------------


def test_patch_print_settings_writes_trace(client: TestClient, projects: Path):
    d = projects / "mounting-plate"
    before = (d / "project.yaml").read_text().splitlines()
    r = client.patch(
        "/api/projects/mounting-plate",
        json={"print": {"material": "ASA/ABS", "printer": "a1-mini"}, "note": "outdoor use"},
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["project"]["print"]["material"] == "ASA/ABS"
    assert any("enclosed" in w for w in body["warnings"])  # flagged, not refused
    after = (d / "project.yaml").read_text().splitlines()
    changed = [(a, b) for a, b in zip(before, after, strict=True) if a != b]
    assert changed == [  # only these two lines
        ("  printer: auto", "  printer: a1-mini"),
        ("  material: PLA", "  material: ASA/ABS"),
    ]
    req_md = (d / "requirements.md").read_text()
    assert "- Print: material PLA → ASA/ABS" in req_md and "> outdoor use" in req_md
    request = body["request"]
    assert request["source"] == "web" and "material PLA → ASA/ABS" in request["summary"]
    assert (d / "requests" / request["file"]).is_file()


def test_patch_params_status_name_no_request(client: TestClient, projects: Path):
    d = projects / "mounting-plate"
    md_before = (d / "requirements.md").read_text()
    r = client.patch(
        "/api/projects/mounting-plate",
        json={"params": {"thickness": 5.0}, "status": "in-progress", "name": "Plate"},
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["request"] is None and body["project"]["params"] == {"thickness": 5.0}
    assert (d / "requirements.md").read_text() == md_before
    r = client.patch("/api/projects/mounting-plate", json={"params": {"thickness": None}})
    assert r.json()["project"]["params"] == {}
    assert client.patch("/api/projects/mounting-plate", json={"status": "gone"}).status_code == 422
    assert client.patch("/api/projects/mounting-plate", json={"bogus": 1}).status_code == 422
    r = client.patch("/api/projects/mounting-plate", json={"print": {"printer": "prusa"}})
    assert r.status_code == 400
    r = client.patch(
        "/api/projects/mounting-plate", json={"print": {"orientation": {"plate": "upside"}}}
    )
    assert r.status_code == 400
    r = client.patch(
        "/api/projects/mounting-plate", json={"print": {"orientation": {"plate": "face:+Z"}}}
    )
    assert (
        r.status_code == 200 and r.json()["project"]["print"]["orientation"]["plate"] == "face:+Z"
    )


# --- requirements ---------------------------------------------------------------------


def test_requirements_add_edit_confirm_archive(client: TestClient, projects: Path):
    d = projects / "mounting-plate"
    base = "/api/projects/mounting-plate/requirements"
    existing = client.get("/api/projects/mounting-plate").json()["project"]["requirements"]
    next_id = f"R{max(int(r['id'][1:]) for r in existing) + 1}"

    r = client.post(base, json={"text": "Must survive 60 °C", "kind": "constraint"})
    assert r.status_code == 201, r.text
    assert r.json()["requirement"]["id"] == next_id
    assert r.json()["requirement"]["source"] == "user"

    r = client.patch(
        f"{base}/{next_id}",
        json={
            "text": "Must survive 70 °C",
            "check": {"type": "bbox", "max_mm": [100, None, None]},
            "note": "hot car",
        },
    )
    assert r.status_code == 200, r.text
    assert r.json()["requirement"]["text"] == "Must survive 70 °C"
    assert r.json()["requirement"]["check"]["type"] == "bbox"
    assert "check: {type: bbox, max_mm: [100.0, null, null]}" in (d / "project.yaml").read_text()

    r = client.patch(f"{base}/{next_id}", json={"check": None})
    assert r.json()["requirement"]["check"] is None
    r = client.patch(f"{base}/{next_id}", json={"text": "Must survive 70 °C"})  # no change
    assert r.status_code == 200 and r.json()["request"] is None

    r = client.delete(f"{base}/{next_id}", params={"note": "not needed"})
    assert r.status_code == 200 and r.json()["requirement"]["status"] == "archived"
    r = client.post(base, json={"text": "Another", "kind": "note"})
    assert r.json()["requirement"]["id"] == f"R{int(next_id[1:]) + 1}"  # ids never reused

    # a proposed requirement: confirmed explicitly, or rewritten by the owner
    (proposed,) = [r["id"] for r in existing if r["source"] == "claude"]
    r = client.patch(f"{base}/{proposed}", json={"confirm": True})
    assert r.json()["requirement"]["source"] == "user"
    assert "confirmed" in r.json()["request"]["summary"]
    r = client.patch(f"{base}/{proposed}", json={"confirm": True})
    assert r.json()["request"] is None  # already the owner's
    other = "/api/projects/box-with-lid/requirements"
    (box_proposed,) = [
        r["id"]
        for r in client.get("/api/projects/box-with-lid").json()["project"]["requirements"]
        if r["source"] == "claude"
    ]
    r = client.patch(f"{other}/{box_proposed}", json={"text": "Reworded by the owner"})
    assert r.json()["requirement"]["source"] == "user"  # the owner's words now

    md = (d / "requirements.md").read_text()
    assert f'{next_id} added (constraint): "Must survive 60 °C"' in md
    assert f'{next_id} changed: "Must survive 60 °C" → "Must survive 70 °C"' in md
    assert f"{next_id} archived" in md and "> hot car" in md
    assert md.count("— web UI") == 1  # one dated section per day
    pending = client.get("/api/projects/mounting-plate/requests?status=pending").json()
    assert len(pending) >= 5 and all(p["source"] == "web" for p in pending)

    assert client.patch(f"{base}/R999", json={"text": "x"}).status_code == 404
    assert client.post(base, json={"text": "x", "check": {"type": "nope"}}).status_code == 400
    assert client.post(base, json={"text": "x", "kind": "wish"}).status_code == 422
    assert client.post(base, json={"text": ""}).status_code == 422


def test_requests_endpoints(client: TestClient):
    r = client.post(
        "/api/projects/box-with-lid/requests",
        json={"summary": "Make the lid snap on", "body": "It falls off."},
    )
    assert r.status_code == 201 and r.json()["source"] == "web"
    listing = client.get("/api/projects/box-with-lid/requests").json()
    assert [x["summary"] for x in listing if x["status"] == "pending"] == ["Make the lid snap on"]
    assert "path" not in listing[0]


# --- files and uploads ----------------------------------------------------------------


def test_uploads_type_detection_and_thumbnails(client: TestClient, projects: Path):
    d = projects / "box-with-lid"
    url = "/api/projects/box-with-lid/uploads"
    r = client.post(
        url,
        files=[
            ("files", ("../../evil name.PNG", png_bytes(), "image/png")),
            ("files", ("part.stl", binary_stl(2), "model/stl")),
            ("files", ("ascii.stl", b"solid x\nendsolid x\n", "model/stl")),
            ("files", ("wall.STEP", STEP_BYTES, "model/step")),
            ("files", ("case.f3d", b"PK\x03\x04rest", "application/zip")),
            ("files", ("notes.txt", b"measured 42 mm", "text/plain")),
        ],
    )
    assert r.status_code == 201, r.text
    saved = {u["name"]: u for u in r.json()["uploads"]}
    assert saved["evil-name.png"]["path"] == "input/images/evil-name.png"
    assert saved["evil-name.png"]["thumbnail"] == "thumbs/evil-name.png"
    assert saved["part.stl"]["kind"] == "ref" and saved["wall.step"]["format"] == "step"
    assert "STEP" in saved["case.f3d"]["note"]
    assert saved["notes.md"]["path"] == "input/notes.md"
    assert not (projects.parent / "evil name.PNG").exists()
    # never overwrites: a second upload with the same name gets a suffix
    r = client.post(url, files=[("files", ("evil-name.png", png_bytes(), "image/png"))])
    assert r.json()["uploads"][0]["name"] == "evil-name-2.png"
    for name, content in [
        ("fake.png", b"GIF89a but called png?"),  # wrong magic for... any image? GIF is ok
    ]:
        r = client.post(url, files=[("files", (name, content, "image/png"))])
        assert r.status_code == 201  # GIF content in a .png name is still an image
    for name, content in [
        ("text.png", b"hello"),
        ("bad.step", b"not step"),
        ("bad.stl", b"\x01" * 100),
        ("tool.exe", b"MZ..."),
        ("empty.png", b""),
    ]:
        r = client.post(url, files=[("files", (name, content, "application/octet-stream"))])
        assert r.status_code in (400, 415), (name, r.status_code)
    detail = client.get("/api/projects/box-with-lid").json()
    images = [i["name"] for i in detail["inputs"]["images"]]
    assert "evil-name.png" in images and "text.png" not in images
    assert {r["name"] for r in detail["inputs"]["refs"]} >= {"part.stl", "wall.step", "case.f3d"}
    thumb = client.get("/api/projects/box-with-lid/thumbs/evil-name.png")
    assert thumb.status_code == 200 and thumb.headers["content-type"] == "image/png"
    assert Image.open(io.BytesIO(thumb.content)).size == (64, 48)
    assert client.get("/api/projects/box-with-lid/thumbs/nope.png").status_code == 404
    assert client.get("/api/projects/box-with-lid/thumbs/..%2F..%2Fmodel.py").status_code in (
        400,
        404,
    )
    assert (d / "input/images/.thumbs").is_dir()


@pytest.mark.parametrize(
    "path",
    [
        "..%2F..%2F..%2Fetc%2Fpasswd",
        "%2e%2e/%2e%2e/etc/passwd",
        "input/..%2F..%2Fbox-with-lid%2Fmodel.py",
        "input/%2e%2e/%2e%2e/mounting-plate/model.py",
        "%2Fetc%2Fpasswd",
        "input%5C..%5C..%5Cmodel.py",
        "input/images/x%00.png",
        "output/runs/x.json",
        ".git/config",
        "model.py/..",
        "C:%5Cwindows",
        "input/link/passwd",  # symlink to outside
        "secrets.txt",  # not a served top-level file
    ],
)
def test_file_traversal_attacks(client: TestClient, projects: Path, tmp_path: Path, path: str):
    outside = tmp_path / "outside"
    outside.mkdir(exist_ok=True)
    (outside / "passwd").write_text("root:x:0:0")
    link = projects / "mounting-plate" / "input" / "link"
    link.parent.mkdir(parents=True, exist_ok=True)
    if not link.exists():
        link.symlink_to(outside)
    (projects / "mounting-plate" / "secrets.txt").write_text("nope")
    r = client.get(f"/api/projects/mounting-plate/files/{path}")
    assert r.status_code in (400, 404), (path, r.status_code)
    assert "root:x" not in r.text and "nope" != r.text


def test_files_served(client: TestClient, projects: Path):
    url = "/api/projects/mounting-plate/files"
    r = client.get(f"{url}/model.py")
    assert r.status_code == 200 and "def build" in r.text
    assert client.get(f"{url}/project.yaml").headers["content-type"].startswith("text/yaml")
    assert client.get(f"{url}/input/nothing.png").status_code == 404
    assert client.get(f"{url}/output/report.json").status_code == 404


# --- builds ---------------------------------------------------------------------------


def test_emptied_collections_with_comments_round_trip(client: TestClient, projects: Path):
    """The template's `params: {}  # ...` and `orientation: {}  # ...` carry comments: removing
    the last entry must give back the original line, not `key:  # ...` + `{}` (invalid)."""
    yaml_path = projects / "mounting-plate" / "project.yaml"
    text = yaml_path.read_text()
    text = text.replace("params: {}", "params: {}               # overrides (web UI sliders)")
    text = text.replace("  orientation: {}", "  orientation: {}        # per part")
    yaml_path.write_text(text)
    assert client.get("/api/projects/mounting-plate").json()["error"] is None
    url = "/api/projects/mounting-plate"
    assert client.patch(url, json={"params": {"thickness": 6.0}}).status_code == 200
    assert "  thickness: 6.0" in yaml_path.read_text()
    r = client.patch(url, json={"params": {"thickness": None}})
    assert r.status_code == 200, r.text
    r = client.patch(url, json={"print": {"orientation": {"plate": "face:+Z"}}})
    assert r.status_code == 200, r.text
    r = client.patch(url, json={"print": {"orientation": {"plate": None}}})
    assert r.status_code == 200, r.text
    assert yaml_path.read_text() == text


def test_build_scene_zip_and_param_validation(client: TestClient, projects: Path):
    slug = "mounting-plate"
    assert client.get(f"/api/projects/{slug}/scene").status_code == 404
    assert client.get(f"/api/projects/{slug}/outputs.zip").status_code == 404
    assert client.get(f"/api/projects/{slug}/build").status_code == 404
    r = client.post(f"/api/projects/{slug}/build", params={"wait": "true"})
    assert r.status_code == 202, r.text
    job = r.json()
    assert job["status"] == "ok" and job["summary"]["ok"] is True
    stages = [s["stage"] for s in job["stages"]]
    assert stages[0] == "load" and stages[-1] == "checks" and "render" in stages
    assert client.get(f"/api/projects/{slug}/build").json()["id"] == job["id"]
    scene = client.get(f"/api/projects/{slug}/scene")
    assert scene.status_code == 200 and scene.json()["parts"][0]["name"] == "design"
    z = client.get(f"/api/projects/{slug}/outputs.zip")
    assert z.status_code == 200 and z.headers["content-type"] == "application/zip"
    import zipfile

    names = zipfile.ZipFile(io.BytesIO(z.content)).namelist()
    assert f"{slug}/report.json" in names and f"{slug}/plate.stl" in names
    d = client.get(f"/api/projects/{slug}").json()
    assert d["report"]["build"]["status"] == "ok" and d["params"]["schema"]
    assert d["summary"]["build"] == "ok" and d["last_build"]["id"] == job["id"]
    assert d["stale"] == []
    model = projects / slug / "model.py"
    later = (projects / slug / "output" / "report.json").stat().st_mtime + 5
    os.utime(model, (later, later))  # an edit in VS Code after the build
    assert client.get(f"/api/projects/{slug}").json()["stale"] == ["model.py"]
    stl = client.get(f"/api/projects/{slug}/files/output/plate.stl")
    assert stl.status_code == 200 and stl.headers["content-type"] == "model/stl"

    # params are now validated against output/params.json
    name = d["params"]["schema"][0]["name"]
    hi = d["params"]["schema"][0]["max"]
    r = client.patch(f"/api/projects/{slug}", json={"params": {"no_such_param": 1.0}})
    assert r.status_code == 400 and "no such parameter" in r.text
    r = client.patch(f"/api/projects/{slug}", json={"params": {name: hi + 1000}})
    assert r.status_code == 400 and "maximum" in r.text
    r = client.patch(f"/api/projects/{slug}", json={"params": {name: "thick"}})
    assert r.status_code == 400


def test_one_build_per_project(client: TestClient):
    first = client.post("/api/projects/box-with-lid/build", params={"render": "false"})
    assert first.status_code == 202 and first.json()["status"] == "running"
    second = client.post("/api/projects/box-with-lid/build")
    assert second.status_code == 409
    other = client.post("/api/projects/mounting-plate/build", params={"render": "false"})
    assert other.status_code == 202  # another project may build at the same time
    deadline = time.time() + 60
    while time.time() < deadline:
        states = [
            client.get(f"/api/projects/{s}/build").json()["status"]
            for s in ("box-with-lid", "mounting-plate")
        ]
        if "running" not in states:
            break
        time.sleep(0.2)
    assert states == ["ok", "ok"]


def test_build_keeps_run_logs(client: TestClient, projects: Path):
    runs = projects / "mounting-plate" / "output" / "runs"
    runs.mkdir(parents=True)
    (runs / "20261219T120000-abcd.json").write_text('{"id": "20261219T120000-abcd"}')
    client.post("/api/projects/mounting-plate/build", params={"wait": "true", "render": "false"})
    assert (runs / "20261219T120000-abcd.json").is_file()
    report = json.loads((projects / "mounting-plate/output/report.json").read_text())
    assert not [o for o in report["outputs"] if "runs" in o]


# --- Claude runs ----------------------------------------------------------------------


def test_claude_run_end_to_end_with_fake_cli(client: TestClient, projects: Path, tmp_path: Path):
    slug = "mounting-plate"
    r = client.post(f"/api/projects/{slug}/claude-runs")
    assert r.status_code == 400 and "nothing to apply" in r.text
    client.post(f"/api/projects/{slug}/requests", json={"summary": "Thicker plate"})
    r = client.post(f"/api/projects/{slug}/claude-runs", json={"instruction": "DONE please"})
    assert r.status_code == 202, r.text
    run = r.json()
    assert run["status"] == "running" and run["prompt"] == f"/cad-apply {slug} DONE please"
    final = wait_run(client, slug, run["id"])
    assert final["status"] == "succeeded", final
    assert final["exit_code"] == 0 and final["result"]["text"] == "done"
    assert final["session_id"] == "00000000-0000-4000-8000-000000000000"
    kinds = [e["kind"] for e in final["log"]]
    assert kinds[0] == "status" and kinds[-1] == "status"
    assert {"init", "text", "tool", "tool_result", "result", "stdout", "stderr"} <= set(kinds)
    tool = next(e for e in final["log"] if e["kind"] == "tool")
    assert tool["name"] == "Bash" and tool["summary"].startswith("cad request list")
    assert [e["seq"] for e in final["log"]] == list(range(1, len(final["log"]) + 1))
    later = client.get(f"/api/projects/{slug}/claude-runs/{run['id']}", params={"after": 3})
    assert all(e["seq"] > 3 for e in later.json()["log"])

    # the CLI got the documented headless flags, in the repository root
    record = json.loads((tmp_path / "fake-claude.json").read_text())
    argv = record["argv"]
    assert argv[argv.index("-p") + 1] == f"/cad-apply {slug} DONE please"
    assert argv[argv.index("--output-format") + 1] == "stream-json"
    assert "--verbose" in argv and argv[argv.index("--permission-mode") + 1] == "acceptEdits"
    assert int(argv[argv.index("--max-turns") + 1]) > 0
    assert Path(record["cwd"]) == config.ROOT

    # the fake processed the pending request like /cad-apply
    reqs = client.get(f"/api/projects/{slug}/requests").json()
    assert all(q["status"] == "done" for q in reqs)
    folder = projects / slug / "output" / "runs"
    assert {p.suffix for p in folder.iterdir()} == {".json", ".jsonl"}
    assert not (folder / "active.json").exists()
    assert client.get(f"/api/projects/{slug}/claude-runs").json()[0]["id"] == run["id"]
    assert client.get(f"/api/projects/{slug}/claude-runs/nope").status_code == 400
    assert client.get(f"/api/projects/{slug}/claude-runs/20990101T000000-0000").status_code == 404


def test_claude_run_with_model_and_effort(client: TestClient, tmp_path: Path):
    """The change dialog picks model and effort; the CLI gets them, the run records them."""
    info = client.get("/api/claude").json()
    assert info["recommended"]["new"]["model"] in {m["id"] for m in info["models"]}
    # the fake answers `--version` with 2.1.355: new enough for Opus 5.6 (D-059)
    assert (info["cli_version"], info["cli_outdated"]) == ("2.1.355", False)
    slug = "box-with-lid"
    bad = client.post(
        f"/api/projects/{slug}/claude-runs", json={"instruction": "x", "model": "gpt"}
    )
    assert bad.status_code == 422 and "unknown model" in bad.text
    bad = client.post(
        f"/api/projects/{slug}/claude-runs", json={"instruction": "x", "effort": "huge"}
    )
    assert bad.status_code == 422
    r = client.post(
        f"/api/projects/{slug}/claude-runs",
        json={"instruction": "x", "model": "sonnet", "effort": "low"},
    )
    assert r.status_code == 202, r.text
    run = r.json()
    assert (run["model"], run["effort"]) == ("sonnet", "low")
    final = wait_run(client, slug, run["id"])
    argv = json.loads((tmp_path / "fake-claude.json").read_text())["argv"]
    assert argv[argv.index("--model") + 1] == "claude-sonnet-5-6"  # the exact id (D-059)
    assert argv[argv.index("--effort") + 1] == "low"
    first = final["log"][0]
    assert first["kind"] == "status" and (first["model"], first["effort"]) == ("sonnet", "low")
    assert first["model_id"] == "claude-sonnet-5-6"
    assert client.get(f"/api/projects/{slug}/claude-runs").json()[0]["model"] == "sonnet"


def test_outdated_claude_cli_is_flagged(
    projects: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """A CLI older than MIN_CLI does not know Opus 5.6 / Sonnet 5.6: the UI warns (D-059)."""
    monkeypatch.setenv("FAKE_CLAUDE_VERSION", "2.1.353")
    with TestClient(make_app(projects, tmp_path)) as c:
        info = c.get("/api/claude").json()
    assert (info["cli_version"], info["min_cli"], info["cli_outdated"]) == (
        "2.1.353",
        "2.1.354",
        True,
    )


def test_change_request_with_files(client: TestClient, projects: Path):
    """The change dialog: a long text plus photos → inputs saved, one pending request that
    lists them (D-054); a bad file stops everything before anything is written."""
    slug = "mounting-plate"
    text = "Make the plate wider and round the corners more\n\nlike on the photo: " + "x " * 80
    r = client.post(
        f"/api/projects/{slug}/requests/with-files",
        data={"body": text},
        files=[("files", ("corner.png", png_bytes(), "image/png"))],
    )
    assert r.status_code == 201, r.text
    out = r.json()
    assert out["uploads"][0]["path"] == "input/images/corner.png"
    req = out["request"]
    assert req["status"] == "pending" and req["source"] == "web"
    assert req["summary"] == "Make the plate wider and round the corners more"
    assert "like on the photo" in req["body"] and "- `input/images/corner.png`" in req["body"]
    assert (projects / slug / "input" / "images" / "corner.png").is_file()

    long_line = "word " * 40
    r = client.post(f"/api/projects/{slug}/requests/with-files", data={"body": long_line})
    assert r.status_code == 201
    summary = r.json()["request"]["summary"]
    assert summary.endswith("…") and len(summary) <= 101

    before = tree(projects / slug)
    r = client.post(
        f"/api/projects/{slug}/requests/with-files",
        data={"body": "  \n "},
        files=[("files", ("corner2.png", png_bytes(), "image/png"))],
    )
    assert r.status_code == 400 and "empty" in r.text
    assert tree(projects / slug) == before
    r = client.post(
        f"/api/projects/{slug}/requests/with-files",
        data={"body": "x"},
        files=[("files", ("evil.exe", b"MZ\x90\x00" * 10, "application/octet-stream"))],
    )
    assert r.status_code == 415
    assert tree(projects / slug) == before


def test_claude_run_failure(client: TestClient):
    r = client.post("/api/projects/box-with-lid/claude-runs", json={"instruction": "FAIL"})
    final = wait_run(client, "box-with-lid", r.json()["id"])
    assert final["status"] == "failed" and final["exit_code"] == 1


@pytest.mark.parametrize("word", ["SLEEP", "SLEEP IGNORE_TERM"])
def test_claude_run_locks_and_cancel(client: TestClient, projects: Path, word: str):
    slug = "mounting-plate"
    r = client.post(f"/api/projects/{slug}/claude-runs", json={"instruction": word})
    assert r.status_code == 202
    run = r.json()
    lock = projects / slug / "output" / "runs" / "active.json"
    assert json.loads(lock.read_text())["id"] == run["id"]
    # one per project and one globally; no edits or builds meanwhile
    assert (
        client.post(f"/api/projects/{slug}/claude-runs", json={"instruction": "x"}).status_code
        == 409
    )
    other = client.post("/api/projects/box-with-lid/claude-runs", json={"instruction": "x"})
    assert other.status_code == 409 and "one at a time" in other.text
    assert client.post(f"/api/projects/{slug}/build").status_code == 409
    assert client.patch(f"/api/projects/{slug}", json={"status": "done"}).status_code == 409
    r = client.post(f"/api/projects/{slug}/requirements", json={"text": "x"})
    assert r.status_code == 409
    assert client.get("/api/projects").json()[1]["claude_running"] is True
    # wait until the fake is sleeping (its output has arrived), then cancel
    deadline = time.time() + 20
    while time.time() < deadline:
        log = client.get(f"/api/projects/{slug}/claude-runs/{run['id']}").json()["log"]
        if any(e["kind"] == "stderr" for e in log):
            break
        time.sleep(0.1)
    started = time.time()
    r = client.delete(f"/api/projects/{slug}/claude-runs/{run['id']}")
    assert r.status_code == 200, r.text
    assert time.time() - started < 10
    final = wait_run(client, slug, run["id"])
    assert final["status"] == "cancelled"
    assert any(e.get("status") == "cancelling" for e in final["log"])
    pid = json.loads(Path(os.environ["FAKE_CLAUDE_RECORD"]).read_text())["pid"]
    with pytest.raises(ProcessLookupError):
        os.kill(pid, 0)
    assert not lock.exists()
    assert client.delete(f"/api/projects/{slug}/claude-runs/{run['id']}").status_code == 404
    assert client.patch(f"/api/projects/{slug}", json={"status": "done"}).status_code == 200


def test_claude_unavailable(projects: Path, tmp_path: Path):
    app = make_app(projects, tmp_path, claude_cmd=[str(tmp_path / "no-claude")])
    with TestClient(app) as c:
        assert c.get("/api/claude").json()["available"] is False
        r = c.post("/api/projects/mounting-plate/claude-runs", json={"instruction": "x"})
        assert r.status_code == 503


def test_interrupted_run_recovered_on_startup(projects: Path, tmp_path: Path):
    runs = projects / "mounting-plate" / "output" / "runs"
    runs.mkdir(parents=True)
    meta = {"id": "20261219T120000-abcd", "slug": "mounting-plate", "status": "running"}
    (runs / "20261219T120000-abcd.json").write_text(json.dumps(meta))
    (runs / "active.json").write_text(json.dumps(meta))
    with TestClient(make_app(projects, tmp_path)) as c:
        listed = c.get("/api/projects/mounting-plate/claude-runs").json()
        assert listed[0]["status"] == "interrupted"
        r = c.post("/api/projects/mounting-plate/claude-runs", json={"instruction": "x"})
        assert r.status_code == 202  # the stale lock does not block
        wait_run(c, "mounting-plate", r.json()["id"])
    assert not (runs / "active.json").exists()


# --- live server: SSE -----------------------------------------------------------------


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
def live(projects: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    import uvicorn

    monkeypatch.setenv("FAKE_CLAUDE_RECORD", str(tmp_path / "fake-claude.json"))
    app = make_app(projects, tmp_path, watch=True)
    port = free_port()
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.time() + 10
    while not server.started and time.time() < deadline:
        time.sleep(0.05)
    time.sleep(0.5)  # the watcher is set up in the lifespan
    yield f"http://127.0.0.1:{port}"
    server.should_exit = True
    thread.join(10)


def collect_events(url: str, until, timeout: float = 15.0) -> list[tuple[str, dict, float]]:
    """Read SSE events until `until(events)` is true; each with its arrival time."""
    events: list[tuple[str, dict, float]] = []
    name = None
    with httpx.stream("GET", url, timeout=timeout) as response:
        assert response.headers["content-type"].startswith("text/event-stream")
        for line in response.iter_lines():
            if line.startswith("event: "):
                name = line[7:]
            elif line.startswith("data: ") and name:
                events.append((name, json.loads(line[6:]), time.time()))
                if until(events):
                    break
    return events


def test_sse_model_edit_arrives_within_a_second(live: str, projects: Path):
    model = projects / "mounting-plate" / "model.py"
    result: dict = {}

    def touch():
        time.sleep(0.5)
        result["t"] = time.time()
        model.write_text(model.read_text() + "\n# edited\n")

    def until(events):
        return any(n == "project_changed" and d["slug"] == "mounting-plate" for n, d, _ in events)

    threading.Thread(target=touch).start()
    events = collect_events(f"{live}/api/events", until)
    assert events[0][0] == "hello"
    name, data, arrived = next(e for e in events if e[0] == "project_changed")
    assert data["areas"] == ["model"] and data["files"] == ["model.py"]
    print(f"model.py edit → SSE event: {arrived - result['t']:.3f} s")
    assert arrived - result["t"] < 1.0, f"took {arrived - result['t']:.2f} s"


def test_sse_build_progress_and_run_log(live: str):
    slug = "box-with-lid"

    def start():
        time.sleep(0.3)
        httpx.post(f"{live}/api/projects/{slug}/build", params={"render": "false"})

    threading.Thread(target=start).start()
    events = collect_events(
        f"{live}/api/events?slug={slug}",
        lambda ev: any(n == "build_progress" and d["phase"] == "finished" for n, d, _ in ev),
        timeout=60,
    )
    phases = [d["phase"] for n, d, _ in events if n == "build_progress"]
    assert phases[0] == "started" and phases[-1] == "finished" and "stage" in phases
    assert all(d["slug"] == slug for n, d, _ in events if n != "hello")

    def run():
        time.sleep(0.3)
        httpx.post(f"{live}/api/projects/{slug}/claude-runs", json={"instruction": "hello"})

    threading.Thread(target=run).start()
    events = collect_events(
        f"{live}/api/events",
        lambda ev: any(
            n == "run_log" and d["event"]["kind"] == "status" and d["event"]["status"] != "running"
            for n, d, _ in ev
        ),
    )
    logs = [d["event"]["kind"] for n, d, _ in events if n == "run_log"]
    assert logs[0] == "status" and "text" in logs and "result" in logs


def test_sse_build_output_is_coalesced(live: str, projects: Path):
    """A build writes a dozen files; the UI gets few project_changed events for them."""
    slug = "mounting-plate"

    def start():
        time.sleep(0.3)
        httpx.post(f"{live}/api/projects/{slug}/build", timeout=60)

    threading.Thread(target=start).start()

    def until(events):
        """The held output changes are flushed after the build has finished."""
        names = [(n, d.get("phase")) for n, d, _ in events]
        if ("build_progress", "finished") not in names:
            return False
        return (
            names[-1][0] == "project_changed"
            and names.index(("build_progress", "finished")) < len(names) - 1
        )

    events = collect_events(f"{live}/api/events?slug={slug}", until, timeout=60)
    changed = [d for n, d, _ in events if n == "project_changed"]
    assert 1 <= len(changed) <= 3, changed
    assert all(set(d["areas"]) <= {"output", "report"} for d in changed)


# --- Claude's questions (D-061) -------------------------------------------------------

QUESTION_SET = """\
status: open
summary: Plate size
created: '2026-12-22T21:00:00'
questions:
- id: depth
  type: measure
  text: Depth of the shelf
  unit: mm
  estimate: 18
  min: 10
  max: 40
  answer:
- id: screws
  type: choice
  text: Which screws?
  options:
  - label: M4 wood
  - label: M3 machine
  recommended: M4 wood
  answer:
"""
QUESTION_FILE = "2026-12-22T2100-plate-size.yaml"


def _ask(projects: Path, slug: str = "mounting-plate") -> Path:
    folder = projects / slug / "questions"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / QUESTION_FILE).write_text(QUESTION_SET)
    return folder / QUESTION_FILE


def test_questions_in_detail_list_and_answers(client: TestClient, projects: Path):
    path = _ask(projects)
    detail = client.get("/api/projects/mounting-plate").json()
    [qset] = detail["questions"]
    assert qset["file"] == QUESTION_FILE and qset["status"] == "open"
    assert detail["summary"]["open_questions"] == 2
    listed = {p["slug"]: p for p in client.get("/api/projects").json()}
    assert listed["mounting-plate"]["open_questions"] == 2
    assert client.get("/api/projects/mounting-plate/questions").json()[0]["summary"] == "Plate size"

    url = f"/api/projects/mounting-plate/questions/{QUESTION_FILE}/answers"
    r = client.post(url, json={"answers": {"depth": "19,5"}})
    assert r.status_code == 400 and "no answer for screws" in r.text
    r = client.post(url, json={"answers": {"depth": "deep", "screws": "M3 machine"}})
    assert r.status_code == 400 and "not a number" in r.text
    r = client.post("/api/projects/mounting-plate/questions/project.yaml/answers", json={})
    assert r.status_code == 400 and "invalid question set name" in r.text
    r = client.post(
        url,
        json={
            "answers": {"depth": "19,5", "screws": "M3 machine"},
            "comments": {"depth": "at the front"},
            "comment": "thanks",
        },
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["run"] is None and body["questions"]["status"] == "answered"
    saved = path.read_text()
    assert "answer: 19.5" in saved and "comment: at the front" in saved
    log = (projects / "mounting-plate" / "requirements.md").read_text()
    assert "Depth of the shelf → 19.5 mm (at the front)" in log
    # answered questions are work for a run, without a pending request
    summary = client.get("/api/projects/mounting-plate").json()["summary"]
    assert summary["open_questions"] == 0 and summary["answered_questions"] == 1


def test_answers_start_a_run_with_the_run_id(client: TestClient, projects: Path, tmp_path: Path):
    _ask(projects)
    url = f"/api/projects/mounting-plate/questions/{QUESTION_FILE}/answers"
    r = client.post(
        url,
        json={
            "answers": {"depth": 20, "screws": "M4 wood"},
            "run": {"model": "sonnet", "effort": "medium"},
        },
    )
    assert r.status_code == 200, r.text
    run = r.json()["run"]
    assert run["prompt"] == "/cad-apply mounting-plate" and run["model"] == "sonnet"
    final = wait_run(client, "mounting-plate", run["id"])
    assert final["status"] == "succeeded"
    record = json.loads((tmp_path / "fake-claude.json").read_text())
    assert record["run_id"] == run["id"]  # `cad status` tells Claude the run is headless
    assert int(record["argv"][record["argv"].index("--max-turns") + 1]) == 200


def test_a_run_may_start_for_answered_questions_only(client: TestClient, projects: Path):
    path = _ask(projects)
    r = client.post("/api/projects/mounting-plate/claude-runs")
    assert r.status_code == 400 and "no answered questions" in r.text
    path.write_text(
        QUESTION_SET.replace("status: open", "status: answered")
        .replace("  answer:\n- id: screws", "  answer: 18\n- id: screws")
        .replace("  recommended: M4 wood\n  answer:", "  recommended: M4 wood\n  answer: M4 wood")
    )
    r = client.post("/api/projects/mounting-plate/claude-runs")
    assert r.status_code == 202, r.text
    wait_run(client, "mounting-plate", r.json()["id"])


def test_photo_measurements_in_detail_and_served(client: TestClient, projects: Path):
    """Saved photo measurements (D-063): values and check image in the detail, PNG served."""
    folder = projects / "mounting-plate" / "measurements"
    folder.mkdir()
    (folder / "shelf.png").write_bytes(png_bytes())
    (folder / "shelf.yaml").write_text(
        "name: shelf\nphoto: input/images/shelf.jpg\ncreated: 2026-12-22T20:55\n"
        "method: plane 210 × 297 mm (given)\nresolution: 0.1–0.2 mm/px\n"
        "values:\n- {name: board, mm: 18.4, length: 18.4, unit: mm, ratio: 1.0}\n",
        encoding="utf-8",
    )
    (folder / "broken.yaml").write_text("values: [\n", encoding="utf-8")
    detail = client.get("/api/projects/mounting-plate").json()
    by_name = {m["name"]: m for m in detail["measurements"]}
    shelf = by_name["shelf"]
    assert shelf["image"] == "measurements/shelf.png"
    assert shelf["values"] == [{"name": "board", "mm": 18.4, "length": 18.4, "unit": "mm"}]
    assert shelf["created"] == "2026-12-22T20:55" and shelf["resolution"] == "0.1–0.2 mm/px"
    assert by_name["broken"]["method"] == "unreadable record" and by_name["broken"]["image"] is None
    r = client.get("/api/projects/mounting-plate/files/measurements/shelf.png")
    assert r.status_code == 200 and r.content.startswith(b"\x89PNG")


def test_question_images_are_served(client: TestClient, projects: Path):
    folder = projects / "mounting-plate" / "questions" / "2026-12-22T2100-plate-size"
    folder.mkdir(parents=True)
    (folder / "depth.png").write_bytes(png_bytes())
    r = client.get(
        "/api/projects/mounting-plate/files/questions/2026-12-22T2100-plate-size/depth.png"
    )
    assert r.status_code == 200 and r.content.startswith(b"\x89PNG")
