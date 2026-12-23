# model.py and project.yaml: the API on one page

Everything a `model.py` and its requirement checks can use, with exact signatures. Read
this instead of the `cadlib/` sources. Worked models: `projects/example-wall-hook`
(screws, loads, drawing dims), `projects/example-cable-clip`, `examples/*` (golden).
build123d itself: the `build123d-reference` skill (`toolchain/docs/`).

## model.py contract (spec §8.3)

```python
"""<Name> — <purpose>. Units: mm.

Design coordinates: <where the wall/floor/mating part is, which axis points where>.
"""

from build123d import Align, Box, Cylinder, Part, Pos, Rot  # import what you use

from cadlib import drawing as dwg
from cadlib import hardware
from cadlib import strength as st
from cadlib.config import print_rules
from cadlib.params import Param, params_dataclass


@params_dataclass
class Params:  # every dimension that matters; the web UI shows them as sliders
    width: float = Param(40.0, min=20.0, max=60.0, step=1.0, unit="mm", doc="Hook width (Y)")
    screw: str = Param("M4", choices=["M3", "M4", "M5"], doc="Wall screws")


def build(p: Params) -> dict[str, Part]:  # required; parts in design orientation (as assembled)
    ...
    return {"hook": hook}  # part names: lowercase a-z 0-9 _ -


def measures(p: Params, parts: dict[str, Part]) -> dict[str, float]:  # for measure:<name>
    return {"seat_reach": ...}  # measure the geometry (bbox, slab intersections); never echo p


def critical_dims(p: Params, parts: dict[str, Part]) -> list:  # drawing + web viewer
    return [*dwg.holes("hook", parts["hook"], param="screw"),
            dwg.Linear("hook", (0, y, 0), (0, -y, 0), axis="Y", param="width")]


def analysis(p: Params, parts: dict[str, Part]) -> list:  # one case per failure mode
    return [st.cantilever_bending("arm_bending", "hook", length=..., stress_axis="X",
                                  section=st.Rect(b=p.width, h=p.arm_thickness), requirement="R1")]


if __name__ == "__main__":  # keep: VS Code "Run" → OCP CAD Viewer preview
    from cadlib.preview import show_project

    show_project(__file__)
```

- No magic numbers in `build()`: derive from `Params`, `print_rules()` and `hardware`.
- Design orientation only. The print orientation is `print.orientation` in project.yaml.
- The build runs `model.py` in a subprocess with the project folder as working directory.

## cadlib.params

`Param(default, *, min=None, max=None, step=None, unit="", doc="", choices=None)`:
a field of a `@params_dataclass` class (frozen). Types: float, int, bool, str (`choices`
for a drop-down). project.yaml `params:` overrides defaults (the web UI sliders).

## cadlib.config.print_rules()  (config/print_rules.yaml)

`min_wall_mm` 1.2 · `min_feature_mm` 0.8 · `max_overhang_deg` 45 · `max_bridge_mm` 15 ·
`clearance_mm.press` 0.075 / `.sliding` 0.2 / `.loose` 0.35 (per side) ·
`hole_compensation_mm` 0.15 · `first_layer_chamfer_mm` 0.4 ·
`inserts.brand` / `.length` / `.extra_depth_mm`. Read the values from `print_rules()`;
the numbers here are today's defaults.

## cadlib.hardware  (metric sizes "M1.6" "M2" "M2.5" "M3" "M4" "M5" "M6" "M8" "M10")

Cutters are solids to subtract. Each **opens at z = 0 and goes into −Z**, with 0.5 mm
overshoot above z = 0: place it with `Pos(...) * Rot(...)` so −Z points into the material.

| Call | Returns |
|---|---|
| `clearance_hole(size, depth, fit="normal", head=None, compensate=True)` | hole cutter; `fit` close/normal/loose; `head` None, `"socket"` (counterbore) or `"countersunk"` (90°) |
| `nut_trap(size, depth=None, clearance=None, rotation=0.0)` | hex pocket for an ISO 4032 nut |
| `insert_pocket(size, length=None, depth=None, brand=None)` | heat-set insert hole (`length` "standard"/"short") |
| `clearance_diameter(size, fit="normal", compensate=True)` | float: ISO 273 + hole compensation (M4 normal: 4.65) |
| `countersunk_head(size)`, `socket_head(size)` | `.diameter`, `.height` |
| `nut(size)` | `.across_flats`, `.thickness` |
| `insert(size, length=None, brand=None)` | `.hole_diameter`, `.length`, `.outer_diameter`, `.min_wall` |

