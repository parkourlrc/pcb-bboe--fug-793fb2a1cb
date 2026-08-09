# fug — D1 Mini + SCD30 CO₂ Sensor Board

**rev A · 2026-08-08** — marked on the back silkscreen. Letter for identity (ASME Y14.35 practice: A, B, C… skipping I, O, Q, S, X, Z), date for provenance. Bump both together on the next spin.

Design document. Review this before KiCad files are generated.

**Goal:** a small, cheap carrier PCB joining a WEMOS/LOLIN D1 Mini (ESP8266) to a
Sensirion SCD30 CO₂/RH/T sensor over I²C, prioritising *measurement accuracy* over
minimum footprint. Both modules socketed and removable. No extras — status
indication uses the D1 Mini's onboard LED.

---

## 1. Reference data

### 1.1 SCD30 — verified from datasheet v1.0 (May 2020) and Assembly Guide v0.2

| Parameter | Value |
|---|---|
| Module size | 35.0 × 23.0 × 7.0 mm (±0.20) |
| Module PCB thickness | 1.60 mm |
| Weight | 3.4 g |
| Header | 7 pins, **2.54 mm** pitch, Ø1.00 mm, span 6 × 2.54 = **15.24 mm** |
| Header inset | 1.40 mm from edges (dims G, H) |
| Supply | 3.3 – 5.5 V (abs max −0.3 – 6.0 V) |
| Current | 19 mA avg @ 2 s interval; **75 mA max** during measurement |
| I²C VIH | **1.75 – 3.0 V** ← note the 3.0 V *maximum* |
| I²C VIL | −0.3 – 0.9 V |
| I²C pull-ups | **Internal 45 kΩ to 3 V, on-module** |
| Operating range | 0 – 50 °C, 0 – 95 %RH non-condensing |
| CO₂ accuracy | ±(30 ppm + 3 %MV), 400 – 10 000 ppm |
| T accuracy | ±(0.4 °C + 0.023 × (T − 25 °C)) |
| Response time τ63 | CO₂ 20 s · RH 8 s · T > 10 s |
| Lifetime | 15 years |

Pin order (per datasheet Fig. 2): `VDD, GND, TX/SCL, RX/SDA, RDY, PWM, SEL`

**Handedness — Fig. 2 is a TOP view.** This was open item 1 for most of the design and
it is now settled. Fig. 1 gives both views explicitly; rotating its *top* view 90° CW
(pins move to the top edge, hook slots to the right) reproduces Fig. 2 exactly. So
viewed from above with VDD leftmost, the body extends **away from the pin row in +Y**.
In footprint terms (drawn from the top, Y down): pad 1 at minimum X, body at +Y.

An earlier revision of this design had it mirrored. The pads would still have been
electrically correct, but the module would have sat *over the spine and the D1 Mini* —
the exact inverse of the layout's purpose. Caught by cross-checking against a SnapEDA/SnapMagic footprint for the same
module, which agrees with the reading above.

Two constraints from the Assembly Guide that drive the whole layout:

> Only contact pins should be used to mount the sensor. SCD30 should not touch any
> part of the host PCB.

> Mounting Orientation: SCD30 can be mounted facing upwards or downwards.

with standoff `sh ≥ 1 mm` and `sh + hc > hp + 0.5 mm`, where `hc` = 1.55 mm
(module underside component height) and `hp` = host-board component height.

