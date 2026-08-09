# rev B ideas

Findings from a design review of rev A, held here rather than acted on. **rev A is
in production and unchanged.** Nothing in this file has been built or measured —
it is a mix of geometry measured out of the rev A files, arithmetic from
datasheets, and engineering judgement, and each entry says which.

Read `DESIGN.md` first for why rev A is the way it is. This file only records what
a review found afterwards. Where the two disagree, §5 below is the reconciliation.

---

## 1. Watch for on the bench

The first powered board is the cheapest experiment available, and several open
questions collapse the moment it runs. In rough order of how likely each is to
bite.

### 1.1 Supply headroom at the SCD30 — measure this first

The D1 Mini regulates with an **ME6211C33**: 500 mA, **±2 %**. Worst case that is
**3.234 V**, and the SCD30's specified supply floor is **3.3 V**. The board's own
+3V3 path adds **12.2 mV** of drop at the 75 mA peak (163 mΩ end to end: 63.5 mm
of 0.2 mm trace at 156 mΩ, plus the 0.6 mm sections and two vias).

So a worst-case regulator puts the sensor at roughly **3.22 V, about 80 mV under
spec**. A typical one is fine. This is a tolerance-stack risk, not a design error.

**Measure:** DC volts at TP1 pin 4 against pin 1 — fit the header, it is DNP.
Below 3.30 V means the sensor is running out of spec. Then scope the same point
during WiFi association and look for droop.

**Symptom if it bites:** intermittent NACKs, CRC failures, or implausible readings
that correlate with *WiFi activity* rather than with time or temperature.

**Field fix:** a flying wire from U2 pad 9 (VBUS/5 V) to U1 pin 1. But see §2.2 —
it costs roughly 1 K of added self-heating, which is about half of what the entire
thermal spine buys.

*Confidence: arithmetic confirmed against the WEMOS v4.0.0 schematic and Sensirion
figures. Whether real ME6211 parts land near the edge of their band is unknown.*

### 1.2 Do not run I²C at 100 kHz

R1 and R2 are DNP, so the only pull-ups on this bus are the SCD30's **internal
45 kΩ to its own 3.0 V rail**. With the routed lengths (/SDA 62.6 mm, /SCL
65.9 mm) bus capacitance lands somewhere around 25–40 pF including pads and pin
capacitance, giving a rise time of **0.95 µs at 25 pF and 1.52 µs at 40 pF**
against the 1.0 µs standard-mode limit.

Marginal at best at 100 kHz; comfortable at 50 kHz.

```c
Wire.setClock(50000);
```

**Measure:** scope SCL rise at TP1 pin 3. Above 1 µs, the slower clock is not
optional.

**Partly settled already (2026-08-09).** A directly-wired prototype — SCD30 to a
D1 Mini on four wires, VDD/GND/SCL/SDA, no pull-ups, no decoupling — runs the bus
reliably. So the internal 45 kΩ is demonstrably sufficient to talk to an SCD30 at
whatever rate that prototype uses.

What it does *not* settle is this board specifically. The prototype's wires are a
few centimetres; this board routes /SDA 62.6 mm and /SCL 65.9 mm, which is where
the 25–40 pF estimate and the marginal 100 kHz rise time come from. The clock
advice above stands until scoped on an assembled board.

Because the pull-ups live inside the sensor module and R1/R2 are DNP, SDA and SCL
float completely when U1's socket is empty — and for the SCD30's own sub-2 s boot.
GPIO4 and GPIO5 have no external pull-up on this board.

Expect `Wire.begin()` plus a scan to hang or report bus-busy on a board powered
without the sensor. That is not a fault. Don't debug the ESP alone and conclude
the board is broken.

### 1.4 WiFi range on the assembled board

The `WEMOS_D1_mini_light` footprint carries an antenna keepout. Placed, it covers
board **x 100.22–125.82, y 108.30–115.10**. What is actually inside it:

