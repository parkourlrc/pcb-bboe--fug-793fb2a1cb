#!/usr/bin/env python3
"""Generate the SCD30 socket footprint.

Geometry, all from SCD30 datasheet v1.0 Fig.1 / Table 6, origin at pad 1:
  - 7 pins, 2.54 mm pitch, span 6*2.54 = 15.24 mm  (dim F)
  - pin row inset 1.40 mm from the 35 mm edge and 1.40 mm from the
    adjacent 23 mm edge                              (dims G, H)
  - module body 35.00 x 23.00 mm                     (dims B, A)
=> body spans x [-1.40, 33.60], y [-1.40, +21.60]
   i.e. the module overhangs 21.60 mm in +Y past the pin row.

HANDEDNESS: Fig.1's top view rotated 90 deg CW reproduces Fig.2 exactly (pins to the
top edge, hook slots to the right), so Fig.2 is a TOP view. Viewed from the top with
VDD leftmost, the body therefore extends AWAY from the pin row in +Y. An earlier
revision had this mirrored, which would have parked the sensor over the ESP8266.
"""

import pathlib

import ids
import paths

PITCH = 2.54
NPIN = 7
DRILL = 1.0
PAD = 1.7

# module body relative to pad 1
BX0, BX1 = -1.40, 33.60
BY0, BY1 = -1.40, 21.60

# pad 1 in the 3D model's own coordinates (see the 3D model block at the bottom)
MX0, MZ0 = -14.65, -13.30

PINS = ["VDD", "GND", "SCL", "SDA", "RDY", "PWM", "SEL"]

# courtyard around the pads only - the body hangs in free air off the board edge
CX0, CX1 = -1.6, (NPIN - 1) * PITCH + 1.6
CY0, CY1 = -1.6, 1.6


u = ids.Ids(scope="footprint")


