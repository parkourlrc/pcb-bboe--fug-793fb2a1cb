#!/usr/bin/env python3
"""Generate fug.kicad_pcb - overhang carrier for D1 Mini + SCD30.

Regions:  SCD30 y83..103 | neck x109..117, SPINE_LEN long | D1 27 mm tall
Layers:   F.Cu = VDD(110.2) SCL(113.0) GND(115.8)     B.Cu = SDA(111.6) RDY(114.4)
The fan uses 2 channel rows, not 4: SCL+RDY share y=100, VDD+SDA share y=101.5.
GND is a B.Cu pour in each end region, joined by ONE F.Cu trace across the spine
(never a pour across the spine - that is the thermal isolation).
"""

from __future__ import annotations

import itertools
import math
import operator
from pathlib import Path

import ids
import paths
from sexp import Symbol, dump, find, parse

NETS = {"": 0, "+3V3": 1, "GND": 2, "/SCL": 3, "/SDA": 4, "/RDY": 5, "/RST": 6, "/GPIO16": 7}

FP_DIRS = {
    paths.NAME: str(paths.PRETTY),
    "RF_Module": paths.footprint_dir(name="RF_Module"),
    "Capacitor_SMD": paths.footprint_dir(name="Capacitor_SMD"),
    "Resistor_SMD": paths.footprint_dir(name="Resistor_SMD"),
    "MountingHole": paths.footprint_dir(name="MountingHole"),
    "Connector_PinHeader_2.54mm": paths.footprint_dir(name="Connector_PinHeader_2.54mm"),
}


u = ids.Ids(scope="board")


def load_fp(*, lib_id: str) -> list:
    """Parse a footprint out of its .pretty library.

    Raises:
        TypeError: if the file does not hold a footprint s-expression.

    """
    lib, name = lib_id.split(":", 1)
    node = parse(text=Path(f"{FP_DIRS[lib]}/{name}.kicad_mod").read_text(encoding="utf-8"))[0]
    if not isinstance(node, list):
        message = f"{lib_id}: not a footprint s-expression"
        raise TypeError(message)
    return node


PADXY = {}  # ref -> {padnum: (bx, by)}
items = []


RIGHT_ANGLES = {0, 90, 180, 270}

# Library bookkeeping that belongs to the .kicad_mod, not to a placement of it.
_LIB_ONLY = {Symbol("version"), Symbol("generator"), Symbol("generator_version"), Symbol("layer")}

# Graphics that carry a uuid in a board file. Stock KiCad libraries ship many of
# them without one, and pcbnew then mints a random uuid per rebuild.
_NEEDS_UUID = {
    Symbol("property"),
    Symbol("fp_text"),
    Symbol("fp_line"),
    Symbol("fp_rect"),
    Symbol("fp_circle"),
    Symbol("fp_poly"),
    Symbol("fp_arc"),
    Symbol("pad"),
}


def _copy_body(*, node: list, courtyard: object, strip_silk: bool) -> list:
    """Copy a library footprint's contents, dropping what this placement replaces."""
    fp = [Symbol("footprint"), node[1]]
    for c in node[2:]:  # node[1] is the bare name string, replaced by the caller
        if isinstance(c, list):
            if c[0] in _LIB_ONLY:
                continue
            layer_node = find(node=c, key=Symbol("layer"))
            if layer_node is not None and courtyard is not None and layer_node[1] == "F.CrtYd":
                continue
            # a module that overhangs the board edge must not draw its body on silk
            if layer_node is not None and strip_silk and layer_node[1] == "F.SilkS" and c[0] != Symbol("property"):
                continue
        fp.append(c)
    return fp


def _mark_dnp(*, fp: list) -> None:
    """Set the real (attr ... dnp) flag.

    Not just " DNP" glued onto the value string: without the attribute
    `kicad-cli export pos` lists the part and an assembler fits it. For R1/R2 that
    is not cosmetic - they are DNP because the unloaded bus idles at exactly 3.0 V
    through the SCD30's internal 45k, which is the sensor's VIH maximum. Fitted to
    3.3 V it goes over.
    """
    attr = find(node=fp, key=Symbol("attr"))
    if attr is None:
        fp.append([Symbol("attr"), Symbol("dnp")])
    elif Symbol("dnp") not in attr:
        attr.append(Symbol("dnp"))


def _add_mandatory_properties(*, fp: list, ref: str, rotation: float) -> None:
    """Emit the two properties pcbnew would otherwise backfill on save.

    It mints a random uuid for each as it does. Empty values and (at 0 0 <rotation>) is
    exactly what it would have written.
    """
    have = {c[1] for c in fp if isinstance(c, list) and c[0] == Symbol("property") and len(c) > 1}
    fp.extend(
        [
            Symbol("property"),
            pname,
            "",
            [Symbol("at"), Symbol("0"), Symbol("0"), Symbol(str(rotation))],
            [Symbol("layer"), "F.Fab"],
            [Symbol("hide"), Symbol("yes")],
            [Symbol("uuid"), u(key=f"{ref}/prop/{pname}")],
            [Symbol("effects"), [Symbol("font"), [Symbol("size"), Symbol("1.27"), Symbol("1.27")]]],
        ]
        for pname in ("Datasheet", "Description")
        if pname not in have
    )