- **43 mm² of B.Cu ground pour** — a roughly 24 × 1.8 mm strip running from
  y 113.30 to 115.10, about a quarter of the keepout area, 8.5 mm below the
  antenna
- all five neck traces, crossing its full 6.8 mm depth
- one GND via, at (115.8, 115.0)

4.70 mm of the keepout's 6.80 mm depth is over the neck and air, so most of it is
honoured better than it needs to be. The 2.10 mm that is not is a ground plane
lying parallel to the antenna. See §2.1 — this is the one finding that would have
changed rev A.

**Measure:** RSSI from a fixed AP with the board assembled, against the same D1
Mini standing alone in the same spot. A few dB is expected and fine. More than
6 dB and the pour edge is the culprit.

*Confidence: geometry confirmed by measurement. Magnitude is judgement, not a
modelled number — no RF simulation was run.*

### 1.5 Expect a temperature offset around 1.5–2.5 °C

Per the model in §3. Nearly all of the residual rise is the SCD30's *own* 63 mW,
not the ESP. If the measured offset is much larger than about 2.5 °C, something
other than the neck is coupling — enclosure, orientation, or the module sitting in
the D1 Mini's convection plume.

Set it once the board has been at steady state for a few minutes, per `DESIGN.md`
§7, which is right that this register matters more than the spine does.

### 1.6 The smallest silkscreen may not print

Measured stroke widths on rev A:

| Item | Height | Stroke |
|---|---|---|
| U1's seven pin labels (VDD/GND/SCL/SDA/RDY/PWM/SEL) | 0.8 mm | **0.10 mm** |
| TP1 legend, `WayWayWay` | 0.8 mm | **0.12 mm** |
| Back `rev A · 2026-08-08`, `bboe` | 0.85 mm | **0.13 mm** |
| Seven footprints' silk outlines | — | **0.12 mm** |

PCBWay's stated minimum legend line width is **0.15 mm**. Everything on this board
that matters for orientation and probing sits below it.

**Look for:** thin, broken or dropped characters on exactly the labels
`gen/checksilk.py` and `gen/checklabels.py` exist to protect. Both verify position
and ownership; neither checks stroke width against fab capability.

### 1.7 Via-in-pad on all four decoupling caps

The GND vias for C1–C4 sit at the pad centre, so four unfilled 0.4 mm vias are
inside SMD pads. Hand-soldering is unaffected. A reflow or stencil build can wick
solder through and starve those joints — watch for cold GND joints on the caps.

### 1.8 Fit H1's screw before plugging in the SCD30

H1 is at (97.85, 93.5) and the SCD30 body edge is at y = 91.4. An M2.5 pan head
(⌀4.5 mm) reaches y = 91.25, tucking just under a module that sits 8.5 mm up. It
fits, but the driver shaft will foul. H2 and H3 are clear of the D1 Mini either
way.

---

## 2. Changes, ranked

### 2.1 Pull the ground pour out of the antenna keepout — and check keepouts in the build

Move the D1-region zone's top edge from y = 113.3 to **y = 115.4**, and jog the
F.Cu/B.Cu traces and the GND via out of x 100.22–125.82 wherever they are
shallower than y = 115.10. The cost is 2.1 × 24 mm of pour, which is nothing.

**The tooling half of this is the more important finding.** A rule area covering
the whole D1 region with tracks, vias, pads and copper pour all `not_allowed` was
injected into a scratch copy of the board, and `kicad-cli pcb drc --severity-all`
reported **zero `items_not_allowed` violations**. `gen/fill.py`'s zone fill ignored
the footprint keepout as well.

So `kicad-cli pcb drc` in KiCad 10.0.0 does not appear to evaluate rule areas at
all, an entire DRC category is silently absent from this project's gate, and the
one keepout on this board had no effect on anything.

That is the same class of bug as the unfilled zones that `gen/checkzones.py` was
written for: a check that reports success without checking. It wants a
`gen/checkkeepout.py` alongside the others, testing pour, track, via and pad
geometry against every keepout region directly rather than trusting DRC.

