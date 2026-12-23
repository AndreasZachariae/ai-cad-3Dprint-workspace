"""Information-gathering tools (D-061, D-062): `cad ref` and mesh → solid, `cad photo`
(grid, rectangles, perspective removed), scratch scripts (`cadlib.scratch`, `load_ref` from a
script in the project), `output/scratch/` kept by builds, and the location of open edges in
the validity check."""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import pytest
import trimesh
from PIL import Image

from cadlib import photo, refs
from cadlib.cli import main
from cadlib.project import ProjectError, load_ref_solid, new_project, ref_path, use_project


@pytest.fixture(autouse=True)
def no_active_project():
    """`use_project()` activates a project for the rest of a script: not across tests."""
    from cadlib.project import _ACTIVE

    token = _ACTIVE.set(None)
    yield
    _ACTIVE.reset(token)


@pytest.fixture
def project(workspace: Path):
    proj = new_project("holder", purpose="test").project
    refs_dir = proj.dir / "input" / "refs"
    refs_dir.mkdir(parents=True, exist_ok=True)
    # a 40 × 30 × 20 block with a Ø10 through hole along z, and a second, separate block
    block = trimesh.creation.box((40, 30, 20))
    hole = trimesh.creation.cylinder(radius=5, height=30, sections=96)
    part = block.difference(hole)
    part.apply_translation((0, 0, 10))
    extra = trimesh.creation.box((5, 5, 5))
    extra.apply_translation((40, 0, 2.5))
    trimesh.util.concatenate([part, extra]).export(refs_dir / "bracket.stl")
    trimesh.creation.box((10, 10, 10)).export(refs_dir / "cube.stl")
    return proj


# --- cad ref --------------------------------------------------------------------------


def test_analyse_bounds_bodies_and_holes(project):
    data = refs.analyse(project.refs_dir / "bracket.stl", "z", at=[10.0])
    assert data["watertight"] and len(data["bodies"]) == 2
    assert data["size"] == pytest.approx([62.5, 30, 20], abs=0.01)
    [section] = data["sections"]
    big = section["regions"][0]
    assert big["outer"].size == pytest.approx((40, 30), abs=0.01)
    [hole] = big["holes"]
    assert hole.round and hole.diameter == pytest.approx(10, abs=0.05)
    text = refs.text(data)
    assert "2 bodies" in text and "1 hole(s): Ø10.0" in text


def test_symmetric_regions_are_grouped(workspace):
    boxes = []
    for x in (-20, 20):
        for y in (-20, 20):
            b = trimesh.creation.box((6, 6, 6))
            b.apply_translation((x, y, 3))
            boxes.append(b)
    path = workspace / "four.stl"
    trimesh.util.concatenate(boxes).export(path)
    text = refs.text(refs.analyse(path, "z", at=[3.0]))
    assert "4× outline 6.00 × 6.00" in text


def test_sections_across_x_use_world_axes(project):
    data = refs.analyse(project.refs_dir / "cube.stl", "x", at=[0.0])
    outer = data["sections"][0]["regions"][0]["outer"]
    assert outer.size == pytest.approx((10, 10), abs=0.01)
    assert outer.center == pytest.approx((0, 0), abs=0.01)
    assert "outlines as y × z" in refs.text(data)


def test_cad_ref_cli_and_plots(project, capsys):
    assert main(["ref", "holder"]) == 0  # all refs, summary only
    out = capsys.readouterr().out
    assert "bracket.stl" in out and "cube.stl" in out and "sections across" not in out
    assert main(["ref", "holder", "brack", "--at", "5,15", "--plot"]) == 0
    out = capsys.readouterr().out
    assert "z=    5.00" in out and "z=   15.00" in out
    folder = project.output_dir / "scratch" / "refs"
    assert (folder / "bracket-sections-z.png").is_file()
    assert (folder / "bracket-views.png").is_file()
    assert main(["ref", "holder", "nothing"]) == 2


