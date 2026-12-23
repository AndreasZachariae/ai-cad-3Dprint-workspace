"""Measure in photos: grid, rectangles, perspective removed, lengths (`cad photo`, D-061, D-062).

An image read by Claude is scaled down and has no coordinates, and a photo taken at an angle
shrinks what is far away, so sizes read "by eye" are rough. Perspective first, then zoom:

1. grid:      `cad photo <slug> <image> [--crop X0,Y0,X1,Y1] [--grid STEP]` writes
              `output/scratch/photos/<stem>-grid[-crop].png`: the photo with a labelled grid in
              the coordinates of the original (upright) photo, so points read in a zoomed crop
              and in the full view agree.
2. rectangles: `--find-rect` finds rectangles (paper sheet, card, box face, a flat face of
              the part) and prints their corners in order, their side ratio and a ready
              `--plane` value (`<stem>-rects.png` shows them numbered).
3. plane:     `--plane X1,Y1,...,X4,Y4[=W[xH]]`: four corners of a rectangle in the plane to
              measure, in order around it, starting at the corner that becomes (0, 0); the
              first side is W mm long. Without H the other side comes from the side ratio,
              which the camera's focal length (EXIF) gives; without W the plane is in relative
              units (first side = 100) until a `--ref` scales it. `--snap R` moves each corner
              onto the photo's corner within R px (sub-pixel).
4. rectify:   `--rectify` warps the photo onto that plane (a homography): a straight top view
              with a grid in plane coordinates (mm). `--crop`, `--seg` and `--ref` then take
              plane coordinates, as the grid labels them. Zoom with `--crop` in mm.
5. measure:   `--seg NAME=X1,Y1,X2,Y2` (several): lengths, ratios to the first one, and mm
              from the plane or from `--ref X1,Y1,X2,Y2=MM` (a known length in the same plane).
              Writes `<stem>[-rect]-marked.png` with the segments drawn and labelled: use it as
              the image of a measure question, so the owner sees which distance is meant.

Only points in the plane are true to scale; what stands above or below it is not.
"""

from __future__ import annotations

import math
import re
import shlex
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

from cadlib.project import Project, ProjectError

MAX_SIDE = 1568  # the long side Claude reads an image at without scaling it down
MIN_SIDE = 900  # small crops are enlarged to this long side
MAX_ZOOM = 4.0  # a rectified crop is drawn at most this much finer than the photo resolves
GRID_STEPS = (0.1, 0.2, 0.5, 1, 2, 5, 10, 20, 25, 50, 100, 200, 250, 500, 1000, 2000, 5000)
GRID_LINES = 18  # at most this many grid lines across the long side
COLORS = ("#ff2d2d", "#00c8ff", "#ffd400", "#3cff3c", "#ff7bff", "#ff9a00")
NUM = r"-?\d+(?:\.\d+)?"
RIGHT_ANGLE = 10.0  # degrees a found shape's corner may be off 90 in space to count as rectangle
FILM_DIAGONAL = math.hypot(36, 24)  # mm: "35 mm equivalent" focal lengths refer to it
KNOWN_RECTANGLES = (  # long side / short side
    ("A-series sheet (A4: 297 × 210 mm)", math.sqrt(2)),
    ("US letter sheet (279.4 × 215.9 mm)", 279.4 / 215.9),
    ("ID card / credit card (85.6 × 54.0 mm)", 85.6 / 53.98),
    ("square", 1.0),
)


def photos_dir(project: Project) -> Path:
    return project.output_dir / "scratch" / "photos"


def register_heif() -> None:
    """Let Pillow open HEIC/HEIF photos (phones), if pillow-heif is installed."""
    try:
        import pillow_heif
    except ImportError:  # pragma: no cover - a dependency since D-062
        return
    pillow_heif.register_heif_opener()


def resolve_image(project: Project, name: str) -> Path:
    """An image by name in input/images, by unique prefix, or a path inside the project."""
    from cadlib.project import IMAGE_SUFFIXES

    folder = project.dir / "input" / "images"
    for path in (folder / name, project.dir / name, Path(name)):
        if path.is_file():
            return path.resolve()
    images = sorted(p for p in folder.glob("*") if p.suffix.lower() in IMAGE_SUFFIXES)
    matches = [p for p in images if p.name.startswith(name)]
    if len(matches) == 1:
        return matches[0]
    known = ", ".join(p.name for p in images) or "none"
    if matches:
        raise ProjectError(f"{name!r} matches several images: {known}")
    raise ProjectError(f"no image {name!r} in {folder} (there: {known})")


def load_upright(path: Path):
    """The photo as RGB, rotated as the camera meant it (EXIF orientation)."""
    from PIL import Image, ImageOps, UnidentifiedImageError

    register_heif()
    try:
        image = Image.open(path)
    except UnidentifiedImageError as exc:
        raise ProjectError(f"{path.name}: cannot read this image format") from exc
    return ImageOps.exif_transpose(image).convert("RGB")


def focal_length(path: Path, size: tuple[int, int]) -> tuple[float | None, str]:
    """The camera's focal length in pixels of the photo, from EXIF (35 mm equivalent)."""
    from PIL import Image

    register_heif()
    try:
        with Image.open(path) as image:
            exif = image.getexif()
            sub = exif.get_ifd(0x8769)
    except Exception:  # noqa: BLE001 - no EXIF: no focal length
        return None, "no EXIF"
    f35 = sub.get(0xA405) or exif.get(0xA405)  # FocalLengthIn35mmFilm
    if not f35:
        return None, "no focal length in EXIF"
    return float(f35) * math.hypot(*size) / FILM_DIAGONAL, f"EXIF, {float(f35):g} mm equiv."


# --- parsing --------------------------------------------------------------------------


def _numbers(text: str, count: int, what: str) -> list[float]:
    values = re.findall(NUM, text)
    if len(values) != count or not re.fullmatch(rf"\s*{NUM}(?:\s*,\s*{NUM})*\s*", text):
        raise ProjectError(f"{what}: expected {count} comma-separated numbers, got {text!r}")
    return [float(v) for v in values]


def parse_box(text: str) -> tuple[float, float, float, float]:
    x0, y0, x1, y1 = _numbers(text, 4, "--crop")
    if x1 <= x0 or y1 <= y0:
        raise ProjectError(f"--crop {text}: needs X0 < X1 and Y0 < Y1")
    return x0, y0, x1, y1


@dataclass
class Segment:
    name: str
    p1: tuple[float, float]
    p2: tuple[float, float]

    @property
    def pixels(self) -> float:
        return math.dist(self.p1, self.p2)