Also relevant — both sensing apertures are on the module's **bottom** face
(datasheet Fig. 1 bottom-view labels "CO₂ sensor opening" and "RH/T sensor
opening"), and the **RH/T opening sits at the pin-header end** of the module.

### 1.2 D1 Mini — verified from KiCad 10 `RF_Module` library

Footprint `WEMOS_D1_mini_light`, symbol `WEMOS_D1_mini`:

| Parameter | Value |
|---|---|
| Header rows | 2 × 8, **22.86 mm (0.9") apart** |
| Pitch / span | 2.54 mm, 7 × 2.54 = **17.78 mm** |
| Board size | 34.2 × 25.6 mm |
| PCB overhang past pins | 8.21 mm at each end, 1.37 mm each side |
| Logic level | 3.3 V |

Pad map (origin at pad 1; row A at x = 0, row B at x = 22.86):

| Pad | Net | Position | | Pad | Net | Position |
|---|---|---|---|---|---|---|
| 1 | RST | (0, 0) | | 16 | TX | (22.86, 0) |
| 2 | A0 | (0, 2.54) | | 15 | RX | (22.86, 2.54) |
| 3 | D0 | (0, 5.08) | | 14 | **SCL/D1** | (22.86, 5.08) |
| 4 | SCK/D5 | (0, 7.62) | | 13 | **SDA/D2** | (22.86, 7.62) |
| 5 | MISO/D6 | (0, 10.16) | | 12 | D3 | (22.86, 10.16) |
| 6 | MOSI/D7 | (0, 12.7) | | 11 | D4 | (22.86, 12.7) |
| 7 | CS/D8 | (0, 15.24) | | 10 | **GND** | (22.86, 15.24) |
| 8 | **3V3** | (0, 17.78) | | 9 | 5V | (22.86, 17.78) |

Useful consequence: **RST/TX are at the antenna end (y = 0); 3V3/5V/GND are at the
USB end (y ≈ 15–18 mm).** All four nets we need cluster at the USB end.

---

## 2. Key decisions

### D1 — Overhang layout, not stacked, not fully supported

Both modules hang off the board edge; the PCB carries only the header footprints
plus a narrow connecting spine.

The Assembly Guide *requires* an air gap under the SCD30 and forbids anything but
the pins bearing load. PCB under the module therefore provides zero mechanical
support — it only traps stagnant air against the down-facing apertures and forms a
conduction path from the ESP8266. Removing it costs nothing and fixes both.

This also makes `sh + hc > hp + 0.5 mm` trivially satisfied: with no components
under the module, `hp ≈ 0`.

Rejected alternatives:
- **Stacked shield** — puts the down-facing apertures directly in the ESP8266's
  rising plume with restricted airflow. Smallest board, worst accuracy.
- **Fully-supported side-by-side** — larger board, no mechanical benefit (see
  above), stagnant gap under the apertures.

**Sensirion do recommend this, explicitly.** An earlier revision of this document
claimed the separation was pure engineering judgment with no backing in the
documentation. That was wrong — it was written before reading the *Design-In
Guidelines* (D1 v0.2), whose §3.2 says:

> Heat sources such as microcontrollers might therefore induce thermal stress on SCD30
> reducing the accuracy. To overcome related performance limitations **the distance
> between SCD30 and heat sources should be as large as possible.**

and adds:

> It is further recommended to **place SCD30 below heat sources** as air convection
> arising from heat sources might heat up the sensor.

So the spine is a direct implementation of a named recommendation. There is still no
*number* — "as large as possible" is the whole specification — so how much board to
spend on it remains judgment. What the guide settles is the direction of that
judgment, and it also independently confirms the vertical-mounting advice in §7
(sensor low, D1 Mini high) as Sensirion's own recommendation rather than ours.

The compensation engine is the complement, not the alternative: §3.2 notes the
residual rise "will affect the humidity and temperature reading" and points to the
interface description for tuning it. Geometry makes the offset small and stable;
firmware removes what's left.

### D2 — Sensor apertures face down; do not invert the module

Sensirion permits either orientation, so this is a free choice. NDIR optics are
gravity-independent, so there is no direct measurement gain from inverting. The
secondary effects all favour apertures-down over a 15-year life: particulates fall
away from the optical path rather than into it, and condensation sheds rather than
pools (RH spec is *non-condensing*).

### D2a — What the separation actually buys

Goal for this board: **CO₂ is the primary measurement; T/RH must also be trustworthy.**
That combination is what justifies the spine, because the three readings are affected
very differently by self-heating:

| Reading | Error from a 3 °C self-heat | Spec | Verdict |
|---|---|---|---|
| Temperature | 3 °C | ±0.4 °C | **7× over spec** |
| Humidity | ~9 %RH | ±3 %RH | **3× over spec** |
| CO₂ | ~7.5 ppm (2.5 ppm/°C) | ±(30 ppm + 3 %MV) | ~14 % of budget |

The RH error follows from the temperature one: at 50 %RH, relative humidity moves
about 3 %RH per °C, so a warm sensor reads dry.

So the spine protects T and RH. **For CO₂ alone it would be over-engineering** — a
single merged rectangle (~34 × 45 mm) with the offset register set would read within a
few ppm of this design. Anyone reusing this layout for a CO₂-only build should delete
the neck and save 18 mm.

### D2b — Other design-in constraints (from the Design-In Guidelines)

Three more requirements from the same document that the *board* cannot satisfy — they
belong to whatever encloses it, and are recorded here so they aren't lost:

- **Isolate from forced air flow (§3.3).** Pressure changes alter the molecule count in
  the optical cavity, so ducts and fan streams cause "increased sensor noise and
  reduced accuracy". Still-air exchange is what you want; a fan blowing across the
  sensor is not. Do not mount this board in a duct or in front of a fan.
- **Keep out of direct sunlight (§3.4).** Sun "might introduce temperature gradients
  and age SCD30 additionally". Shade it.
- **Couple to ambient (§3.1).** Mount close to the enclosure's outer shell with a large
  opening, and keep the enclosure's internal free volume small — both shorten response
  time.

Also confirmed by §2, and relevant to the layout: the RH/T part is an **SHT31 mounted
on the bottom side** of the SCD30's PCB, and **CO₂ diffuses into the cavity from both
the top and the bottom**. So obstructing the underside slows the CO₂ path but does not
block it — whereas the RH/T opening is bottom-only. §3.1 also recommends mounting with
"the bottom side of the sensor facing the host PCB", which is what this design does.

### D3 — 3.3 V supply, no level shifter

SCD30 accepts 3.3 – 5.5 V; running it at 3.3 V off the D1 Mini's regulator keeps
I²C levels matched and avoids level shifting entirely.

### D4 — I²C pull-ups fitted but DNP

This is the subtle one. The SCD30's I²C VIH maximum is **3.0 V**, and the module
carries internal 45 kΩ pull-ups to its own 3 V rail. I²C is open-drain and the
ESP8266 only ever pulls low, so with **no external pull-ups** the bus idles at
exactly 3.0 V — in spec for the SCD30, and comfortably above the ESP8266's ~2.48 V
VIH threshold.

Adding 10 kΩ to 3.3 V pulls the idle level to ≈ 3.25 V (Thévenin of 45 kΩ→3.0 V
against 10 kΩ→3.3 V), which is out of spec. Common in practice, but out of spec.

Against that, 45 kΩ is weak: ≈ 2.3 µs rise into 50 pF versus the 1 µs limit at
100 kHz. On a two-device bus with ~5 cm of trace this is fine — and more so than it
first looked, because Sensirion recommends running the bus at **50 kHz or slower**
(Interface Description §1.1), which doubles the rise-time budget to 2 µs.

**Resolution:** footprint R1/R2 but leave them unpopulated. Zero cost, and they are
there if the bus ever misbehaves or a third device is added later.

**Confirmed on hardware (2026-08-09).** A prototype wiring an SCD30 directly to a
D1 Mini — VDD to 3V3, GND to G, SCL to D1, SDA to D2, four wires and nothing else —
runs the bus reliably with **no external pull-ups at all**. That is electrically the
configuration this board ships, since R1/R2 are DNP, so the reasoning above is no
longer only reasoning. It also rules out the failure this decision risked: if the
internal 45 kΩ were too weak, the symptom would be a bus that does not enumerate,
not one that degrades quietly.

The prototype leaves SEL floating and does not connect RDY, so it does not speak to
D5 or to the RDY routing; and with no C1–C4 it is a *less* decoupled case than the
board, not a different one.

### D5 — SEL tied to GND

Datasheet: "leave floating or connect to GND for selecting I²C". Hard-tie to GND
rather than float, for determinism.

### D6 — RDY routed to a spare GPIO

One extra trace, no components. Lets firmware wait on the data-ready pin instead of
polling over I²C. Firmware may ignore it.

Honest accounting: on a **USB-powered ESP8266 this buys almost nothing.** The bus
traffic it saves is ~0.7 ms per check, and its real use — waking a sleeping MCU —
needs GPIO wake, which ESP8266 deep sleep does not have (wake is GPIO16→RST only).
It stays because it costs **0 mm of board**: the fan needs two F.Cu channel rows
either way and the B.Cu rows hide underneath, so removing RDY would not shorten
anything. It also gains real value if the socket is ever populated with an ESP32,
which *can* wake on a GPIO edge.

Cost is two vias — SDA hops layers in the D1 Mini region to cross it, because RDY is
the only net that must travel from the right end of the SCD30 header to the *left*
column of the D1 Mini (every boot-safe spare GPIO is on that side).

### D7 — GPIO16→RST link (R3), 470 Ω and DNP

The D1 Mini does not connect GPIO16 to RST, so **ESP8266 deep sleep is impossible
out of the box** — timer wake needs that link. R3 provides it.

**470 Ω rather than 0 Ω**, for two reasons that both stem from the D1 Mini having an
onboard reset button:
- Pressing RST with the link closed shorts GPIO16's output straight to GND.
- The CH340 pulls RST low via DTR/RTS to enter the bootloader; if GPIO16 is driving
  high at that moment the two fight, and flashing gets unreliable.

A 470 Ω series resistor limits both to a couple of mA while still pulling RST low
reliably at wake, since RST is a high-impedance input. Left **DNP** — populate only
if you want deep sleep, and remove it if auto-reset misbehaves during flashing.

### D8 — I²C test points (TP1)

A 1×4 through-hole header, **DNP**, ordered **GND · SDA · SCL · 3V3** — ground first,
so it is hard to hook up backwards. Through-hole rather than SMD pads so dupont wires
push in without a steady hand.

This exists to close open item 4: the SCD30 uses clock stretching, the ESP8266's I²C
is historically twitchy about it, and if the bus misbehaves during bring-up you want
to *see* it. Costs nothing — no BOM, no new drill size (1.0 mm is already used by the
SCD30 header), same fab tier, and it sits in blank pour clear of the sensor body.

The pin legend is on **F.Silkscreen**, one label per pad, rotated 90° in the band
directly above the pin row.

It did not start that way, and the first version was wrong in a way worth recording.
The legend was four `Cmts.User` labels stacked *vertically* at x = 117.5 — a layout
for a pin column that does not exist. TP1 is placed at rot 90, so its pads actually
run **horizontally** along y = 101 at x = 117.00 / 119.54 / 122.08 / 124.62. The
labels floated 1–8.5 mm above them across the routing fan, and the net effect was
that the `3V3` label sat nearest pad 1 — which is **GND**. On a header whose entire
purpose is to be probed during bring-up, that is the one mistake that matters: it
would have put 3.3 V where someone expected ground. Caught by noticing the pile-up in
the fab view and checking the pad coordinates against the label coordinates.

Moving the labels onto silk forced three small relocations to clear DRC's silkscreen
check: U1's reference into the overhang, TP1's own reference to the left of pad 1,
and C2's reference below its body. Pin 1 is a rectangular pad, and the order is in
the schematic, so there are now three independent ways to get the orientation right.

### D9 — GPIO2 (D4) deliberately left free

The D1 Mini's onboard LED is on GPIO2, active-low. Nothing on this board connects to
it, and nothing should: the LED's series resistor to 3.3 V doubles as GPIO2's boot
strap, which must be high at reset. RDY was put on D5 (GPIO14) partly for this reason
— D3, D4 and D8 are all strapping pins. If the optional sensor power switch is ever
added, use **D6 (GPIO12)** or **D7 (GPIO13)**, never D4.

Minor: GPIO2 is also UART1 TX, so enabling `Serial1` for debug makes the LED flicker.

### D10 — SCD30 3D model placed from KiCad's own numbers

`lib/SCD30_Sensirion.step` is the manufacturer's file, unmodified. It is authored
with **+Y up** and the part lying in the X–Z plane, origin near the body centre, so
it needs both a rotation and a large offset before it lands on the footprint.

The first attempt at deriving that transform was render-and-measure, and it failed:
~30 s per attempt, and every measurement was corrupted because `kicad-cli pcb render`
auto-fits the camera to the scene, so a model that moved also changed the pixel
scale. Offset gains came back as 1.0 on one probe and 0.35 on the next.

The working method reads the transform instead of inferring it. A STEP export writes
each component as an *assembly reference*: the model's vertices stay in local
coordinates and the entire placement sits in a single `AXIS2_PLACEMENT_3D` that can
be parsed straight out of the file. That is exact, in millimetres, and takes half a
second. Since the map is affine, four probes — baseline plus one unit step per axis —
determine it outright, and the offset that lands pin 1 on the origin is a linear
solve. `gen/probe.py` does this and prints the result in board coordinates.

Model-local geometry, recovered from the STEP's own `CIRCLE` entities:

| Feature | Local coordinates |
|---|---|
| 7 through-holes, r = 0.5, pitch 2.54 | along X at Z = −13.30, X = −14.65 … 0.59 |
| Body | X −16.05…19.02, Y 0…7.00, Z −14.70…8.30 |

Pin 1 is therefore local (−14.65, 0, −13.30), with 1.40 mm of body behind it and
33.60 mm ahead in X, and 1.40 / 21.60 mm in Z — **datasheet Table 6 exactly**. This
is a third independent confirmation of the handedness in §1.1, from Sensirion's own
CAD rather than from a drawing or a third-party footprint.

Result: `(offset (xyz 14.65 -13.3 8.5)) (rotate (xyz -90 0 0))`. Pin 1 lands on the
footprint origin to 0.00 mm and the body to 0.07 mm (the STEP is 35.07 mm long where
the datasheet says 35.00). `rotate +90` would bury the module *below* the board; the
8.5 mm is the female header the module rides on, matching D1's socket assumption.

The model is decoration — the dashed `Cmts.User` outline remains the authoritative
geometry — but it now agrees with that outline, which is the point. It renders white
because the STEP carries no colour information.

---

## 3. Schematic

```
  D1 Mini (U2)                              SCD30 (U1)
  ┌──────────────┐                          ┌──────────────┐
  │ 3V3   pad 8  ├──────────┬───────┬───────┤ 1  VDD       │
  │              │          │       │       │              │
  │ GND   pad 10 ├────┬─────┼───────┼───┬───┤ 2  GND       │
  │              │    │     │       │   │   │              │
  │ SCL/D1 pad 14├────┼─────┼───┬───┼───┼───┤ 3  TX/SCL    │
  │              │    │     │   │   │   │   │              │
  │ SDA/D2 pad 13├────┼─────┼─┬─┼───┼───┼───┤ 4  RX/SDA    │
  │              │    │     │ │ │   │   │   │              │
  │ SCK/D5 pad 4 ├────┼─────┼─┼─┼───┼───┼───┤ 5  RDY       │
  │              │    │     │ │ │   │   │   │              │
  │              │    │     │ │ │   │   │   │ 6  PWM   n/c │
  │              │    │     │ │ │   │   │   │              │
  │              │    │     │ │ │   │   └───┤ 7  SEL       │
  └──────────────┘    │     │ │ │   │       └──────────────┘
                      │     │ │ │   │
              C3 ─────┤     │ │ │   ├───── C1  100 µF bulk
              10 µF   │     │ │ │   │
              C4 ─────┤     │ │ │   ├───── C2  100 nF
              100 nF  │     │ │ │   │
                      │     │ │ │   │
                     GND    │ │ │  GND
                            │ │ │
                       R1 ──┘ │ │      R1, R2 = 10 kΩ to 3V3
                       10k    │ │      *** DNP — see D4 ***
                       R2 ────┘ │
                       10k      │
                                (SEL → GND)
```

**Nets:** `3V3`, `GND`, `SDA`, `SCL`, `RDY` — five across the spine.

---

## 4. Bill of materials

| Ref | Part | Package | Qty | Note |
|---|---|---|---|---|
| U1 | Sensirion SCD30 | module | 1 | Article 1-101625-10 |
| U2 | WEMOS/LOLIN D1 Mini (ESP8266) | module | 1 | |
| J1 | Female header 1×7 | 2.54 mm TH | 1 | SCD30 socket |
| J2, J3 | Female header 1×8 | 2.54 mm TH | 2 | D1 Mini socket |
| — | Male pin strip 1×7 | 2.54 mm | 1 | **Solders into the SCD30 itself** |
| C1 | 100 µF X5R 6.3 V | 1210 | 1 | Bulk at SCD30 VDD — ceramic, see note |
| C2 | 100 nF X7R | 0805 | 1 | Decoupling at SCD30 VDD |
| C3 | 10 µF X7R | 0805 | 1 | Bulk at D1 Mini 3V3 |
| C4 | 100 nF X7R | 0805 | 1 | Decoupling at D1 Mini 3V3 |
| R1, R2 | 10 kΩ | 0805 | 2 | I²C pull-ups — **DNP** |
| R3 | 470 Ω | 0805 | 1 | GPIO16→RST deep-sleep link — **DNP** |
| TP1 | Pin header 1×4 | 2.54 mm TH | 1 | Logic-analyser breakout — **DNP** |
| — | M2.5 mounting hardware | — | 3 | |

0805 chosen throughout for hand assembly. The SCD30 ships bare — the male pin strip
is soldered into the sensor, then plugged into J1.

**C1 is a 1210 ceramic, not an electrolytic.** Low ESR for the 75 mA peaks,
hand-solderable, and no polarity to install backwards. Note that X5R derates hard
with DC bias — a 100 µF 6.3 V part sitting at 3.3 V delivers roughly half its
nameplate value. That is still ample here, but do not expect 100 µF.

---

## 5. Board outline and placement

As built the board is **portrait**, not the landscape first sketched — same topology,
but the spine runs vertically. This lets both modules sit at rotation 0, which keeps
the footprint transforms trivial and the routing orthogonal.

```
        ┌─── SCD30 body 35 × 23 mm, entirely off-board ───┐
        │   apertures face DOWN · ~8.5 mm above board     │
        └───────────────┬─┬─┬─┬─┬─┬─┬────────────────────┘
                        │ │ │ │ │ │ │  J1: 7 × 2.54 = 15.24 mm
   ╔════════════════════╧═╧═╧═╧═╧═╧═╧═══════════════════╗  y 83
   ║  R1 R2 (DNP)   VDD GND SCL SDA RDY PWM SEL         ║
   ║                                                    ║
   ║  C1 (100µF)                              ⌾ H1      ║   SCD30 region
   ║  C2 (100nF)                                        ║   36 × 20 mm
   ╚═══════════════════╗              ╔═════════════════╝  y 103
                       ║   spine      ║   8 mm wide, 16 mm long
                       ║   5 nets     ║   NO pour — 2.4 mm of copper total
   ╔═══════════════════╝              ╚═════════════════╗  y 119
   ║   ○○○○○○○○                      ○○○○○○○○           ║
   ║   J2                              J3               ║   D1 Mini region
   ║        D1 Mini socket, rows 22.86 mm apart         ║   36 × 27 mm
   ║   ⌾ H3      C3   C4                     ⌾ H2       ║
   ╚════════════════════════════════════════════════════╝  y 146
        antenna end overhangs UP into the spine
        USB end overhangs DOWN past the bottom edge
```

**Overall: 36.0 × 57.0 mm**, two-layer, 1.6 mm FR4, 13 footprints, 6 vias. Well
inside every fab's 100 × 100 mm price break.

### Layer allocation

The spine carries five nets through a 6 mm neck, split across both layers so the
one unavoidable crossing is free:

| Layer | Nets (x position in spine) |
|---|---|
| F.Cu | VDD 110.2 · SCL 113.0 · GND 115.8 |
| B.Cu | RDY 111.6 · SDA 114.4 |

With U1 at rot 180 the header order reverses to
`SEL 99.00 · PWM 101.54 · RDY 104.08 · SDA 106.62 · SCL 109.16 · GND 111.70 · VDD 114.24`.
That change is a net win for routing: B.Cu now needs **no crossing at either end**, so
the via pair SDA previously used in the D1 Mini region is gone. The one crossing that
remains is VDD over SCL near the header, resolved by putting VDD on B.Cu for 4 mm
between its pad and the spine.

Total copper crossing the neck: **2.4 mm** of trace width, against 8 mm of FR4.

The convergence from the 15.24 mm header into the 8 mm neck ("the fan") needs only
**two channel rows, not one per net** — F.Cu and B.Cu channels can share a y, because
different layers can't short. SCL and RDY both turn at y=100; VDD and SDA both turn at
y=101.5. The ordering rule (rightmost target turns highest) applies per layer, so both
pairs are legal. An earlier revision stacked all four at separate heights and wasted
5 mm doing it.

**Why a crossing is unavoidable:** the SCD30's header order is SCL, SDA, RDY, but on
the D1 Mini the I²C pins (D1/D2) are in the *right* column while every boot-safe
spare GPIO — D5/D6/D7 — is in the *left* column. So RDY must end up on the opposite
side from SDA/SCL no matter how the spine is ordered. RDY is routed straight through
on B.Cu, and SDA takes a via pair in the D1 Mini region to hop over it.

RDY lands on **D5 (GPIO14)**, chosen because D3/D4/D8 are boot-strap pins and TX/RX
are the programming UART.

### Orientation of the D1 Mini

The antenna end faces the spine and the USB end faces outboard. This is a
deliberate trade:

- *For:* the USB cable exits away from the sensor, so it never runs under the
  down-facing apertures or disturbs airflow there. USB gets used constantly;
  this matters daily.
- *Against:* the D1 Mini's PCB extends 8.21 mm past its pins, so the antenna
  region sits over roughly half the spine.
- *Mitigation:* the spine is only 5 mm wide and sits ~9 mm below the antenna, so
  there is very little copper under it. Keep the spine free of any pour (§6).

Lengthening the spine to 15 mm serves both goals at once — more antenna clearance
*and* more thermal separation. It is the cheapest knob on the board; increase it
further if the outline permits.

### Thermal note

The RH/T aperture is at the pin-header end of the module — i.e. the part most
sensitive to your board's heat is the part nearest the D1 Mini. The spine length is
the main mitigation. Mounting the finished board **vertically, SCD30 end low, D1
Mini end high** is worth more than any layout tweak, since convection then carries
ESP8266 heat straight up and away.

---

### Board width is set by centring the sensor

The board is 36 mm wide, and nothing on it needs that: the D1 Mini is 25.6 mm and the
SCD30 header spans 15.24 mm. The width exists so the **sensor can be centred**.

Pad 1 sits 16.1 mm from the module's body centre (1.40 mm inset from a 35.00 mm
edge). Centring the body on the board therefore forces pad 1 to sit
`BOARD_W/2 − 16.1` mm from the right edge — a fixed consequence of the module's own
geometry, independent of where the board is placed:

| Board width | Pad 1 → right edge | Copper → edge | Verdict |
|---|---|---|---|
| 34 mm | 0.90 mm | **0.05 mm** | not manufacturable |
| 35 mm | 1.40 mm | 0.55 mm | pad fine, but the silk pin-1 bracket overhangs |
| **36 mm** | **1.90 mm** | **1.05 mm** | comfortable, bracket clears by 0.28 mm |

At 34 mm the module was 1.10 mm left of centre. That was not a placement mistake — it
was the only legal position. `BOARD_W` and `BOARD_CX` in `gen_pcb.py` now derive the
outline, both zones and U1's x, so the whole board stays symmetric about one number.

Net area still fell: 34 × 63 = 2142 mm² before the neck was shortened, 36 × 57 =
2052 mm² now.

---

## 6. Layout rules

1. **No copper pour across the spine.** Route the five nets as discrete traces and
   nothing else. Conduction through 4–5 thin traces is ~0.003 W/K — negligible —
   whereas a poured spine hands the sensor a thermal bridge for free.
2. ~~No ground pour under or near the SCD30 header.~~ **Revised during layout.**
   Each end region now carries a B.Cu GND pour, joined by that single F.Cu trace
   across the spine. Reasoning: the rule as first written conflated two things. The
   thermal bridge that matters is the *spine* — that is the only conduction path
   from the ESP8266, and it stays pour-free. A pour in the SCD30 end region sits at
   ambient and has nothing to conduct; meanwhile the sensor overhangs into free air,
   so there is no copper under it either way. Against that, the pour buys a proper
   low-impedance I²C return path and removes seven awkward GND routes. The thermal
   cost is nil, so the pour wins.
3. Power traces 0.6 mm, signals 0.4 mm. Voltage drop is a non-issue (75 mA over
   20 mm of 0.5 mm trace ≈ 1.4 mV); this is purely for robustness.
3a. **Through the neck, all five traces narrow to 0.2 mm** — a thermal decision, not
   an electrical one. Copper carries 73–88 % of the neck's conduction (2.80 mW/K of
   a 3.18–3.82 mW/K total), so trace width is the cheapest dial on the board:
   halving 2.0 mm of copper to 1.0 mm cuts total conduction **37–44 %** for free.

   0.2 mm rather than finer, for three independent reasons that agree: PCBWay's
   6/6 mil tier floors at 0.1524 mm (31 % margin); `min_track_width` is already
   0.2 mm, so nothing has to be loosened; and VDD drop at the SCD30's 75 mA peak is
   3.6 mV against a 745 mA rating. Going to the 0.16 mm floor buys ~7 more points
   and spends all three margins.

   The range on the FR4 share is real: heat travels *along* the neck, where FR4 is
   ~0.8 W/m·K in-plane, not the 0.3 W/m·K through-plane figure an earlier revision
   of this document assumed. Copper dominates on either number, so the conclusion
   holds — but the FR4 share is likelier 27 % than 12 %.

   Caveat: this reduces *neck conduction*, not measured self-heating. Air and
   radiation still couple the two ends across the 10 mm gap, and that path is
   unquantified here.
