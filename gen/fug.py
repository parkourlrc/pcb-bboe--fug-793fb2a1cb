#!/usr/bin/env python3
"""Build fug: generate the project, validate it, and produce fab/.

Every stage is a subcommand that runs on its own, so a change to the board does
not mean re-running ERC or re-exporting Gerbers to see it:

    ./gen/fug.py                 the lot, in order (same as `build`)
    ./gen/fug.py board           regenerate just the board
    ./gen/fug.py check           the six design checks
    ./gen/fug.py checkfab        check the exported Gerbers hold this board
    ./gen/fug.py drc             DRC with schematic parity
    ./gen/fug.py package         normalise timestamps and build the archive

Each is also an importable function returning an exit code, which is what makes
them testable - `from fug import drc; assert drc() == 0` needs no subprocess.

This replaces gen/build.sh. The shell version grew two Python heredocs that no
linter could see, and its checks lived in a sourced fragment that mutated a
caller's variable to avoid `set -e` aborting the build. Both were symptoms of
writing a program in a language chosen for launching other programs.

KiCad is still required for everything except the three generate steps: filling
zones, ERC, DRC and the fab exports are real computation, not data lookup.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import TYPE_CHECKING

import checkfab as checkfab_mod
import checks as checks_mod
import gen_fp
import gen_pcb
import gen_sch
import package as package_mod
import paths

if TYPE_CHECKING:
    from collections.abc import Callable

# Manufacturing layers only. The default exports every layer, which produced
# eight files holding nothing but a Gerber header plus three documentation
# layers nobody manufactures from.
FAB_LAYERS = "F.Cu,B.Cu,F.Mask,B.Mask,F.Silkscreen,B.Silkscreen,F.Paste,B.Paste,Edge.Cuts"
CHECK_LAYERS = "F.Cu,F.Silkscreen,Edge.Cuts"

# ERC and DRC both report warnings this board is expected to carry, so passing
# --exit-code-violations alone would fail every build on day one: DRC exits 5 with
# 23 warnings and zero errors. These baselines turn DESIGN.md's prose into a gate.
# Errors always fail. Expected warnings fail too if their counts *move*, because a
# changed count means something in the design changed and nobody looked at it.
#
# Update these deliberately, alongside the DESIGN.md sections that explain them.
EXPECTED_ERC_WARNINGS: dict[str, int] = {}

EXPECTED_DRC_WARNINGS: dict[str, int] = {
    # The board copies legitimately differ from the library: U2's courtyard is
    # overridden to its header envelope, its body silk is stripped, and several
    # refdes were nudged. See gen_pcb._copy_body and DESIGN.md section 8 item 6.
    "lib_footprint_mismatch": 9,
    # The 14 schematic-parity items of DESIGN.md section 10: 10 pads the schematic
    # leaves unconnected and the board simply has no net for, the 3 mounting holes
    # which have no symbol by design, and U1's MPN field not copied to the footprint.
    "net_conflict": 10,
    "extra_footprint": 3,
    "footprint_symbol_field_mismatch": 1,
}


# --------------------------------------------------------------------- tools --


def kicad_cli(*args: str, quiet: bool = True) -> subprocess.CompletedProcess[str]:
    """Run kicad-cli, returning the completed process rather than raising."""
    exe = shutil.which("kicad-cli")
    if exe is None:
        sys.exit("kicad-cli not found on PATH; KiCad 10 is required for this step")
    return subprocess.run(  # ruff: ignore[subprocess-without-shell-equals-true] - fixed argv, never user input
        [exe, *args],
        capture_output=quiet,
        text=True,
        check=False,
    )


def kicad_python() -> str:
    """Return the interpreter that can `import pcbnew` - KiCad's own, not the system."""
    env = os.environ.get("KICAD_PYTHON")
    if env and os.access(env, os.X_OK):
        return env
    mac = "/Applications/KiCad/KiCad.app/Contents/Frameworks/Python.framework/Versions/Current/bin/python3"
    if os.access(mac, os.X_OK):
        return mac
    return sys.executable  # Linux packages put pcbnew on the system path


