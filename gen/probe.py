#!/usr/bin/env python3
"""Solve KiCad's 3D-model placement convention by reading the exported matrix.

The loop that failed before was render-and-eyeball: ~30 s per attempt, and the
numbers were contaminated by kicad-cli auto-zooming to fit whatever it was
rendering, so a model that moved also changed the pixel scale.

This reads the transform instead of inferring it. KiCad's STEP export writes the
component as an assembly reference: the model's own vertices stay in local
coordinates and the placement lives in a single AXIS2_PLACEMENT_3D. Parsing that
gives the exact rotation and translation, in millimetres, per probe.

The map is affine, so translation is linear in the offset field:
    t(offset) = t0 + mcols . offset
Four probes (baseline + one unit step per axis) determine t0 and mcols outright, and
then the offset that lands the model anywhere we want is one linear solve.

Model-local geometry, established from the STEP's own circle entities:
    7 through-holes, r=0.5, pitch 2.54, along X at Z=-13.30, X=-14.65..0.59
    body X -16.05..19.02, Y 0..7.00 (Y is up), Z -14.70..8.30
Pin 1 is local (-14.65, 0, -13.30): the body runs 1.40/33.60 in X and
1.40/21.60 in Z from it, matching datasheet Table 6 dims exactly.
"""

from __future__ import annotations

import re
import subprocess
import sys
import tempfile
from pathlib import Path

import paths
from sexp import Symbol, find, parse

PRJ = str(paths.PRJ)
SRC = str(paths.PCB)
SCRATCH = Path(tempfile.gettempdir())
PCB = str(SCRATCH / "probe-board.kicad_pcb")  # scratch copy; the real board is never written
OUT = str(SCRATCH / "probe-u1.step")
# Absolute by necessity: the scratch copy lives in /tmp, so a ${KIPRJMOD}
# reference would resolve against /tmp rather than the project.
MODEL = str(paths.SCD30_STEP)

# Distinguishing the identity placement (the board body) from U1's: anything this
# small is float noise around zero, not a real translation.
IDENTITY_EPS = 1e-9
# The probe answers "is the model still on its footprint", not "where exactly".
# 5 um is far tighter than any placement error that would matter and far looser
# than STEP export rounding.
PLACEMENT_TOL_MM = 0.005
# Z needs its own, looser tolerance. The STEP export measures Z from the board's
# bottom face, so a top-side model sits at (board thickness + its own offset) -
# but the measured difference is 1.595 mm against a nominal 1.600 mm board. That
# 5 um is KiCad's, and not worth chasing for a model no manufacturing output
# depends on; it is still three orders of magnitude below a socket-height error.
Z_TOL_MM = 0.01
# The socket this design assumes: a 2.54 mm female header insulator, on which the
# module PCB rides 8.5 mm above the carrier. gen_fp.py writes that into the
# footprint's model offset as socket_h.
#
# Asserting it here is what keeps the Z check honest. Deriving the expectation
# from the offset - "pin 1 should land at board thickness + offset z" - compares
# the offset with itself and passes for any socket height at all. A check whose
# expectation comes from the thing under test is not a check, so this number is
# maintained by hand, and that is the point.
EXPECTED_SOCKET_HEIGHT_MM = 8.5
# (xyz x y z) - the head symbol plus three coordinates.
XYZ_NODE_LEN = 4

PIN1 = (-14.65, 0.0, -13.30)  # local coords of pad 1 / module PCB underside
BODY = ((-16.05, 19.02), (0.0, 7.00), (-14.70, 8.30))


def block(*, txt: str, start: int) -> tuple[int, int]:
    """Span of the balanced s-expression beginning at `start`.

    Text surgery rather than parse-and-dump, deliberately: patch() rewrites one
    node of a board pcbnew wrote and hands the result to kicad-cli, and
    round-tripping it through this project's serializer would reformat everything
    else on the way through.

    This scanner has no notion of a quoted string, so an unbalanced paren inside
    one would mis-slice the footprint - but here that fails loudly. A mis-sliced
    block produces a board kicad-cli cannot load, the STEP export fails, and
    placement() raises. The same flaw in a check that only measures coordinates
    is what made it worth removing from checksilk and checklabels.
    """
    d, i = 0, start
    while True:
        if txt[i] == "(":
            d += 1
        elif txt[i] == ")":
            d -= 1
            if d == 0:
                return start, i + 1
        i += 1