def test_mesh_solid_is_exact_and_usable_in_booleans(project):
    from build123d import Box, Compound, Solid

    use_project(project.dir)
    cube = load_ref_solid("cube.stl")
    assert isinstance(cube, Solid) and cube.is_valid
    assert len(cube.faces()) == 6  # coplanar triangles merged
    assert cube.volume == pytest.approx(1000, rel=1e-6)
    cut = cube - Box(5, 5, 20)
    assert cut.volume == pytest.approx(750, rel=1e-6)
    two = load_ref_solid("bracket.stl")
    assert isinstance(two, Compound) and len(two.solids()) == 2


def test_mesh_solid_refuses_an_open_mesh(workspace):
    box = trimesh.creation.box((10, 10, 10))
    box.update_faces(np.arange(len(box.faces)) != 0)
    with pytest.raises(ProjectError, match="not watertight"):
        refs.mesh_solid(box)


# --- scratch scripts ------------------------------------------------------------------


def test_ref_path_from_a_script_inside_the_project(project, workspace):
    import subprocess
    import sys

    script = project.output_dir / "scratch" / "probe.py"
    script.parent.mkdir(parents=True)
    script.write_text(
        "from cadlib.project import ref_path\nprint(ref_path('cube.stl'))\n"
        "from cadlib.scratch import open_model\n"
        "m = open_model('holder')\nprint(sorted(m.parts), m.scratch.name)\n"
    )
    out = subprocess.run(
        [sys.executable, str(script)], capture_output=True, text=True, cwd=workspace, check=True
    ).stdout
    assert str(project.refs_dir / "cube.stl") in out
    assert "scratch" in out.splitlines()[-1]


def test_ref_path_without_a_project_says_what_to_do(workspace):
    with pytest.raises(ProjectError, match="use_project"):
        ref_path("cube.stl")


def test_build_keeps_the_scratch_folder(project):
    from cadlib.build import clean_output

    scratch = project.output_dir / "scratch"
    scratch.mkdir(parents=True)
    (scratch / "check.py").write_text("print(1)\n")
    (project.output_dir / "old.stl").write_text("x")
    clean_output(project)
    assert (scratch / "check.py").is_file()
    assert not (project.output_dir / "old.stl").exists()


# --- validity check -------------------------------------------------------------------


def test_validity_names_the_open_edges():
    from build123d import Box, Shell, Solid

    from cadlib.printability import validity

    box = Box(10, 20, 30)
    open_solid = Solid(Shell(box.faces()[:-1]))
    result, _ = validity("demo", open_solid, False)
    assert result.status == "fail"
    assert "4 open edge(s), centers at" in result.message and "length 20.00" in result.message
    assert validity("ok", box, False)[0].message == "1 closed solid(s)"


# --- cad photo ------------------------------------------------------------------------


@pytest.fixture
def photo_project(project):
    images = project.dir / "input" / "images"
    images.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (1200, 900), (180, 140, 90)).save(images / "IMG_1.jpg")
    return project


def test_grid_and_crop_images(photo_project, capsys):
    assert main(["photo", "holder", "IMG_1"]) == 0
    out = capsys.readouterr().out
    assert "1200 × 900 px" in out and "grid every 100 px" in out
    grid = photo_project.output_dir / "scratch" / "photos" / "IMG_1-grid.png"
    assert Image.open(grid).size == (1200, 900)  # under MAX_SIDE: kept, not enlarged
    assert main(["photo", "holder", "IMG_1", "--crop", "100,100,300,250"]) == 0
    crop = photo_project.output_dir / "scratch" / "photos" / "IMG_1-grid-100-100-300-250.png"
    assert max(Image.open(crop).size) == photo.MIN_SIDE  # a small crop is enlarged


def test_lengths_from_a_reference(photo_project, capsys):
    args = ["photo", "holder", "IMG_1", "--ref", "100,100,500,100=40", "--seg", "h=200,200,200,500"]
    assert main([*args, "--seg", "d=0,0,300,400"]) == 0
    out = capsys.readouterr().out
    assert "h: 300.0 px · 1.000× h = 30.00 mm" in out
    assert "d: 500.0 px · 1.667× h = 50.00 mm" in out
    assert (photo_project.output_dir / "scratch" / "photos" / "IMG_1-marked.png").is_file()
    assert main(["photo", "holder", "IMG_1", "--ref", "1,2,3=4", "--seg", "a=0,0,1,1"]) == 2