def seed_kicad_config() -> None:
    """Point KiCad at a throwaway config holding only the stock library tables.

    Without this, ERC and DRC resolve libraries against whatever the user has
    configured - which reported 37 phantom violations on a clean board - and a
    run could modify their real KiCad settings.
    """
    cfg = paths.GEN / ".kicadcfg"
    os.environ["KICAD_CONFIG_HOME"] = str(cfg)
    destination = cfg / "10.0"
    destination.mkdir(parents=True, exist_ok=True)
    if (destination / "sym-lib-table").is_file():
        return
    template = Path(paths.kicad_share()) / "template"
    for name in ("sym-lib-table", "fp-lib-table"):
        src = template / name
        if src.is_file():
            shutil.copyfile(src, destination / name)


# --------------------------------------------------------------------- steps --


def vendor() -> int:
    """Fetch third-party files and confirm the vendored KiCad subset is current.

    A failed STEP fetch is not a build failure - the model is an input to the 3D
    placement check only, and that check reports its own skip. Drift in
    vendor/kicad-libs/ *is* a failure: it means the generators built the board from
    different geometry than DRC validated it against.
    """
    fetch = paths.VENDOR / "fetch.sh"
    if subprocess.run([str(fetch)], check=False).returncode:  # ruff: ignore[subprocess-without-shell-equals-true]
        print("  (continuing without the 3D model; the 3D placement check will skip)")
    if paths.kicad_share_if_present() is None:
        print("  no KiCad install found - cannot verify vendor/kicad-libs is current")
        return 0
    extract = paths.VENDOR / "extract-kicad-libs.py"
    proc = subprocess.run(  # ruff: ignore[subprocess-without-shell-equals-true]
        [sys.executable, str(extract), "--check"], capture_output=True, text=True, check=False
    )
    if proc.returncode:
        print("  !! vendor/kicad-libs differs from this KiCad install")
        for line in proc.stdout.splitlines()[-10:]:
            print(f"     {line}")
        print("     run: ./vendor/extract-kicad-libs.py")
        return 1
    print("  vendor/kicad-libs matches this KiCad install")
    return 0


def footprint() -> int:
    """Generate the SCD30 socket footprint."""
    print(f"  wrote {gen_fp.generate()}")
    return 0


def schematic() -> int:
    """Generate the schematic."""
    print(f"  wrote {gen_sch.generate()}")
    return 0


def board() -> int:
    """Generate the board."""
    print(f"  wrote {gen_pcb.generate()}")
    return 0


def fill() -> int:
    """Fill copper zones. Runs under KiCad's interpreter - pcbnew lives there.

    The board path is passed as an argument rather than looked up by fill.py, so
    that fill.py imports nothing of ours. It is the project's entire Python 3.9
    surface; see its docstring.
    """
    proc = subprocess.run(  # ruff: ignore[subprocess-without-shell-equals-true]
        [kicad_python(), str(paths.GEN / "fill.py"), str(paths.PCB)],
        capture_output=True,
        text=True,
        check=False,
    )
    for line in proc.stdout.splitlines():
        if not line.startswith(("Debug:", "assert", "stdpbase")):
            print(f"  {line}")
    if proc.returncode:
        print(f"  !! zone fill failed: {proc.stderr.strip()[:200]}")
    return proc.returncode


def collect_violations(*, report: Path) -> list[dict]:
    """Flatten every violation in a kicad-cli JSON report, whatever section it sits in.

    DRC splits its findings across `violations`, `unconnected_items` and
    `schematic_parity`; ERC nests them per sheet. Reading only one section is how
    a whole category goes unnoticed.
    """
    data = json.loads(report.read_text(encoding="utf-8"))
    found: list[dict] = []
    for section in ("violations", "unconnected_items", "schematic_parity"):
        found += data.get(section, [])
    for sheet in data.get("sheets", []):
        found += sheet.get("violations", [])
    return found


