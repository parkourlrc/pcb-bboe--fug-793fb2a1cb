#!/usr/bin/env python3
"""Extract the handful of stock KiCad library parts this board uses.

The generators need geometry from KiCad's standard symbol and footprint
libraries, which meant a full KiCad install just to run gen_sch.py or
gen_pcb.py. That is a 2 GB dependency for what amounts to seven symbols and six
footprints.

Vendoring the whole libraries is not an option either: Connector_Generic alone
is 6.8 MB because it carries every generic connector from 1x01 to 1x40, and the
four symbol libraries together come to 10 MB. So this extracts only what is
actually referenced - about 60 kB - into vendor/kicad-libs/, which IS committed.

The result is that generating the board needs nothing but stock Python. Filling
zones, running ERC/DRC and exporting fab outputs still need KiCad; those are
real computation and file-format correctness, not data lookup.

Run this only when the manifest below changes or to move to a newer KiCad:

    ./vendor/extract-kicad-libs.py            # reads $KICAD_SHARE or the usual paths
    ./vendor/extract-kicad-libs.py --check    # verify the committed copies match

Upstream: https://gitlab.com/kicad/libraries - the symbol and footprint
libraries are CC-BY-SA 4.0 with an exception for use in designs. See
vendor/README.md for the attribution notice.
"""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "gen"))
import paths
from sexp import Symbol, dump, findall, parse

HERE = Path(__file__).resolve().parent
OUT = HERE / "kicad-libs"

# Everything the generators reference. Keep in step with sexp.LIBPATH (symbols)
# and gen_pcb.FP_DIRS / FP (footprints); --check fails loudly if a part is gone.
SYMBOLS = {
    "Device": ["C", "R"],
    "power": ["+3V3", "GND", "PWR_FLAG"],
    "RF_Module": ["WEMOS_D1_mini"],
    "Connector_Generic": ["Conn_01x04"],
}
FOOTPRINTS = {
    "Capacitor_SMD": ["C_0805_2012Metric", "C_1210_3225Metric"],
    "Resistor_SMD": ["R_0805_2012Metric"],
    "MountingHole": ["MountingHole_2.7mm_M2.5"],
    "RF_Module": ["WEMOS_D1_mini_light"],
    "Connector_PinHeader_2.54mm": ["PinHeader_1x04_P2.54mm_Vertical"],
}


def subset_symbols(*, src: Path, names: list[str]) -> str:
    """Return a .kicad_sym containing only `names`, keeping the library header.

    Raises:
        SystemExit: if a requested symbol is absent from the source library.
        TypeError: if the file does not hold a symbol library.

    """
    root = parse(text=src.read_text(encoding="utf-8"))[0]
    if not isinstance(root, list):
        message = f"{src.name}: not a symbol library s-expression"
        raise TypeError(message)
    header = [c for c in root[1:] if isinstance(c, list) and c[0] != Symbol("symbol")]
    found = {}
    # findall returns direct children only, so these are already top-level symbols;
    # sub-units are nested and travel with their parent. The `s in root` guard this
    # replaced was always true, and compared whole subtrees to say so.
    for s in findall(node=root, key=Symbol("symbol")):
        if isinstance(s[1], str) and s[1] in names:
            found[s[1]] = s
    missing = [n for n in names if n not in found]
    if missing:
        message = f"  !! {src.name}: symbol(s) not found: {missing}"
        raise SystemExit(message)
    return dump(node=[root[0]] + header + [found[n] for n in names]) + "\n"


def _copy_footprints(*, share: Path, check: bool) -> list[str]:
    """Copy the referenced footprints; return the ones that were out of date.

    Raises:
        SystemExit: if a referenced footprint is absent from the install.

    """
    changed = []
    for lib, names in FOOTPRINTS.items():
        for n in names:
            src = share / "footprints" / f"{lib}.pretty" / f"{n}.kicad_mod"
            if not src.is_file():
                message = f"  !! footprint not found: {src}"
                raise SystemExit(message)
            destination = OUT / "footprints" / f"{lib}.pretty" / f"{n}.kicad_mod"
            destination.parent.mkdir(parents=True, exist_ok=True)
            if not destination.is_file() or destination.read_bytes() != src.read_bytes():
                changed.append(str(destination.relative_to(paths.PRJ)))
                if not check:
                    shutil.copyfile(src, destination)
    return changed


def main() -> int:
    """Subset the referenced KiCad parts into vendor/kicad-libs."""
    check = "--check" in sys.argv
    share = Path(paths.kicad_share())
    print(f"  source: {share}")
    changed = []

    for lib, names in SYMBOLS.items():
        text = subset_symbols(src=share / "symbols" / f"{lib}.kicad_sym", names=names)
        destination = OUT / "symbols" / f"{lib}.kicad_sym"
        destination.parent.mkdir(parents=True, exist_ok=True)
        if not destination.is_file() or destination.read_text(encoding="utf-8") != text:
            changed.append(str(destination.relative_to(paths.PRJ)))
            if not check:
                destination.write_text(text, encoding="utf-8")
        print(f"    {lib}.kicad_sym: {len(names)} symbol(s), {len(text)} bytes")

    changed += _copy_footprints(share=share, check=check)
    footprint_count = sum(len(v) for v in FOOTPRINTS.values())
    total = sum(f.stat().st_size for f in OUT.rglob("*") if f.is_file())
    print(f"    {footprint_count} footprint(s)")
    print(f"  vendor/kicad-libs: {total} bytes total")

    if check and changed:
        print("  !! committed copies differ from this KiCad install:")
        for c in changed:
            print(f"       {c}")
        return 1
    if changed:
        print(f"  wrote {len(changed)} file(s)")
    else:
        print("  already up to date")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