def test_plane_removes_perspective():
    # A 200 × 100 mm rectangle seen in perspective: a projective map of its corners.
    true = np.array([[0, 0], [200, 0], [200, 100], [0, 100]], dtype=float)
    seen = np.array([[100, 120], [700, 80], [760, 520], [60, 470]], dtype=float)
    h_img = photo.homography(true, seen)  # plane → image
    a, b = (50.0, 20.0), (150.0, 80.0)
    seg = photo.Segment("s", photo.apply(h_img, a), photo.apply(h_img, b))
    result = photo.measure([seg], plane=photo.fit_plane(seen, 200.0, 100.0))
    assert result["segments"][0]["mm"] == pytest.approx(math.dist(a, b), abs=0.01)


def test_photo_errors(photo_project):
    with pytest.raises(ProjectError, match="no image"):
        photo.resolve_image(photo_project, "nope")
    with pytest.raises(ProjectError, match="X0 < X1"):
        photo.parse_box("10,10,5,20")
    with pytest.raises(ProjectError, match=r"=W\[xH\]"):
        photo.parse_plane("1,2,3,4,5,6,7,8=wide")
    assert photo.parse_plane("1,2,3,4,5,6,7,8")[1:] == (None, None)
    assert photo.parse_plane("1,2,3,4,5,6,7,8=85.6")[1:] == (85.6, None)
    assert photo.parse_plane("1,2,3,4,5,6,7,8=85.6x54")[1:] == (85.6, 54.0)
    with pytest.raises(ProjectError, match="at least one --seg"):
        photo.run(photo_project, "IMG_1", ref="0,0,10,0=5")
    with pytest.raises(ProjectError, match="--rectify needs --plane"):
        photo.run(photo_project, "IMG_1", rectify_view=True)


# --- perspective: a synthetic photo of an A4 sheet --------------------------------------

F_PX = 1560.0  # focal length in pixels of a 2000 × 1500 photo with "27 mm" in EXIF
SHEET = (210.0, 297.0)
MARKS = ((40, 60), (160, 60), (40, 240))  # centers of 10 mm black squares on the sheet


def sheet_camera(size=(2000, 1500), f=F_PX, tilt_x=35.0, tilt_y=12.0, dist=420.0):
    """Plane (mm) → image map of a camera looking at the sheet's center from an angle."""
    w, h = size
    k = np.array([[f, 0, w / 2], [0, f, h / 2], [0, 0, 1.0]])
    ax, ay = math.radians(tilt_x), math.radians(tilt_y)
    rx = np.array([[1, 0, 0], [0, math.cos(ax), -math.sin(ax)], [0, math.sin(ax), math.cos(ax)]])
    ry = np.array([[math.cos(ay), 0, math.sin(ay)], [0, 1, 0], [-math.sin(ay), 0, math.cos(ay)]])
    r = ry @ rx
    t = np.array([-SHEET[0] / 2, -SHEET[1] / 2, 0]) @ r.T + np.array([0, 0, dist])
    return k @ np.column_stack([r[:, 0], r[:, 1], t])


def sheet_photo(size=(2000, 1500)):
    import cv2

    per_mm = 4
    tex = np.full((int(SHEET[1]) * per_mm, int(SHEET[0]) * per_mm, 3), 245, np.uint8)
    for x, y in MARKS:
        tex[(y - 5) * per_mm : (y + 5) * per_mm, (x - 5) * per_mm : (x + 5) * per_mm] = 0
    to_image = sheet_camera(size) @ np.diag([1 / per_mm, 1 / per_mm, 1])
    img = np.full((size[1], size[0], 3), (90, 70, 50), np.uint8)
    warped = cv2.warpPerspective(tex, to_image, size, flags=cv2.INTER_AREA)
    mask = cv2.warpPerspective(np.full(tex.shape[:2], 255, np.uint8), to_image, size)
    img[mask > 127] = warped[mask > 127]
    return Image.fromarray(img)


