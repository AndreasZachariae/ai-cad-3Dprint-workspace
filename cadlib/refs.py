"""Reference geometry: measure meshes and STEP files, and turn meshes into solids (D-061).

`cad ref <slug> [file]` prints what a modelling run needs to know about a reference file in
`input/refs/` (bounds, volume, bodies, cross-sections with outline sizes and hole
diameters) and, with `--plot`, writes one image of the sections and one with four views to
`output/scratch/refs/`. Before this, every run wrote its own trimesh script for that, and
lost time on missing packages and API changes.

`mesh_solid()` turns a closed triangle mesh into an exact build123d solid (one planar face
per triangle, coplanar faces merged), so an STL can be used in booleans: cut, extend or
remix an existing part. `cadlib.project.load_ref_solid()` is the model.py entry point.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from cadlib.project import Project, ProjectError

AXES = {"x": 0, "y": 1, "z": 2}
# Rigid transforms (rotation with det +1, then the level offset) from world coordinates to
# the section plane: the 2D coordinates are the other two world axes, so a section's
# numbers read like the model's (z: x/y; x: y/z; y: x/z).
_PLANE_ROWS = {
    "z": ((1, 0, 0), (0, 1, 0), (0, 0, 1)),
    "x": ((0, 1, 0), (0, 0, 1), (1, 0, 0)),
    "y": ((1, 0, 0), (0, 0, 1), (0, -1, 0)),
}
PLANE_LABELS = {"z": ("x", "y"), "x": ("y", "z"), "y": ("x", "z")}
ROUND = 0.97  # circularity 4πA/P² above which an outline is reported as a diameter
MAX_HOLES = 8  # per region in the text; the plot shows all
DEFAULT_SECTIONS = 6
MESH_SUFFIXES = {".stl", ".obj", ".3mf", ".ply", ".off"}  # read by trimesh


def scratch_dir(project: Project) -> Path:
    """`output/scratch/`: kept by `cad build` (cadlib.build.KEEP_IN_OUTPUT)."""
    return project.output_dir / "scratch"


# --- loading --------------------------------------------------------------------------


def load_mesh(path: Path):
    """A reference file as one trimesh.Trimesh (STEP/BREP are tessellated at 0.05 mm)."""
    import trimesh

    suffix = path.suffix.lower()
    if suffix in MESH_SUFFIXES:
        mesh = trimesh.load(path, force="mesh", process=True)
        if not isinstance(mesh, trimesh.Trimesh) or len(mesh.faces) == 0:
            raise ProjectError(f"{path.name}: no triangles found")
        return mesh
    if suffix in (".step", ".stp", ".brep"):
        from build123d import import_brep, import_step

        from cadlib.mesh import mesh_shape

        shape = import_brep(path) if suffix == ".brep" else import_step(path)
        m = mesh_shape(shape)
        return trimesh.Trimesh(m.vertices, m.triangles, process=True)
    if suffix == ".f3d":
        raise ProjectError(f"{path.name}: export it as STEP from Fusion to measure it")
    raise ProjectError(f"{path.name}: unsupported reference format {suffix}")


def resolve_ref(project: Project, name: str) -> Path:
    """A file in input/refs by name, by unique prefix, or by a path inside the project."""
    folder = project.refs_dir
    direct = [folder / name, project.dir / name, Path(name)]
    for path in direct:
        if path.is_file():
            return path.resolve()
    matches = [p for p in project.refs() if p.name.startswith(name)]
    if len(matches) == 1:
        return matches[0]
    known = ", ".join(p.name for p in project.refs()) or "none"
    if matches:
        raise ProjectError(f"{name!r} matches several reference files: {known}")
    raise ProjectError(f"no reference file {name!r} in {folder} (there: {known})")


# --- analysis -------------------------------------------------------------------------


@dataclass
class Outline:
    """One closed loop of a section: an outer boundary or a hole."""

    center: tuple[float, float]
    size: tuple[float, float]  # bounding box in the plane's two axes
    area: float
    circularity: float

    @property
    def round(self) -> bool:
        return self.circularity >= ROUND

    @property
    def diameter(self) -> float:
        return float(sum(self.size) / 2)

    def as_dict(self) -> dict[str, Any]:
        d = {
            "center": [round(c, 3) for c in self.center],
            "size": [round(s, 3) for s in self.size],
            "area": round(self.area, 3),
            "circularity": round(self.circularity, 4),
        }
        if self.round:
            d["diameter"] = round(self.diameter, 3)
        return d

    def text(self) -> str:
        at = f"({self.center[0]:.2f}, {self.center[1]:.2f})"
        if self.round:
            return f"Ø{self.diameter:.2f} at {at}"
        return f"{self.size[0]:.2f} × {self.size[1]:.2f} at {at}"


def _outline(coords) -> Outline:
    from shapely.geometry import Polygon

    poly = Polygon(coords)
    lo_x, lo_y, hi_x, hi_y = poly.bounds
    perimeter = poly.exterior.length or 1.0
    return Outline(
        center=((lo_x + hi_x) / 2, (lo_y + hi_y) / 2),
        size=(hi_x - lo_x, hi_y - lo_y),
        area=abs(poly.area),
        circularity=4 * math.pi * abs(poly.area) / perimeter**2,
    )


def plane_matrix(axis: str, level: float) -> np.ndarray:
    """4×4 transform from world coordinates to the section plane at `level` along `axis`."""
    m = np.eye(4)
    m[:3, :3] = np.array(_PLANE_ROWS[axis], dtype=float)
    m[2, 3] = -level if axis != "y" else level
    return m


def section_polygons(mesh, axis: str, level: float) -> list:
    """Shapely polygons (with holes) of the cut at `level`, in the plane's world axes."""
    normal = np.zeros(3)
    normal[AXES[axis]] = 1.0
    origin = np.zeros(3)
    origin[AXES[axis]] = level
    path = mesh.section(plane_origin=origin, plane_normal=normal)
    if path is None:
        return []
    planar, _ = path.to_2D(to_2D=plane_matrix(axis, level), check=False)
    return list(planar.polygons_full)