def _seed_uuids(*, fp: list, ref: str) -> None:
    """Give every graphic a deterministic uuid before pcbnew sees the file.

    Stock KiCad libraries ship 108 of them without one, which alone made every
    rebuild differ. Keyed by refdes and position in the tree, so one footprint's
    contents do not renumber another's.
    """
    for i, c in enumerate(fp):
        if isinstance(c, list) and c[0] in _NEEDS_UUID and find(node=c, key=Symbol("uuid")) is None:
            c.append([Symbol("uuid"), u(key=f"{ref}/{c[0]}/{i}")])


def _apply_placement(
    *,
    fp: list,
    ref: str,
    value: str,
    at: tuple[float, float],
    rotation: float,
    nets: dict[str, str] | None,
    ref_at: tuple[float, float] | None,
    ref_hide: bool,
) -> dict[str, tuple[float, float]]:
    """Stamp refdes and value, then map every pad into board coordinates."""
    origin_x, origin_y = at
    cos_rotation, sin_rotation = round(math.cos(math.radians(rotation))), round(math.sin(math.radians(rotation)))
    coords: dict[str, tuple[float, float]] = {}
    for c in fp:
        if not isinstance(c, list):
            continue
        if c[0] == Symbol("property") and c[1] in {"Reference", "Value"}:
            c[2] = ref if c[1] == "Reference" else value
            effects = find(node=c, key=Symbol("effects"))
            if c[1] == "Reference" and ref_hide and effects is not None:
                effects.append([Symbol("hide"), Symbol("yes")])
            if c[1] == "Reference" and ref_at is not None:
                a = find(node=c, key=Symbol("at"))
                if a is not None:
                    a[1], a[2] = Symbol(str(ref_at[0])), Symbol(str(ref_at[1]))
        if c[0] == Symbol("pad"):
            pad_number = c[1]
            a = find(node=c, key=Symbol("at"))
            if a is None:
                continue
            local_x, local_y = float(a[1]), float(a[2])
            coords[pad_number] = (
                origin_x + local_x * cos_rotation + local_y * sin_rotation,
                origin_y - local_x * sin_rotation + local_y * cos_rotation,
            )
            if nets and pad_number in nets:
                nm = nets[pad_number]
                c.append([Symbol("net"), Symbol(str(NETS[nm])), nm])
    return coords


def place_fp(
    *,
    lib_id: str,
    ref: str,
    value: str,
    at: tuple[float, float],
    rotation: float = 0,
    nets: dict[str, str] | None = None,
    courtyard: object = None,
    ref_at: tuple[float, float] | None = None,
    ref_hide: bool = False,
    strip_silk: bool = False,
    dnp: bool = False,
    sch: bool = True,
) -> dict[str, tuple[float, float]]:
    """Place one footprint and return its pad coordinates on the board.

    courtyard: None keep as-is | 'strip' drop it | (x0,y0,x1,y1) replace with a rect.
    A socketed module sits ~8.5 mm above the board on its header, so its
    board-surface keep-out is the header footprint, not the module body.

    Raises:
        ValueError: for a placement angle the integer rotation cannot express.

    """
    if rotation not in RIGHT_ANGLES:
        # cos_rotation/sin_rotation are rounded to integers, so only right angles are exact.
        message = f"unsupported placement angle {rotation}; use 0, 90, 180 or 270"
        raise ValueError(message)

    fp = _copy_body(node=load_fp(lib_id=lib_id), courtyard=courtyard, strip_silk=strip_silk)
    fp[1] = lib_id
    if isinstance(courtyard, tuple):
        x0, y0, x1, y1 = courtyard
        fp.append([
            Symbol("fp_rect"),
            [Symbol("start"), Symbol(str(x0)), Symbol(str(y0))],
            [Symbol("end"), Symbol(str(x1)), Symbol(str(y1))],
            [Symbol("stroke"), [Symbol("width"), Symbol("0.05")], [Symbol("type"), Symbol("solid")]],
            [Symbol("fill"), Symbol("no")],
            [Symbol("layer"), "F.CrtYd"],
            [Symbol("uuid"), u()],
        ])
    if dnp:
        _mark_dnp(fp=fp)
    _add_mandatory_properties(fp=fp, ref=ref, rotation=rotation)
    _seed_uuids(fp=fp, ref=ref)

    origin_x, origin_y = at
    fp.insert(2, [Symbol("layer"), "F.Cu"])
    fp.insert(3, [Symbol("uuid"), u(key=f"footprint/{ref}")])
    fp.insert(
        4,
        [
            Symbol("at"),
            Symbol(f"{origin_x:.4f}"),
            Symbol(f"{origin_y:.4f}"),
            *([Symbol(str(rotation))] if rotation else []),
        ],
    )
    # Link the footprint to its schematic symbol. Derived rather than handed over:
    # ids.sym_uuid keys on the refdes, so both generators agree without anything
    # passing between them. Parts with no symbol (the mounting holes) pass
    # sch=False; a wrong answer here surfaces as a DRC schematic-parity error.
    if sch:
        fp.insert(5, [Symbol("path"), f"/{ids.SHEET_UUID}/{ids.sym_uuid(ref=ref)}"])

    coords = _apply_placement(
        fp=fp, ref=ref, value=value, at=at, rotation=rotation, nets=nets, ref_at=ref_at, ref_hide=ref_hide
    )
    PADXY[ref] = coords
    items.append(fp)
    return coords