def patch(*, off: tuple[float, float, float], rotation: tuple[float, float, float]) -> None:
    """Write a scratch board with U1's 3D model set to `off`/`rotation`."""
    txt = Path(SRC).read_text(encoding="utf-8")
    a = txt.index('(footprint "fug:SCD30_Module_1x07_P2.54mm"')
    a, b = block(txt=txt, start=a)
    fp = re.sub(r"\n\t\t\(model .*?\n\t\t\)", "", txt[a:b], flags=re.DOTALL)
    model = (
        f'\n\t\t(model "{MODEL}"'
        f"\n\t\t\t(offset\n\t\t\t\t(xyz {off[0]} {off[1]} {off[2]})\n\t\t\t)"
        f"\n\t\t\t(scale\n\t\t\t\t(xyz 1 1 1)\n\t\t\t)"
        f"\n\t\t\t(rotate\n\t\t\t\t(xyz {rotation[0]} {rotation[1]} {rotation[2]})\n\t\t\t)"
        f"\n\t\t)"
    )
    Path(PCB).write_text(txt[:a] + fp[:-1].rstrip() + model + "\n\t)" + txt[b:], encoding="utf-8")


def placement(
    *, off: tuple[float, float, float], rotation: tuple[float, float, float]
) -> tuple[list[float], list[list[float]]]:
    """Export and return (origin, 3x3 rows) of U1's placement, in STEP mm.

    Raises:
        SystemExit: if kicad-cli fails to export the STEP.

    """
    patch(off=off, rotation=rotation)
    r = subprocess.run(
        ["kicad-cli", "pcb", "export", "step", "--component-filter", "U1", "-f", "-o", OUT, PCB],
        capture_output=True,
        text=True,
        check=False,
    )
    if "created" not in r.stdout:
        message = f"step export failed: {r.stdout.strip()} {r.stderr.strip()}"
        raise SystemExit(message)
    txt = Path(OUT).read_text(encoding="utf-8", errors="replace")
    val = {}
    for m in re.finditer(
        r"#(\d+) = (?:CARTESIAN_POINT|DIRECTION)"
        r"\s*\(\s*''\s*,\s*\(([^)]*)\)\s*\)",
        txt,
    ):
        val[int(m.group(1))] = [float(x) for x in m.group(2).split(",")]
    # the two ITEM_DEFINED_TRANSFORMATIONs are the board body (identity) and U1
    candidates = []
    for m in re.finditer(r"ITEM_DEFINED_TRANSFORMATION\('','',#(\d+),#(\d+)\);", txt):
        tgt = int(m.group(2))
        ap = re.search(rf"#{tgt} = AXIS2_PLACEMENT_3D\('',#(\d+),#(\d+),#(\d+)\)", txt)
        if ap:
            candidates.append(tuple(val[int(ap.group(i))] for i in (1, 2, 3)))
    pick = [c for c in candidates if any(abs(v) > IDENTITY_EPS for v in c[0])] or candidates
    origin, z, x = pick[0]
    z_axis, x_axis = z, x
    y_axis = [
        z_axis[1] * x_axis[2] - z_axis[2] * x_axis[1],  # Y = Z x X
        z_axis[2] * x_axis[0] - z_axis[0] * x_axis[2],
        z_axis[0] * x_axis[1] - z_axis[1] * x_axis[0],
    ]
    # columns are the images of local X, Y, Z
    rmat = [[x_axis[i], y_axis[i], z_axis[i]] for i in range(3)]
    return origin, rmat


def apply(*, origin: list[float], rotation: list[list[float]], p: tuple[float, float, float]) -> list[float]:
    """Map a model-local point through the exported placement."""
    return [origin[i] + sum(rotation[i][j] * p[j] for j in range(3)) for i in range(3)]


def board(*, v: list[float]) -> tuple[float, float, float]:
    """STEP mm -> board mm (KiCad exports board (x,y) as STEP (x,-y))."""
    return (v[0], -v[1], v[2])


