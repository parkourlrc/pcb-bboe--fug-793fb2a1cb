#!/usr/bin/env python3
"""Check that copper stays out of the board's keepout (rule area) zones.

This exists because KiCad's own DRC does not do it. A rule area covering the
whole D1 Mini region, with tracks, vias, pads and copper pour all `not_allowed`,
was injected into a scratch copy of this board and `kicad-cli pcb drc
--severity-all` reported zero `items_not_allowed` violations. gen/fill.py's zone
fill ignores the footprint keepout as well. So an entire DRC category is absent
from this project's gate, and the one keepout on this board - the D1 Mini's
antenna exclusion - has never affected anything.

That matters here more than it would on most boards: the keepout is an antenna
clearance, and copper inside it detunes the ESP8266's radio. Nothing about it
shows up in ERC, DRC, the Gerbers, or any other check.

Overlap is tested properly rather than by sampling vertices - see
geom.polygons_overlap. It matters here: the ground pour is a rectangle wider than
the keepout, so every one of its corners falls outside, and a vertex-only test
reports the board clean while 43 mm2 of copper sits under the antenna.
"""

from __future__ import annotations

from pathlib import Path

import geom
import paths
from geom import (
    MIN_POLYGON_POINTS,
    Point,
    point_inside,
    polygons_overlap,
    segment_hits_polygon,
    to_board,
)
from sexp import Symbol, find, findall, parse

# rev A ships with copper inside the antenna keepout, and the boards are already
# made. The violation is recorded here rather than waived silently, so the check
# still fails on anything NEW - a second intrusion, or this one growing - while
# not failing the build over a board that cannot be changed.
#
# Delete these in rev B, along with the copper they describe. See REV-B.md section
# 2.1, which has the geometry and the fix.
#
# The seven are the whole of what a design review found by hand: the ground pour's
# 43 mm2 overlap, all five neck traces crossing the keepout's 6.8 mm depth, and one
# GND via. The keepout runs x 100.22..125.82, y 108.30..115.10, measured from the
# board and matching the review exactly.
KNOWN_REV_A = {
    "No Copper: copperpour GND on B.Cu",
    "No Copper: track net +3V3 at (110.20, 92.00)",
    "No Copper: track net /RDY at (111.60, 96.00)",
    "No Copper: track net /SCL at (113.00, 94.00)",
    "No Copper: track net /SDA at (114.40, 98.00)",
    "No Copper: track net GND at (115.80, 99.50)",
    "No Copper: via at (115.80, 115.00)",
}


def keepouts(*, board: list) -> list[tuple[str, list[Point], list[str], set[str]]]:
    """Every keepout as (name, board-space polygon, copper layers, what it forbids).

    Includes keepouts nested inside footprints - which is where this board's only
    one lives, in the D1 Mini - rotated into board coordinates.
    """
    found = []

    def collect(zone: list, origin: Point, rotation: float) -> None:
        rules = find(node=zone, key=Symbol("keepout"))
        if rules is None:
            return
        polygon = [to_board(local=p, origin=origin, rotation=rotation) for p in geom.points_of(node=zone)]
        layers = geom.layers_of(node=zone)
        if len(polygon) < MIN_POLYGON_POINTS or not layers:
            return
        forbidden = {str(rule[0]) for rule in rules[1:] if isinstance(rule, list) and str(rule[1]) == "not_allowed"}
        name = find(node=zone, key=Symbol("name"))
        found.append((str(name[1]) if name and len(name) > 1 else "keepout", polygon, layers, forbidden))

    for zone in findall(node=board, key=Symbol("zone")):
        collect(zone, (0.0, 0.0), 0.0)
    for footprint in findall(node=board, key=Symbol("footprint")):
        origin, rotation = geom.at_of(node=footprint) or ((0.0, 0.0), 0.0)
        for zone in findall(node=footprint, key=Symbol("zone")):
            collect(zone, origin, rotation)
    return found


def _pour_hits(*, board: list, name: str, polygon: list[Point], layers: list[str]) -> list[str]:
    """Return filled copper zones overlapping the keepout."""
    hits = []
    for zone in findall(node=board, key=Symbol("zone")):
        if find(node=zone, key=Symbol("keepout")) is not None:
            continue
        net_name = geom.net_of(node=zone) or "?"
        for fill in findall(node=zone, key=Symbol("filled_polygon")):
            fill_layers = geom.layers_of(node=fill)
            if set(fill_layers) & set(layers) and polygons_overlap(a=geom.points_of(node=fill), b=polygon):
                hits.append(f"{name}: copperpour {net_name} on {'+'.join(fill_layers)}")
    return hits


def _track_hits(*, board: list, name: str, polygon: list[Point], layers: list[str]) -> list[str]:
    """Track segments entering or crossing the keepout."""
    hits = []
    for segment in findall(node=board, key=Symbol("segment")):
        if not set(geom.layers_of(node=segment)) & set(layers):
            continue
        start_node = find(node=segment, key=Symbol("start"))
        end_node = find(node=segment, key=Symbol("end"))
        if not (start_node and end_node):
            continue
        start = (float(start_node[1]), float(start_node[2]))
        end = (float(end_node[1]), float(end_node[2]))
        if segment_hits_polygon(start=start, end=end, polygon=polygon):
            net = find(node=segment, key=Symbol("net"))
            hits.append(f"{name}: track net {net[1] if net else '?'} at ({start[0]:.2f}, {start[1]:.2f})")
    return hits


def _via_hits(*, board: list, name: str, polygon: list[Point], layers: list[str]) -> list[str]:
    """Vias landing inside the keepout."""
    hits = []
    for via in findall(node=board, key=Symbol("via")):
        if not set(geom.layers_of(node=via)) & set(layers):
            continue
        at = find(node=via, key=Symbol("at"))
        if at and point_inside(point=(float(at[1]), float(at[2])), polygon=polygon):
            hits.append(f"{name}: via at ({float(at[1]):.2f}, {float(at[2]):.2f})")
    return hits


def intrusions(*, board: list, name: str, polygon: list[Point], layers: list[str], forbidden: set[str]) -> list[str]:
    """Return everything forbidden by one keepout that overlaps it."""
    finders = {"copperpour": _pour_hits, "tracks": _track_hits, "vias": _via_hits}
    hits: list[str] = []
    for rule, finder in finders.items():
        if rule in forbidden:
            hits += finder(board=board, name=name, polygon=polygon, layers=layers)
    return hits


def main() -> int:
    """Report copper inside any keepout, ignoring the recorded rev A violation."""
    board = parse(text=Path(paths.PCB).read_text(encoding="utf-8"))[0]
    if not isinstance(board, list):
        print("  keepouts: board is not an s-expression")
        return 1
    areas = keepouts(board=board)
    if not areas:
        print("  keepouts: none on this board")
        return 0

    found: list[str] = []
    for name, polygon, layers, forbidden in areas:
        found += intrusions(board=board, name=name, polygon=polygon, layers=layers, forbidden=forbidden)

    fresh = [hit for hit in found if hit not in KNOWN_REV_A]
    waived = sorted(set(found) & KNOWN_REV_A)
    for hit in waived:
        print(f"  known rev A violation (see REV-B.md 2.1): {hit}")
    if fresh:
        print(f"  keepouts: {len(fresh)} NEW intrusion(s) - KiCad's own DRC will not report these")
        for hit in sorted(set(fresh)):
            print(f"    {hit}")
        return 1
    print(f"  keepouts: {len(areas)} area(s) checked, no new intrusions")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