4. C1 and C2 within 5 mm of J1 pin 1, on the same side.
5. Keep the region under the D1 Mini's antenna end clear of copper on both layers.
6. Mark **pin 1 of J1 unambiguously** on silkscreen — see §8.
7. Route SDA/SCL as a pair, keep them short, avoid running them under C1.

---

## 7. Firmware notes

- I²C on `D1` (GPIO5, SCL) and `D2` (GPIO4, SDA) — the ESP8266 defaults. Address
  **0x61**. Data is CRC-8 protected (poly 0x31, init 0xFF, no reflection, no final
  XOR).

All of the following is now **verified** against the SCD30 Interface Description
v1.0 – D1 (May 2020) §1.1, which resolves open item 4.

- **Bus speed: 100 kHz maximum, but Sensirion recommends 50 kHz or slower.** Use
  `Wire.setClock(50000)`. The 100 kHz figure repeated everywhere is the ceiling, not
  the recommendation.
- **Clock stretching: 30 ms in normal write- and read-frames, up to 150 ms once per
  day** during internal calibration. Note this is **30 ms, not the 12 ms** that a lot
  of forum and library documentation quotes — that number is wrong for the SCD30.
  Stretching "is necessary to start the microcontroller and might occur before every
  ACK", so it is not confined to the data phase.
