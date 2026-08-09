#!/usr/bin/env python3
"""Check that every copper zone on the board is actually filled.

A zone with no `filled_polygon` still draws its outline in the editor and still
passes ERC, DRC and every other check here - and exports Gerbers with no copper
in it. On this board that is both ground pours: B.Cu drops from 2059 draw
operations to 57, so the fab would produce two ends with no ground plane and no
return path, and nothing upstream would have said a word.

It is easy to reach. `kicad-cli` cannot fill zones, so filling is a separate step
(gen/fill.py, which needs KiCad's own interpreter). Regenerating the board on its
own - `fug.py board` - therefore leaves every zone empty until `fug.py fill`
runs. That is exactly how an unfilled board once reached a commit.

Three assertions, not one - each covers a board the others pass:

  1. the expected number of copper zones exists at all
  2. each is filled
  3. each is filled on every layer it is drawn on
"""

from __future__ import annotations

from pathlib import Path

import paths
from sexp import Symbol, find, findall, parse

# One pour per region, both on B.Cu. Asserting the count is what catches a
# generate() that never emitted the zone() calls at all: an empty zone fails test
# 2, but a board with *no* zones has nothing for test 2 to look at.
EXPECTED_COPPER_ZONES = 2

COPPER_LAYERS = ("F.Cu", "B.Cu")


def net_name(*, zone: list) -> str:
    """Return the zone's net, tolerating both spellings of the node.

    pcbnew writes `(net "GND")`; the generator emits `(net 3 "GND")` before the
    board has been through pcbnew. KiCad 10 writes no `net_name` node at all, so
    matching on that names every offender `?`. checklabels.py handles the same pair.
    """
    node = find(node=zone, key=Symbol("net"))
    if not node:
        return "?"
    # Symbol subclasses str, so this keeps quoted names and drops the bare net code.
    quoted = [x for x in node[1:] if isinstance(x, str) and not isinstance(x, Symbol)]
    return quoted[-1] if quoted else "?"


def zone_layers(*, zone: list) -> list[str]:
    """Every copper layer a zone is drawn on, from either (layer) or (layers)."""
    for key in ("layer", "layers"):
        node = find(node=zone, key=Symbol(key))
        if node:
            return [str(x) for x in node[1:] if str(x) in COPPER_LAYERS]
    return []


def copper_zones(*, board: list) -> list[tuple[str, list[str], list[str]]]:
    """Return (net, layers drawn on, layers actually filled) for each copper zone.

    Keepouts are zones too and correctly carry no fill - the D1 Mini's antenna
    cut-out is one, "No Copper" over F.Cu/B.Cu/Dwgs.User - so they are skipped
    rather than reported as empty.
    """
    found = []
    for zone in findall(node=board, key=Symbol("zone")):
        if find(node=zone, key=Symbol("keepout")) is not None:
            continue
        drawn = zone_layers(zone=zone)
        if not drawn:
            continue
        filled = []
        for polygon in findall(node=zone, key=Symbol("filled_polygon")):
            layer = find(node=polygon, key=Symbol("layer"))
            if layer:
                filled.append(str(layer[1]))
        found.append((net_name(zone=zone), drawn, filled))
    return found


def main() -> int:
    """Report any zone that is missing, or unfilled on any layer it is drawn on."""
    board = parse(text=Path(paths.PCB).read_text(encoding="utf-8"))[0]
    if not isinstance(board, list):
        print("  zone fill: board is not an s-expression")
        return 1
    zones = copper_zones(board=board)
    problems = []
    if len(zones) != EXPECTED_COPPER_ZONES:
        problems.append(f"expected {EXPECTED_COPPER_ZONES} copper zone(s), found {len(zones)}")
    for net, drawn, filled in zones:
        # One filled_polygon per layer, so a zone drawn on two layers and filled
        # on one is half-missing from the Gerbers while still looking filled.
        missing = [layer for layer in drawn if layer not in filled]
        if missing:
            problems.append(f"{net} is drawn on {'+'.join(drawn)} but has no fill on {'+'.join(missing)}")
    if problems:
        print(f"  zone fill: {len(problems)} problem(s) - the Gerbers would be missing copper")
        for problem in problems:
            print(f"    {problem}")
        print("    run: ./gen/fug.py fill")
        return 1
    polygons = sum(len(filled) for _, _, filled in zones)
    print(f"  zone fill: all {len(zones)} zone(s) filled ({polygons} polygon(s))")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