def section(mesh, axis: str, level: float) -> dict[str, Any]:
    regions = []
    for poly in section_polygons(mesh, axis, level):
        outer = _outline(poly.exterior.coords)
        holes = sorted((_outline(ring.coords) for ring in poly.interiors), key=lambda o: -o.area)
        regions.append({"outer": outer, "holes": holes, "area": float(poly.area)})
    regions.sort(key=lambda r: -r["area"])
    return {"level": float(level), "regions": regions}


def default_levels(mesh, axis: str, count: int) -> list[float]:
    lo, hi = mesh.bounds[0][AXES[axis]], mesh.bounds[1][AXES[axis]]
    if count <= 0 or hi - lo <= 0:
        return []
    step = (hi - lo) / count
    return [round(float(lo + step * (i + 0.5)), 3) for i in range(count)]


def analyse(
    path: Path,
    axis: str = "z",
    count: int = DEFAULT_SECTIONS,
    at: list[float] | None = None,
    sections: bool = True,
) -> dict[str, Any]:
    """Everything `cad ref` prints about one reference file (also its --json)."""
    mesh = load_mesh(path)
    lo, hi = mesh.bounds
    bodies = mesh.split(only_watertight=False) if mesh.body_count > 1 else [mesh]
    data: dict[str, Any] = {
        "file": path.name,
        "triangles": int(len(mesh.faces)),
        "watertight": bool(mesh.is_watertight),
        "bounds": {"min": lo.round(3).tolist(), "max": hi.round(3).tolist()},
        "size": (hi - lo).round(3).tolist(),
        "volume_mm3": round(float(mesh.volume), 2) if mesh.is_watertight else None,
        "area_mm2": round(float(mesh.area), 2),
        "center_mass": mesh.center_mass.round(3).tolist() if mesh.is_watertight else None,
        "bodies": [
            {
                "size": (b.bounds[1] - b.bounds[0]).round(3).tolist(),
                "center": ((b.bounds[1] + b.bounds[0]) / 2).round(3).tolist(),
                "volume_mm3": round(float(b.volume), 2) if b.is_watertight else None,
            }
            for b in bodies
        ],
        "axis": axis,
        "sections": [],
    }
    if sections:
        levels = at if at else default_levels(mesh, axis, count)
        data["sections"] = [section(mesh, axis, level) for level in levels]
    return data


def _groups(regions: list[dict[str, Any]]) -> list[list[dict[str, Any]]]:
    """Regions of the same size, area and holes (a symmetric pattern) as one group."""

    def key(r: dict[str, Any]) -> tuple:
        size = tuple(sorted(round(v, 1) for v in r["outer"].size))
        holes = tuple(tuple(sorted(round(v, 1) for v in h.size)) for h in r["holes"])
        return (size, round(r["area"], 0), holes)

    groups: dict[tuple, list[dict[str, Any]]] = {}
    for reg in regions:
        groups.setdefault(key(reg), []).append(reg)
    return list(groups.values())


def _fmt(values) -> str:
    return " × ".join(f"{v:.2f}" for v in values)


