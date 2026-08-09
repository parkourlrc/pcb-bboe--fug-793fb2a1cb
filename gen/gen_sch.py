#!/usr/bin/env python3
"""Generate fug.kicad_sch.

Connectivity is label-based (stub wire + label at each used pin), which is the
usual style for a small module-carrier board and keeps the netlist unambiguous.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import ids
import paths
import sexp
from sexp import Symbol, dump

if TYPE_CHECKING:
    from pathlib import Path

SHEET_UUID = ids.SHEET_UUID
PROJECT = paths.NAME

lib_syms = {}  # lib_id -> node
body = []  # top-level schematic elements
refs = {}  # ref -> pin sheet coords


u = ids.Ids(scope="schematic")


def place(
    *,
    lib_id: str,
    ref: str,
    value: str,
    at: tuple[float, float],
    footprint: str = "",
    rotation: float = 0,
    dnp: bool = False,
    hide_ref: bool = False,
    hide_val: bool = False,
    extra: dict[str, str] | None = None,
) -> dict[str, tuple[float, float]]:
    """Place one symbol and return its pin coordinates on the sheet."""
    node, pins = sexp.get_symbol(lib_id=lib_id)
    lib_syms.setdefault(lib_id, node)
    origin_x, origin_y = at
    if rotation:
        message = "rotation not needed for this sheet"
        raise NotImplementedError(message)
    coords = {n: (origin_x + sx, origin_y - sy) for n, (sx, sy) in pins.items()}
    refs[ref] = coords

    def prop(*, name: str, val: str, dy: float, hide: bool) -> list:
        e = [Symbol("effects"), [Symbol("font"), [Symbol("size"), Symbol("1.27"), Symbol("1.27")]]]
        if hide:
            e.append([Symbol("hide"), Symbol("yes")])
        return [
            Symbol("property"),
            name,
            val,
            [Symbol("at"), Symbol(f"{origin_x:.2f}"), Symbol(f"{origin_y + dy:.2f}"), Symbol("0")],
            e,
        ]

    sym = [
        Symbol("symbol"),
        [Symbol("lib_id"), lib_id],
        [Symbol("at"), Symbol(f"{origin_x:.2f}"), Symbol(f"{origin_y:.2f}"), Symbol("0")],
        [Symbol("unit"), Symbol("1")],
        [Symbol("exclude_from_sim"), Symbol("no")],
        [Symbol("in_bom"), Symbol("yes")],
        [Symbol("on_board"), Symbol("yes")],
        [Symbol("dnp"), Symbol("yes" if dnp else "no")],
        [Symbol("uuid"), ids.sym_uuid(ref=ref)],
        prop(name="Reference", val=ref, dy=-16.51, hide=hide_ref),
        prop(name="Value", val=value, dy=16.51, hide=hide_val),
        prop(name="Footprint", val=footprint, dy=19.05, hide=True),
        prop(name="Datasheet", val="", dy=21.59, hide=True),
        prop(name="Description", val="", dy=24.13, hide=True),
    ]
    for k, v in (extra or {}).items():
        sym.append(prop(name=k, val=v, dy=26.67, hide=True))
    sym.extend(
        [Symbol("pin"), n, [Symbol("uuid"), u()]] for n in sorted(coords, key=lambda s: int(s) if s.isdigit() else 0)
    )
    sym.append([
        Symbol("instances"),
        [
            Symbol("project"),
            PROJECT,
            [Symbol("path"), f"/{SHEET_UUID}", [Symbol("reference"), ref], [Symbol("unit"), Symbol("1")]],
        ],
    ])
    body.append(sym)
    return coords


def wire(*, start: tuple[float, float], end: tuple[float, float]) -> None:
    """Draw a wire segment between two sheet points."""
    body.append([
        Symbol("wire"),
        [
            Symbol("pts"),
            [Symbol("xy"), Symbol(f"{start[0]:.2f}"), Symbol(f"{start[1]:.2f}")],
            [Symbol("xy"), Symbol(f"{end[0]:.2f}"), Symbol(f"{end[1]:.2f}")],
        ],
        [Symbol("stroke"), [Symbol("width"), Symbol("0")], [Symbol("type"), Symbol("default")]],
        [Symbol("uuid"), u()],
    ])


def label(
    *, name: str, at: tuple[float, float], rotation: float = 0, justify: tuple[str, ...] = ("left", "bottom")
) -> None:
    """Place a net label."""
    body.append([
        Symbol("label"),
        name,
        [Symbol("at"), Symbol(f"{at[0]:.2f}"), Symbol(f"{at[1]:.2f}"), Symbol(str(rotation))],
        [
            Symbol("effects"),
            [Symbol("font"), [Symbol("size"), Symbol("1.27"), Symbol("1.27")]],
            [Symbol("justify")] + [Symbol(j) for j in justify],
        ],
        [Symbol("uuid"), u()],
    ])


PWR_N = [0]


def power(*, kind: str, at: tuple[float, float], rotation: float = 0) -> tuple[float, float]:
    """kind: '+3V3' or 'GND'. Returns the connection point."""
    PWR_N[0] += 1
    ref = f"#PWR{PWR_N[0]:02d}"
    lib_id = f"power:{kind}"
    node, _pins = sexp.get_symbol(lib_id=lib_id)
    lib_syms.setdefault(lib_id, node)
    origin_x, origin_y = at
    e_hide = [
        Symbol("effects"),
        [Symbol("font"), [Symbol("size"), Symbol("1.27"), Symbol("1.27")]],
        [Symbol("hide"), Symbol("yes")],
    ]
    e_show = [Symbol("effects"), [Symbol("font"), [Symbol("size"), Symbol("1.27"), Symbol("1.27")]]]
    dy = -3.81 if kind != "GND" else 3.81
    sym = [
        Symbol("symbol"),
        [Symbol("lib_id"), lib_id],
        [Symbol("at"), Symbol(f"{origin_x:.2f}"), Symbol(f"{origin_y:.2f}"), Symbol(str(rotation))],
        [Symbol("unit"), Symbol("1")],
        [Symbol("exclude_from_sim"), Symbol("no")],
        [Symbol("in_bom"), Symbol("yes")],
        [Symbol("on_board"), Symbol("yes")],
        [Symbol("dnp"), Symbol("no")],
        [Symbol("uuid"), u()],
        [
            Symbol("property"),
            "Reference",
            ref,
            [Symbol("at"), Symbol(f"{origin_x:.2f}"), Symbol(f"{origin_y:.2f}"), Symbol("0")],
            e_hide,
        ],
        [
            Symbol("property"),
            "Value",
            kind,
            [Symbol("at"), Symbol(f"{origin_x:.2f}"), Symbol(f"{origin_y + dy:.2f}"), Symbol("0")],
            e_show,
        ],
        [
            Symbol("property"),
            "Footprint",
            "",
            [Symbol("at"), Symbol(f"{origin_x:.2f}"), Symbol(f"{origin_y:.2f}"), Symbol("0")],
            e_hide,
        ],
        [
            Symbol("property"),
            "Datasheet",
            "",
            [Symbol("at"), Symbol(f"{origin_x:.2f}"), Symbol(f"{origin_y:.2f}"), Symbol("0")],
            e_hide,
        ],
        [
            Symbol("property"),
            "Description",
            "",
            [Symbol("at"), Symbol(f"{origin_x:.2f}"), Symbol(f"{origin_y:.2f}"), Symbol("0")],
            e_hide,
        ],
        [Symbol("pin"), "1", [Symbol("uuid"), u()]],
        [
            Symbol("instances"),
            [
                Symbol("project"),
                PROJECT,
                [Symbol("path"), f"/{SHEET_UUID}", [Symbol("reference"), ref], [Symbol("unit"), Symbol("1")]],
            ],
        ],
    ]
    body.append(sym)
    return (origin_x, origin_y)


FLG_N = [0]


def pwr_flag(*, at: tuple[float, float]) -> tuple[float, float]:
    """PWR_FLAG so ERC sees the GND net as driven."""
    FLG_N[0] += 1
    ref = f"#FLG{FLG_N[0]:02d}"
    lib_id = "power:PWR_FLAG"
    node, _ = sexp.get_symbol(lib_id=lib_id)
    lib_syms.setdefault(lib_id, node)
    origin_x, origin_y = at
    e_hide = [
        Symbol("effects"),
        [Symbol("font"), [Symbol("size"), Symbol("1.27"), Symbol("1.27")]],
        [Symbol("hide"), Symbol("yes")],
    ]
    e_show = [Symbol("effects"), [Symbol("font"), [Symbol("size"), Symbol("1.27"), Symbol("1.27")]]]
    sym = [
        Symbol("symbol"),
        [Symbol("lib_id"), lib_id],
        [Symbol("at"), Symbol(f"{origin_x:.2f}"), Symbol(f"{origin_y:.2f}"), Symbol("0")],
        [Symbol("unit"), Symbol("1")],
        [Symbol("exclude_from_sim"), Symbol("no")],
        [Symbol("in_bom"), Symbol("yes")],
        [Symbol("on_board"), Symbol("yes")],
        [Symbol("dnp"), Symbol("no")],
        [Symbol("uuid"), u()],
        [
            Symbol("property"),
            "Reference",
            ref,
            [Symbol("at"), Symbol(f"{origin_x:.2f}"), Symbol(f"{origin_y:.2f}"), Symbol("0")],
            e_hide,
        ],
        [
            Symbol("property"),
            "Value",
            "PWR_FLAG",
            [Symbol("at"), Symbol(f"{origin_x:.2f}"), Symbol(f"{origin_y - 3.81:.2f}"), Symbol("0")],
            e_show,
        ],
        [
            Symbol("property"),
            "Footprint",
            "",
            [Symbol("at"), Symbol(f"{origin_x:.2f}"), Symbol(f"{origin_y:.2f}"), Symbol("0")],
            e_hide,
        ],
        [
            Symbol("property"),
            "Datasheet",
            "",
            [Symbol("at"), Symbol(f"{origin_x:.2f}"), Symbol(f"{origin_y:.2f}"), Symbol("0")],
            e_hide,
        ],
        [
            Symbol("property"),
            "Description",
            "",
            [Symbol("at"), Symbol(f"{origin_x:.2f}"), Symbol(f"{origin_y:.2f}"), Symbol("0")],
            e_hide,
        ],
        [Symbol("pin"), "1", [Symbol("uuid"), u()]],
        [
            Symbol("instances"),
            [
                Symbol("project"),
                PROJECT,
                [Symbol("path"), f"/{SHEET_UUID}", [Symbol("reference"), ref], [Symbol("unit"), Symbol("1")]],
            ],
        ],
    ]
    body.append(sym)
    return (origin_x, origin_y)


def nc(*, at: tuple[float, float]) -> None:
    """Mark a pin explicitly not connected, so ERC stays quiet about it."""
    body.append([
        Symbol("no_connect"),
        [Symbol("at"), Symbol(f"{at[0]:.2f}"), Symbol(f"{at[1]:.2f}")],
        [Symbol("uuid"), u()],
    ])


def text(*, txt: str, at: tuple[float, float], size: float = 1.27) -> None:
    """Place a free-text note on the sheet."""
    body.append([
        Symbol("text"),
        txt,
        [Symbol("exclude_from_sim"), Symbol("no")],
        [Symbol("at"), Symbol(f"{at[0]:.2f}"), Symbol(f"{at[1]:.2f}"), Symbol("0")],
        [
            Symbol("effects"),
            [Symbol("font"), [Symbol("size"), Symbol(f"{size}"), Symbol(f"{size}")]],
            [Symbol("justify"), Symbol("left"), Symbol("bottom")],
        ],
        [Symbol("uuid"), u()],
    ])


# ---------------------------------------------------------------- placement --

FP_SCD30 = "fug:SCD30_Module_1x07_P2.54mm"
FP_D1 = "RF_Module:WEMOS_D1_mini_light"
FP_C0805 = "Capacitor_SMD:C_0805_2012Metric"
FP_R0805 = "Resistor_SMD:R_0805_2012Metric"
FP_TP = "Connector_PinHeader_2.54mm:PinHeader_1x04_P2.54mm_Vertical"
FP_C1210 = "Capacitor_SMD:C_1210_3225Metric"


# U1 - SCD30
def generate() -> Path:
    """Write the schematic; return the path written."""
    global u
    lib_syms.clear()
    body.clear()
    refs.clear()
    PWR_N[0] = FLG_N[0] = 0
    u = ids.Ids(scope="schematic")

    u1 = place(
        lib_id="fug:SCD30", ref="U1", value="SCD30", at=(76.2, 88.9), footprint=FP_SCD30, extra={"MPN": "1-101625-10"}
    )
    wire(start=u1["1"], end=(55.88, 83.82))
    power(kind="+3V3", at=(55.88, 83.82))
    wire(start=u1["2"], end=(55.88, 96.52))
    power(kind="GND", at=(55.88, 96.52))
    wire(start=u1["7"], end=(55.88, 91.44))
    power(kind="GND", at=(55.88, 91.44))
    wire(start=u1["3"], end=(99.06, 83.82))
    label(name="SCL", at=(99.06, 83.82))
    wire(start=u1["4"], end=(99.06, 86.36))
    label(name="SDA", at=(99.06, 86.36))
    wire(start=u1["5"], end=(99.06, 88.90))
    label(name="RDY", at=(99.06, 88.90))
    nc(at=u1["6"])

    # U2 - D1 Mini
    u2 = place(lib_id="RF_Module:WEMOS_D1_mini", ref="U2", value="WEMOS_D1_mini", at=(190.5, 88.9), footprint=FP_D1)
    wire(start=u2["8"], end=(193.04, 63.5))
    power(kind="+3V3", at=(193.04, 63.5))
    wire(start=u2["10"], end=(190.5, 114.3))
    power(kind="GND", at=(190.5, 114.3))
    wire(start=u2["14"], end=(215.9, 81.28))
    label(name="SCL", at=(215.9, 81.28))
    wire(start=u2["13"], end=(215.9, 83.82))
    label(name="SDA", at=(215.9, 83.82))
    wire(start=u2["4"], end=(215.9, 91.44))
    label(name="RDY", at=(215.9, 91.44))
    wire(start=u2["1"], end=(170.18, 78.74))
    label(name="RST", at=(170.18, 78.74), rotation=0, justify=("right", "bottom"))
    wire(start=u2["3"], end=(215.9, 78.74))
    label(name="GPIO16", at=(215.9, 78.74))
    for p in ["2", "5", "6", "7", "9", "11", "12", "15", "16"]:
        nc(at=u2[p])

    # GND is only ever a power *input* on both modules, so ERC needs a flag to
    # consider the net driven. 3V3 is driven by U2 pin 8 (power_out) already.
    pwr_flag(at=(36.83, 91.44))
    wire(start=(36.83, 91.44), end=(36.83, 96.52))
    power(kind="GND", at=(36.83, 96.52))

    # Decoupling - SCD30 side
    # C1 is a 100uF 1210 X5R ceramic: low ESR for the SCD30's 75 mA peaks,
    # hand-solderable, and no polarity to get wrong.
    for ref, val, fp, x in [("C1", "100uF", FP_C1210, 114.3), ("C2", "100nF", FP_C0805, 127.0)]:
        c = place(lib_id="Device:C", ref=ref, value=val, at=(x, 111.76), footprint=fp)
        wire(start=c["1"], end=(x, 104.14))
        power(kind="+3V3", at=(x, 104.14))
        wire(start=c["2"], end=(x, 119.38))
        power(kind="GND", at=(x, 119.38))

    # Decoupling - D1 Mini side
    for ref, val, x in [("C3", "10uF", 233.68), ("C4", "100nF", 246.38)]:
        c = place(lib_id="Device:C", ref=ref, value=val, at=(x, 111.76), footprint=FP_C0805)
        wire(start=c["1"], end=(x, 104.14))
        power(kind="+3V3", at=(x, 104.14))
        wire(start=c["2"], end=(x, 119.38))
        power(kind="GND", at=(x, 119.38))

    # I2C pull-ups - DNP by default, see DESIGN.md D4
    # Refdes follow the BOARD placement, where R1 sits by the SCL pad and R2 by SDA.
    # They were the other way round here, which DRC --schematic-parity flags as a
    # net_conflict on both pads. Harmless electrically (identical pull-ups) but it means
    # editing "the SDA pull-up" in the schematic would move the SCL one on the board.
    for ref, net, x in [("R2", "SDA", 139.7), ("R1", "SCL", 152.4)]:
        r = place(lib_id="Device:R", ref=ref, value="10k", at=(x, 71.12), footprint=FP_R0805, dnp=True)
        wire(start=r["1"], end=(x, 63.5))
        power(kind="+3V3", at=(x, 63.5))
        wire(start=r["2"], end=(x, 78.74))
        label(name=net, at=(x, 78.74))

    r3 = place(lib_id="Device:R", ref="R3", value="470", at=(152.4, 100.33), footprint=FP_R0805, dnp=True)
    wire(start=r3["1"], end=(152.4, 93.98))
    label(name="RST", at=(152.4, 93.98), rotation=0, justify=("left", "bottom"))
    wire(start=r3["2"], end=(152.4, 106.68))
    label(name="GPIO16", at=(152.4, 106.68), rotation=0, justify=("left", "bottom"))

    # TP1: bring the I2C bus out for a logic analyser. GND first so it is hard to
    # hook up backwards. Unpopulated - fit a header only when debugging.
    # dnp: D8 specifies TP1 as unpopulated - fit a header only if you need to probe.
    # It was missing here, so the schematic said "populate" while the doc said not to.
    tp = place(
        lib_id="Connector_Generic:Conn_01x04",
        ref="TP1",
        value="TestPoints",
        at=(76.2, 139.7),
        footprint=FP_TP,
        dnp=True,
    )
    wire(start=tp["1"], end=(63.5, tp["1"][1]))
    power(kind="GND", at=(63.5, tp["1"][1]))
    wire(start=tp["2"], end=(63.5, tp["2"][1]))
    label(name="SDA", at=(63.5, tp["2"][1]), rotation=0, justify=("right", "bottom"))
    wire(start=tp["3"], end=(63.5, tp["3"][1]))
    label(name="SCL", at=(63.5, tp["3"][1]), rotation=0, justify=("right", "bottom"))
    wire(start=tp["4"], end=(63.5, tp["4"][1]))
    power(kind="+3V3", at=(63.5, tp["4"][1]))

    # ------------------------------------------------------------------- notes --
    text(
        txt="SCD30 pull-ups R1/R2 are DNP.\n"
        "SCD30 VIH(max) = 3.0 V and the module has internal 45k pull-ups to 3 V,\n"
        "so an unloaded open-drain bus idles at 3.0 V - in spec. Fitting 10k to\n"
        "3V3 raises idle to ~3.25 V, which is out of spec. Populate only if the\n"
        "bus misbehaves or a third I2C device is added.",
        at=(132.08, 40.64),
        size=1.27,
    )
    text(txt="SEL tied to GND selects I2C.\nPWM output unused.", at=(55.88, 111.76), size=1.27)
    text(
        txt="TP1: logic-analyser breakout, DNP.\n"
        "R3: close for ESP8266 deep sleep (GPIO16 -> RST).\n"
        "470R, not 0R - limits contention with the RST button\n"
        "and the CH340 auto-reset during flashing.",
        at=(96.52, 132.08),
        size=1.27,
    )
    text(
        txt="SCD30 body overhangs the PCB edge - see DESIGN.md.\nApertures face DOWN into open air.",
        at=(55.88, 127.0),
        size=1.27,
    )

    # ------------------------------------------------------------------ output --
    doc = [
        Symbol("kicad_sch"),
        [Symbol("version"), Symbol("20250114")],
        [Symbol("generator"), "eeschema"],
        [Symbol("generator_version"), "9.0"],
        [Symbol("uuid"), SHEET_UUID],
        [Symbol("paper"), "USLetter"],  # see gen_pcb.py - printed at true size
        [
            Symbol("title_block"),
            [Symbol("title"), "fug - D1 Mini + SCD30 CO2 sensor"],
            [Symbol("rev"), "A"],
            [Symbol("comment"), Symbol("1"), "I2C. SCD30 pull-ups DNP - see DESIGN.md D4."],
            [Symbol("comment"), Symbol("2"), "Both modules socketed and overhang the board edge."],
        ],
        [Symbol("lib_symbols"), *lib_syms.values()],
    ]
    doc += body
    doc.append([Symbol("sheet_instances"), [Symbol("path"), "/", [Symbol("page"), "1"]]])
    doc.append([Symbol("embedded_fonts"), Symbol("no")])

    out = dump(node=doc) + "\n"
    path = paths.SCH
    path.write_text(out, encoding="utf-8")
    print(f"wrote {path} ({len(out)} bytes)")
    print(f"symbols placed: {len(refs)} + {PWR_N[0]} power flags")
    print("refs: " + ", ".join(sorted(refs)))
    return path


if __name__ == "__main__":
    generate()