- **`Wire.setClockStretchLimit(200000)` — the argument is microseconds**, so this is
  200 ms. Current ESP8266 cores default to `150000L`, i.e. exactly 150 ms, which
  *equals* the worst case rather than exceeding it — no margin at all on the
  once-a-day calibration stretch. Older cores (pre-2018) defaulted to **230 µs**,
  which is 130× short of the routine 30 ms and fails immediately. Setting 200000
  explicitly is correct on every core version and costs nothing.
- **The SCD30 does not support the repeated start condition.** A read is: write the
  command, **STOP**, wait **> 3 ms**, then a fresh **START** for the read frame. In
  Arduino terms that means `Wire.endTransmission()` with the default `true`, never
  `endTransmission(false)`. A driver that uses repeated start — a common pattern, and
  what several generic I²C helpers do by default — will not work with this sensor.
- **Boot-up time is < 2 s.** Do not talk to the sensor immediately after power-on.
  This matters at cold start only: with R3 fitted, deep sleep resets the ESP8266 but
  the SCD30 stays powered and keeps measuring, so after a wake you should poll
  data-ready (0x0202) rather than assume a fresh reading is waiting.
- **Set the temperature offset — this matters more than the spine does.** It is
  Sensirion's own prescribed remedy (footnote 7), and it is what actually makes T/RH
  trustworthy. Procedure:
  1. Assemble the board and run it in its final enclosure and orientation, doing
     whatever it will normally do (WiFi on, normal reporting interval). The offset
     depends on the *installed* thermal environment, not the bare board.
  2. Let it reach steady state — at least 1 hour, ideally 2–3.
  3. Compare the SCD30's temperature against a reference thermometer in the same air.
  4. Write the difference to the temperature offset register
     (`setTemperatureOffset()` in the common libraries). The value is stored in the
     sensor's non-volatile memory and survives power cycles.
  5. Re-check RH afterwards; it is derived at the corrected temperature and should
     fall back into spec once T is right.

  What the offset **cannot** fix is a *varying* offset — heating that changes with
  WiFi duty cycle or ambient conditions. That is precisely what the spine buys: not
  zero self-heating, but a small and stable one that a single constant can correct.
  Geometry and firmware do different halves of the job.