### 2.2 Keep the SCD30 on 3.3 V — but fix the stated reason

`DESIGN.md` D3 says 3.3 V "keeps I²C levels matched and avoids level shifting
entirely." **That reasoning does not hold.** The SCD30's I²C pull-ups go to its own
internal 3.0 V rail, so the bus idles at 3.0 V whether VDD is 3.3 V or 5.5 V —
which is precisely why VIH(max) is 3.0 V on a part that accepts 5.5 V. Powering
from the 5 V pin would have given identical logic levels.

The decision is still right, for a reason D3 never states. At 5 V the SCD30's
internal regulator burns an extra ~19 mA × 1.7 V ≈ **32 mW inside the module**,
next to the RH/T aperture. Against a baseline of 63 mW producing +2.1 K, that adds
roughly **1 K** — about half the thermal benefit the entire spine buys.

Right answer, wrong reason, and the actual risk (§1.1) was never weighed. For
rev B: stay at 3.3 V, and either widen the +3V3 run or confirm the regulator's
real-world output on assembled boards.

### 2.3 Do not narrow the neck traces further

The dial is nearly exhausted — see §3. Going 0.4 → 0.2 mm bought **0.08 K**.
Halving again to 0.1 mm buys another **0.06 K** and spends all three of the margins
`DESIGN.md` identifies.

If T/RH accuracy is still the goal, spend the effort on **`SPINE_LEN`** (currently
10 mm), on measurement interval, and on WiFi duty cycle. All three act on the
SCD30's own dissipation, which dominates by roughly 15×.

### 2.4 Increase the zone inset from 0.3 mm to 0.4–0.5 mm

Both B.Cu rectangles are drawn at exactly 0.3 mm inset — confirmed, the zone
outlines span x 95.30–130.70 against a board at x 95–131. That puts the *entire*
pour perimeter exactly at `min_copper_edge_clearance` with zero margin for routing
tolerance, which is on the order of ±0.1 mm. A one-character change in
`gen/gen_pcb.py`.

### 2.5 Add an F.Cu ground pour

There is **no F.Cu pour anywhere** on this board — confirmed, the only two copper
zones are both B.Cu. Two consequences: copper balance is roughly **8 % top / 82 %
bottom**, which is a warp risk on a 1.6 mm panel, and F.Cu signals rely on a pour
1.6 mm away on the other side for their return.

An F.Cu pour in the two end regions — still not the neck — fixes the balance,
tightens returns, and costs nothing thermally. Keep it out of the antenna keepout
per §2.1.

### 2.6 Raise every silk stroke to ≥0.15 mm

Per §1.6. Text at 1.0 mm with 0.15 mm strokes still fits — U1's pin labels have
2.9 mm of clear band. Worth adding a stroke-width check to the build at the same
time, since this is exactly the kind of thing the existing silk checks look like
they cover but do not.

### 2.7 Move the C1–C4 GND vias off the pads

Pairs with §1.7. A 0.5 mm offset stub is enough.

### 2.8 Put the sockets in the BOM

`fab/fug-bom.csv` lists U1 and U2 — the SCD30 and D1 Mini modules — as placeable
parts, and contains no J1/J2/J3 at all. The female headers the entire design
depends on exist only in `DESIGN.md` §4, with no symbol and no footprint.
`fab/fug-pos.csv` likewise gives positions for U1 and U2.

Harmless for a hand build. Actively wrong if assembly is ever ordered.

### 2.9 Consider a series 100 Ω in SDA and SCL near the ESP

Cheap insurance against §1.2 and §1.4 interacting. It damps ringing and reduces RF
pickup on a bus whose 45 kΩ pull-ups make it unusually high-impedance, sitting
directly under a transmitting antenna. Two 0805s, DNP-able.

---

## 3. Thermal: what the spine actually buys

**The isolation works, but the neck was never the binding constraint, and trace
width buys far less than the effort spent on it suggests.**

