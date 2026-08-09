#!/usr/bin/env python3
"""Every path the generators need, derived rather than hardcoded.

These were once absolute strings pointing at one machine's home directory, which
meant the repository could only be built by its author - and that the project
directory could not be renamed without editing nine files. Everything here is
derived from this file's own location, so the tree can live anywhere.

KiCad's own install is a separate problem: it is absolute by nature, differs per
platform, and cannot be derived. It is probed across the usual locations and can
be overridden with $KICAD_SHARE.

"""

from __future__ import annotations

import os
import sys
from pathlib import Path

GEN = Path(__file__).resolve().parent
PRJ = GEN.parent

# One string renames the project. It is a name, not a location.
NAME = "fug"

# Board revision, single source of truth. Feeds the back silkscreen and the
# timestamps stamped into fab/ - see gen/package.py. Bump both together: the date
# records which spin a physical board in your hand actually is.
REV = "A"
REV_DATE = "2026-08-08"

PCB = PRJ / f"{NAME}.kicad_pcb"
SCH = PRJ / f"{NAME}.kicad_sch"

LIB = PRJ / "lib"
SYM_LIB = LIB / f"{NAME}.kicad_sym"
PRETTY = LIB / f"{NAME}.pretty"
FAB = PRJ / "fab"

# Third-party files we do not redistribute; see vendor/README.md.
VENDOR = PRJ / "vendor"
SCD30_STEP = VENDOR / "SCD30_Sensirion.step"

_SHARE_CANDIDATES = [
    "/Applications/KiCad/KiCad.app/Contents/SharedSupport",  # macOS
    "/usr/share/kicad",  # Linux
    "/usr/local/share/kicad",
    "C:/Program Files/KiCad/10.0/share/kicad",  # Windows
]


def kicad_share_if_present() -> str | None:
    """Locate KiCad's shared library directory, or None if this machine has no KiCad.

    Separate from kicad_share() so a caller can tell "KiCad is absent" (a reason to
    skip a step and say so) from "KiCad is broken" (a reason to stop).
    """
    env = os.environ.get("KICAD_SHARE")
    candidates = [env] if env else _SHARE_CANDIDATES
    for candidate in candidates:
        if candidate and (Path(candidate) / "symbols").is_dir():
            return str(candidate)
    return None


def kicad_share() -> str:
    """Locate KiCad's SharedSupport/share directory (stock symbol+footprint libs).

    Only reached when a part is missing from vendor/kicad-libs/. Generating the
    board from the committed subset needs no KiCad at all - see symbol_lib().
    """
    found = kicad_share_if_present()
    if found is not None:
        return found
    env = os.environ.get("KICAD_SHARE")
    candidates = [env] if env else _SHARE_CANDIDATES
    sys.exit(
        "cannot find KiCad's shared library directory.\n"
        "  Set KICAD_SHARE to the directory containing symbols/ and footprints/,\n"
        f"  e.g. KICAD_SHARE={_SHARE_CANDIDATES[0]}\n"
        f"  tried: {', '.join(str(c) for c in candidates)}"
    )


# Stock KiCad parts, subset into the repo by vendor/extract-kicad-libs.py. Seven
# symbols and six footprints, ~39 kB, against a 2 GB install - so the generators
# run on stock Python. A full KiCad is still needed to fill zones, run ERC/DRC
# and export fab outputs; those are computation, not data lookup.
KICAD_LIBS = VENDOR / "kicad-libs"


def symbol_lib(*, name: str) -> str:
    """Path to a stock symbol library: the vendored subset, else a real KiCad."""
    v = KICAD_LIBS / "symbols" / f"{name}.kicad_sym"
    return str(v) if v.is_file() else f"{kicad_share()}/symbols/{name}.kicad_sym"


def footprint_dir(*, name: str) -> str:
    """Path to a stock footprint library: the vendored subset, else a real KiCad."""
    v = KICAD_LIBS / "footprints" / f"{name}.pretty"
    return str(v) if v.is_dir() else f"{kicad_share()}/footprints/{name}.pretty"


def require_step() -> Path:
    """Exit with fetch instructions if the vendored SCD30 model is absent."""
    if SCD30_STEP.is_file():
        return SCD30_STEP
    sys.exit(
        f"missing {SCD30_STEP.relative_to(PRJ)}\n"
        "  It is Sensirion's file and is not redistributed here.\n"
        "  Run:  ./vendor/fetch.sh        (see vendor/README.md)"
    )