def sheet_corners() -> np.ndarray:
    h = sheet_camera()
    return np.array([photo.apply(h, p) for p in [(0, 0), (SHEET[0], 0), SHEET, (0, SHEET[1])]])


def test_side_ratio_and_right_angle_from_the_corners():
    corners = sheet_corners()
    center = (1000.0, 750.0)
    ratio, how = photo.side_ratio(corners, F_PX, center)
    assert ratio == pytest.approx(SHEET[0] / SHEET[1], rel=1e-6) and "EXIF" in how
    # without a focal length it is estimated from the corners themselves
    ratio, how = photo.side_ratio(corners, None, center)
    assert ratio == pytest.approx(SHEET[0] / SHEET[1], rel=1e-3) and "estimated" in how
    # seen square-on the focal length does not matter: the pixel ratio is the ratio
    flat = np.array([[100, 100], [310, 100], [310, 397], [100, 397]], dtype=float)
    assert photo.side_ratio(flat, None, center)[0] == pytest.approx(210 / 297, rel=1e-3)
    assert photo.known_rectangle(ratio).startswith("A-series")
    assert photo.corner_angle(corners, F_PX, center) == pytest.approx(90, abs=1e-6)
    skewed = corners.copy()
    skewed[2] += (250, 0)  # no rectangle in space looks like this
    assert abs(photo.corner_angle(skewed, F_PX, center) - 90) > photo.RIGHT_ANGLE


def test_find_rects_and_snap_find_the_sheet():
    image = sheet_photo()
    rects = photo.find_rects(image)
    assert rects, "the sheet is found"
    assert np.max(np.linalg.norm(rects[0] - sheet_corners(), axis=1)) < 2.5
    rough = sheet_corners() + np.array([[6, -5], [-4, 7], [5, 5], [-7, -3]])
    snapped, moves = photo.snap_corners(photo._gray(image), rough, 15)
    assert all(m is not None for m in moves)
    assert np.max(np.linalg.norm(snapped - sheet_corners(), axis=1)) < 1.5


@pytest.fixture
def sheet_project(project):
    images = project.dir / "input" / "images"
    images.mkdir(parents=True, exist_ok=True)
    exif = Image.Exif()
    exif[0x8769] = {0xA405: 27}  # FocalLengthIn35mmFilm
    sheet_photo().save(images / "sheet.jpg", exif=exif, quality=92)
    return project


def test_rectified_view_measures_in_mm(sheet_project, capsys):
    corners = ",".join(f"{v:.1f}" for v in sheet_corners().ravel())
    plane = f"{corners}=210"  # one side known: the other from the side ratio
    assert main(["photo", "holder", "sheet", "--find-rect"]) == 0
    out = capsys.readouterr().out
    assert "focal length 1560" in out and "same side ratio as: A-series" in out
    assert (sheet_project.output_dir / "scratch/photos/sheet-rects.png").is_file()

    args = ["photo", "holder", "sheet", "--plane", plane, "--snap", "8", "--rectify"]
    assert main([*args, "--seg", "a=35,55,155,55", "--seg", "b=35,55,35,235"]) == 0
    out = capsys.readouterr().out
    assert "210 × 297" in out and "rectified top view" in out
    lengths = {
        line.split(":")[0].strip(): float(line.split(":")[1].split("mm")[0])
        for line in out.splitlines()
        if line.startswith("    a:") or line.startswith("    b:")
    }
    assert lengths["a"] == pytest.approx(120, abs=0.4)
    assert lengths["b"] == pytest.approx(180, abs=0.6)
    assert (sheet_project.output_dir / "scratch/photos/sheet-rect-marked.png").is_file()

    assert main([*args, "--crop", "25,45,55,75"]) == 0
    out = capsys.readouterr().out
    zoom = Image.open(sheet_project.output_dir / "scratch/photos/sheet-rect-25-45-55-75.png")
    assert max(zoom.size) >= photo.MIN_SIDE and "grid every 2 mm" in out