def parse_segment(text: str, default_name: str) -> Segment:
    name, _, coords = text.rpartition("=")
    x1, y1, x2, y2 = _numbers(coords, 4, f"--seg {text}")
    return Segment(name.strip() or default_name, (x1, y1), (x2, y2))


def parse_ref(text: str) -> tuple[Segment, float]:
    coords, sep, length = text.partition("=")
    if not sep:
        raise ProjectError(f"--ref {text}: give it as X1,Y1,X2,Y2=LENGTH_MM")
    x1, y1, x2, y2 = _numbers(coords, 4, f"--ref {text}")
    mm = _numbers(length, 1, f"--ref {text}")[0]
    if mm <= 0 or (x1, y1) == (x2, y2):
        raise ProjectError(f"--ref {text}: needs two different points and a length > 0")
    return Segment("ref", (x1, y1), (x2, y2)), mm


def parse_plane(text: str) -> tuple[np.ndarray, float | None, float | None]:
    """Corners and the known sizes: `X1,Y1,...,X4,Y4[=W[xH]]` (mm)."""
    coords, sep, size = text.partition("=")
    width = height = None
    if sep:
        match = re.fullmatch(rf"\s*({NUM})\s*(?:[x×*]\s*({NUM})\s*)?", size)
        if not match:
            raise ProjectError(f"--plane {text}: give it as X1,Y1,...,X4,Y4[=W[xH]] (mm)")
        width = float(match.group(1))
        height = float(match.group(2)) if match.group(2) else None
        if width <= 0 or (height is not None and height <= 0):
            raise ProjectError(f"--plane {text}: sizes must be > 0")
    corners = np.array(_numbers(coords, 8, f"--plane {text}")).reshape(4, 2)
    return corners, width, height


# --- geometry -------------------------------------------------------------------------


def homography(src: np.ndarray, dst: np.ndarray) -> np.ndarray:
    """3×3 projective map with dst ~ H @ src for four point pairs (direct linear transform)."""
    rows = []
    for (x, y), (u, v) in zip(src, dst, strict=True):
        rows.append([x, y, 1, 0, 0, 0, -u * x, -u * y, -u])
        rows.append([0, 0, 0, x, y, 1, -v * x, -v * y, -v])
    _, _, vt = np.linalg.svd(np.asarray(rows, dtype=float))
    h = vt[-1].reshape(3, 3)
    return h / h[2, 2]


def apply(h: np.ndarray, point: tuple[float, float]) -> tuple[float, float]:
    x, y, w = h @ np.array([point[0], point[1], 1.0])
    return x / w, y / w


def plane_map(corners: np.ndarray, width: float, height: float) -> np.ndarray:
    """Image → plane for a rectangle whose corners are given in order around it,
    starting at the corner that becomes (0, 0); the first side is `width` long."""
    target = np.array([[0, 0], [width, 0], [width, height], [0, height]], dtype=float)
    return homography(corners, target)


def side_ratio(
    corners: np.ndarray, focal: float | None, center: tuple[float, float]
) -> tuple[float, str]:
    """First side / second side of the rectangle the four image corners show.

    Perspective changes the apparent ratio; with the focal length (pixels) and the principal
    point the true one follows from the corners alone (Zhang & He, "Whiteboard scanning and
    image enhancement", 2007). Without a focal length it is estimated from the corners too,
    which fails when the view is nearly square-on: then the ratio of the pixel lengths is used.
    """
    c = np.asarray(corners, dtype=float)
    m1, m2, m4, m3 = (np.array([x, y, 1.0]) for x, y in c)  # (0,0) (w,0) (w,h) (0,h)
    u0, v0 = center
    with np.errstate(divide="ignore", invalid="ignore"):
        k2 = np.dot(np.cross(m1, m4), m3) / np.dot(np.cross(m2, m4), m3)
        k3 = np.dot(np.cross(m1, m4), m2) / np.dot(np.cross(m3, m4), m2)
        n2 = k2 * m2 - m1
        n3 = k3 * m3 - m1
    pixel_ratio = (math.dist(c[0], c[1]) + math.dist(c[3], c[2])) / (
        math.dist(c[1], c[2]) + math.dist(c[0], c[3])
    )
    if not (np.all(np.isfinite(n2)) and np.all(np.isfinite(n3))):
        return pixel_ratio, "from the pixel lengths (corners do not form a rectangle's image)"
    how = "focal length from EXIF"
    f = focal
    if f is None:
        denominator = n2[2] * n3[2]
        diag = 2 * math.hypot(u0, v0)
        f2 = (
            -(
                (n2[0] * n3[0] - (n2[0] * n3[2] + n2[2] * n3[0]) * u0 + denominator * u0**2)
                + (n2[1] * n3[1] - (n2[1] * n3[2] + n2[2] * n3[1]) * v0 + denominator * v0**2)
            )
            / denominator
            if abs(denominator) > 1e-12
            else -1.0
        )
        if not (f2 > 0 and 0.3 * diag < math.sqrt(f2) < 5 * diag):
            return pixel_ratio, "from the pixel lengths (no focal length: rough)"
        f = math.sqrt(f2)
        how = "focal length estimated from the corners (rough)"
    a_inv = np.linalg.inv(np.array([[f, 0, u0], [0, f, v0], [0, 0, 1.0]]))
    q2, q3 = a_inv @ n2, a_inv @ n3
    ratio = math.sqrt(float(q2 @ q2) / float(q3 @ q3))
    return ratio, how


def corner_angle(corners: np.ndarray, focal: float, center: tuple[float, float]) -> float:
    """The angle in space (degrees) between the first two sides of the four-cornered shape
    the corners show, for a camera with this focal length: about 90 for a real rectangle."""
    c = np.asarray(corners, dtype=float)
    m1, m2, m4, m3 = (np.array([x, y, 1.0]) for x, y in c)
    with np.errstate(divide="ignore", invalid="ignore"):
        k2 = np.dot(np.cross(m1, m4), m3) / np.dot(np.cross(m2, m4), m3)
        k3 = np.dot(np.cross(m1, m4), m2) / np.dot(np.cross(m3, m4), m2)
        n2, n3 = k2 * m2 - m1, k3 * m3 - m1
    if not (np.all(np.isfinite(n2)) and np.all(np.isfinite(n3))):
        return float("nan")
    a_inv = np.linalg.inv(np.array([[focal, 0, center[0]], [0, focal, center[1]], [0, 0, 1.0]]))
    q2, q3 = a_inv @ n2, a_inv @ n3
    cos = abs(float(q2 @ q3)) / (np.linalg.norm(q2) * np.linalg.norm(q3))
    return math.degrees(math.acos(min(1.0, cos)))