def text(data: dict[str, Any]) -> str:
    """The compact text of `cad ref` for one file."""
    lo = ", ".join(f"{v:.2f}" for v in data["bounds"]["min"])
    hi = ", ".join(f"{v:.2f}" for v in data["bounds"]["max"])
    lines = [
        f"{data['file']}  ({data['triangles']:,} triangles; mesh units read as mm)",
        f"  size {_fmt(data['size'])} mm · bounds min ({lo}) max ({hi})",
    ]
    if max(data["size"]) < 5:
        lines.append("  ⚠ under 5 mm overall: the file may be in cm, m or inches")
    closed = "watertight" if data["watertight"] else "NOT watertight (open edges: no volume)"
    volume = (
        f"volume {data['volume_mm3'] / 1000:.2f} cm³ · " if data["volume_mm3"] is not None else ""
    )
    count = len(data["bodies"])
    lines.append(f"  {volume}{closed} · {count} bod{'y' if count == 1 else 'ies'}")
    if len(data["bodies"]) > 1:
        for i, b in enumerate(data["bodies"][:12], 1):
            vol = f", {b['volume_mm3'] / 1000:.2f} cm³" if b["volume_mm3"] is not None else ""
            lines.append(
                f"    body {i}: {_fmt(b['size'])} mm at "
                f"({', '.join(f'{v:.2f}' for v in b['center'])}){vol}"
            )
    if data["sections"]:
        u, v = PLANE_LABELS[data["axis"]]
        lines.append(
            f"  sections across {data['axis']} (outlines as {u} × {v}, centers ({u}, {v})):"
        )
        for sec in data["sections"]:
            regions = sec["regions"]
            if not regions:
                lines.append(f"    {data['axis']}={sec['level']:8.2f}: empty")
                continue
            head = f"    {data['axis']}={sec['level']:8.2f}: "
            for i, group in enumerate(_groups(regions)):
                reg = group[0]
                holes = reg["holes"]
                hole_text = ""
                if holes:
                    shown = "; ".join(h.text() for h in holes[:MAX_HOLES])
                    more = f"; +{len(holes) - MAX_HOLES} more" if len(holes) > MAX_HOLES else ""
                    hole_text = f" · {len(holes)} hole(s): {shown}{more}"
                prefix = head if i == 0 else " " * len(head)
                if len(group) == 1:
                    lines.append(
                        f"{prefix}outline {reg['outer'].text()}, area {reg['area']:.1f} mm²"
                        f"{hole_text}"
                    )
                else:
                    shape = reg["outer"]
                    size = f"Ø{shape.diameter:.2f}" if shape.round else _fmt(shape.size)
                    centers = ", ".join(
                        f"({r['outer'].center[0]:.2f}, {r['outer'].center[1]:.2f})" for r in group
                    )
                    lines.append(
                        f"{prefix}{len(group)}× outline {size}, area {reg['area']:.1f} mm² each"
                        f"{hole_text}; at {centers}"
                    )
    return "\n".join(lines)


def to_json(data: dict[str, Any]) -> dict[str, Any]:
    out = dict(data)
    out["sections"] = [
        {
            "level": s["level"],
            "regions": [
                {
                    "outer": r["outer"].as_dict(),
                    "area": round(r["area"], 3),
                    "holes": [h.as_dict() for h in r["holes"]],
                }
                for r in s["regions"]
            ],
        }
        for s in data["sections"]
    ]
    return out


# --- images ---------------------------------------------------------------------------