def report(
    *, off: tuple[float, float, float], rotation: tuple[float, float, float], label: str
) -> tuple[list[float], list[list[float]]]:
    """Print where a candidate transform puts pin 1 and the module body."""
    origin, rmat = placement(off=off, rotation=rotation)
    start = board(v=apply(origin=origin, rotation=rmat, p=PIN1))
    corners = [
        board(v=apply(origin=origin, rotation=rmat, p=(BODY[0][a], BODY[1][b], BODY[2][c])))
        for a in (0, 1)
        for b in (0, 1)
        for c in (0, 1)
    ]
    ext = [(min(c[i] for c in corners), max(c[i] for c in corners)) for i in range(3)]
    print(
        f"  {label:26s} pin1 ({start[0]:7.2f},{start[1]:7.2f},{start[2]:6.2f})   "
        f"body x {ext[0][0]:7.2f}..{ext[0][1]:7.2f}  "
        f"y {ext[1][0]:7.2f}..{ext[1][1]:7.2f}  z {ext[2][0]:5.2f}..{ext[2][1]:5.2f}"
    )
    return origin, rmat


# The transform derive() originally solved. Kept as the starting point for
# derive() only - verify() reads the real one out of the generated footprint,
# because checking a constant against itself is not a check. See footprint_model().
SOLVED = ((14.65, -13.3, 8.5), (-90, 0, 0))

FOOTPRINT = paths.PRETTY / "SCD30_Module_1x07_P2.54mm.kicad_mod"

Transform = tuple[tuple[float, float, float], tuple[float, float, float]]


def footprint_model() -> Transform:
    """Read U1's 3D model (offset, rotation) out of the footprint gen_fp.py wrote.

    The transform has to come from gen_fp.py's output, because that is the thing
    under test. Feeding patch() a constant instead only confirms the constant: a
    socket_h of 12.0, or the +90 rotation that buries the module under the board,
    would both still report OK.

    Raises:
        SystemExit: if the footprint carries no usable 3D model node.

    """
    node = parse(text=FOOTPRINT.read_text(encoding="utf-8"))[0]
    if not isinstance(node, list):
        message = f"{FOOTPRINT}: not a footprint s-expression"
        raise SystemExit(message)
    model = find(node=node, key=Symbol("model"))
    if model is None:
        message = f"{FOOTPRINT}: no (model ...) node - the 3D placement is unverifiable"
        raise SystemExit(message)
    values = []
    for key in ("offset", "rotate"):
        parent = find(node=model, key=Symbol(key))
        xyz = find(node=parent, key=Symbol("xyz")) if parent else None
        if xyz is None or len(xyz) < XYZ_NODE_LEN:
            message = f"{FOOTPRINT}: model has no ({key} (xyz ...))"
            raise SystemExit(message)
        values.append((float(xyz[1]), float(xyz[2]), float(xyz[3])))
    return values[0], values[1]


def board_thickness() -> float:
    """Return the board thickness, which the STEP export adds to a top-side model.

    Scoped to the (general ...) block: an unscoped search for `(thickness ...)`
    also matches every silkscreen stroke width on the board.

    Raises:
        SystemExit: if the board carries no thickness.

    """
    txt = Path(SRC).read_text(encoding="utf-8")
    match = re.search(r"\(general\b.*?\(thickness ([\d.]+)\)", txt, re.DOTALL)
    if match is None:
        message = "board has no (general (thickness ...)) - cannot place the 3D model in Z"
        raise SystemExit(message)
    return float(match.group(1))


def u1_origin() -> tuple[float, float]:
    """Return where the board actually places U1 - do not hardcode it.

    This check exists to catch a broken model transform, not to pin the sensor to
    one spot. It asserted (128, 90) until centring the module moved U1 to 129.1,
    at which point a correct board reported MISMATCH.

    Raises:
        SystemExit: if U1 carries no placement in the board.

    """
    txt = Path(SRC).read_text(encoding="utf-8")
    a = txt.index('(footprint "fug:SCD30_Module_1x07_P2.54mm"')
    m = re.search(r"\(at ([-\d.]+) ([-\d.]+)", txt[a : a + 400])
    if m is None:
        message = "U1 has no (at ...) placement in the board"
        raise SystemExit(message)
    return float(m.group(1)), float(m.group(2))