Neck conduction, from measured geometry — 8 mm × 1.6 mm FR4, 10 mm long, five
0.2 mm × 35 µm copper traces:

| Path | Conductance |
|---|---|
| Copper, 5 × 0.2 mm | 1.400 mW/K |
| FR4 in-plane (k = 0.8) | 1.024 mW/K |
| FR4 through-plane (k = 0.3) | 0.384 mW/K |
| **Total neck** | **1.78 – 2.42 mW/K** (copper 58–78 %) |
| Air across the two 14 × 10 mm notches | ~0.12 mW/K 1-D, <0.6 mW/K with 3-D spreading |

So copper does dominate *within* the neck, and air and radiation across the gap
are an order of magnitude smaller. That much of `DESIGN.md`'s reasoning is sound.

A lumped network over the whole assembly shows why it barely matters. Using
h ≈ 13 W/m²K for combined convection and radiation, and ~2.4 mW/K per socket
contact:

| Path | Conductance |
|---|---|
| D1 Mini module → ambient | 22.8 mW/K |
| D1 Mini module → carrier, via 16 socket pins | 38.4 mW/K |
| Carrier D1 region → ambient | 25.3 mW/K |
| **Neck** | **2.4 mW/K** |
| Carrier sensor region → ambient | 18.7 mW/K |

With the ESP at 0.32 W and the SCD30 at 63 mW, that gives the D1 Mini module
+8.3 K, the carrier's D1 region +4.9 K, the carrier's sensor region +1.3 K, and the
SCD30 module **+2.25 K**.

**Only about 2.7 % of the ESP's dissipation crosses the neck at all.** The module
and its own board region shed the rest to ambient first.

Decomposing that +2.25 K: **+2.11 K is the SCD30's own 63 mW; the ESP contributes
+0.14 K.** The sensitivity to the parameter rev A spent its effort on:

| Neck | SCD30 rise |
|---|---|
| removed entirely | +2.115 K |
| 0.1 mm traces | +2.188 K |
| **as built, 0.2 mm** | **+2.252 K** |
| 0.4 mm traces (pre-narrowing) | +2.332 K |
| solid poured spine | +2.915 K |

`DESIGN.md` §6.3a is honest that narrowing "reduces neck conduction, not measured
self-heating," and §7 correctly says the offset register matters more than the
spine does. The model agrees emphatically and puts a number on it: **the
temperature offset is roughly 15× larger than everything the neck geometry
controls.**

The spine is still worth having. A solid poured spine would cost 0.66 K, which is
1.6× the SCD30's ±0.4 °C spec. But the win comes from the **cut-outs and the
physical separation**, not from narrowing traces.

*Confidence: neck conduction is confirmed arithmetic on measured geometry. The
assembly network is a lumped model with assumed convection coefficients — the
ratios are robust, the absolute numbers are not.*

---

## 4. Return path across the neck

The only DC ground crossing is **one 0.2 mm F.Cu trace at x = 115.8, running
y 99.5 → 115.0** — 15.5 mm, 38.1 mΩ — with a via at each end into the two B.Cu
pours. That single trace is the entire ground return for the SCD30; the two pours
are otherwise disconnected islands of 566.6 and 811.0 mm².

At I²C edge rates return current follows least *resistance*, so it takes that
trace. The resulting loops:

| Signal | Layer | x | Separation from GND | Loop area |
|---|---|---|---|---|
| /SDA | B.Cu | 114.4 | 1.4 mm lateral + 1.6 mm vertical = 2.13 mm | ~21 mm² |
| /SCL | F.Cu | 113.0 | 2.8 mm coplanar | ~28 mm² |
| /RDY | B.Cu | 111.6 | 4.2 mm lateral + 1.6 mm vertical = 4.49 mm | ~45 mm² |

**For signal integrity this is a non-issue** — 10–20 nH against 1 µs edges at
50 kHz. Route quality is fine.