Wood screws: use the nearest metric size (a 4 mm wood screw → `"M4"`), and say so in a
`source: claude` requirement.

Today's values in mm (holes include the 0.15 mm compensation; inserts: ruthex standard).
Use them for planning; in `model.py` call the functions, never copy the numbers:

| size | clearance close / normal / loose | countersunk head Ø × h | socket head Ø × h | nut s × m | insert hole Ø × length |
|---|---|---|---|---|---|
| M2 | 2.35 / 2.55 / 2.75 | – | 3.98 × 2 | 4 × 1.6 | 3.2 × 4 |
| M2.5 | 2.85 / 3.05 / 3.25 | – | 4.68 × 2.5 | 5 × 2 | 4 × 5.7 |
| M3 | 3.35 / 3.55 / 3.75 | 6 × 1.7 | 5.68 × 3 | 5.5 × 2.4 | 4 × 5.7 |
| M4 | 4.45 / 4.65 / 4.95 | 8 × 2.3 | 7.22 × 4 | 7 × 3.2 | 5.6 × 8.1 |
| M5 | 5.45 / 5.65 / 5.95 | 10 × 2.8 | 8.72 × 5 | 8 × 4.7 | 6.4 × 9.5 |
| M6 | 6.55 / 6.75 / 7.15 | 12 × 3.3 | 10.22 × 6 | 10 × 5.2 | 8 × 12.7 |
| M8 | 8.55 / 9.15 / 10.15 | 16 × 4.4 | 13.27 × 8 | 13 × 6.8 | 9.6 × 12.7 |

## Materials (config/materials.yaml)

`cadlib.config.materials().materials["PETG"]`: each value is `Sourced` (`.value`,
`.source`, `.note`): `youngs_modulus_xy_mpa`, `tensile_strength_xy_mpa`,
`tensile_strength_z_mpa`, `flexural_strength_mpa`, `flexural_modulus_mpa`,
`density_g_cm3`, `heat_deflection_c`, `derating_factor`, `cross_layer_factor`,
`max_overhang_deg`; plain: `structural_walls`, `structural_infill_percent`,
`enclosure_required`. Use them for hand estimates the load cases do not cover (snap-fit
strain, spring force); `analysis()` load cases take the material from project.yaml
themselves.

| id | E (X-Y) MPa | tensile X-Y / Z MPa | density g/cm³ | derating × cross-layer | HDT °C | enclosure |
|---|---|---|---|---|---|---|
| PLA | 2580 | 35 / 31 | 1.24 | 0.5 × 0.5 | 54 | no |
| PETG | 2780 | 51 / 35 | 1.25 | 0.5 × 0.5 | 68 | no |
| ASA/ABS | 2200 | 33 / 28 | 1.05 | 0.5 × 0.5 | 84 | yes |

## cadlib.strength (`analysis()`)

Sections: `st.Rect(b, h)` (h along the load) · `st.Round(d)` · `st.Tube(D, d)` ·
`st.RectTube(b, h, t)`.

Load cases, all `(name, part, *, ..., stress_axis, requirement=None, force_N=None,
force_factor=1.0, force_note="", title="", assumptions=())`:

| Case | Own arguments |
|---|---|
| `cantilever_bending` | `length`, `section`, `load="point"`, `deflection=True` |
| `beam_bending` (two supports, mid-span) | `span`, `section`, `load="point"`, `deflection=True` |
| `tension` | `area` (mm²) |
| `bearing_pressure` (pin/screw on its hole wall) | `diameter`, `thickness` |
| `pullout` (insert or screw head pulled through) | `diameter`, `length`, `what="insert"` or `"screw head"` |

- `stress_axis`: `"X"`, `"Y"`, `"Z"` or a vector, in **design** coordinates: the direction
  of the governing stress (bending: along the beam). cadlib maps it to the print
  orientation and applies the cross-layer factor.
- The force comes from the `load` requirement named in `requirement` (`force_N` there);
  `force_factor` scales it for a lever (explain it in `force_note`). Without a
  requirement, give `force_N`.
- Met when utilization ≤ 1 / safety factor. Every `load` requirement needs a case.

## cadlib.drawing (`critical_dims()`)

- `dwg.Linear(part, p1, p2, axis=None, view="auto", label=None, name=None,
  requirement=None, param=None)`: distance p1 → p2 along a world axis ("X"/"Y"/"Z");
  points are tuples, Vectors, Vertices or shapes (their centre). `view`: auto, front, top,
  right.
- `dwg.Diameter(part, at, diameter=None, axis=None, centers=(), count=None, label=None,
  suffix="", view="auto", name=None, requirement=None, param=None)`: `at` is a cylindrical
  Face, a circular Edge, a `find_holes()` entry, or a point (then give `diameter`, `axis`).
