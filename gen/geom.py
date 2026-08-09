#!/usr/bin/env python3
"""Board geometry: coordinate transforms, polygon tests, and node accessors.

Everything here reads geometry out of a parsed board rather than out of its text.
The checks that use it used to hand-scan the file for balanced parentheses, which
has no notion of a quoted string - one unbalanced paren inside a `descr` and a
footprint block runs on past its own closing bracket, swallowing the next
footprint. The checks then compare phantom pads at coordinates no part occupies
and pass or fail arbitrarily, with no diagnostic. sexp.parse tokenises strings
properly, so it cannot mis-slice.

The transforms and polygon tests were also duplicated: to_board in three files and
the point-in-polygon test in two, each free to drift from the others.
"""

from __future__ import annotations

import math

from sexp import Symbol, find, findall

Point = tuple[float, float]
Segment = tuple[Point, Point]

COPPER_LAYERS = ("F.Cu", "B.Cu")
SILK_LAYERS = ("F.SilkS", "B.SilkS", "F.Silkscreen", "B.Silkscreen")
# A polygon needs three corners; anything less encloses no area.
MIN_POLYGON_POINTS = 3
# (at x y) carries an optional third element, the rotation in degrees.
_AT_WITH_ROTATION = 4


# ------------------------------------------------------------------ transforms --


def to_board(*, local: Point, origin: Point, rotation: float) -> Point:
    """Rotate a footprint-local point into board coordinates.

    Taken as arguments rather than closed over: as a nested function this bound
    the enclosing loop's variables, which is correct only for as long as nobody
    stores the closure and calls it a footprint later.
    """
    cos_rotation, sin_rotation = math.cos(math.radians(rotation)), math.sin(math.radians(rotation))
    local_x, local_y = local
    origin_x, origin_y = origin
    return (
        origin_x + local_x * cos_rotation + local_y * sin_rotation,
        origin_y - local_x * sin_rotation + local_y * cos_rotation,
    )


def distance(*, a: Point, b: Point) -> float:
    """Euclidean distance between two board points, in mm."""
    return math.hypot(a[0] - b[0], a[1] - b[1])


# -------------------------------------------------------------- node accessors --


def at_of(*, node: list) -> tuple[Point, float] | None:
    """Return a node's (at x y [rotation]), or None if it carries no position."""
    at = find(node=node, key=Symbol("at"))
    if not at or len(at) < MIN_POLYGON_POINTS:
        return None
    rotation = float(at[3]) if len(at) >= _AT_WITH_ROTATION else 0.0
    return (float(at[1]), float(at[2])), rotation


def layers_of(*, node: list, keep: tuple[str, ...] = COPPER_LAYERS) -> list[str]:
    """Return the layers of `keep` a node applies to, from (layer) or (layers)."""
    for key in ("layer", "layers"):
        found = find(node=node, key=Symbol(key))
        if found:
            named = [str(x) for x in found[1:]]
            # "*.Cu" is KiCad's all-copper wildcard, used by through-hole pads and vias.
            if keep == COPPER_LAYERS and any(name in {"*.Cu", "*"} for name in named):
                return list(COPPER_LAYERS)
            return [name for name in named if name in keep]
    return []


def points_of(*, node: list) -> list[Point]:
    """Every (xy x y) under a node, in order.

    A filled_polygon holds its (pts ...) directly; a zone outline wraps it in a
    (polygon ...) first, so both spellings are accepted - looking only for a direct
    child finds the fills and silently returns nothing for every zone outline.
    """
    pts = find(node=node, key=Symbol("pts"))
    if not pts:
        wrapper = find(node=node, key=Symbol("polygon"))
        pts = find(node=wrapper, key=Symbol("pts")) if wrapper else None
    if not pts:
        return []
    return [(float(xy[1]), float(xy[2])) for xy in findall(node=pts, key=Symbol("xy"))]


def property_of(*, node: list, name: str) -> str | None:
    """Return the value of a named (property "Name" "value") child."""
    for prop in findall(node=node, key=Symbol("property")):
        if len(prop) > 2 and str(prop[1]) == name:  # ruff: ignore[magic-value-comparison] - (property name value)
            return str(prop[2])
    return None


def net_of(*, node: list) -> str:
    """Return a node's net name, tolerating both spellings.

    pcbnew writes `(net "GND")`; the generator emits `(net 3 "GND")` before the
    board has been through pcbnew. KiCad 10 writes no `net_name` node at all.
    """
    net = find(node=node, key=Symbol("net"))
    if not net:
        return ""
    # Symbol subclasses str, so this keeps quoted names and drops the bare net code.
    quoted = [x for x in net[1:] if isinstance(x, str) and not isinstance(x, Symbol)]
    return quoted[-1] if quoted else ""


def is_hidden(*, node: list) -> bool:
    """Whether a text node carries (hide yes)."""
    hide = find(node=node, key=Symbol("hide"))
    return bool(hide) and str(hide[1]) == "yes"


# ------------------------------------------------------------- polygon testing --


def point_inside(*, point: Point, polygon: list[Point]) -> bool:
    """Even-odd ray cast."""
    x, y = point
    hits = 0
    for i, (x1, y1) in enumerate(polygon):
        x2, y2 = polygon[(i + 1) % len(polygon)]
        if (y1 > y) != (y2 > y):
            crossing = x1 + (y - y1) / (y2 - y1) * (x2 - x1)
            if crossing > x:
                hits += 1
    return hits % 2 == 1


def _side(*, a: Point, b: Point, c: Point) -> float:
    """Cross product of (b - a) and (c - a); its sign is which side c is on."""
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def segments_cross(*, p1: Point, p2: Point, p3: Point, p4: Point) -> bool:
    """Whether segment p1p2 properly intersects segment p3p4."""
    d1, d2 = _side(a=p3, b=p4, c=p1), _side(a=p3, b=p4, c=p2)
    d3, d4 = _side(a=p1, b=p2, c=p3), _side(a=p1, b=p2, c=p4)
    return ((d1 > 0) != (d2 > 0)) and ((d3 > 0) != (d4 > 0))


def segment_hits_polygon(*, start: Point, end: Point, polygon: list[Point]) -> bool:
    """Whether a segment touches a polygon's interior or crosses its boundary."""
    if point_inside(point=start, polygon=polygon) or point_inside(point=end, polygon=polygon):
        return True
    return any(
        segments_cross(p1=start, p2=end, p3=polygon[i], p4=polygon[(i + 1) % len(polygon)]) for i in range(len(polygon))
    )


def polygons_overlap(*, a: list[Point], b: list[Point]) -> bool:
    """Whether two simple polygons share any area.

    All three tests are needed. A vertex of one inside the other catches the usual
    case; edge crossings catch the case this board actually has, where a wide
    rectangle straddles a narrower one and neither shape's corners land inside.
    """
    if any(point_inside(point=point, polygon=b) for point in a):
        return True
    if any(point_inside(point=point, polygon=a) for point in b):
        return True
    return any(segment_hits_polygon(start=a[i], end=a[(i + 1) % len(a)], polygon=b) for i in range(len(a)))