**For susceptibility it is worth watching**, because those loops sit directly under
the antenna (§1.4) on a bus held up by 45 kΩ. CRC failures that track WiFi
transmission rather than time would point here, and §2.9 is the mitigation.

rev B could also simply put GND on B.Cu between /SDA and /RDY instead of F.Cu. One
layer swap collapses all three loop areas.

---

## 5. Where DESIGN.md disagrees with the files

Mostly stale numbers from earlier revisions rather than wrong reasoning — the board
shrank and the spine changed shape more than once. Two entries change reasoning
rather than just figures, and are marked.

| § | Says | Actually |
|---|---|---|
| **§6.5** | keep the antenna end "clear of copper on both layers" | 43 mm² of B.Cu pour, a GND via and all five traces are inside the keepout — **§2.1, the one that changes an outcome** |
| **D3** | 3.3 V "keeps I²C levels matched" | I²C idles at 3.0 V from the sensor's internal rail regardless of VDD — **reasoning wrong, conclusion right, §2.2** |
| §5 | "Total copper crossing the neck: **2.4 mm**" | **1.0 mm** (5 × 0.2 mm). §6.3a's "halving 2.0 mm to 1.0 mm" is the current one |
| §5 | neck "**6 mm**"; art says "**8 mm wide, 16 mm long**"; "spine is only **5 mm** wide" | **8 mm wide × 10 mm long** (`SPINE_LEN = 10.0`) — three widths and two lengths in one document |
| §6.3 | "Power traces 0.6 mm, signals 0.4 mm" | the +3V3 feed to the SCD30 is **0.2 mm for 63.5 mm**, not only through the neck |
| §6.3a | "VDD drop at 75 mA is **3.6 mV**" | **12.2 mV** (163 mΩ end to end) — still harmless, but 3.4× the quoted figure |
| §6.4 | "C1 and C2 within **5 mm** of J1 pin 1" | C2 is 6.0 mm ✓; **C1 is ~26 mm** of trace away. `gen_pcb.py` deliberately overrides this ("C1 is bulk, so proximity is not critical") — the rule was never updated. No electrical consequence |
| §5 | "13 footprints, **6 vias**" | **8 vias** |
| §5 | header at "SEL 99.00 · PWM 101.54 … VDD 114.24" | 113.86 / 116.40 / 118.94 / 121.48 / 124.02 / 126.56 / **129.10** — from the old 34 mm board |
| §7 | "at 425 mA the LDO dissipates **~0.7 W**" | true instantaneously, but 425 mA is a coincident-peak figure; average WiFi-connected load is ~80 mA → **~0.13 W**. Conclusion unchanged |
| §7 | LDO "**typically** rated 500 mA" | **ME6211C33, 500 mA** — now confirmed from the WEMOS v4.0.0 schematic |
| §8 item 6 | "**9 ×** `lib_footprint_mismatch` warnings are expected" | **1** mismatch (U1) + 12 `lib_footprint_issues` (library paths). §10's "remaining 14 parity items" is exactly right ✓ |
| §2 D10 | body "x 94.4..129.4" | x **95.43..130.50** |
| `gen_pcb.py:5` | "B.Cu = SDA(111.6) RDY(114.4)" | swapped — the code has `SDA_X = 114.4`, `RDY_X = 111.6`. Docstring only |
| `gen_pcb.py:376` | narrowing "from 0.6 to 0.4 mm drops the copper to 2.0 mm" | `W_NECK = 0.2`; copper is 1.0 mm. Stale header comment |

---

## 6. Verified sound in rev A

Recorded so a rev B does not re-litigate settled ground.

- **Pour integrity.** Both filled polygons rasterised at 20 µm and flood-filled:
  each region's B.Cu pour is one connected mass with **zero orphaned islands**
  (559.4 and 806.8 mm²). All six GND vias land on live copper in the right region.
