#!/usr/bin/env python3
"""Fill a board's copper zones. Runs under KiCad's own interpreter.

    ./gen/fill.py <board.kicad_pcb> [--courtyards]

kicad-cli has no zone-fill command, so this is the one step in the build that
needs `pcbnew` - and pcbnew is a compiled CPython extension linked against the
Python inside KiCad.app (3.9.13 in KiCad 10.0.0) and against wxWidgets shipped in
the same bundle. Neither link is negotiable, so this script cannot run on the
Python everything else uses.

So it takes the board path as an argument rather than importing gen/paths.py, and
imports nothing else of ours either. That keeps this file the whole of the
project's 3.9 surface and leaves the rest of the build on current Python;
gen/fug.py passes paths.PCB when it shells out.

Keep it that way: any import added here drags that module down to 3.9 too, and the
symptom is narrow enough to miss - zone filling breaks while every other stage
passes.
"""

from __future__ import annotations

import sys

# macOS only. There, importing pcbnew before a wx.App exists aborts the
# interpreter, so the App has to come first - pcbnew links wx's Cocoa and GL
# libraries, so the wx runtime has to be alive before it loads.
#
# On headless Linux the requirement inverts: wx.App() wants an X display, and
# finding none it does not raise - it prints "Unable to access the X Display" and
# kills the process from C, which no try/except can catch. That failure mode is
# why this is a platform test and not an exception handler: in CI it produced a
# board whose zones were never filled.
#
# Zone filling needs no GUI on either platform; verified against KiCad 10.0.0 in
# kicad/kicad:10.0.0, where pcbnew fills both zones with no wx at all.
if sys.platform == "darwin":
    import wx

    _app = wx.App()

import pcbnew


def fill_zones(*, board_path: str) -> bool:
    """Fill every zone and save the board. Returns whether the fill succeeded.

    The board is saved only on success, so a failed fill leaves the unfilled board
    on disk rather than writing empty pours over a good one - and gen/checkzones.py
    then catches it too, which is the belt to this braces.
    """
    board = pcbnew.LoadBoard(board_path)
    zones = list(board.Zones())
    print(f"loaded: {len(board.GetFootprints())} footprints, {len(zones)} zones")

    container = pcbnew.ZONES()
    for zone in zones:
        container.append(zone)
    filled = pcbnew.ZONE_FILLER(board).Fill(container)
    print("zone fill:", filled)
    if not filled:
        print("  !! fill failed - board not saved, zones left empty")
        return False
    pcbnew.SaveBoard(board_path, board)
    print("saved")
    return True


def report_courtyards(*, board_path: str) -> None:
    """Print each footprint's front courtyard bounding box, in millimetres."""
    board = pcbnew.LoadBoard(board_path)
    for footprint in sorted(board.GetFootprints(), key=lambda f: f.GetReference()):
        box = footprint.GetCourtyard(pcbnew.F_CrtYd).BBox()
        if box.GetWidth() == 0:
            print(f"  {footprint.GetReference():4s} (no courtyard)")
            continue
        print(
            f"  {footprint.GetReference():4s} x[{pcbnew.ToMM(box.GetLeft()):7.2f},"
            f"{pcbnew.ToMM(box.GetRight()):7.2f}] "
            f"y[{pcbnew.ToMM(box.GetTop()):7.2f},{pcbnew.ToMM(box.GetBottom()):7.2f}]"
        )


def main(*, argv: list) -> int:
    """Fill the board named by argv[0]; with --courtyards, also print extents."""
    positional = [arg for arg in argv if not arg.startswith("-")]
    if len(positional) != 1:
        print(__doc__ or "", file=sys.stderr)
        return 2
    board_path = positional[0]
    if not fill_zones(board_path=board_path):
        return 1
    if "--courtyards" in argv:
        report_courtyards(board_path=board_path)
    return 0


if __name__ == "__main__":
    sys.exit(main(argv=sys.argv[1:]))