def judge_violations(*, found: list[dict], expected: dict[str, int], label: str) -> int:
    """Print a breakdown, then fail on any error or any drift from `expected`."""
    errors = [violation for violation in found if violation.get("severity") == "error"]
    warnings: dict[str, int] = {}
    for violation in found:
        if violation.get("severity") != "error":
            kind = violation.get("type", "?")
            warnings[kind] = warnings.get(kind, 0) + 1
    for kind, count in sorted(warnings.items()):
        drift = " " if expected.get(kind) == count else "!"
        print(f"  {drift} {count:4d} {kind}")
    for violation in errors[:20]:
        print(f"  !! ERROR {violation.get('type')}: {violation.get('description', '')[:100]}")
    if errors:
        print(f"  {label}: {len(errors)} error(s)")
        return 1
    if warnings != expected:
        print(f"  {label}: warning counts moved from the documented baseline")
        print(f"    expected {expected or '{}'}")
        print(f"    got      {warnings or '{}'}")
        print(f"    if the change is intended, update EXPECTED_{label}_WARNINGS in gen/fug.py")
        return 1
    print(f"  {label}: 0 errors, {sum(warnings.values())} expected warning(s)")
    return 0


def erc() -> int:
    """Run ERC on the schematic, failing on any error or new warning."""
    seed_kicad_config()
    with tempfile.TemporaryDirectory() as tmp:
        report = Path(tmp) / "erc.json"
        proc = kicad_cli("sch", "erc", "--format", "json", "-o", str(report), str(paths.SCH))
        if not report.is_file():
            print(f"  !! ERC produced no report (exit {proc.returncode}): {proc.stderr.strip()[:200]}")
            return proc.returncode or 1
        return judge_violations(found=collect_violations(report=report), expected=EXPECTED_ERC_WARNINGS, label="ERC")


def drc() -> int:
    """Run DRC with schematic parity, failing on any error or new warning."""
    seed_kicad_config()
    with tempfile.TemporaryDirectory() as tmp:
        report = Path(tmp) / "drc.json"
        proc = kicad_cli("pcb", "drc", "--schematic-parity", "--format", "json", "-o", str(report), str(paths.PCB))
        # kicad-cli writes no report at all when it cannot load the board, so
        # reading the file unconditionally either crashes or - worse, when a
        # previous run left one behind - reports the previous board's findings.
        if not report.is_file():
            print(f"  !! DRC produced no report (exit {proc.returncode}): {proc.stderr.strip()[:200]}")
            return proc.returncode or 1
        return judge_violations(found=collect_violations(report=report), expected=EXPECTED_DRC_WARNINGS, label="DRC")


def check() -> int:
    """Run the six design checks: rules, zones, keepouts, silk, labels, 3D model."""
    return checks_mod.main()