def verify() -> bool:
    """Check gen_fp.py's own transform still lands pin 1 on the footprint origin."""
    offset, rotation = footprint_model()
    print(f"verifying the transform gen_fp.py wrote: offset {offset}, rotate {rotation}")
    if abs(offset[2] - EXPECTED_SOCKET_HEIGHT_MM) > Z_TOL_MM:
        print(
            f"  socket height: the footprint's model offset says {offset[2]} mm, "
            f"but this design is built around a {EXPECTED_SOCKET_HEIGHT_MM} mm socket. "
            f"Change EXPECTED_SOCKET_HEIGHT_MM in gen/probe.py if that is intended."
        )
        return False
    origin, rmat = report(off=offset, rotation=rotation, label="from footprint")
    start = board(v=apply(origin=origin, rotation=rmat, p=PIN1))
    ox, oy = u1_origin()
    # Z was previously unchecked, so the entire socket-height question - the one
    # thing an offset error is most likely to get wrong - was outside the test.
    # Pin 1 is the module PCB's underside, which rides on the socket, so it should
    # land exactly socket_h above the board: the offset's own Z component.
    want = (ox, oy, board_thickness() + offset[2])
    delta = [abs(start[axis] - want[axis]) for axis in range(3)]
    ok = delta[0] < PLACEMENT_TOL_MM and delta[1] < PLACEMENT_TOL_MM and delta[2] < Z_TOL_MM
    print(
        f"  pin 1 vs footprint origin ({want[0]:.2f}, {want[1]:.2f}, {want[2]:.2f}): "
        f"{'OK' if ok else 'MISMATCH'}  "
        f"dx {delta[0]:.4f}  dy {delta[1]:.4f}  dz {delta[2]:.4f} mm"
    )
    return ok


def derive() -> None:
    """Re-derive the convention from scratch: t(offset) = t0 + mcols.offset."""
    print("baseline + one unit step per axis:")
    o0, rot0 = report(off=(0.0, 0.0, 0.0), rotation=SOLVED[1], label="offset (0,0,0)")
    mcols = []
    for ax, name in enumerate("xyz"):
        off = [0.0, 0.0, 0.0]
        off[ax] = 10.0
        o1, _ = report(off=(off[0], off[1], off[2]), rotation=SOLVED[1], label=f"offset {name}=+10")
        mcols.append([(o1[i] - o0[i]) / 10.0 for i in range(3)])
    print("\n  columns of mcols (image of a unit offset step), STEP frame:")
    for ax, name in enumerate("xyz"):
        print(f"    offset {name} -> ({mcols[ax][0]:+.3f}, {mcols[ax][1]:+.3f}, {mcols[ax][2]:+.3f})")
    print("\n  rotation rmat (columns = images of model X, Y, Z):")
    for row in rot0:
        print("    " + "  ".join(f"{v:+.3f}" for v in row))
    print("\n  the other X rotation, which puts the module under the board:")
    report(off=(0, 0, 0), rotation=(90, 0, 0), label="rotation (+90,0,0)")


def main(*, rederive: bool = False) -> int:
    """Verify the shipped transform, or skip cleanly if the model is absent.

    `rederive` is a parameter rather than a sys.argv test because checks.py calls
    main() with no arguments: reading argv meant that running `./gen/checks.py
    --derive` turned this check into a no-op that printed numbers and reported a
    pass without verifying anything.
    """
    # The model is fetched, not committed (vendor/README.md). Without it there is
    # nothing to place and nothing to check - report that plainly and exit clean,
    # rather than failing a build whose manufacturing outputs are unaffected.
    if not paths.SCD30_STEP.is_file():
        print("  SKIPPED: vendor/SCD30_Sensirion.step not present (run ./vendor/fetch.sh)")
        return 0
    if rederive:
        derive()
        return 0
    return 0 if verify() else 1


if __name__ == "__main__":
    raise SystemExit(main(rederive="--derive" in sys.argv))