def generate() -> pathlib.Path:
    """Write the SCD30 socket footprint; return the path written."""
    # Rebind the counter so a second call in the same process emits the same
    # UUIDs as the first. gen_sch and gen_pcb already did this; without it, calling
    # generate() twice - which fug.py's own docstring advertises - silently wrote
    # 22 different UUIDs and broke byte-reproducibility with no error anywhere.
    global u  # ruff: ignore[global-statement]
    u = ids.Ids(scope="footprint")

    lines = []
    w = lines.append

    w('(footprint "SCD30_Module_1x07_P2.54mm"')
    w("\t(version 20260206)")
    w('\t(generator "fug-gen")')
    w('\t(generator_version "10.0")')
    w('\t(layer "F.Cu")')
    w(
        '\t(descr "Sensirion SCD30 CO2/RH/T module on a 1x07 2.54mm socket. '
        "Body outline (35x23mm) drawn on Cmts.User - it overhangs the board edge in +Y. "
        'Sensing apertures are on the module BOTTOM face. Datasheet v1.0 Table 6.")'
    )
    w('\t(tags "SCD30 Sensirion CO2 NDIR sensor module socket")')
    w("\t(attr through_hole)")

    # --- properties ---
    w(
        f'\t(property "Reference" "U**"\n\t\t(at 18.6 0 0)\n\t\t(layer "F.SilkS")\n\t\t(uuid "{u()}")\n\t\t(effects\n\t\t\t(font\n\t\t\t\t(size 1 1)\n\t\t\t\t(thickness 0.15)\n\t\t\t)\n\t\t)\n\t)'
    )
    w(
        f'\t(property "Value" "SCD30"\n\t\t(at 18.6 -2.2 0)\n\t\t(layer "F.Fab")\n\t\t(uuid "{u()}")\n\t\t(effects\n\t\t\t(font\n\t\t\t\t(size 1 1)\n\t\t\t\t(thickness 0.15)\n\t\t\t)\n\t\t)\n\t)'
    )

    # --- pads ---
    for i in range(NPIN):
        x = i * PITCH
        shape = "rect" if i == 0 else "oval"
        w(f'\t(pad "{i + 1}" thru_hole {shape}')
        w(f"\t\t(at {x:.2f} 0)")
        w(f"\t\t(size {PAD} {PAD})")
        w(f"\t\t(drill {DRILL})")
        w('\t\t(layers "*.Cu" "*.Mask")')
        w("\t\t(remove_unused_layers no)")
        w(f'\t\t(uuid "{u()}")')
        w("\t)")

    # --- silkscreen: pin labels (rotated 90) ---
    for i, name in enumerate(PINS):
        x = i * PITCH
        w(f'\t(fp_text user "{name}"')
        w(f"\t\t(at {x:.2f} -2.9 90)")
        w('\t\t(layer "F.SilkS")')
        w(f'\t\t(uuid "{u()}")')
        w("\t\t(effects\n\t\t\t(font\n\t\t\t\t(size 0.8 0.8)\n\t\t\t\t(thickness 0.1)\n\t\t\t)\n\t\t)")
        w("\t)")

    # --- silkscreen: pin-1 marker (unmistakable: bar + arrow outside pad 1) ---
    for sx, sy, ex, ey in [(-1.5, -1.5, -1.5, 1.5), (-1.5, -1.5, -0.6, -1.5), (-1.5, 1.5, -0.6, 1.5)]:
        w("\t(fp_line")
        w(f"\t\t(start {sx} {sy})")
        w(f"\t\t(end {ex} {ey})")
        w("\t\t(stroke\n\t\t\t(width 0.25)\n\t\t\t(type solid)\n\t\t)")
        w('\t\t(layer "F.SilkS")')
        w(f'\t\t(uuid "{u()}")')
        w("\t)")
    # The numeral sits on the body side of pad 1, not outboard of the bracket. At
    # local (-2.6, 0) it landed at board x = 130.6 with U1 at rotation 180 - 0.6 mm past
    # the 130 mm board edge, so the fab clipped it and it never printed. DRC does not
    # check silk containment, only clearance; gen/checksilk.py does.
    w('\t(fp_text user "1"')
    w("\t\t(at 0 2.4 0)")
    w('\t\t(layer "F.SilkS")')
    w(f'\t\t(uuid "{u()}")')
    w("\t\t(effects\n\t\t\t(font\n\t\t\t\t(size 0.9 0.9)\n\t\t\t\t(thickness 0.18)\n\t\t\t)\n\t\t)")
    w("\t)")

    # --- courtyard (pads only) ---
    w("\t(fp_rect")
    w(f"\t\t(start {CX0} {CY0})")
    w(f"\t\t(end {CX1} {CY1})")
    w("\t\t(stroke\n\t\t\t(width 0.05)\n\t\t\t(type solid)\n\t\t)")
    w("\t\t(fill no)")
    w('\t\t(layer "F.CrtYd")')
    w(f'\t\t(uuid "{u()}")')
    w("\t)")

    # --- module body outline on Cmts.User (the overhang) ---
    w("\t(fp_rect")
    w(f"\t\t(start {BX0} {BY0})")
    w(f"\t\t(end {BX1} {BY1})")
    w("\t\t(stroke\n\t\t\t(width 0.15)\n\t\t\t(type dash)\n\t\t)")
    w("\t\t(fill no)")
    w('\t\t(layer "Cmts.User")')
    w(f'\t\t(uuid "{u()}")')
    w("\t)")

    # Body annotations. Keep them ABOVE local_y = 7.5: with U1 at (128, 90) rotation 180 the
    # board edge falls at local_y = 7, so anything below that lands on the board and
    # collides with the header silk and the R1/R2 refdes, while the 14 mm of empty
    # overhang above it goes unused. Text stays upright - KiCad unflips it.
    #
    # The RH/T note sits at the low-local_x (pin 1 / VDD) end because that is where the
    # SHT31 actually is: it is visible in Sensirion's STEP as a small windowed DFN
    # with four corner marks on the underside, at the pin-1 end of the NDIR cavity.
    notes = [
        (16.0, 19.0, 0.9, "SCD30 35 x 23 mm"),
        (16.0, 16.9, 0.8, "body overhangs board edge"),
        (16.0, 15.1, 0.8, "apertures face DOWN"),
        (8.0, 11.5, 0.8, "RH/T aperture this end"),
    ]
    for x, y, sz, txt in notes:
        w(f'\t(fp_text user "{txt}"')
        w(f"\t\t(at {x} {y} 0)")
        w('\t\t(layer "Cmts.User")')
        w(f'\t\t(uuid "{u()}")')
        w(f"\t\t(effects\n\t\t\t(font\n\t\t\t\t(size {sz} {sz})\n\t\t\t\t(thickness 0.12)\n\t\t\t)\n\t\t)")
        w("\t)")

    # --- F.Fab: header extent, so the board silk/fab shows what is populated ---
    w("\t(fp_rect")
    w("\t\t(start -1.27 -1.27)")
    w(f"\t\t(end {(NPIN - 1) * PITCH + 1.27:.2f} 1.27)")
    w("\t\t(stroke\n\t\t\t(width 0.1)\n\t\t\t(type solid)\n\t\t)")
    w("\t\t(fill no)")
    w('\t\t(layer "F.Fab")')
    w(f'\t\t(uuid "{u()}")')
    w("\t)")

    # --- 3D model ---
    # Sensirion's own STEP, unmodified. It is authored with +Y up and the part lying in
    # the X-Z plane, origin near the body centre rather than on a pin, so it needs both
    # a rotation and a sizeable offset.
    #
    # Derived by reading KiCad's own numbers rather than eyeballing renders: a STEP
    # export writes the component as an assembly reference, so the model's vertices stay
    # in local coordinates and the whole placement sits in one AXIS2_PLACEMENT_3D that
    # can be parsed straight out of the file. (gen/probe.py does this.)
    #
    #   model-local geometry, from the STEP's own CIRCLE entities:
    #     7 holes, r=0.5, pitch 2.54, along X at Z=-13.30, X=-14.65..0.59
    #     body X -16.05..19.02, Y 0..7.00, Z -14.70..8.30
    #   => pin 1 is local (-14.65, 0, -13.30), and the body runs 1.40/33.60 in X and
    #      1.40/21.60 in Z from it - datasheet Table 6 exactly, which independently
    #      confirms the handedness above.
    #
    # rotate -90 about X lays it flat with the body ABOVE the board (+90 buries it);
    # the offset then walks pin 1 onto the footprint origin. Offset is applied in the
    # footprint's own frame with the 3D viewer's Y-up sign, hence the negative Y.
    #
    # The model lives in vendor/ because it is Sensirion's file, fetched rather than
    # redistributed (vendor/README.md). It is not needed to manufacture the board -
    # no copper, silk or drill layer depends on it - so a missing model degrades the
    # 3D view and nothing else.
    socket_h = 8.5  # 2.54mm female header insulator: module PCB rides this high
    w('\t(model "${KIPRJMOD}/vendor/SCD30_Sensirion.step"')
    w(f"\t\t(offset\n\t\t\t(xyz {-MX0} {MZ0} {socket_h})\n\t\t)")
    w("\t\t(scale\n\t\t\t(xyz 1 1 1)\n\t\t)")
    w("\t\t(rotate\n\t\t\t(xyz -90 0 0)\n\t\t)")
    w("\t)")
    w("\t(embedded_fonts no)")
    w(")")

    out = "\n".join(lines) + "\n"
    paths.PRETTY.mkdir(parents=True, exist_ok=True)
    path = paths.PRETTY / "SCD30_Module_1x07_P2.54mm.kicad_mod"
    pathlib.Path(path).write_text(out, encoding="utf-8")
    print(f"wrote {path} ({len(out)} bytes)")
    print(f"pads: {NPIN} @ {PITCH}mm, span {(NPIN - 1) * PITCH}mm")
    print(f"body: x[{BX0}, {BX1}] y[{BY0}, {BY1}] = {BX1 - BX0} x {BY1 - BY0} mm")
    return path


if __name__ == "__main__":
    generate()
