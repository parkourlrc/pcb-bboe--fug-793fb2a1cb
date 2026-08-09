# vendor/

Third-party files this project depends on. Nothing in here is authored by this
project.

Two different things live here, handled two different ways:

| | What | Committed? |
|---|---|---|
| `SCD30_Sensirion.step` | Sensirion's 3D model, 6.7 MB | no — `./vendor/fetch.sh` |
| `kicad-libs/` | 7 stock KiCad symbols + 6 footprints, 39 kB | yes |

`gen/fug.py` calls `fetch.sh` automatically, so a normal build needs no
separate step.

---

## kicad-libs/

The generators need geometry from KiCad's standard libraries, which used to mean
a full KiCad install just to run `gen_sch.py` or `gen_pcb.py` — a 2 GB dependency
for seven symbols and six footprints.

Vendoring the libraries whole isn't viable either: `Connector_Generic` alone is
6.8 MB because it carries every generic connector from 1×01 to 1×40, and the four
symbol libraries come to 10 MB together. So `extract-kicad-libs.py` subsets out
only what's referenced — **10 MB → 39 kB** — and that subset is committed.

The effect: **generating the board needs nothing but stock Python.** Filling
zones, running ERC/DRC and exporting fab outputs still need KiCad, because those
are real computation and file-format correctness rather than data lookup.

```sh
./vendor/extract-kicad-libs.py           # re-extract from your KiCad install
./vendor/extract-kicad-libs.py --check   # verify the committed copies match
```

`fug.py vendor` runs `--check` when KiCad is present, so the subset can't silently
drift from the install everything else is validated against.

What's included:

| Library | Parts |
|---|---|
| `Device` | `C`, `R` |
| `power` | `+3V3`, `GND`, `PWR_FLAG` |
| `RF_Module` | `WEMOS_D1_mini` (symbol), `WEMOS_D1_mini_light` (footprint) |
| `Connector_Generic` | `Conn_01x04` |
| `Capacitor_SMD` | `C_0805_2012Metric`, `C_1210_3225Metric` |
| `Resistor_SMD` | `R_0805_2012Metric` |
| `MountingHole` | `MountingHole_2.7mm_M2.5` |
| `Connector_PinHeader_2.54mm` | `PinHeader_1x04_P2.54mm_Vertical` |

### Attribution

These files come from the [KiCad
Libraries](https://gitlab.com/kicad/libraries), © the KiCad Librarian Team and
contributors, licensed **CC BY-SA 4.0** with the [KiCad library
exception](https://www.kicad.org/libraries/license/). They are unmodified apart
from having unused parts removed. Redistributed here under those terms.

Worth being precise about the exception, because it cuts one way and not the
other: it waives ShareAlike for a *design that uses* the libraries — which is
why a board built with them can carry any licence at all — but **explicitly not
for redistributing the library files**, which is what this directory does. In
KiCad's own words, redistributed collections "must be shared under the same
license agreement".

That would normally force a licence boundary inside the repo. It doesn't here:
`fug` is itself CC BY-SA 4.0, so the terms coincide.

---

## SCD30_Sensirion.step

Sensirion's own STEP model of the SCD30 module, used as the 3D body for the
`SCD30_Module_1x07_P2.54mm` footprint.

| | |
|---|---|
| Source | [Sensirion SCD30 product page](https://sensirion.com/products/catalog/SCD30) → *STEP file SCD30* |
| Direct | `https://sensirion.com/media/documents/E9438033/61653143/Sensirion_CO2_Sensors_SCD30_POD_STEP_File.zip` |
| Archive member | `Sensirion_CO2_Sensors_SCD30_POD_STEP_File.step` |
| Size | 7,015,230 bytes |
| SHA-256 | `631817923aa10cb08566c3675760788406ec6e4b6507609176557cf0bce6c2fc` |

The archive is ~1.4 MB; the extracted STEP is 6.7 MB, which is most of why it
isn't committed. The other reason is that it's Sensirion's to distribute.

### Why the hash is pinned

The footprint's 3D placement is not eyeballed — `gen/probe.py` solves it from
this model's own geometry, reading the seven Ø1.0 mm pin holes out of the STEP's
`CIRCLE` entities to locate pin 1 at local `(-14.65, 0, -13.30)`. That same
geometry independently confirmed the footprint's handedness against datasheet
Table 6.

So the model is an *input to the design*, not decoration. A silently different
revision could shift the sensor body without any check failing. If Sensirion
republishes and the hash stops matching, that is a thing to look at rather than
route around: re-run `python3 gen/probe.py --derive` and confirm pin 1 still
lands where the footprint expects.

### Doing it by hand

If the direct link rots, download *STEP file SCD30* from the product page's
Downloads section, unzip it, and save the `.step` as
`vendor/SCD30_Sensirion.step`. Then check it:

```sh
shasum -a 256 vendor/SCD30_Sensirion.step
```

### If you'd rather not

The model is cosmetic to the *manufactured board* — it affects the 3D viewer,
the STEP export and the 3D viewer, and nothing on any copper,
silkscreen or drill layer. Gerbers built without it are identical. The build
skips the 3D placement check and reports that it did, rather than passing
quietly.