- **GPIO choices**, against the WEMOS v4.0.0 schematic: J3.3 = IO5 → **SCL/GPIO5**,
  J3.4 = IO4 → **SDA/GPIO4**, J2.4 = IO14 → **/RDY on GPIO14**. **None is a
  strapping pin**, and GPIO0/2/15 are left entirely unconnected so the module's own
  boot straps are undisturbed. D9's reasoning holds and is correctly implemented.
- **0.2 mm trace ampacity.** IPC-2221, 1 oz external, 10 °C rise: **~730 mA**. The
  SCD30's 75 mA peak is 10 % of that, at 3.6 mV/mm.
- **ERC and DRC.** ERC 0 electrical violations. DRC with `--schematic-parity`:
  **0 errors, 0 unconnected**, 14 parity items all expected. (Note that the build
  was not *checking* these exit codes — a separate finding, now fixed — but the
  design underneath passes on its own merits.)
- **Courtyards.** All 10 computed in board coordinates: **zero overlaps.** The U2
  override to the header envelope is correct for an 8.5 mm socket.
- **Copper to edge.** Minimum over every track, pad and via: **0.600 mm**. Zone
  fills at exactly 0.300 mm — see §2.4.
- **Annular rings.** Minimum **0.200 mm** at the eight vias (0.8/0.4); 0.35 mm at
  all THT pads. Above PCBWay's 0.15 mm.
- **Drill.** 38 holes; min 0.4 mm PTH, a routine 4:1 aspect on 1.6 mm. NPTH
  correctly designated on the three 2.7 mm mounting holes, with **zero copper
  overlap** and 2.39 mm to the nearest copper.
- **Hole spacing.** Closest pair 1.54 mm edge to edge; closest hole to board edge
  1.40 mm.
- **Acid traps: none.** Every track is axis-aligned except one at 89.6° (`/SCL`
  from R1 to the header); both zone outlines are plain rectangles. Minimum interior
  angle on copper is 90°.
- **Mask slivers: none.** Narrowest web 0.74 mm, between U2 pads 1 and 2. Mask
  expansion is 0.000 mm — KiCad's default, and fabs apply their own swell.
- **Paste.** 1:1 aperture-to-pad on all seven front parts; B.Paste empty, correctly.
  The only wrinkle is that DNP R1/R2/R3 still get apertures, which matters only if
  a stencil is ever cut from these files.
- **Mechanical fit.** D1 Mini spans y 108.29–142.49 (USB clears the edge by
  2.49 mm); SCD30 body y 68.4–91.4, x 95.43–130.50, centred on the board to
  0.03 mm. All three mounting holes reachable with both modules fitted.
- **The custom SCD30 footprint** — 1.7 mm pads, 1.0 mm drill, 0.84 mm pad gaps,
  rectangular pad 1, courtyard on the pads with the body on `Cmts.User` — is clean
  and consistent with the placement, and has been checked against a physical module
  at 1:1.
- **Decoupling topology.** C2 is 6.0 mm from U1 pin 1; C3/C4 are 4–6 mm from U2
  pad 8. The D1 Mini itself carries 10 µF on 3V3 and 10 µF on VBUS.
- **PWR_FLAG and floating pins.** One PWR_FLAG on GND is correct. U1 pin 6 (PWM) is
  an output, explicitly `no_connect`. All nine unused U2 pads are module pins,
  safely unconnected.

---

## 7. Not investigated

- **SCD30 peak-current pulse width.** The 75 mA peak and the 45 kΩ/3.0 V internal
  pull-ups are confirmed from sources quoting Sensirion, but the datasheet PDF
  could not be retrieved during the review, so the *duration* of the measurement
  pulse is unverified — and with it, C1's ability to hold the rail through one.
  Given a 500 mA LDO and 110 µF of local bulk this is not expected to be a problem.
  Worth closing properly before rev B.
- **RF simulation.** §1.4's magnitude is judgement from geometry, not a modelled
  number.
- **Enclosure and orientation**, which `DESIGN.md` §7 correctly identifies as
  dominating the temperature offset in practice.