- **Recalibrate after assembly.** The Assembly Guide recommends this to compensate
  minor mechanical stresses from mounting. Either do a forced recalibration (FRC)
  against outdoor air at ~420 ppm, or enable ASC.
- If ASC is enabled it needs regular exposure to ~400 ppm fresh air to work; the
  datasheet warns that sustained exposure below 400 ppm causes drift.
- Consider a longer measurement interval and WiFi power saving. Both cut average
  self-heating, which is the dominant error source in this design.

### Power budget

| Rail | Load |
|---|---|
| ESP8266 idle | ~70–80 mA |
| ESP8266 WiFi TX peak | ~350 mA |
| SCD30 average | 19 mA |
| SCD30 peak | 75 mA |
| **Worst case combined** | **~425 mA** |

The D1 Mini's onboard LDO is typically rated 500 mA, so worst case fits — but not by
much, and the peaks coincide unpredictably. This is what C1 is for. Note also that
at 425 mA the LDO dissipates ~0.7 W dropping 5 V → 3.3 V, which is itself a heat
source on the D1 Mini; another argument for the spine.

---

## 8. Open items — resolve before fab

| # | Item | Status |
|---|---|---|
| 1 | ~~SCD30 pin-1 end and mirroring.~~ **RESOLVED** — Fig. 1's top view rotated 90° CW reproduces Fig. 2, so Fig. 2 is a top view: body at +Y from the pin row with VDD leftmost. Footprint corrected; U1 now placed at rot 180 to keep the overhang pointing away from the D1 Mini. Independently confirmed twice: by the SnapEDA footprint, and by the hole positions inside Sensirion's own STEP (see D10). | **Resolved** |
| 2 | ~~Placement of the 15.24 mm pin span along the 35 mm edge.~~ **Confirmed** — G = H = 1.40 mm, row starts 1.40 mm from the short edge leaving 18.36 mm beyond. SnapEDA agrees (their body outline is drawn 0.8 mm oversized in X; ours follows the datasheet). | Resolved |
| 3 | ~~No SCD30 footprint in KiCad 10.~~ **Done** — `fug:SCD30_Module_1x07_P2.54mm` created: 1×7, 2.54 mm, Ø1.0 mm drill, rect pad 1, body outline on `Cmts.User`. | Done |
| 4 | ~~Clock stretching limit and 100 kHz maximum — confirm against the SCD30 Interface Description.~~ **RESOLVED** — verified against Interface Description v1.0 – D1 §1.1: 100 kHz ceiling but 50 kHz recommended; stretching 30 ms normal / 150 ms once daily (**not** the widely-quoted 12 ms); `setClockStretchLimit` takes µs and current cores default to exactly 150 ms, which has zero margin. Also surfaced two constraints that were not in this document at all: **no repeated start**, and **> 3 ms** between the command write and the read frame. See §7. | **Resolved** |
| 5 | D1 Mini board width quoted as 25.6 mm by vendor docs, 25.4 mm elsewhere. Irrelevant to the footprint (pins are what matter) but affects the overhang drawing. | Cosmetic |
| 7 | **Solder paste is applied to the DNP parts.** `fab/fug-F_Paste.gtp` has 14 flashes — every SMD pad on the board, including R1/R2/R3's six. `kicad-cli export gerbers` has no option to exclude DNP from paste (its `--hdnp`/`--sdnp`/`--cdnp` flags only affect *fab* layers). Consequence is cosmetic: with no part placed, the paste reflows into two separate bumps on each 0805, and the ~0.7 mm pad gap is far too wide to bridge. Either tell the assembler, or accept it — the bumps make the pads easier to populate later if the pull-ups are ever wanted. | Cosmetic |
| 6 | 9 × `lib_footprint_mismatch` DRC warnings are **expected**: U2's courtyard is deliberately overridden to its header envelope and its body silk stripped (see below), and several refdes were nudged. The board copies legitimately differ from the library. | Expected |