def track(*, points: list[tuple[float, float]], net: str, layer: str = "F.Cu", width: float = 0.4) -> None:
    """Lay a polyline of copper segments."""
    for (x1, y1), (x2, y2) in itertools.pairwise(points):
        if (x1, y1) == (x2, y2):
            continue
        items.append([
            Symbol("segment"),
            [Symbol("start"), Symbol(f"{x1:.4f}"), Symbol(f"{y1:.4f}")],
            [Symbol("end"), Symbol(f"{x2:.4f}"), Symbol(f"{y2:.4f}")],
            [Symbol("width"), Symbol(str(width))],
            [Symbol("layer"), layer],
            [Symbol("net"), Symbol(str(NETS[net]))],
            [Symbol("uuid"), u()],
        ])


def via(*, at: tuple[float, float], net: str, size: float = 0.8, drill: float = 0.4) -> None:
    """Place a through via."""
    items.append([
        Symbol("via"),
        [Symbol("at"), Symbol(f"{at[0]:.4f}"), Symbol(f"{at[1]:.4f}")],
        [Symbol("size"), Symbol(str(size))],
        [Symbol("drill"), Symbol(str(drill))],
        [Symbol("layers"), "F.Cu", "B.Cu"],
        [Symbol("net"), Symbol(str(NETS[net]))],
        [Symbol("uuid"), u()],
    ])


def edge(
    *, points: list[tuple[float, float]], closed: bool = True, layer: str = "Edge.Cuts", width: float = 0.1
) -> None:
    """Draw the board outline as a polyline."""
    seq = [*points, points[0]] if closed else list(points)
    for (x1, y1), (x2, y2) in itertools.pairwise(seq):
        items.append([
            Symbol("gr_line"),
            [Symbol("start"), Symbol(f"{x1:.4f}"), Symbol(f"{y1:.4f}")],
            [Symbol("end"), Symbol(f"{x2:.4f}"), Symbol(f"{y2:.4f}")],
            [Symbol("stroke"), [Symbol("width"), Symbol(str(width))], [Symbol("type"), Symbol("default")]],
            [Symbol("layer"), layer],
            [Symbol("uuid"), u()],
        ])


def gtext(
    *,
    txt: str,
    at: tuple[float, float],
    layer: str = "F.SilkS",
    size: float = 1.0,
    thick: float = 0.15,
    just: tuple[str, ...] | None = None,
    mirror: bool = False,
    rotation: float = 0,
) -> None:
    """Place board-level graphic text.

    Raises:
        AssertionError: if the node loses the effects child it was built with.

    """
    n = [
        Symbol("gr_text"),
        txt,
        [Symbol("at"), Symbol(f"{at[0]:.4f}"), Symbol(f"{at[1]:.4f}"), Symbol(str(rotation))],
        [Symbol("layer"), layer],
        [Symbol("uuid"), u()],
        [
            Symbol("effects"),
            [
                Symbol("font"),
                [Symbol("size"), Symbol(str(size)), Symbol(str(size))],
                [Symbol("thickness"), Symbol(str(thick))],
            ],
        ],
    ]
    j = list(just or [])
    if mirror:
        j.append("mirror")
    if j:
        effects = find(node=n, key=Symbol("effects"))
        if effects is None:  # unreachable: n was built with one three lines above
            message = "gr_text lost its effects node"
            raise AssertionError(message)
        effects.append([Symbol("justify"), *(Symbol(x) for x in j)])
    items.append(n)


def zone(*, polygon: list[tuple[float, float]], net: str, layer: str = "B.Cu") -> None:
    """Add a filled copper zone."""
    points = [[Symbol("xy"), Symbol(f"{x:.4f}"), Symbol(f"{y:.4f}")] for x, y in polygon]
    items.append([
        Symbol("zone"),
        [Symbol("net"), Symbol(str(NETS[net]))],
        [Symbol("net_name"), net],
        [Symbol("layers"), layer],
        [Symbol("uuid"), u()],
        [Symbol("name"), f"{net}_{layer}"],
        [Symbol("hatch"), Symbol("edge"), Symbol("0.5")],
        [Symbol("connect_pads"), [Symbol("clearance"), Symbol("0.3")]],
        [Symbol("min_thickness"), Symbol("0.25")],
        [Symbol("filled_areas_thickness"), Symbol("no")],
        [
            Symbol("fill"),
            Symbol("yes"),
            [Symbol("thermal_gap"), Symbol("0.5")],
            [Symbol("thermal_bridge_width"), Symbol("0.5")],
        ],
        [Symbol("polygon"), [Symbol("pts"), *points]],
    ])


