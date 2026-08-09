#!/usr/bin/env python3
"""Turn a directory of freshly exported layers into the package a fab receives.

Three jobs, all of which used to be shell heredocs inside the old build.sh where neither
ruff nor pyright could see them:

  1. Normalise the generation timestamp. kicad-cli stamps wall-clock time into
     every Gerber and the drill file and ignores SOURCE_DATE_EPOCH, so a no-op
     rebuild rewrote 25 committed files with nothing but a new date - real
     changes then hid in the noise. The date these files should carry is the
     board's revision date: it describes the design, not the run. Metadata only;
     no coordinate, aperture or tool definition is touched.
  2. Build the archive. Written with zipfile rather than zip(1) because the
     archive stores each member's mtime, which would reintroduce exactly the
     churn step 1 removes - and because the kicad/kicad container ships neither
     zip nor unzip.
  3. Guard against staleness: every artefact must be newer than the board it
     claims to describe.
"""

from __future__ import annotations

import re
import sys
import zipfile
from typing import TYPE_CHECKING

import paths

if TYPE_CHECKING:
    from pathlib import Path

# Manufacturing layers, drill and job file. Courtyard, Fab, Adhesive, Margin and
# User_* are documentation and only confuse a fab's parser.
MEMBERS = [
    "{n}-F_Cu.gtl",
    "{n}-B_Cu.gbl",
    "{n}-F_Mask.gts",
    "{n}-B_Mask.gbs",
    "{n}-F_Silkscreen.gto",
    "{n}-B_Silkscreen.gbo",
    "{n}-F_Paste.gtp",
    "{n}-B_Paste.gbp",
    "{n}-Edge_Cuts.gm1",
    "{n}.drl",
    "{n}-job.gbrjob",
]

GERBER_SUFFIXES = {
    ".gbr",
    ".gbl",
    ".gtl",
    ".gbs",
    ".gts",
    ".gbo",
    ".gto",
    ".gbp",
    ".gtp",
    ".gba",
    ".gta",
    ".gm1",
    ".drl",
    ".gbrjob",
}

# Every fab output that carries a generation date: nine Gerbers, the drill file,
# the .gbrjob, and both PDFs. See normalise_timestamps for why this is asserted.
EXPECTED_STAMPED_FILES = 13


def normalise_timestamps(*, fab: Path, rev: str) -> tuple[int, int]:
    """Replace every embedded generation date with the board's revision date.

    Returns (files changed, files now carrying the revision stamp).

    The second number is the one worth asserting, and the reason this returns a
    pair. "Files changed" is 0 on any re-run, because the dates are already
    correct - so it cannot distinguish "nothing to do" from "the regexes matched
    nothing at all". If KiCad changes its date format, every regex here silently
    stops matching, this function reports 0, the build passes, and every rebuild
    from then on differs. Counting files that actually carry the stamp afterwards
    catches that; see EXPECTED_STAMPED_FILES.

    Raises:
        ValueError: if a PDF patch would change the file length and break its xref.

    """
    stamp_iso, stamp_txt = f"{rev}T00:00:00+00:00", f"{rev}T00:00:00"
    n = 0
    stamped = 0

    # PDFs are binary and their xref table indexes byte offsets, so the
    # replacement must be exactly as long as what it replaces. KiCad writes
    # D:YYYY:MM:DD:HH:MM:SS, and midnight on the rev date is the same width.
    pdf_stamp = ("D:" + rev.replace("-", ":") + ":00:00:00").encode()
    for p in sorted(fab.glob("*.pdf")):
        original = p.read_bytes()
        patched = re.sub(rb"D:\d{4}:\d{2}:\d{2}:\d{2}:\d{2}:\d{2}", pdf_stamp, original)
        if patched != original:
            if len(patched) != len(original):
                message = f"{p.name}: length changed, the xref table would break"
                raise ValueError(message)
            p.write_bytes(patched)
            n += 1
        if pdf_stamp in patched:
            stamped += 1

    for p in sorted(fab.iterdir()):
        if p.suffix.lower() not in GERBER_SUFFIXES:
            continue
        original = p.read_text(encoding="utf-8", errors="surrogateescape")
        patched = re.sub(r"(CreationDate,)[0-9T:+\-]{19,25}", rf"\g<1>{stamp_iso}", original)
        # .gbrjob is JSON, so its date is quoted rather than comma-delimited
        patched = re.sub(r'("CreationDate":\s*")[0-9T:+\-]{19,25}"', rf'\g<1>{stamp_iso}"', patched)
        patched = re.sub(r"(date )\d{4}-\d{2}-\d{2} [\d:]{8}", rf"\g<1>{rev} 00:00:00", patched)
        patched = re.sub(r"(DRILL file KiCad [\d.]+ date )[0-9T:\-]+", rf"\g<1>{stamp_txt}", patched)
        if patched != original:
            # encoding is explicit on both sides: this is the one place in a
            # byte-reproducible build whose behaviour would otherwise follow $LANG.
            p.write_text(patched, encoding="utf-8", errors="surrogateescape")
            n += 1
        if stamp_iso in patched or stamp_txt in patched or f"{rev} 00:00:00" in patched:
            stamped += 1
    return n, stamped


def build_archive(*, fab: Path, name: str, rev: str) -> Path:
    """Zip the manufacturing set, dating members by the revision, not the clock.

    Raises:
        SystemExit: if an expected layer is missing from fab/.

    """
    members = [m.format(n=name) for m in MEMBERS]
    missing = [m for m in members if not (fab / m).is_file()]
    if missing:
        message = f"cannot package, missing: {', '.join(missing)}"
        raise SystemExit(message)

    year, month, day = (int(x) for x in rev.split("-"))
    out = fab / f"{name}-gerbers.zip"
    out.unlink(missing_ok=True)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for member in members:
            info = zipfile.ZipInfo(member, date_time=(year, month, day, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            z.writestr(info, (fab / member).read_bytes())
    return out


def stale_files(*, fab: Path, board: Path) -> list[Path]:
    """Artefacts not newer than the board - they describe a different design."""
    cutoff = board.stat().st_mtime
    return sorted(p for p in fab.iterdir() if p.is_file() and p.stat().st_mtime < cutoff)


def main() -> int:
    """Normalise, package and validate fab/. Returns 1 if anything is stale."""
    fab, name, rev = paths.FAB, paths.NAME, paths.REV_DATE
    changed, stamped = normalise_timestamps(fab=fab, rev=rev)
    print(f"  timestamps: {changed} file(s) rewritten, {stamped} now carry rev date {rev}")
    if stamped != EXPECTED_STAMPED_FILES:
        print(f"  !! expected {EXPECTED_STAMPED_FILES} stamped file(s), found {stamped}")
        print("     A date format kicad-cli no longer writes means the regexes in")
        print("     normalise_timestamps match nothing, and every rebuild will differ.")
        return 1

    archive = build_archive(fab=fab, name=name, rev=rev)
    with zipfile.ZipFile(archive) as z:
        count = len(z.namelist())
    print(f"  fab/: {len(list(fab.iterdir()))} files")
    print(f"  package: {archive.name} ({count} files)")

    stale = stale_files(fab=fab, board=paths.PCB)
    if stale:
        print(f"  !! {len(stale)} STALE fab file(s) - they describe a different board")
        for p in stale:
            print(f"       {p.name}")
        return 1
    print("  all fab outputs newer than the board")
    return 0


if __name__ == "__main__":
    sys.exit(main())