| 8 | ~~The SCD30 footprint had never met a physical module.~~ **RESOLVED (rev A)** — a real SCD30 was laid on `fab/footprint-check-1to1.pdf` printed at 1:1 and matches. This is the only check that can catch an error shared by both of its sources: the footprint was derived from the datasheet and cross-checked against Sensirion's STEP, so a mistake present in both would have survived every other test in this document. | **Resolved** |

Item 1 is the one that can waste a PCB order. The footprint carries a strong pin-1
marker (rectangular pad 1, silk bracket, and a "1" legend) plus the module outline on
`Cmts.User`, so the intended orientation is obvious during assembly. As of rev A the
geometry is confirmed against hardware (item 8), which leaves orientation-at-assembly
as the remaining way to get it wrong.

---

## 9. Deliberate deviations from stock footprints

Two board-side overrides are intentional, and they are why DRC reports
`lib_footprint_mismatch`:

**U2 courtyard reduced to its header envelope.** The stock `WEMOS_D1_mini_light`
courtyard covers the whole 34 × 26 mm module body, which spans nearly the entire
lower region and makes every component and mounting hole there look like a
collision. But the module is *socketed* — it sits ~8.5 mm above the board on female
headers. The real board-surface keep-out is the header, not the elevated body. The
courtyard is therefore set to the pad envelope + 1.6 mm. (The same reasoning is
baked into the SCD30 footprint from the start: courtyard around the pads, body on
`Cmts.User`.)