def sections_png(path: Path, axis: str, levels: list[float], out: Path) -> Path:
    """One image with every section (filled, holes labelled with their size)."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import PathPatch
    from matplotlib.path import Path as MPath

    mesh = load_mesh(path)
    levels = levels or default_levels(mesh, axis, DEFAULT_SECTIONS)
    cols = min(3, max(1, len(levels)))
    rows = -(-len(levels) // cols)
    fig, axes = plt.subplots(rows, cols, figsize=(5.2 * cols, 5.0 * rows), squeeze=False)
    u, v = PLANE_LABELS[axis]
    for ax, level in zip(axes.ravel(), levels, strict=False):
        polys = section_polygons(mesh, axis, level)
        for poly in polys:
            rings = [np.asarray(poly.exterior.coords)] + [
                np.asarray(r.coords) for r in poly.interiors
            ]
            verts = np.concatenate(rings)
            codes = np.concatenate(
                [[MPath.MOVETO] + [MPath.LINETO] * (len(r) - 2) + [MPath.CLOSEPOLY] for r in rings]
            )
            ax.add_patch(PathPatch(MPath(verts, codes), facecolor="#9ec5e8", edgecolor="#1f4e79"))
            for ring in poly.interiors:
                hole = _outline(ring.coords)
                ax.annotate(
                    hole.text().split(" at ")[0],
                    hole.center,
                    ha="center",
                    va="center",
                    fontsize=7,
                    color="#b00000",
                )
        ax.set_title(f"{axis} = {level:.2f}", fontsize=10)
        ax.set_aspect("equal")
        ax.autoscale_view()
        ax.grid(True, linewidth=0.3)
        ax.set_xlabel(f"{u} (mm)", fontsize=8)
        ax.set_ylabel(f"{v} (mm)", fontsize=8)
        ax.tick_params(labelsize=7)
        if not polys:
            ax.text(0.5, 0.5, "empty", transform=ax.transAxes, ha="center")
    for ax in axes.ravel()[len(levels) :]:
        ax.axis("off")
    fig.suptitle(f"{path.name}: sections across {axis}", fontsize=12)
    fig.tight_layout()
    out.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out, dpi=100)
    plt.close(fig)
    return out


def views_png(path: Path, out: Path) -> Path | None:
    """Iso, front, top and right of the mesh in one image (the review sheet's layout)."""
    import tempfile

    from cadlib import render
    from cadlib.mesh import Mesh

    mesh = load_mesh(path)
    m = Mesh(
        np.asarray(mesh.vertices, dtype=float),
        np.asarray(mesh.faces, dtype=int),
        np.zeros(len(mesh.faces), dtype=int),
    )
    with tempfile.TemporaryDirectory() as tmp:
        views = ["iso", "front", "top", "right"]
        paths = render.render_part(m, path.stem, "#d9a441", Path(tmp), views)
        size = " x ".join(f"{v:.1f}" for v in mesh.bounds[1] - mesh.bounds[0])
        return render.review_sheet(
            path.name,
            (mesh.bounds[1] - mesh.bounds[0]).tolist(),
            "",
            dict(zip(views, paths, strict=True)),
            out,
            title=f"{path.name} (reference): {size} mm, file coordinates",
        )


# --- mesh → solid ---------------------------------------------------------------------


def mesh_solid(mesh, tolerance: float = 1e-3, unify: bool = True):
    """An exact build123d shape from a closed triangle mesh (a trimesh.Trimesh or a path).

    Every triangle becomes a planar face; the faces are sewn into shells, each shell into a
    solid (outward oriented), and coplanar faces are merged (`unify`) so flat sides become
    one face and booleans stay fast. One body gives a `Solid`, several a `Compound`.
    Raises ProjectError for a mesh that is not watertight: repair it first (or use
    `load_ref()` for display and collision checks only).
    """
    import trimesh
    from build123d import Compound, Solid
    from OCP.BRepBuilderAPI import (
        BRepBuilderAPI_MakeFace,
        BRepBuilderAPI_MakePolygon,
        BRepBuilderAPI_MakeSolid,
        BRepBuilderAPI_Sewing,
    )
    from OCP.gp import gp_Pnt
    from OCP.ShapeFix import ShapeFix_Solid
    from OCP.ShapeUpgrade import ShapeUpgrade_UnifySameDomain
    from OCP.TopAbs import TopAbs_SHELL
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopoDS import TopoDS

    if not isinstance(mesh, trimesh.Trimesh):
        mesh = load_mesh(Path(mesh))
    if not mesh.is_watertight:
        raise ProjectError(
            "mesh_solid(): the mesh is not watertight (open edges), so it has no inside. "
            "Repair it (e.g. trimesh.repair.fill_holes) or use load_ref() for display only."
        )
    sewing = BRepBuilderAPI_Sewing(tolerance)
    areas = mesh.area_faces
    for triangle, area in zip(mesh.triangles, areas, strict=True):
        if area < 1e-9:
            continue  # degenerate: no face
        corners = [gp_Pnt(*(float(c) for c in vertex)) for vertex in triangle]
        wire = BRepBuilderAPI_MakePolygon(*corners, True).Wire()
        sewing.Add(BRepBuilderAPI_MakeFace(wire, True).Face())
    sewing.Perform()
    sewed = sewing.SewedShape()

    solids = []
    explorer = TopExp_Explorer(sewed, TopAbs_SHELL)
    while explorer.More():
        maker = BRepBuilderAPI_MakeSolid(TopoDS.Shell(explorer.Current()))  # OCP 8: no `_s`
        fix = ShapeFix_Solid(maker.Solid())
        fix.Perform()
        shape = fix.Solid()
        if unify:
            unifier = ShapeUpgrade_UnifySameDomain(shape, True, True, False)
            unifier.Build()
            shape = unifier.Shape()
        solids.append(Solid(TopoDS.Solid(shape)))
        explorer.Next()
    if not solids:
        raise ProjectError("mesh_solid(): sewing gave no closed shell")
    for s in solids:
        if s.volume < 0:
            raise ProjectError("mesh_solid(): a body came out inside-out")
    return solids[0] if len(solids) == 1 else Compound(solids)