def known_rectangle(ratio: float, tolerance: float = 0.03) -> str | None:
    """The common rectangle whose long/short ratio is within `tolerance` of this one."""
    r = max(ratio, 1 / ratio) if ratio > 0 else 0
    best = min(KNOWN_RECTANGLES, key=lambda k: abs(k[1] - r))
    return best[0] if abs(best[1] - r) <= tolerance * best[1] else None


@dataclass
class Plane:
    """A plane in the photo: a rectangle's corners and its size in plane units."""

    corners: np.ndarray  # 4 × 2 photo pixels, in order around the rectangle
    width: float  # first side
    height: float
    unit: str  # "mm", or "u" (relative: first side = 100) until a --ref scales it
    note: str
    h: np.ndarray = field(init=False)  # photo pixels → plane units

    def __post_init__(self) -> None:
        self.h = plane_map(self.corners, self.width, self.height)

    def density(self) -> tuple[float, float]:
        """Photo pixels per plane unit along the rectangle's sides: (finest, coarsest)."""
        c = self.corners
        sides = (self.width, self.height, self.width, self.height)
        per = [math.dist(c[i], c[(i + 1) % 4]) / sides[i] for i in range(4)]
        return max(per), min(per)


RELATIVE_HINT = "give =W or --ref for mm"


def fit_plane(
    corners: np.ndarray,
    width: float | None,
    height: float | None,
    focal: float | None = None,
    center: tuple[float, float] = (0.0, 0.0),
) -> Plane:
    """The plane through a rectangle's corners; missing sizes from the side ratio."""
    if width is not None and height is not None:
        return Plane(corners, width, height, "mm", f"{width:g} × {height:g} mm (given)")
    ratio, how = side_ratio(corners, focal, center)
    known = known_rectangle(ratio)
    looks = f"; same side ratio as: {known}" if known else ""
    if width is not None:
        h = width / ratio
        note = (
            f"{width:g} × {h:.1f} mm: the second side from the side ratio {ratio:.3f} "
            f"({how}{looks})"
        )
        return Plane(corners, width, h, "mm", note)
    note = (
        f"relative units: first side = 100, side ratio {ratio:.3f} ({how}{looks}); {RELATIVE_HINT}"
    )
    return Plane(corners, 100.0, 100.0 / ratio, "u", note)


def order_corners(quad: np.ndarray) -> np.ndarray:
    """Four corners clockwise on screen, starting top left."""
    q = np.asarray(quad, dtype=float).reshape(4, 2)
    c = q.mean(axis=0)
    q = q[np.argsort(np.arctan2(q[:, 1] - c[1], q[:, 0] - c[0]))]
    return np.roll(q, -int(np.argmin(q.sum(axis=1))), axis=0)


def _gray(image) -> np.ndarray:
    import cv2

    return cv2.cvtColor(np.asarray(image), cv2.COLOR_RGB2GRAY)


def snap_corners(
    gray: np.ndarray, corners: np.ndarray, radius: float
) -> tuple[np.ndarray, list[float | None]]:
    """Each corner moved onto the strongest image corner within `radius` px (sub-pixel);
    returns the corners and how far each moved (None: no corner found, kept)."""
    import cv2

    out = []
    moves: list[float | None] = []
    r = max(3, int(round(radius)))
    criteria = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 50, 0.01)
    for x, y in np.asarray(corners, dtype=float):
        x0, y0 = max(0, int(x) - r), max(0, int(y) - r)
        window = gray[y0 : int(y) + r + 1, x0 : int(x) + r + 1]
        found = None
        if window.size and min(window.shape) > 7:
            pts = cv2.goodFeaturesToTrack(
                window, maxCorners=12, qualityLevel=0.05, minDistance=2, blockSize=7
            )
            if pts is not None:  # strongest first: the corner, not a nearby edge pixel
                found = pts.reshape(-1, 2)[0] + (x0, y0)
        if found is None or math.dist(found, (x, y)) > radius:
            out.append((x, y))
            moves.append(None)
            continue
        refined = cv2.cornerSubPix(
            gray, np.array([[found]], dtype=np.float32), (5, 5), (-1, -1), criteria
        ).reshape(2)
        point = (float(refined[0]), float(refined[1]))
        if math.dist(point, (x, y)) > radius * 1.5:
            point = (float(found[0]), float(found[1]))
        out.append(point)
        moves.append(math.dist(point, (x, y)))
    return np.array(out), moves