**U2 body silk stripped.** The stock footprint draws the module outline on
F.Silkscreen. Because this module deliberately overhangs both board edges, that
outline crosses Edge.Cuts and would print off the board. It is replaced with small
`D1 Mini` / `ANT` / `USB` orientation legends.

Mounting-hole courtyards are also stripped; `missing_courtyard` is set to ignore, and
an M2.5 screw head clears a module mounted 8.5 mm up.

---

## 10. Build and verify

Generators live in `gen/`. The board is produced from scripts rather than by hand so
geometry is derived, not typed:

```
./gen/fug.py
```

which regenerates footprint → schematic → board, fills the copper zones, runs ERC,
DRC and seven checks of its own, and writes `fab/`. Current status: **ERC 0 violations,
DRC 0 errors, 0 unconnected items**, plus the 9 expected `lib_footprint_mismatch`
warnings and the 14 expected schematic-parity items.

Those expected warnings are not merely documented here — `EXPECTED_DRC_WARNINGS` in
`gen/fug.py` asserts them, so a build fails on any error *and* on any change to the
warning counts. Without that, `--exit-code-violations` alone would fail every build:
DRC exits 5 on this board, with 23 warnings and zero errors.

DRC runs with **`--schematic-parity`**, which is not the default and was not being run
for most of this project's life. It compares the board against the schematic netlist
and caught three things nothing else did:

- **R1/R2 were swapped.** The board had R1 on SCL and R2 on SDA; the schematic had
  them the other way round. Electrically harmless — both are identical 10 kΩ
  pull-ups — but it meant editing "the SDA pull-up" in the schematic would have
  changed the SCL one on the board. Schematic now follows the board's physical order.
- **No footprint carried a real DNP flag.** R1/R2/R3 were marked do-not-populate only
  by the string `" DNP"` appended to the value — a human convention. The board
  footprints had `(attr smd)` with no `dnp`, so `export pos` listed them and an
  assembler working from the position file would have fitted them. For R1/R2 that is
  a spec violation, not an inconvenience: see D4. They now carry `(attr smd dnp)`,
  the values are plain `10k` / `470`, the BOM has a real `DNP` column, and pos export
  passes `--exclude-dnp`.
