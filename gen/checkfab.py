#!/usr/bin/env python3
"""Check that the exported fab outputs actually contain a board.

Everything else in this build validates the *design*. Nothing looked at what
`kicad-cli` wrote, and the packaging step only checks that the eleven expected
filenames exist and are newer than the board. An empty-but-present Gerber passes
both: correct name, correct timestamp, no copper.

That is not hypothetical here. An unfilled board exports B.Cu with a fraction of
its usual draw operations - both ground pours simply absent - and every other
check on the design passes, because the design is not what changed. gen/checkzones.py
now catches that upstream, but only that one cause. A failed export, a wrong
--layers argument, or a kicad-cli change would all produce the same shape of
damage and reach the fab unremarked.

So this measures the exports themselves:

  1. every layer carries the number of draw operations, flashes and apertures it
     is expected to
  2. the drill file carries the expected tools and holes
  3. Edge.Cuts measures the board size this project claims

Counts, not checksums: CI already compares the whole tree byte-for-byte against
the commit. The point of a count is that it is legible - a human can see that
B.Cu has two thousand draws and F.Paste has fourteen flashes, and tell whether a
change to those numbers is the change they meant to make.
"""

from __future__ import annotations

import re

import paths

# name template -> (D01 draws, D03 flashes, %ADD apertures)
#
# B.Cu carries both ground pours, which is why it dwarfs the rest. B.Paste is
# legitimately empty: every SMD part is on the front, so there is no back stencil.
# Update deliberately, and look at the diff when you do.
EXPECTED_GERBERS: dict[str, tuple[int, int, int]] = {
    "{n}-F_Cu.gtl": (30, 49, 12),
    "{n}-B_Cu.gbl": (2011, 35, 9),
    "{n}-F_Mask.gts": (0, 44, 9),
    "{n}-B_Mask.gbs": (0, 30, 6),
    "{n}-F_Silkscreen.gto": (595, 0, 5),
    "{n}-B_Silkscreen.gbo": (342, 0, 3),
    "{n}-F_Paste.gtp": (0, 14, 3),
    "{n}-B_Paste.gbp": (0, 0, 0),
    "{n}-Edge_Cuts.gm1": (12, 0, 1),
}

EXPECTED_DRILL_TOOLS = 4
EXPECTED_DRILL_HOLES = 38

# The board this project is about, from DESIGN.md section 5.
BOARD_SIZE_MM = (36.00, 57.00)
SIZE_TOL_MM = 0.005

DRAW = re.compile(r"D01\*")
FLASH = re.compile(r"D03\*")
APERTURE = re.compile(r"^%ADD", re.MULTILINE)
COORD = re.compile(r"X(-?\d+)Y(-?\d+)D0[12]\*")
FORMAT = re.compile(r"%FSLAX(\d)(\d)Y(\d)(\d)\*%")


def gerber_counts(*, text: str) -> tuple[int, int, int]:
    """Return (draws, flashes, apertures) for one Gerber file."""
    return (
        len(DRAW.findall(text)),
        len(FLASH.findall(text)),
        len(APERTURE.findall(text)),
    )


def outline_size(*, text: str) -> tuple[float, float] | None:
    """Return the (width, height) in mm spanned by a Gerber's coordinates.

    The scale comes from the file's own %FSLAX..Y..*% header rather than being
    assumed. Reading coordinates without it is how an earlier measurement of this
    board came out as 131 x 140 mm: the format header itself matched the
    coordinate pattern and was averaged in with the real points.
    """
    fmt = FORMAT.search(text)
    if not fmt:
        return None
    scale = 10 ** int(fmt.group(2))
    points = [(int(x) / scale, int(y) / scale) for x, y in COORD.findall(text)]
    if not points:
        return None
    xs = [x for x, _ in points]
    ys = [y for _, y in points]
    return (max(xs) - min(xs), max(ys) - min(ys))


def drill_counts(*, text: str) -> tuple[int, int]:
    """Return (tool count, hole count) for the drill file."""
    tools = len(re.findall(r"^T\d+C", text, re.MULTILINE))
    holes = len(re.findall(r"^X", text, re.MULTILINE))
    return tools, holes


def _gerber_problems(*, name: str) -> list[str]:
    """Report every layer whose operation counts differ from the expected board."""
    problems = []
    for template, expected in EXPECTED_GERBERS.items():
        path = paths.FAB / template.format(n=name)
        if not path.is_file():
            problems.append(f"{path.name}: missing")
            continue
        found = gerber_counts(text=path.read_text(encoding="utf-8", errors="replace"))
        if found != expected:
            problems.append(f"{path.name}: draws/flashes/apertures {found}, expected {expected}")
    return problems


def _outline_problems(*, name: str) -> list[str]:
    """Report whether Edge.Cuts spans the board size this project claims."""
    edge = paths.FAB / f"{name}-Edge_Cuts.gm1"
    if not edge.is_file():
        return []  # already reported as missing by _gerber_problems
    size = outline_size(text=edge.read_text(encoding="utf-8", errors="replace"))
    if size is None:
        return [f"{edge.name}: no coordinates - the outline is empty"]
    if any(abs(size[i] - BOARD_SIZE_MM[i]) > SIZE_TOL_MM for i in range(2)):
        message = (
            f"{edge.name}: outline measures {size[0]:.2f} x {size[1]:.2f} mm, "
            f"expected {BOARD_SIZE_MM[0]:.2f} x {BOARD_SIZE_MM[1]:.2f} mm"
        )
        return [message]
    return []


def _drill_problems(*, name: str) -> list[str]:
    """Report whether the drill file carries the expected tools and holes."""
    drill = paths.FAB / f"{name}.drl"
    if not drill.is_file():
        return [f"{drill.name}: missing"]
    tools, holes = drill_counts(text=drill.read_text(encoding="utf-8", errors="replace"))
    if (tools, holes) != (EXPECTED_DRILL_TOOLS, EXPECTED_DRILL_HOLES):
        return [
            f"{drill.name}: {tools} tools / {holes} holes, expected {EXPECTED_DRILL_TOOLS} / {EXPECTED_DRILL_HOLES}"
        ]
    return []


def main() -> int:
    """Report any fab output whose contents differ from the expected board."""
    name = paths.NAME
    problems = _gerber_problems(name=name) + _outline_problems(name=name) + _drill_problems(name=name)

    if problems:
        print(f"  fab contents: {len(problems)} problem(s) - what would ship is not this board")
        for problem in problems:
            print(f"    {problem}")
        print("    if the change is intended, update EXPECTED_* in gen/checkfab.py")
        return 1
    print(
        f"  fab contents: {len(EXPECTED_GERBERS)} layers, "
        f"{EXPECTED_DRILL_HOLES} holes, outline {BOARD_SIZE_MM[0]:.2f} x {BOARD_SIZE_MM[1]:.2f} mm"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
