#!/usr/bin/env python3
"""Report silkscreen text that falls outside Edge.Cuts.

Silk outside the board outline is simply not printed - the fab clips it - so a
legend that lands off the edge is silently lost. DRC does not flag this: its
silk rules check clearance against pads and other silk, not containment.

Reports the text anchor only, which is enough to catch a legend placed wholly
off the board; a long string straddling the edge would need the rendered extent.
"""

from __future__ import annotations

from pathlib import Path

import geom
import paths
from geom import SILK_LAYERS as SILK
from geom import Point, Segment, to_board
from sexp import Symbol, find, findall, parse

# In a closed outline every corner joins exactly two segments; any other count is
# a gap or a stray overlapping edge.
SEGMENTS_PER_CORNER = 2

Offender = tuple[str, Point, str, str]  # text, position, layer, owner


def outline(*, board: list) -> list[Segment]:
    """Every Edge.Cuts line segment, as ((x1, y1), (x2, y2)) pairs."""
    segments: list[Segment] = []
    for line in findall(node=board, key=Symbol("gr_line")):
        if not geom.layers_of(node=line, keep=("Edge.Cuts",)):
            continue
        start = find(node=line, key=Symbol("start"))
        end = find(node=line, key=Symbol("end"))
        if start and end:
            segments.append((
                (float(start[1]), float(start[2])),
                (float(end[1]), float(end[2])),
            ))
    return segments


def inside(*, pt: Point, segments: list[Segment]) -> bool:
    """Even-odd ray cast against the Edge.Cuts segment soup.

    Segment-based rather than geom.point_inside's vertex-based form, because the
    outline arrives as unordered segments; open_ends below is what establishes
    that they actually close, which is what makes this meaningful.
    """
    x, y = pt
    hits = 0
    for (x1, y1), (x2, y2) in segments:
        if (y1 > y) != (y2 > y):
            crossing = x1 + (y - y1) / (y2 - y1) * (x2 - x1)
            if crossing > x:
                hits += 1
    return hits % 2 == 1


def _text_of(*, node: list) -> str:
    """Return the string a silk text node displays: gr_text, fp_text or property."""
    head = str(node[0])
    index = 2 if head in {"fp_text", "property"} else 1
    return str(node[index]) if len(node) > index else "?"


def _board_text(*, board: list, segments: list[Segment]) -> list[Offender]:
    """Board-level silk text lying outside the outline."""
    bad: list[Offender] = []
    for node in findall(node=board, key=Symbol("gr_text")):
        layers = geom.layers_of(node=node, keep=SILK)
        at = geom.at_of(node=node)
        if not layers or at is None:
            continue
        if not inside(pt=at[0], segments=segments):
            bad.append((_text_of(node=node), at[0], layers[0], "board text"))
    return bad


def _footprint_text(*, footprint: list, segments: list[Segment]) -> list[Offender]:
    """One footprint's silk text, rotated into board coordinates first."""
    placement = geom.at_of(node=footprint)
    if placement is None:
        return []
    origin, rotation = placement
    ref = geom.property_of(node=footprint, name="Reference") or "?"

    bad: list[Offender] = []
    for key in ("fp_text", "property"):
        for node in findall(node=footprint, key=Symbol(key)):
            layers = geom.layers_of(node=node, keep=SILK)
            at = geom.at_of(node=node)
            if not layers or at is None or geom.is_hidden(node=node):
                continue
            position = to_board(local=at[0], origin=origin, rotation=rotation)
            if not inside(pt=position, segments=segments):
                bad.append((_text_of(node=node), position, layers[0], ref))
    return bad


def open_ends(*, segments: list[Segment]) -> list[Point]:
    """Endpoints not shared by exactly two segments - i.e. gaps in the outline.

    A closed outline is what makes inside() meaningful, and an open one cannot be
    routed by any fab. Nothing else in the build looks: DRC as invoked does not
    flag it, and dropping one point from edge()'s list produces an outline that
    checksilk reports either nothing or spurious offenders for, depending on
    where the gap falls.
    """
    seen: dict[Point, int] = {}
    for start, end in segments:
        for point in (start, end):
            key = (round(point[0], 4), round(point[1], 4))
            seen[key] = seen.get(key, 0) + 1
    return sorted(point for point, count in seen.items() if count != SEGMENTS_PER_CORNER)


def main() -> int:
    """Report every silkscreen anchor that falls outside the board outline."""
    board = parse(text=Path(paths.PCB).read_text(encoding="utf-8"))[0]
    if not isinstance(board, list):
        print("  silk containment: board is not an s-expression")
        return 1
    segments = outline(board=board)
    if not segments:
        # Reported, not raised: SystemExit is not an Exception, so it escapes
        # checks.py's handler and aborts the build before the fab export.
        print("  silk containment: no Edge.Cuts segments found - board has no outline")
        return 1
    gaps = open_ends(segments=segments)
    if gaps:
        print(f"  silk containment: Edge.Cuts is not a closed loop - {len(gaps)} open endpoint(s)")
        for point in gaps[:8]:
            print(f"    ({point[0]:7.2f}, {point[1]:7.2f})")
        return 1

    bad = _board_text(board=board, segments=segments)
    for footprint in findall(node=board, key=Symbol("footprint")):
        bad.extend(_footprint_text(footprint=footprint, segments=segments))

    if not bad:
        print(f"  silk containment: all silkscreen text inside a closed {len(segments)}-segment outline")
        return 0
    print(f"  silk containment: {len(bad)} item(s) OFF the board (will not print)")
    for text, position, layer, owner in bad:
        print(f"    {owner:>6s}  {layer:<12s} ({position[0]:7.2f}, {position[1]:7.2f})  {text!r}")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