- **TP1 was not DNP in the schematic** even though D8 specifies it as unpopulated.

The remaining 14 parity items are expected: 10 are pads the schematic leaves
unconnected (it names them `unconnected-(U2-A0-Pad2)` and the board simply has no
net — same thing), 3 are the mounting holes, which have no symbol by design, and 1 is
U1's `MPN` field not being copied onto the footprint.

Two further checks exist because DRC does not cover what they test at all:

- **`gen/checksilk.py` — silk containment.** Silkscreen outside `Edge.Cuts` is
  clipped by the fab and never printed. DRC's silk rules check *clearance* against
  pads and other silk, not *containment*, so this fails silently. It found two live
  cases: U1's `1` pin-1 legend at x = 130.60 against a 130 mm edge, and U2's
  reference at y = 149.50 against a 146 mm edge — meaning the D1 Mini had no printed
  refdes at all. Both were visible in the fab view as text floating outside the
  outline, and both had survived several rounds of "DRC is clean".
- **`gen/checklabels.py` — does each label name the thing it sits next to?** Two
  rules. *Ownership*: a reference designator must be nearer its own footprint's pads
  than any other part's. *Net*: a label whose text names a net (`SDA`, `3V3`, …) must
  have a pad of that net as its nearest pad — and "nearest" prefers a pad the label
  lines up with, because a legend row is read by alignment, not raw proximity.
  Verified by re-injecting the original TP1 legend bug: it flags all four labels,
  including `3V3` whose nearest pad was `TP1.1` — GND — at 1.01 mm.
  It then found one live case: U1's reference sat in open copper 12.9 mm from its own
  pads and 11.1 mm from C1's. The `Cmts.User` body outline that made it *look* owned
  is a comment layer and is not printed.
- **`gen/probe.py` — 3D model placement.** See D10.

- **`gen/checkzones.py` — is every copper zone actually filled?** A zone with no
  `filled_polygon` draws its outline in the editor, passes ERC and DRC, and exports
  Gerbers with no copper in it: B.Cu drops from 2059 draw operations to 57, both
  ground pours gone. It is easy to reach, because `kicad-cli` cannot fill zones and
  `fug.py board` on its own therefore leaves them empty — which is how an unfilled
  board once reached a commit. Three assertions, not one: the expected zones exist,
  each is filled, and each is filled on *every* layer it is drawn on.
- **`gen/checkkeepout.py` — does copper stay out of the keepouts?** KiCad's own DRC
  does not check this at all: a rule area with everything `not_allowed` injected over
  the whole D1 region produced zero violations from `kicad-cli pcb drc
  --severity-all`, and `gen/fill.py` ignores the footprint keepout too. On this board
  the keepout is the D1 Mini's antenna clearance, so copper inside it detunes the
  radio and nothing else would ever say so. rev A's known intrusions are recorded in
  the check itself; see `REV-B.md` §2.1.

These checks exist because most defects found by review in this project have been
*placement or legibility* faults, not netlist or clearance faults — the categories
ERC and DRC already cover. A label 2 mm from the wrong part is electrically perfect.

The other recurring shape is a check that reports success without checking, and each
of these is written against it. Every check asserts that the thing it inspects is
*present* before comparing it — a board with no zones, no footprints or no outline
fails rather than passing vacuously — and none takes its expected value from the
thing under test. The expected-warning baselines above are asserted in `gen/fug.py`
rather than only described here, so a changed count fails the build.

Two gotchas worth recording, both cost real time:

- **`kicad-cli` cannot fill zones.** Without a fill, every GND pad reads as
  unconnected. `gen/fill.py` does it via `pcbnew` (which needs a `wx.App()` created
  before import, or `LoadBoard` silently returns `None`).
- **Layer names in files are the canonical ones**, not the UI aliases — `Cmts.User`,
  not `User.Comments`. The footprint editor tolerates the alias; the board loader
  rejects the file outright with only "Failed to load board".

KiCad 10 native formats: board `20260206`, schematic `20260306`, footprint `20260206`.

---

## 11. Sources

- [Sensirion SCD30 Datasheet v1.0, May 2020](https://sensirion.com/media/documents/4EAF6AF8/61652C3C/Sensirion_CO2_Sensors_SCD30_Datasheet.pdf)
- [Sensirion SCD30 Handling and Assembly Guide v0.2, Feb 2019](https://sensirion.com/media/documents/6E0DB3D9/616534F2/Sensirion_CO2_Sensors_SCD30_Assembly_Guideline.pdf)
- [Sensirion SCD30 Design-In Guidelines D1 v0.2, Feb 2019](https://sensirion.com/media/documents/84D49268/616536CB/Sensirion_CO2_Sensors_SCD30_Design-In_Guidelines_D1.pdf)
  — the thermal, airflow and sunlight recommendations
- [Sensirion SCD30 STEP file](https://sensirion.com/media/documents/E9438033/61653143/Sensirion_CO2_Sensors_SCD30_POD_STEP_File.zip)
  — `lib/SCD30_Sensirion.step`, the manufacturer's own 3D model
- KiCad 10.0.0 `RF_Module.pretty/WEMOS_D1_mini_light.kicad_mod` and
  `RF_Module.kicad_sym` (local install)
- SnapEDA/SnapMagic `MODULE_SCD30` footprint — used only
  to cross-check handedness. **Their model files are deliberately not redistributed
  here**: the SnapMagic licence permits distributing boards and board designs built
  with the Models, but clause (a) forbids making the Model files themselves available
  to third parties. The 3D model in `lib/` is Sensirion's own instead.
- [LOLIN D1 Mini specifications](https://www.espboards.dev/esp8266/d1-mini/)