def find_rects(image, count: int = 6) -> list[np.ndarray]:
    """Convex four-cornered outlines (paper, cards, box faces), largest first, each with
    its corners clockwise from the top left (photo pixels)."""
    import cv2

    gray = _gray(image)
    h, w = gray.shape
    scale = min(1.0, 1200 / max(w, h))
    small = cv2.resize(gray, (round(w * scale), round(h * scale)), interpolation=cv2.INTER_AREA)
    blur = cv2.GaussianBlur(small, (5, 5), 0)
    median = float(np.median(blur))
    edges = cv2.Canny(blur, int(max(0, 0.66 * median)), int(min(255, 1.33 * median)))
    edges = cv2.dilate(edges, np.ones((3, 3), np.uint8))
    _, otsu = cv2.threshold(blur, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    area_all = small.shape[0] * small.shape[1]
    found: list[tuple[float, np.ndarray]] = []
    for mask in (edges, otsu, 255 - otsu):
        contours, _ = cv2.findContours(mask, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
        for contour in contours:
            area = cv2.contourArea(contour)
            if not 0.01 * area_all < area < 0.98 * area_all:
                continue
            approx = cv2.approxPolyDP(contour, 0.02 * cv2.arcLength(contour, True), True)
            if len(approx) == 4 and cv2.isContourConvex(approx):
                found.append((area, order_corners(approx.reshape(4, 2) / scale)))
    found.sort(key=lambda item: -item[0])
    unique: list[np.ndarray] = []
    near = 0.02 * math.hypot(w, h)
    for _, quad in found:
        if all(np.max(np.linalg.norm(quad - other, axis=1)) > near for other in unique):
            unique.append(quad)
        if len(unique) == count:
            break
    radius = 0.006 * math.hypot(w, h)
    return [snap_corners(gray, quad, radius)[0] for quad in unique]


def measure(
    segments: list[Segment],
    ref: tuple[Segment, float] | None = None,
    plane: Plane | None = None,
    rectified: bool = False,
) -> dict[str, Any]:
    """Lengths of the segments, ratios to the first one, and mm if scaled.

    Segment points are photo pixels, or plane coordinates if `rectified`. With a plane the
    lengths are measured in the plane (perspective removed), so even the ratios are true."""
    if plane is not None and not rectified:

        def length(s: Segment) -> float:
            return math.dist(apply(plane.h, s.p1), apply(plane.h, s.p2))

    else:

        def length(s: Segment) -> float:
            return s.pixels

    unit = plane.unit if plane is not None else "px"
    mm_per = 1.0 if unit == "mm" else None
    method = "pixels" if plane is None else "in the plane, perspective removed"
    if ref is not None:
        ref_length = length(ref[0])
        mm_per = ref[1] / ref_length
        where = " in the plane, perspective removed" if plane is not None else ""
        method = (
            f"reference {ref[1]:g} mm = {ref_length:.2f} {unit}{where} ({mm_per:.4f} mm/{unit})"
        )
    out: dict[str, Any] = {"method": method, "length_unit": unit, "segments": []}
    first = length(segments[0]) if segments else 0
    for seg in segments:
        value = length(seg)
        entry = {
            "name": seg.name,
            "p1": list(seg.p1),
            "p2": list(seg.p2),
            "length": round(value, 2),
            "ratio": round(value / first, 4) if first else None,
        }
        if mm_per is not None:
            entry["mm"] = round(value * mm_per, 2)
        out["segments"].append(entry)
    return out


# --- images ---------------------------------------------------------------------------


@dataclass
class Frame:
    """The coordinates an image is shown in: `per_unit` image pixels per unit, the image's
    top left corner at (x0, y0). Photo pixels: the default; plane: mm (or relative units)."""

    x0: float = 0.0
    y0: float = 0.0
    per_unit: float = 1.0
    unit: str = "px"

    def px(self, p: tuple[float, float]) -> tuple[float, float]:
        return (p[0] - self.x0) * self.per_unit, (p[1] - self.y0) * self.per_unit


def _grid_step(span: float) -> float:
    return next((s for s in GRID_STEPS if span / s <= GRID_LINES), GRID_STEPS[-1])


def _fmt(value: float) -> str:
    return f"{round(value, 3):g}"


def _font(size: int):
    """DejaVu Sans (in the image: fonts-dejavu-core; has × and –), else Pillow's own."""
    from PIL import ImageFont

    try:
        return ImageFont.truetype("DejaVuSans.ttf", max(10, size))
    except OSError:
        return ImageFont.load_default(size=max(10, size))


def render_view(
    image,
    crop: tuple[float, float, float, float] | None = None,
    grid: float | None = None,
    segments: list[Segment] | None = None,
    labels: dict[str, str] | None = None,
    frame: Frame | None = None,
):
    """The (cropped) image scaled for reading, with a grid in the frame's coordinates and
    the segments drawn. Returns (image, crop box in frame units, scale factor, grid step)."""
    from PIL import Image, ImageDraw

    frame = frame or Frame()
    w, h = image.size
    left, top = frame.x0, frame.y0
    right, bottom = left + w / frame.per_unit, top + h / frame.per_unit
    box = crop or (left, top, right, bottom)
    b0, b1 = max(left, box[0]), max(top, box[1])
    b2, b3 = min(right, box[2]), min(bottom, box[3])
    if frame.unit == "px":
        b0, b1, b2, b3 = (int(round(v)) for v in (b0, b1, b2, b3))
    if b2 <= b0 or b3 <= b1:
        raise ProjectError(
            f"crop {tuple(box)} lies outside the image "
            f"(x {_fmt(left)}…{_fmt(right)}, y {_fmt(top)}…{_fmt(bottom)} {frame.unit})"
        )
    px0, py0 = frame.px((b0, b1))
    px1, py1 = frame.px((b2, b3))
    view = image.crop((round(px0), round(py0), round(px1), round(py1)))
    long_side = max(view.size)
    factor = min(MAX_SIDE / long_side, max(1.0, MIN_SIDE / long_side))
    if factor != 1:
        size = (max(1, round(view.width * factor)), max(1, round(view.height * factor)))
        view = view.resize(size, Image.LANCZOS)
    draw = ImageDraw.Draw(view, "RGBA")
    font = _font(round(max(view.size) / 75))
    zoom = frame.per_unit * factor  # view pixels per unit

    def to_view(p: tuple[float, float]) -> tuple[float, float]:
        return (p[0] - b0) * zoom, (p[1] - b1) * zoom

    step = grid if grid is not None else _grid_step(max(b2 - b0, b3 - b1))
    if step > 0:
        for i in range(math.ceil(b0 / step - 1e-9), math.floor(b2 / step + 1e-9) + 1):
            vx = (i * step - b0) * zoom
            draw.line([(vx, 0), (vx, view.height)], fill=(255, 255, 255, 110), width=1)
            draw.line([(vx + 1, 0), (vx + 1, view.height)], fill=(0, 0, 0, 70), width=1)
            draw.text(
                (vx + 3, 2),
                _fmt(i * step),
                fill=(255, 255, 0, 255),
                font=font,
                stroke_width=2,
                stroke_fill=(0, 0, 0, 255),
            )
        for i in range(math.ceil(b1 / step - 1e-9), math.floor(b3 / step + 1e-9) + 1):
            vy = (i * step - b1) * zoom
            draw.line([(0, vy), (view.width, vy)], fill=(255, 255, 255, 110), width=1)
            draw.line([(0, vy + 1), (view.width, vy + 1)], fill=(0, 0, 0, 70), width=1)
            draw.text(
                (3, vy + 2),
                _fmt(i * step),
                fill=(255, 255, 0, 255),
                font=font,
                stroke_width=2,
                stroke_fill=(0, 0, 0, 255),
            )
    width = max(2, round(max(view.size) / 400))
    for i, seg in enumerate(segments or []):
        color = "#ffffff" if seg.name == "ref" else COLORS[i % len(COLORS)]
        a, b = to_view(seg.p1), to_view(seg.p2)
        draw.line([a, b], fill=color, width=width)
        _arrow_head(draw, b, a, color, width * 5)
        _arrow_head(draw, a, b, color, width * 5)
        text = (labels or {}).get(seg.name, seg.name)
        mid = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
        big = _font(round(max(view.size) / 45))
        draw.text(
            (mid[0] + 6, mid[1] + 6),
            text,
            fill=color,
            font=big,
            stroke_width=3,
            stroke_fill=(0, 0, 0, 255),
        )
    return view, (b0, b1, b2, b3), factor, step


def _arrow_head(draw, tip, tail, color: str, size: float) -> None:
    angle = math.atan2(tip[1] - tail[1], tip[0] - tail[0])
    left = (tip[0] - size * math.cos(angle - 0.45), tip[1] - size * math.sin(angle - 0.45))
    right = (tip[0] - size * math.cos(angle + 0.45), tip[1] - size * math.sin(angle + 0.45))
    draw.polygon([tip, left, right], fill=color)


def _outline(view, points, used, factor, frame: Frame, color: str, label: str | None = None):
    from PIL import ImageDraw

    zoom = frame.per_unit * factor
    pts = [((x - used[0]) * zoom, (y - used[1]) * zoom) for x, y in points]
    draw = ImageDraw.Draw(view)
    draw.polygon(pts, outline=color, width=3)
    r = max(4, round(max(view.size) / 200))
    draw.ellipse([pts[0][0] - r, pts[0][1] - r, pts[0][0] + r, pts[0][1] + r], fill=color)
    if label:
        draw.text(
            (pts[0][0] + 2 * r, pts[0][1] + 2 * r),
            label,
            fill=color,
            font=_font(round(max(view.size) / 40)),
            stroke_width=3,
            stroke_fill="#000000",
        )


# --- rectification --------------------------------------------------------------------


def plane_region(
    plane: Plane, size: tuple[int, int], margin: float | None
) -> tuple[float, float, float, float]:
    """The part of the plane a rectified view shows: the rectangle plus a margin, cut to
    what the photo covers (in front of the camera)."""
    m = margin if margin is not None else 0.1 * max(plane.width, plane.height)
    x0, y0, x1, y1 = -m, -m, plane.width + m, plane.height + m
    w, h = size
    border = [(t * w, 0) for t in np.linspace(0, 1, 60)]
    border += [(w, t * h) for t in np.linspace(0, 1, 60)]
    border += [(t * w, h) for t in np.linspace(0, 1, 60)]
    border += [(0, t * h) for t in np.linspace(0, 1, 60)]
    mapped = []
    for x, y in border:
        u, v, s = plane.h @ np.array([x, y, 1.0])
        if s > 0:
            mapped.append((u / s, v / s))
    if mapped:
        xs, ys = zip(*mapped, strict=True)
        x0, y0 = max(x0, min(xs)), max(y0, min(ys))
        x1, y1 = min(x1, max(xs)), min(y1, max(ys))
    return x0, y0, x1, y1


def rectify(image, plane: Plane, region: tuple[float, float, float, float], per_unit: float):
    """The photo warped onto the plane: `region` (plane units) at `per_unit` px per unit."""
    import cv2
    from PIL import Image

    x0, y0, x1, y1 = region
    size = (max(1, math.ceil((x1 - x0) * per_unit)), max(1, math.ceil((y1 - y0) * per_unit)))
    to_view = np.array([[per_unit, 0, -x0 * per_unit], [0, per_unit, -y0 * per_unit], [0, 0, 1.0]])
    warped = cv2.warpPerspective(
        np.asarray(image),
        to_view @ plane.h,
        size,
        flags=cv2.INTER_CUBIC,
        borderMode=cv2.BORDER_CONSTANT,
        borderValue=(40, 40, 40),
    )
    return Image.fromarray(warped)


def view_density(span: float, native: float) -> float:
    """Pixels per unit for a rectified view of `span` units: as fine as the photo resolves,
    at most MAX_SIDE pixels long, enlarged to MIN_SIDE up to MAX_ZOOM× the photo's own."""
    density = min(native, MAX_SIDE / span)
    if density * span < MIN_SIDE:
        density = min(MIN_SIDE / span, MAX_ZOOM * native)
    return density


# --- check image and saved measurements -----------------------------------------------

CHECK_WIDTH = 1600  # px: the check image the owner (web UI) and Claude look at
TILE = 190  # px: one close-up of a point
MAX_TILES = 16
NAME_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,40}$")


def measurements_dir(project: Project) -> Path:
    """Saved photo measurements: `<name>.yaml` (values, how) and `<name>.png` (check image)."""
    return project.dir / "measurements"


def _closeup(photo, point: tuple[float, float], radius: int, color: str, label: str):
    """The photo around a point, enlarged, with a crosshair on the exact point."""
    from PIL import Image, ImageDraw

    x, y = point
    box = (round(x) - radius, round(y) - radius, round(x) + radius, round(y) + radius)
    tile = photo.crop(box).resize((TILE, TILE), Image.BICUBIC)
    draw = ImageDraw.Draw(tile)
    scale = TILE / (2 * radius)
    cx, cy = (x - box[0]) * scale, (y - box[1]) * scale
    gap, arm = 7, TILE
    for a, b in (((cx - arm, cy), (cx - gap, cy)), ((cx + gap, cy), (cx + arm, cy))):
        draw.line([a, b], fill=color, width=1)
    for a, b in (((cx, cy - arm), (cx, cy - gap)), ((cx, cy + gap), (cx, cy + arm))):
        draw.line([a, b], fill=color, width=1)
    draw.ellipse([cx - 3, cy - 3, cx + 3, cy + 3], outline=color, width=1)
    draw.rectangle([0, 0, TILE - 1, TILE - 1], outline=color, width=2)
    draw.text((5, 3), label, fill=color, font=_font(17), stroke_width=3, stroke_fill="#000000")
    draw.text(
        (5, TILE - 22),
        f"{x:.0f}, {y:.0f} px",
        fill="#ffffff",
        font=_font(13),
        stroke_width=2,
        stroke_fill="#000000",
    )
    return tile


def _wrap(text: str, font, width: float) -> list[str]:
    """The text in lines no wider than `width` pixels (at spaces)."""
    lines: list[str] = []
    current = ""
    for word in text.split(" "):
        trial = f"{current} {word}" if current else word
        if current and font.getlength(trial) > width:
            lines.append(current)
            current = "    " + word  # continuation lines indented
        else:
            current = trial
    lines.append(current)
    return lines


def check_sheet(
    photo,
    view,
    header: list[str],
    lines: list[tuple[str, list[tuple[float, float]], str, bool]],
    points: list[tuple[str, tuple[float, float], str]],
):
    """One image to check a measurement: the whole photo with what was used drawn on it,
    the view it was measured in (grid, lines), and a close-up of every point picked.

    `lines`: (label, photo points, color, closed); `points`: (label, photo point, color)."""
    from PIL import Image, ImageDraw

    pad = 12
    half = (CHECK_WIDTH - 3 * pad) // 2
    overview = photo.copy()
    f = half / overview.width
    overview = overview.resize((half, max(1, round(overview.height * f))), Image.LANCZOS)
    draw = ImageDraw.Draw(overview)
    width = max(2, round(half / 300))
    for label, pts, color, closed in lines:
        scaled = [(x * f, y * f) for x, y in pts]
        if closed:
            draw.polygon(scaled, outline=color, width=width)
        else:
            draw.line(scaled, fill=color, width=width)
        if label:
            mid = (
                (sum(p[0] for p in scaled) / len(scaled), sum(p[1] for p in scaled) / len(scaled))
                if not closed
                else scaled[0]
            )
            draw.text(
                (mid[0] + 6, mid[1] + 4),
                label,
                fill=color,
                font=_font(18),
                stroke_width=3,
                stroke_fill="#000000",
            )
    for _label, (x, y), color in points:
        draw.ellipse([x * f - 5, y * f - 5, x * f + 5, y * f + 5], outline=color, width=2)

    shown = view
    room = max(overview.height, 700)
    g = min(half / shown.width, room / shown.height)
    shown = shown.resize((max(1, round(shown.width * g)), max(1, round(shown.height * g))))

    radius = max(16, round(0.007 * math.hypot(*photo.size)))
    tiles = [_closeup(photo, p, radius, color, label) for label, p, color in points[:MAX_TILES]]
    per_row = max(1, (CHECK_WIDTH - pad) // (TILE + pad))
    rows = math.ceil(len(tiles) / per_row) if tiles else 0

    font = _font(20)
    line_h = 28
    header = [
        part for text_line in header for part in _wrap(text_line, font, CHECK_WIDTH - 2 * pad)
    ]
    head_h = pad + line_h * len(header)
    row_h = max(overview.height, shown.height)
    tiles_h = rows * (TILE + pad) + (line_h if tiles else 0)
    sheet = Image.new(
        "RGB", (CHECK_WIDTH, head_h + pad + row_h + pad + tiles_h + pad), (28, 28, 30)
    )
    out = ImageDraw.Draw(sheet)
    for i, text_line in enumerate(header):
        out.text((pad, pad + i * line_h), text_line, fill="#ffffff" if i else "#ffd400", font=font)
    top = head_h + pad
    sheet.paste(overview, (pad, top))
    sheet.paste(shown, (2 * pad + half, top))
    if tiles:
        y0 = top + row_h + pad
        out.text(
            (pad, y0),
            f"Close-ups (crosshair = the point used; {2 * radius} px of the photo each):",
            fill="#ffffff",
            font=font,
        )
        y0 += line_h
        for i, tile in enumerate(tiles):
            r, c = divmod(i, per_row)
            sheet.paste(tile, (pad + c * (TILE + pad), y0 + r * (TILE + pad)))
    return sheet


def _to_photo(surface: Plane | None, rectified: bool):
    if surface is None or not rectified:
        return lambda p: (float(p[0]), float(p[1]))
    inverse = np.linalg.inv(surface.h)
    return lambda p: apply(inverse, p)


def save_measurement(
    project: Project, name: str, data: dict[str, Any], sheet, command: str
) -> dict[str, Any]:
    """`measurements/<name>.png` (the check image) and `<name>.yaml` (values and how)."""
    import datetime as dt

    from ruamel.yaml import YAML

    if not NAME_RE.fullmatch(name):
        raise ProjectError(f"--save {name!r}: lowercase letters, digits, - and _ (max 41)")
    folder = measurements_dir(project)
    folder.mkdir(exist_ok=True)
    sheet.save(folder / f"{name}.png", optimize=True)
    plane = data.get("plane")
    record: dict[str, Any] = {
        "name": name,
        "photo": data["image"],
        "created": dt.datetime.now().strftime("%Y-%m-%dT%H:%M"),
        "method": data["method"],
        "values": [
            {
                k: v
                for k, v in {
                    "name": e["name"],
                    "mm": e.get("mm"),
                    "length": e["length"],
                    "unit": data["length_unit"],
                    "ratio": e["ratio"],
                }.items()
                if v is not None
            }
            for e in data["segments"]
        ],
        "plane": plane["note"] if plane else None,
        "corners": plane["corners"] if plane else None,
        "resolution": (
            f"{plane['resolution'][0]:.3g}–{plane['resolution'][1]:.3g} {plane['unit']}/px"
            if plane
            else None
        ),
        "command": command,
    }
    record = {k: v for k, v in record.items() if v is not None}
    yaml = YAML()
    yaml.default_flow_style = None
    yaml.width = 4096
    path = folder / f"{name}.yaml"
    with path.open("w", encoding="utf-8") as fh:
        fh.write(f"# Photo measurement by `cad photo --save` (D-063); check image: {name}.png\n")
        yaml.dump(record, fh)
    return {"yaml": str(path.relative_to(project.dir)), "image": f"measurements/{name}.png"}


def list_measurements(project: Project) -> list[dict[str, Any]]:
    """Saved photo measurements, newest first, each with its check image's path."""
    from ruamel.yaml import YAML

    folder = measurements_dir(project)
    if not folder.is_dir():
        return []
    out = []
    for path in sorted(folder.glob("*.yaml")):
        try:
            record = YAML(typ="safe").load(path.read_text(encoding="utf-8")) or {}
        except Exception:  # noqa: BLE001 - a broken record is listed, not fatal
            record = {"name": path.stem, "method": "unreadable record"}
        record = dict(record)
        record["file"] = f"measurements/{path.name}"
        image = path.with_suffix(".png")
        record["image"] = f"measurements/{image.name}" if image.is_file() else None
        out.append(record)
    return sorted(out, key=lambda r: str(r.get("created", "")), reverse=True)


def values_text(record: dict[str, Any]) -> str:
    parts = []
    for v in record.get("values", []):
        if v.get("mm") is not None:
            parts.append(f"{v['name']} {v['mm']:.1f} mm")
        else:
            parts.append(f"{v['name']} {v.get('length')} {v.get('unit', '')}".strip())
    return ", ".join(parts)


# --- the command ----------------------------------------------------------------------


def run(
    project: Project,
    image_name: str,
    crop: str | None = None,
    grid: float | None = None,
    segs: list[str] | None = None,
    ref: str | None = None,
    plane: str | None = None,
    rectify_view: bool = False,
    snap: float | None = None,
    find_rect: bool = False,
    margin: float | None = None,
    save: str | None = None,
) -> dict[str, Any]:
    """What `cad photo` does; returns the data it prints (also its --json)."""
    if save is not None and not NAME_RE.fullmatch(save):
        raise ProjectError(f"--save {save!r}: lowercase letters, digits, - and _ (max 41)")
    if save is not None and not segs:
        raise ProjectError("--save keeps measured lengths: give at least one --seg")
    path = resolve_image(project, image_name)
    image = load_upright(path)
    size = image.size
    focal, focal_note = focal_length(path, size)
    center = (size[0] / 2, size[1] / 2)
    box = parse_box(crop) if crop else None
    segments = [parse_segment(s, chr(ord("A") + i)) for i, s in enumerate(segs or [])]
    reference = parse_ref(ref) if ref else None
    if reference and not segments:
        raise ProjectError("--ref scales segments: give at least one --seg NAME=X1,Y1,X2,Y2")
    if rectify_view and not plane:
        raise ProjectError("--rectify needs --plane (four corners; --find-rect proposes some)")
    if snap is not None and not plane:
        raise ProjectError("--snap moves the --plane corners: give --plane")
    out_dir = photos_dir(project)
    out_dir.mkdir(parents=True, exist_ok=True)
    data: dict[str, Any] = {
        "image": str(path.relative_to(project.dir)) if project.dir in path.parents else str(path),
        "size_px": list(size),
        "focal_px": round(focal, 1) if focal else None,
        "focal_note": focal_note,
    }

    surface = None
    if plane:
        corners, width, height = parse_plane(plane)
        given = corners
        if snap is not None:
            corners, moves = snap_corners(_gray(image), corners, snap)
            data["snap"] = [None if m is None else round(m, 1) for m in moves]
        surface = fit_plane(corners, width, height, focal, center)
        native, coarse = surface.density()
        data["plane"] = {
            "corners": [[round(float(x), 1), round(float(y), 1)] for x, y in surface.corners],
            "given": [[float(x), float(y)] for x, y in given],
            "width": round(surface.width, 2),
            "height": round(surface.height, 2),
            "unit": surface.unit,
            "note": surface.note.replace(RELATIVE_HINT, "mm from the --ref length")
            if ref
            else surface.note,
            "resolution": [round(1 / native, 4), round(1 / coarse, 4)],
        }

    frame = Frame()
    view_image = image
    used_box = box
    if rectify_view and surface is not None:
        native, _ = surface.density()
        region = box or plane_region(surface, size, margin)
        span = max(region[2] - region[0], region[3] - region[1])
        if span <= 0:
            raise ProjectError(f"--rectify: empty region {region}")
        density = view_density(span, native)
        view_image = rectify(image, surface, region, density)
        frame = Frame(region[0], region[1], density, surface.unit)
        used_box = None
        data["mode"] = "rectified"
    else:
        data["mode"] = "photo"

    labels: dict[str, str] = {}
    drawn: list[Segment] = []
    if segments:
        result = measure(segments, reference, surface, rectified=frame.unit != "px")
        data.update(result)
        drawn = list(segments) + ([reference[0]] if reference else [])
        for e in result["segments"]:
            if "mm" in e:
                labels[e["name"]] = f"{e['name']} {e['mm']:.1f} mm"
        if reference:
            labels["ref"] = f"ref {reference[1]:g} mm"
        if used_box is None and frame.unit == "px":  # zoom onto what is measured
            pts = [p for s in drawn for p in (s.p1, s.p2)]
            if surface is not None:
                pts += [tuple(c) for c in surface.corners]
            xs, ys = [p[0] for p in pts], [p[1] for p in pts]
            grow = 0.15 * max(max(xs) - min(xs), max(ys) - min(ys)) + 40
            used_box = (min(xs) - grow, min(ys) - grow, max(xs) + grow, max(ys) + grow)
    view, used, factor, step = render_view(view_image, used_box, grid, drawn, labels, frame)

    if surface is not None:
        if frame.unit == "px":
            _outline(view, surface.corners, used, factor, frame, "#00ff66", "1")
        else:
            rect = [
                (0, 0),
                (surface.width, 0),
                (surface.width, surface.height),
                (0, surface.height),
            ]
            _outline(view, rect, used, factor, frame, "#00ff66")
    if find_rect:
        rects = find_rects(image)
        data["rects"] = []
        data["rects_dropped"] = 0
        if focal:  # a rectangle seen in perspective keeps its right angles in space
            kept = [q for q in rects if abs(corner_angle(q, focal, center) - 90) <= RIGHT_ANGLE]
            data["rects_dropped"] = len(rects) - len(kept)
            rects = kept
        for i, quad in enumerate(rects, start=1):
            ratio, how = side_ratio(quad, focal, center)
            shown = (
                quad
                if surface is None or frame.unit == "px"
                else [apply(surface.h, p) for p in quad]
            )
            _outline(view, shown, used, factor, frame, COLORS[(i - 1) % len(COLORS)], str(i))
            data["rects"].append(
                {
                    "n": i,
                    "corners": [[round(float(x)), round(float(y))] for x, y in quad],
                    "ratio": round(ratio, 4),
                    "how": how,
                    "looks_like": known_rectangle(ratio),
                }
            )

    stem = path.stem + ("-rect" if frame.unit != "px" else "")
    if segments:
        target = out_dir / f"{stem}-marked.png"
    elif find_rect:
        target = out_dir / f"{path.stem}-rects.png"
    else:
        named = box if frame.unit != "px" else used
        suffix = "-" + "-".join(_fmt(v) for v in named) if box else ""
        target = out_dir / f"{stem if frame.unit != 'px' else path.stem + '-grid'}{suffix}.png"
    view.save(target, optimize=True)
    data.update(
        {
            "crop": [round(v, 2) for v in used],
            "unit": frame.unit,
            "scale": round(factor * frame.per_unit, 4),
            "grid": step,
            "out": str(target.relative_to(project.dir)),
        }
    )
    if segments:
        sheet = _check_sheet_for(image, view, data, surface, reference, segments, frame)
        check = out_dir / f"{path.stem}-check.png"
        sheet.save(check, optimize=True)
        data["check"] = str(check.relative_to(project.dir))
        if save:
            command = ["cad", "photo", project.slug, path.name]
            options = (
                ("--plane", plane),
                ("--snap", snap),
                ("--margin", margin),
                ("--crop", crop),
                ("--grid", grid),
            )
            for flag, value in options:
                if value is not None:
                    command += [flag, f"{value:g}" if isinstance(value, float) else value]
            command += ["--rectify"] if rectify_view else []
            command += ["--ref", ref] if ref else []
            for s in segs or []:
                command += ["--seg", s]
            data["saved"] = save_measurement(project, save, data, sheet, shlex.join(command))
    return data


def _check_sheet_for(image, view, data, surface, reference, segments, frame):
    """The check image of a `cad photo` measurement: what was used, drawn on the photo."""
    to_photo = _to_photo(surface, frame.unit != "px")
    lines: list[tuple[str, list[tuple[float, float]], str, bool]] = []
    points: list[tuple[str, tuple[float, float], str]] = []
    if surface is not None:
        corners = [tuple(map(float, c)) for c in surface.corners]
        lines.append(("1", corners, "#00ff66", True))
        points += [(f"corner {i}", c, "#00ff66") for i, c in enumerate(corners, start=1)]
    if reference is not None:
        seg, mm = reference
        a, b = to_photo(seg.p1), to_photo(seg.p2)
        lines.append((f"ref {mm:g} mm", [a, b], "#ffffff", False))
        points += [("ref start", a, "#ffffff"), ("ref end", b, "#ffffff")]
    by_name = {e["name"]: e for e in data.get("segments", [])}
    for i, seg in enumerate(segments):
        color = COLORS[i % len(COLORS)]
        entry = by_name.get(seg.name, {})
        value = f"{entry['mm']:.1f} mm" if "mm" in entry else f"{entry.get('length', 0):g}"
        a, b = to_photo(seg.p1), to_photo(seg.p2)
        lines.append((f"{seg.name} {value}", [a, b], color, False))
        points += [(f"{seg.name} start", a, color), (f"{seg.name} end", b, color)]
    values = ", ".join(
        f"{e['name']} = {e['mm']:.1f} mm" if "mm" in e else f"{e['name']} = {e['length']:g}"
        for e in data.get("segments", [])
    )
    header = [f"{data['image']}: {values}", f"how: {data['method']}"]
    plane = data.get("plane")
    if plane:
        header.append(f"plane: {plane['note']}")
        fine, coarse = plane["resolution"]
        header.append(
            f"the photo resolves {fine:.3g}–{coarse:.3g} {plane['unit']}/px in this plane"
        )
    header.append(
        "left: the photo with what was used · right: where it was measured"
        + (
            f" (perspective removed, grid in {frame.unit})"
            if frame.unit != "px"
            else " (grid in photo px)"
        )
    )
    return check_sheet(image, view, header, lines, points)


def _pts(points) -> str:
    return ",".join(_fmt(round(float(v), 1)) for p in points for v in p)


def text(data: dict[str, Any], project: Project) -> str:
    w, h = data["size_px"]
    x0, y0, x1, y1 = data["crop"]
    unit = data["unit"]
    focal = (
        f" · focal length {data['focal_px']:g} px ({data['focal_note']})"
        if data.get("focal_px")
        else f" · {data['focal_note']}"
    )
    lines = [f"{data['image']}: {w} × {h} px (upright){focal}"]
    plane = data.get("plane")
    if plane:
        lines.append(f"  plane: {plane['note']}")
        lines.append(f"    corners: {_pts(plane['corners'])}")
        if "snap" in data:
            moved = ", ".join("not found" if m is None else f"{m:g}" for m in data["snap"])
            lines.append(f"    snapped onto the photo's corners (moved px: {moved})")
        fine, coarse = plane["resolution"]
        lines.append(
            f"    the photo resolves {fine:.3g}…{coarse:.3g} {plane['unit']}/px in this plane"
        )
    if unit == "px":
        lines.append(
            f"  view: x {_fmt(x0)}…{_fmt(x1)}, y {_fmt(y0)}…{_fmt(y1)} at {data['scale']:g}× ·"
            + (
                f" grid every {_fmt(data['grid'])} px (original coordinates)"
                if data["grid"]
                else ""
            )
        )
    else:
        lines.append(
            f"  rectified top view of the plane: x {_fmt(x0)}…{_fmt(x1)}, y {_fmt(y0)}…{_fmt(y1)} "
            f"{unit} at {data['scale']:.3g} px/{unit}"
            + (f" · grid every {_fmt(data['grid'])} {unit}" if data["grid"] else "")
        )
        lines.append(
            f"    (0, 0) is the first corner, x runs along the first side; --crop, --seg and "
            f"--ref now take these {unit} coordinates"
        )
    for r in data.get("rects", []):
        looks = f" · same side ratio as: {r['looks_like']}" if r["looks_like"] else ""
        lines.append(
            f"  rectangle {r['n']}: corners {_pts(r['corners'])} · side ratio {r['ratio']:.3f} "
            f"({r['how']}){looks}"
        )
        lines.append(f"      --plane {_pts(r['corners'])}=W  (W: the first side in mm, if known)")
    if data.get("rects_dropped"):
        lines.append(
            f"  ({data['rects_dropped']} more four-cornered shape(s) left out: no right angles "
            "in space, so not a rectangle)"
        )
    if "rects" in data and not data["rects"]:
        lines.append(
            "  no rectangle found: read four corners of a flat rectangular face from the grid "
            "view and give them with --plane"
        )
    if "segments" in data:
        lines.append(f"  lengths ({data['method']}):")
        first = data["segments"][0]["name"] if data["segments"] else ""
        seg_unit = data["length_unit"]
        for e in data["segments"]:
            ratio = f" · {e['ratio']:.3f}× {first}" if e["ratio"] else ""
            if seg_unit == "mm" and "mm" in e:
                lines.append(f"    {e['name']}: {e['mm']:.2f} mm{ratio}")
            else:
                mm = f" = {e['mm']:.2f} mm" if "mm" in e else ""
                lines.append(f"    {e['name']}: {e['length']:.1f} {seg_unit}{ratio}{mm}")
        if plane:
            lines.append(
                "  true only for points in the plane; what stands above or below it is off"
            )
        elif data["method"].startswith("reference"):
            lines.append(
                "  valid for lengths in the reference's plane, square to the camera; "
                "depth differences and lens distortion add error (--plane removes perspective)"
            )
    lines.append(f"  look: {project.dir / data['out']}")
    if data.get("check"):
        lines.append(
            f"  check image (photo with the points used, close-ups): {project.dir / data['check']}"
        )
    if data.get("saved"):
        lines.append(
            f"  saved: {data['saved']['yaml']} and {data['saved']['image']} (the owner sees it in "
            "the web UI; name it in a question set's `measurements`)"
        )
    return "\n".join(lines)