def test_plane_in_relative_units_scaled_by_a_reference(sheet_project):
    corners = ",".join(f"{v:.1f}" for v in sheet_corners().ravel())
    h = sheet_camera()
    a, b, c = (photo.apply(h, m) for m in MARKS)
    seg = f"ab={a[0]},{a[1]},{b[0]},{b[1]}"
    ref = f"{a[0]},{a[1]},{c[0]},{c[1]}=180"  # the owner measured this one
    data = photo.run(sheet_project, "sheet", plane=corners, segs=[seg], ref=ref)
    assert data["plane"]["unit"] == "u"
    assert data["segments"][0]["mm"] == pytest.approx(120, abs=0.5)


def test_check_image_and_saved_measurement(sheet_project, capsys):
    """Every measurement draws a check image (the photo with the corners and points used,
    the rectified view, close-ups); --save keeps it with its values in measurements/."""
    from ruamel.yaml import YAML

    corners = ",".join(f"{v:.1f}" for v in sheet_corners().ravel())
    args = ["photo", "holder", "sheet", "--plane", f"{corners}=210", "--snap", "8", "--rectify"]
    assert main([*args, "--seg", "a=35,55,155,55", "--save", "marks"]) == 0
    out = capsys.readouterr().out
    assert "check image (photo with the points used, close-ups)" in out
    assert "saved: measurements/marks.yaml" in out
    check = Image.open(sheet_project.output_dir / "scratch/photos/sheet-check.png")
    assert check.width == photo.CHECK_WIDTH and check.height > 600

    folder = sheet_project.dir / "measurements"
    assert Image.open(folder / "marks.png").size == check.size
    record = YAML(typ="safe").load((folder / "marks.yaml").read_text(encoding="utf-8"))
    assert record["photo"] == "input/images/sheet.jpg"
    assert record["values"][0]["name"] == "a"
    assert record["values"][0]["mm"] == pytest.approx(120, abs=0.4)
    assert len(record["corners"]) == 4 and "--save" not in record["command"]
    assert record["command"].startswith("cad photo holder sheet.jpg --plane ")

    (saved,) = photo.list_measurements(sheet_project)
    assert saved["image"] == "measurements/marks.png"
    assert photo.values_text(saved).startswith("a 12")

    assert main(["status", "holder"]) == 0
    assert "photo measurements (measurements/" in capsys.readouterr().out

    with pytest.raises(ProjectError, match="give at least one --seg"):
        photo.run(sheet_project, "sheet", plane=corners, save="nothing")
    with pytest.raises(ProjectError, match="lowercase letters"):
        photo.run(sheet_project, "sheet", segs=["a=1,1,5,5"], save="Bad Name")


def test_relative_plane_note_after_a_reference(sheet_project):
    corners = ",".join(f"{v:.1f}" for v in sheet_corners().ravel())
    h = sheet_camera()
    a, b, c = (photo.apply(h, m) for m in MARKS)
    seg = f"ab={a[0]},{a[1]},{b[0]},{b[1]}"
    without = photo.run(sheet_project, "sheet", plane=corners, segs=[seg])
    assert without["plane"]["note"].endswith(photo.RELATIVE_HINT)
    ref = f"{a[0]},{a[1]},{c[0]},{c[1]}=180"
    data = photo.run(sheet_project, "sheet", plane=corners, segs=[seg], ref=ref)
    assert photo.RELATIVE_HINT not in data["plane"]["note"]
    assert "mm from the --ref length" in data["plane"]["note"]


def test_heic_photos_open(project):
    pillow_heif = pytest.importorskip("pillow_heif")
    images = project.dir / "input" / "images"
    images.mkdir(parents=True, exist_ok=True)
    pillow_heif.register_heif_opener()
    try:
        Image.new("RGB", (64, 48), (200, 10, 10)).save(images / "phone.heic")
    except (KeyError, OSError, ValueError):
        pytest.skip("no HEIF encoder in this build")
    assert photo.load_upright(images / "phone.heic").size == (64, 48)