# ----------------------------------------------------------------- neck ----
# The neck is the one thermal dial on this board. Conduction across it is ~90%
# copper (2.4 mm of it at 400 W/m.K against 8 mm of FR4 at ~0.3), so it scales as
# copper-width / length, not length alone. Narrowing VDD and GND through the neck
# from 0.6 to 0.4 mm drops the copper to 2.0 mm, which pays for 4 mm of shortening:
# 10 mm of neck at 2.0 mm conducts the same as 12 mm at 2.4 mm would have.
# Raise SPINE_LEN to trade board length back for T/RH accuracy. CO2 is barely
# affected either way - see D2a. Every coordinate below derives from it.
def generate() -> Path:
    """Write the board; return the path written."""
    global u
    items.clear()
    PADXY.clear()
    u = ids.Ids(scope="board")

    SPINE_LEN = 10.0

    # ---- board width is set by CENTRING the sensor, not by the parts on it ----
    # The SCD30 is 35 mm across on a board that only has to hold a 25.6 mm D1 Mini, and
    # its pin 1 sits 16.1 mm from the body centre. Centring the module therefore forces
    # pad 1 to (BOARD_W/2 - 16.1) mm from the right edge: at 34 mm that is 0.9 mm, i.e.
    # 0.05 mm of copper to the edge - not manufacturable. 36 mm gives 1.9 mm (1.05 mm
    # of copper) and keeps the silk pin-1 bracket, which reaches 1.6 mm past pad 1, on
    # the board. Everything stays symmetric about BOARD_CX.
    BOARD_CX = 113.0
    BOARD_W = 36.0
    BX0, BX1 = BOARD_CX - BOARD_W / 2, BOARD_CX + BOARD_W / 2
    Y_SENSOR_BOT = 103.0  # bottom edge of the sensor region
    Y_D1 = Y_SENSOR_BOT + SPINE_LEN  # top edge of the D1 region

    # ============================================================== placement ====
    FP = {
        "scd30": "fug:SCD30_Module_1x07_P2.54mm",
        "d1": "RF_Module:WEMOS_D1_mini_light",
        "c0805": "Capacitor_SMD:C_0805_2012Metric",
        "c1210": "Capacitor_SMD:C_1210_3225Metric",
        "r0805": "Resistor_SMD:R_0805_2012Metric",
        "mh": "MountingHole:MountingHole_2.7mm_M2.5",
        "hdr4": "Connector_PinHeader_2.54mm:PinHeader_1x04_P2.54mm_Vertical",
    }

    # U1 at rotation 180 so the body (+Y in the footprint) points away from the D1 Mini,
    # positioned so the 35 mm module centres on the board: body x 94.4..129.4 against a
    # 96..130 board. Pin 1 therefore lands at the right-hand end and the header reads
    # SEL..VDD; everything else in this region sits to its left, under the module.
    U1X = BOARD_CX + 16.1  # centres the 35 mm body on BOARD_CX
    u1 = place_fp(
        lib_id=FP["scd30"],
        ref="U1",
        value="SCD30",
        at=(U1X, 90.0),
        rotation=180,
        nets={
            "1": "+3V3",
            "2": "GND",
            "3": "/SCL",
            "4": "/SDA",
            # in line with the header, left of pad 7. Out at (28, 2) it sat in
            # open copper 12.9 mm from its own pads and 11.1 mm from C1's - the
            # Cmts.User body outline that made it look owned is not printed.
            "5": "/RDY",
            "7": "GND",
        },
        ref_at=(20.0, 0),
    )
    u2 = place_fp(
        lib_id=FP["d1"],
        ref="U2",
        value="WEMOS_D1_mini",
        at=(101.57, Y_D1 + 3.5),
        rotation=0,
        nets={"8": "+3V3", "10": "GND", "13": "/SDA", "14": "/SCL", "4": "/RDY", "1": "/RST", "3": "/GPIO16"},
        courtyard=(-1.6, -1.6, 24.46, 19.38),
        strip_silk=True,
        # stock position puts "U2" at board y 149.5, 3.5 mm below the bottom
        # edge, so it was clipped and the module had no printed refdes at all
        ref_at=(11.43, 5.5),
    )
    SCL_PAD, SDA_PAD, RDY_PAD = U1X - 2 * 2.54, U1X - 3 * 2.54, U1X - 4 * 2.54
    # C1 is bulk, so proximity is not critical - it goes in the open left zone,
    # leaving the crowded right-hand strip to C2 (100nF, which does want to be close).
    c1 = place_fp(
        lib_id=FP["c1210"],
        ref="C1",
        value="100uF",
        at=(103.0, 99.0),
        rotation=180,
        nets={"1": "+3V3", "2": "GND"},
        ref_at=(0, -2.6),
    )
    # C2 decouples the sensor, so it tracks the header rather than the board edge;
    # left behind, its GND pad clips TP1's '3V3' label.
    c2 = place_fp(
        lib_id=FP["c0805"],
        ref="C2",
        value="100nF",
        at=(U1X - 0.5, 96.0),
        rotation=180,
        nets={"1": "+3V3", "2": "GND"},
        ref_at=(0, -2.0),
    )  # below, clear of "3V3"
    c3 = place_fp(
        lib_id=FP["c0805"],
        ref="C3",
        value="10uF",
        at=(108.0, Y_D1 + 25.0),
        rotation=180,
        nets={"1": "+3V3", "2": "GND"},
        ref_at=(0, 1.7),
    )
    c4 = place_fp(
        lib_id=FP["c0805"],
        ref="C4",
        value="100nF",
        at=(114.0, Y_D1 + 25.0),
        rotation=0,
        nets={"1": "+3V3", "2": "GND"},
        ref_at=(0, -1.7),
    )
    r1 = place_fp(
        lib_id=FP["r0805"],
        ref="R1",
        value="10k",
        at=(SCL_PAD - 0.94, 86.0),
        rotation=0,
        # above its own body, same convention as R2. At (-2.6, 0) the label
        # landed between the two parts, as close to R2's pads as its own.
        nets={"1": "+3V3", "2": "/SCL"},
        ref_at=(0, -1.9),
        dnp=True,
    )
    r2 = place_fp(
        lib_id=FP["r0805"],
        ref="R2",
        value="10k",
        at=(117.0, 86.0),
        rotation=0,
        nets={"1": "+3V3", "2": "/SDA"},
        ref_at=(0, -1.9),
        dnp=True,
    )
    TP1X = U1X - 11.0  # keeps the SDA/SCL drops weaving between TP1's pads
    tp = place_fp(
        lib_id=FP["hdr4"],
        ref="TP1",
        value="TestPoints",
        at=(TP1X, 101.0),
        rotation=90,
        nets={"1": "GND", "2": "/SDA", "3": "/SCL", "4": "+3V3"},
        ref_at=(0, -3.5),  # left of pad 1; the band above is the pin legend
        dnp=True,
    )
    r3 = place_fp(
        lib_id=FP["r0805"],
        ref="R3",
        value="470",
        at=(98.0, Y_D1 + 6.04),
        rotation=0,
        nets={"1": "/RST", "2": "/GPIO16"},
        dnp=True,
    )
    # H1 was at (101, 96): 0.30 mm of hole-edge clearance to C1's pad, which passes
    # DRC's 0.25 mm hole rule but is meaningless mechanically - an M2.5 pan head
    # (4.5 mm) overlapped C1's pad by 0.60 mm, a washer by 0.85. DRC scores copper
    # against the HOLE and knows nothing about the head. Moved to y=93.5, giving
    # 4.15 mm to C1's pad edge: 1.65 mm clear even under a 5 mm washer, and still
    # clear of the sensor body (y<=91.4) so it stays reachable with modules fitted.
    # Mounting holes are placed from the BOARD EDGE, not by eye. The binding
    # constraint was never pad clearance - H2/H3 had 3.25 mm to U2's pads but only
    # 1.15 mm of FR4 to the bottom edge. Driving them from a fixed edge margin fixes
    # the tighter number and improves the other at the same time (pad clearance
    # 3.25 -> 3.51 mm). MH_EDGE is the dial: 1.5 mm is about one board thickness of
    # material, the usual rule of thumb. Dropping it to 1.2 buys another 0.4 mm of
    # pad clearance - enough for O6 mm standoffs - at the cost of thinner FR4.
    #
    # MH_X is additionally pinned on the right by U2's left pad column at x=101.57:
    # a 2.7 mm hole plus a 1.7 mm pad needs 2.20 mm centre-to-centre.
    MH_EDGE = 1.5
    MH_R = 1.35  # 2.7 mm hole
    MH_X = BX0 + MH_R + MH_EDGE  # 97.85, shared by H1 and H3
    MH_X2 = 2 * BOARD_CX - MH_X  # 128.15, mirrored
    MH_Y = (Y_D1 + 27.0) - MH_R - MH_EDGE  # 137.15, up off the bottom edge
    for i, (x, y) in enumerate([(MH_X, 93.5), (MH_X2, MH_Y), (MH_X, MH_Y)], 1):
        place_fp(
            lib_id=FP["mh"],
            ref=f"H{i}",
            value="M2.5",
            at=(x, y),
            rotation=0,
            ref_hide=True,
            courtyard="strip",
            sch=False,
        )  # mounting holes exist on the board only

    # ================================================================= outline ===
    edge(
        points=[
            (BX0, 83),
            (BX1, 83),
            (BX1, Y_SENSOR_BOT),
            (117, Y_SENSOR_BOT),
            (117, Y_D1),
            (BX1, Y_D1),
            (BX1, Y_D1 + 27.0),
            (BX0, Y_D1 + 27.0),
            (BX0, Y_D1),
            (109, Y_D1),
            (109, Y_SENSOR_BOT),
            (BX0, Y_SENSOR_BOT),
        ]
    )

    # =================================================================== F.Cu ====
    W_PWR, W_SIG = 0.6, 0.4
    # Width through the neck is a THERMAL parameter, not an electrical one. Copper is
    # 73-88% of the neck's conduction (2.80 mW/K of 3.18-3.82), so trace width is the
    # cheapest dial on the board: all five at 0.2 mm instead of 0.4 mm cuts total
    # conduction 37-44% and costs nothing.
    #
    # 0.2 mm and no finer, for three separate reasons that happen to agree:
    #   - PCBWay's 6/6 mil tier floors at 0.1524 mm, so 0.2 mm keeps 31% margin
    #   - min_track_width in the DRC rules is already 0.2 mm; going finer means
    #     loosening the rule that would catch a genuine mistake
    #   - VDD drop at the SCD30's 75 mA peak is 3.6 mV, on a 745 mA rating (IPC-2221,
    #     1 oz external, 10 C rise). 10x margin.
    # Dropping to the 0.16 mm floor would buy only ~7 more points and spend all three.
    W_NECK = 0.2
    VDD_X, SCL_X, GND_X = 110.2, 113.0, 115.8

    # VDD heads left to the spine and must cross SCL's drop. It hops to B.Cu for 2.5 mm,
    # with the vias threading the 2.54 mm gaps either side of that drop.
    track(points=[u1["1"], (U1X, 92.0), (SCL_PAD + 1.27, 92.0)], net="+3V3", layer="F.Cu", width=W_PWR)
    via(at=(SCL_PAD + 1.27, 92.0), net="+3V3")
    via(at=(SCL_PAD - 1.27, 92.0), net="+3V3")
    track(points=[(SCL_PAD + 1.27, 92.0), (SCL_PAD - 1.27, 92.0)], net="+3V3", layer="B.Cu", width=W_PWR)
    track(
        points=[(SCL_PAD - 1.27, 92.0), (VDD_X, 92.0), (VDD_X, u2["8"][1]), u2["8"]],
        net="+3V3",
        layer="F.Cu",
        width=W_NECK,
    )
    # SCL turns below the VDD run, then takes the spine; it also drops to TP1
    track(
        points=[u1["3"], (SCL_PAD, 94.0), (SCL_X, 94.0), (SCL_X, u2["14"][1]), u2["14"]],
        net="/SCL",
        layer="F.Cu",
        width=W_NECK,
    )
    track(points=[(SCL_PAD, 94.0), (SCL_PAD, 101.0), tp["3"]], net="/SCL", layer="F.Cu", width=W_SIG)
    # pull-up rail along the top, tucked under the sensor body
    track(points=[u1["1"], (U1X, 83.8), (r2["1"][0], 83.8)], net="+3V3", layer="F.Cu", width=W_SIG)
    track(points=[(r1["1"][0], 83.8), r1["1"]], net="+3V3", layer="F.Cu", width=W_SIG)
    track(points=[(r2["1"][0], 83.8), r2["1"]], net="+3V3", layer="F.Cu", width=W_SIG)
    track(points=[r1["2"], (SCL_PAD, 90.0)], net="/SCL", layer="F.Cu", width=W_SIG)
    track(points=[r2["2"], (r2["2"][0], 88.0), (SDA_PAD, 88.0), (SDA_PAD, 90.0)], net="/SDA", layer="F.Cu", width=W_SIG)
    # right-hand 3V3 spine: decoupling and TP1's 3V3 pin
    track(points=[(U1X, 92.0), (U1X, 101.0), tp["4"]], net="+3V3", layer="F.Cu", width=W_SIG)
    track(points=[(U1X, 96.0), c2["1"]], net="+3V3", layer="F.Cu", width=W_SIG)
    track(points=[(VDD_X, 99.0), c1["1"]], net="+3V3", layer="F.Cu", width=W_SIG)
    via(at=c1["2"], net="GND")
    via(at=c2["2"], net="GND")
    # GND: one trace across the spine joining the two pours
    via(at=(GND_X, 99.5), net="GND")
    via(at=(GND_X, Y_D1 + 2.0), net="GND")
    track(points=[(GND_X, 99.5), (GND_X, Y_D1 + 2.0)], net="GND", layer="F.Cu", width=W_NECK)
    # D1-side decoupling
    track(points=[(VDD_X, u2["8"][1]), (VDD_X, Y_D1 + 25.0)], net="+3V3", layer="F.Cu", width=W_SIG)
    track(points=[c3["1"], c4["1"]], net="+3V3", layer="F.Cu", width=W_SIG)
    via(at=c3["2"], net="GND")
    via(at=c4["2"], net="GND")
    # R3: GPIO16 -> RST
    track(points=[r3["1"], (r3["1"][0], u2["1"][1]), u2["1"]], net="/RST", layer="F.Cu", width=W_SIG)
    track(points=[r3["2"], (r3["2"][0], u2["3"][1]), u2["3"]], net="/GPIO16", layer="F.Cu", width=W_SIG)

    # =================================================================== B.Cu ====
    SDA_X, RDY_X = 114.4, 111.6
    # Both move left with order preserved, so B.Cu needs no crossing at either end.
    track(
        points=[u1["5"], (RDY_PAD, 96.0), (RDY_X, 96.0), (RDY_X, u2["4"][1]), u2["4"]],
        net="/RDY",
        layer="B.Cu",
        width=W_NECK,
    )
    track(
        points=[u1["4"], (SDA_PAD, 98.0), (SDA_X, 98.0), (SDA_X, u2["13"][1]), u2["13"]],
        net="/SDA",
        layer="B.Cu",
        width=W_NECK,
    )
    track(points=[(SDA_PAD, 98.0), (SDA_PAD, 101.0), tp["2"]], net="/SDA", layer="B.Cu", width=W_SIG)

    # =================================================================== zones ===
    zone(polygon=[(BX0 + 0.3, 83.3), (BX1 - 0.3, 83.3), (BX1 - 0.3, 102.7), (BX0 + 0.3, 102.7)], net="GND")
    zone(
        polygon=[(BX0 + 0.3, Y_D1 + 0.3), (BX1 - 0.3, Y_D1 + 0.3), (BX1 - 0.3, Y_D1 + 26.7), (BX0 + 0.3, Y_D1 + 26.7)],
        net="GND",
    )

    # ================================================================ silk/doc ===
    # Back silk: on this board nearly every front surface ends up under a module,
    # so the back is the face you actually see. Letter AND date - the letter is
    # the identity you quote (ASME Y14.35 practice, skipping I/O/Q/S/X/Z); the
    # date records which spin it was. Bump both together.
    # Centred on the open back of the D1 region - the largest uninterrupted area on
    # the board. Clear of both U2 pad columns by ~3 mm and of C3/C4 below.
    gtext(txt="fug", at=(113.0, Y_D1 + 16.0), layer="B.SilkS", size=3.0, thick=0.45, just=None, mirror=True)
    gtext(
        txt=f"rev {paths.REV} \u00b7 {paths.REV_DATE}",
        at=(113.0, Y_D1 + 19.5),
        layer="B.SilkS",
        size=0.85,
        thick=0.13,
        just=None,
        mirror=True,
    )
    gtext(txt="bboe", at=(113.0, Y_D1 + 21.8), layer="B.SilkS", size=0.85, thick=0.13, just=None, mirror=True)
    # PCBWay stamp their own product number on every board. Left unspecified they
    # place it wherever they like, which on a board this small means somewhere in the
    # fug/rev/bboe block. Their "Specify a location" option is free and works by
    # looking for the literal string "WayWayWay" in silkscreen: they substitute the
    # real number for it. So this is a placeholder that will NOT appear on the
    # finished board - do not tidy it away, and keep it if the board is re-ordered.
    #
    # Back silk, sensor end. Chosen from a clear-space scan of the back side: a
    # ~23 mm wide band at y 85-87.5 with no through-hole pad, via or mounting hole
    # within 0.4 mm, and 43 mm clear of the branding at y 129-135.
    gtext(txt="WayWayWay", at=(113.0, 86.0), layer="B.SilkS", size=0.8, thick=0.12, just=None, mirror=True)
    # TP1 pinout, one label per pad. These used to be stacked vertically at x=117.5,
    # laid out for a pin column that does not exist: TP1 is at rotation 90, so its pads run
    # HORIZONTALLY along y=101 at x = 117.00 / 119.54 / 122.08 / 124.62. The old legend
    # floated 1-8.5 mm above them across the routing fan, and put the "3V3" label
    # nearest pad 1 - which is GND. Exactly the wrong thing to read off while probing.
    # y=96.8 clears TP1's own silk box, whose top edge sits at 99.62.
    for i, lbl in enumerate(["GND", "SDA", "SCL", "3V3"]):
        gtext(txt=lbl, at=(TP1X + i * 2.54, 96.8), layer="F.SilkS", size=0.8, thick=0.12, just=None, rotation=90)
    # "ANT" and "USB" end markers removed at request. U2 is a symmetric 2x8
    # header, so the module CAN be inserted 180 deg out; orientation now rests
    # on U2's square pin-1 pad matching the module's RST pin.
    gtext(txt="D1 Mini", at=(113.0, Y_D1 + 5.0), layer="F.SilkS", size=1.0, thick=0.15, just=None)
    gtext(
        txt="no pour across spine (thermal isolation)",
        at=(119.0, Y_SENSOR_BOT + SPINE_LEN / 2),
        layer="Cmts.User",
        size=0.8,
        thick=0.12,
        just=("left", "bottom"),
    )

    # ================================================================== output ===
    doc = [
        Symbol("kicad_pcb"),
        [Symbol("version"), Symbol("20260206")],
        [Symbol("generator"), "pcbnew"],
        [Symbol("generator_version"), "10.0"],
        [Symbol("general"), [Symbol("thickness"), Symbol("1.6")], [Symbol("legacy_teardrops"), Symbol("no")]],
        # US Letter, not A4. fab/footprint-check-1to1.pdf is only meaningful if
        # it prints at true size, and A4 landscape (297mm) is wider than Letter
        # (279.4mm), so a US printer scales it to fit by 94% - a 36mm board then
        # measures 33.9mm and reads as a footprint error that isn't there.
        [Symbol("paper"), "USLetter"],
        [
            Symbol("layers"),
            [Symbol("0"), "F.Cu", Symbol("signal")],
            [Symbol("2"), "B.Cu", Symbol("signal")],
            [Symbol("9"), "F.Adhes", Symbol("user"), "F.Adhesive"],
            [Symbol("11"), "B.Adhes", Symbol("user"), "B.Adhesive"],
            [Symbol("13"), "F.Paste", Symbol("user")],
            [Symbol("15"), "B.Paste", Symbol("user")],
            [Symbol("5"), "F.SilkS", Symbol("user"), "F.Silkscreen"],
            [Symbol("7"), "B.SilkS", Symbol("user"), "B.Silkscreen"],
            [Symbol("1"), "F.Mask", Symbol("user")],
            [Symbol("3"), "B.Mask", Symbol("user")],
            [Symbol("17"), "Dwgs.User", Symbol("user"), "User.Drawings"],
            [Symbol("19"), "Cmts.User", Symbol("user"), "Cmts.User"],
            [Symbol("21"), "Eco1.User", Symbol("user"), "User.Eco1"],
            [Symbol("23"), "Eco2.User", Symbol("user"), "User.Eco2"],
            [Symbol("25"), "Edge.Cuts", Symbol("user")],
            [Symbol("27"), "Margin", Symbol("user")],
            [Symbol("31"), "F.CrtYd", Symbol("user"), "F.Courtyard"],
            [Symbol("29"), "B.CrtYd", Symbol("user"), "B.Courtyard"],
            [Symbol("35"), "F.Fab", Symbol("user")],
            [Symbol("33"), "B.Fab", Symbol("user")],
        ],
        [
            Symbol("setup"),
            [Symbol("pad_to_mask_clearance"), Symbol("0")],
            [Symbol("allow_soldermask_bridges_in_footprints"), Symbol("no")],
            [
                Symbol("pcbplotparams"),
                [Symbol("layerselection"), Symbol("0x00000000_00000000_55555555_5755f5ff")],
                [Symbol("plot_on_all_layers_selection"), Symbol("0x00000000_00000000_00000000_00000000")],
                [Symbol("disableapertmacros"), Symbol("no")],
                [Symbol("usegerberextensions"), Symbol("no")],
                [Symbol("usegerberattributes"), Symbol("yes")],
                [Symbol("usegerberadvancedattributes"), Symbol("yes")],
                [Symbol("creategerberjobfile"), Symbol("yes")],
                [Symbol("dashed_line_dash_ratio"), Symbol("12.000000")],
                [Symbol("dashed_line_gap_ratio"), Symbol("3.000000")],
                [Symbol("svgprecision"), Symbol("4")],
                [Symbol("plotframeref"), Symbol("no")],
                [Symbol("mode"), Symbol("1")],
                [Symbol("useauxorigin"), Symbol("no")],
                [Symbol("hpglpennumber"), Symbol("1")],
                [Symbol("hpglpenspeed"), Symbol("20")],
                [Symbol("hpglpendiameter"), Symbol("15.000000")],
                [Symbol("pdf_front_fp_property_popups"), Symbol("yes")],
                [Symbol("pdf_back_fp_property_popups"), Symbol("yes")],
                [Symbol("dxfpolygonmode"), Symbol("yes")],
                [Symbol("dxfimperialunits"), Symbol("yes")],
                [Symbol("dxfusepcbnewfont"), Symbol("yes")],
                [Symbol("psnegative"), Symbol("no")],
                [Symbol("psa4output"), Symbol("no")],
                [Symbol("plotreference"), Symbol("yes")],
                [Symbol("plotvalue"), Symbol("yes")],
                [Symbol("plotfptext"), Symbol("yes")],
                [Symbol("plotinvisibletext"), Symbol("no")],
                [Symbol("sketchpadsonfab"), Symbol("no")],
                [Symbol("subtractmaskfromsilk"), Symbol("no")],
                [Symbol("outputformat"), Symbol("1")],
                [Symbol("mirror"), Symbol("no")],
                [Symbol("drillshape"), Symbol("1")],
                [Symbol("scaleselection"), Symbol("1")],
                [Symbol("outputdirectory"), "fab/"],
            ],
        ],
        [Symbol("net"), Symbol("0"), ""],
    ]
    for name, code in sorted(NETS.items(), key=operator.itemgetter(1)):
        if code:
            doc.append([Symbol("net"), Symbol(str(code)), name])
    doc += items

    out = dump(node=doc) + "\n"
    path = paths.PCB
    path.write_text(out, encoding="utf-8")
    print(f"wrote {path} ({len(out)} bytes)")
    for ref in ["C1", "C2", "C3", "C4", "R1", "R2"]:
        print(f"  {ref}: " + "  ".join(f"p{n}=({x:.2f},{y:.2f})" for n, (x, y) in sorted(PADXY[ref].items())))
    return path


if __name__ == "__main__":
    generate()