- `dwg.holes(part, shape, min_diameter=0.0, param=None)`: callouts for every hole.
- Give `param="<field>"` to every dimension a parameter sets, including the overall sizes
  (drawing label "width = 50", named line in the web viewer, D-052).

## Other helpers

- `cadlib.project.load_ref("<file>")`: a file from `input/refs` (STEP/BREP exact, STL as a
  mesh for display and `ref_clearance` only).
- `cadlib.project.load_ref_solid("<file>", unify=True)`: an STL/OBJ/3MF from `input/refs` as
  an exact solid (planar faces, coplanar ones merged) for booleans: cut, extend or remix an
  existing printed part. Needs a watertight mesh; several bodies give a Compound. 25k
  triangles take a few seconds: call it once per build.
- `cadlib.checks.find_holes(shape)`: holes grouped by axis (dicts), e.g. for `Diameter(at=)`.

Scratch scripts (`projects/<slug>/output/scratch/`, kept by `cad build`; run them from the
repository root): `from cadlib.scratch import open_model`, then
`m = open_model("<slug>", <param>=<value>)` gives `m.parts`, `m.params`, `m.measures()`,
`m.module` (no `import model`), and makes the project active so `load_ref()` works.
`cadlib.project.use_project("<slug>")` only activates it. Reference meshes: `cad ref <slug>
<file> --plot` (size, bodies, sections with hole sizes, images) before writing a script;
`cadlib.refs.load_mesh(path)` gives a `trimesh.Trimesh` (shapely, networkx, rtree and
manifold3d are installed: sections, `.split()`, proximity and mesh booleans work).

Installed for scratch analysis, no install needed (D-062): `cv2` (OpenCV: homography,
`warpPerspective`, contours, Canny, Hough circles, `cornerSubPix`, ArUco and chessboard
markers), `skimage` (edges, `measure.regionprops`, sub-pixel fits, RANSAC circles/ellipses),
`scipy`, `sympy` (equations, geometry), `sklearn`, `numpy`, `matplotlib`, `PIL` (with
`pillow_heif`: HEIC photos), `pypdfium2` (a datasheet PDF page as an image, its text),
`shapely`, `trimesh`, `ezdxf`, `requests` and `httpx` (download a file the web search
found). `cadlib.photo` has the pieces of `cad photo`: `load_upright`, `focal_length`,
`find_rects`, `snap_corners`, `fit_plane`, `rectify`, `measure`, `check_sheet` (the check
image: photo with the points used, the measured view, close-ups), `save_measurement` and
`list_measurements` (`measurements/<name>.yaml` + `.png`, D-063).

## project.yaml requirements (schema: `cadlib/schema.py`)

```yaml
  - id: R1                  # next free id; never reused (archived ones count)
    text: Holds 3 kg (29.4 N) hanging on the arm, safety factor 2
    kind: load              # dimension | fit | load | feature | constraint | note
    added: 2026-12-22
    source: user            # user | claude (proposed: the owner must confirm)
    check: {type: load, force_N: 29.4, safety_factor: 2.0}
    status: open            # open | met | violated | unverifiable | archived
    evidence: ""            # for requirements without a check: why met / unverifiable
```

Check types (D-024); values are `"param:<field>"` or `"measure:<name>"`:

| type | fields |
|---|---|
| `bbox` | `part` (omit: assembly), `max_mm: [x, y, z]`, `min_mm: [x, y, z]` (null = any), `tol_mm` 0.01 |
| `dimension` | `value`, `target_mm` ± `tol_mm` (0.05) and/or `min_mm`, `max_mm` |
| `clearance` | `clearance_mm`, then `value` + `target_mm` (a mating part of known size) or `hole` + `shaft` (both measured); `per_side: true` for diametral values; `tol_mm` 0.05 |
| `hole` | `part`, `diameter_mm`, `count` (distinct axes), `tol_mm` 0.02, `min_arc_deg` 270 |
| `ref_clearance` | `part`, `ref` (file in input/refs), `min_mm` 0 |
| `load` | `force_N`, `safety_factor` 2.0 (needs an `analysis()` case naming it) |

`print:` `printer: auto | a1-mini | x1c | h2s` · `material: PLA | PETG | ASA/ABS` ·
`orientation: {<part>: auto | as-modeled | face:±X|Y|Z | rot:[rx, ry, rz]}` ·
`allow_multiple_solids: [<part>]`. `params: {<field>: value}` overrides defaults.