def export() -> int:
    """Export the manufacturing and documentation outputs into a clean fab/.

    Everything is built into a temporary directory first and moved into place only
    once every export has succeeded, so a failed export cannot destroy the
    committed outputs.
    """
    seed_kicad_config()
    pcb, sch, name = str(paths.PCB), str(paths.SCH), paths.NAME
    with tempfile.TemporaryDirectory() as tmp:
        staged = Path(tmp)
        into = str(staged) + "/"
        jobs = [
            ("gerbers", ("pcb", "export", "gerbers", "--layers", FAB_LAYERS, "-o", into, pcb)),
            ("drill", ("pcb", "export", "drill", "-o", into, pcb)),
            # --exclude-dnp: R1/R2/R3/TP1 must not reach an assembler
            (
                "pos",
                (
                    "pcb",
                    "export",
                    "pos",
                    "--format",
                    "csv",
                    "--units",
                    "mm",
                    "--exclude-dnp",
                    "-o",
                    f"{into}{name}-pos.csv",
                    pcb,
                ),
            ),
            ("bom", ("sch", "export", "bom", "-o", f"{into}{name}-bom.csv", sch)),
            ("schematic pdf", ("sch", "export", "pdf", "-o", f"{into}{name}-schematic.pdf", sch)),
            # 1:1 check sheet - print at 100% and lay a real SCD30 on it
            (
                "1:1 check sheet",
                (
                    "pcb",
                    "export",
                    "pdf",
                    "--mode-single",
                    "--layers",
                    CHECK_LAYERS,
                    "--scale",
                    "1",
                    "--drill-shape-opt",
                    "2",
                    "-o",
                    f"{into}footprint-check-1to1.pdf",
                    pcb,
                ),
            ),
        ]
        failed = []
        for label, argv in jobs:
            proc = kicad_cli(*argv)
            if proc.returncode:
                failed.append(label)
                print(f"  !! {label} failed (exit {proc.returncode}): {proc.stderr.strip()[:200]}")
        if failed:
            print(f"  fab/ left untouched;{''.join(' ' + f for f in failed)} failed")
            return 1
        # Only now is replacing fab/ safe. It should hold exactly what this build
        # produced and nothing else - it once accumulated stale renders of a
        # previous outline.
        if paths.FAB.exists():
            shutil.rmtree(paths.FAB)
        paths.FAB.mkdir(parents=True)
        for produced in sorted(staged.iterdir()):
            shutil.move(str(produced), paths.FAB / produced.name)
    print(f"  wrote {len(list(paths.FAB.iterdir()))} file(s) to {paths.FAB}")
    return 0


def checkfab() -> int:
    """Check the exported Gerbers and drill file actually contain this board.

    A separate stage from `check` because it reads fab/, which does not exist
    until export has run. Everything under `check` inspects the design; this
    inspects what was written from it.
    """
    return checkfab_mod.main()


def package() -> int:
    """Normalise timestamps, build the archive, and guard against staleness."""
    return package_mod.main()


def build() -> int:
    """Run every stage in order. A failing check never skips the fab export.

    That ordering is deliberate: a check that aborts the build leaves fab/
    holding a previous board while still looking complete, which is exactly what
    happened before the checks were separated from the export.
    """
    failed = []
    for name, step in STAGES:
        print(f"--- {name} ---")
        if step():
            failed.append(name)
    print("--- summary ---")
    if failed:
        print(f"  FAILED:{''.join(' ' + f for f in failed)}")
        return 1
    print("  all checks passed")
    return 0


STAGES: list[tuple[str, Callable[[], int]]] = [
    ("vendor", vendor),
    ("footprint", footprint),
    ("schematic", schematic),
    ("board", board),
    ("zone fill", fill),
    ("ERC", erc),
    ("DRC", drc),
    ("checks", check),
    ("fab outputs", export),
    ("fab contents", checkfab),
    ("package", package),
]

COMMANDS: dict[str, Callable[[], int]] = {
    "build": build,
    "vendor": vendor,
    "footprint": footprint,
    "schematic": schematic,
    "board": board,
    "fill": fill,
    "erc": erc,
    "drc": drc,
    "check": check,
    "export": export,
    "checkfab": checkfab,
    "package": package,
}


def main(*, argv: list[str] | None = None) -> int:
    """Dispatch a subcommand; with no argument, run the whole build."""
    parser = argparse.ArgumentParser(
        prog="fug",
        description=(__doc__ or "").split("\n\n")[0],
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="\n".join(f"  {k:<10} {(v.__doc__ or '').splitlines()[0]}" for k, v in COMMANDS.items()),
    )
    parser.add_argument("command", nargs="?", default="build", choices=sorted(COMMANDS))
    args = parser.parse_args(argv)
    return COMMANDS[args.command]()


if __name__ == "__main__":
    sys.exit(main())
