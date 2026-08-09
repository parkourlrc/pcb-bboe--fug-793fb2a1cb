#!/usr/bin/env python3
"""Deterministic UUIDs, so the same source always produces the same files.

The generators used uuid.uuid4(), which meant every rebuild produced a
different-but-electrically-identical project. The consequences were not
cosmetic:

  - fab/ is committed, so a no-op rebuild rewrote 28 files with no real change,
    and a genuine change was invisible in the noise.
  - pcbnew orders footprints by KIID when it saves, so random UUIDs reshuffled
    the footprint order, which reshuffled Gerber aperture numbering. Two builds
    of one board produced Gerbers that differed in thousands of lines while
    every coordinate matched.
  - A committed Gerber therefore could not be checked against a rebuild.

uuid5 fixes this: it hashes a namespace and a name, so the same name always
gives the same UUID. Counters are per scope, so adding a track to the board
does not renumber the schematic, and vice versa.

Pass an explicit key wherever one exists (a refdes, a pad number). Those survive
insertions anywhere else in the file, which keeps diffs small; bare counter
calls only stay stable while the surrounding generation order does.
"""

from __future__ import annotations

import uuid

# Derived, not a magic constant: any checkout reproduces it from the project name.
NS = uuid.uuid5(uuid.NAMESPACE_DNS, "fug.bboe.invalid")

# The single sheet's own identity. Arbitrary but fixed; KiCad only requires that
# the schematic and the board agree on it.
SHEET_UUID = "b1f0c4a2-3d6e-4a19-9c2f-5e8a7d0b1234"


def sym_uuid(*, ref: str) -> str:
    """Return the schematic symbol UUID for a refdes.

    Each footprint on the board carries (path "/<sheet>/<symbol>") linking it to
    its schematic symbol. That used to travel between the two generators through
    gen/schmeta.json, written by gen_sch.py and read by gen_pcb.py - a build
    intermediate that existed only because the UUIDs were random and so could not
    be recomputed. Now that they are derived, both generators just call this and
    agree without anything passing between them.

    Refdes are unique per board, which is what makes them a safe key.
    """
    return str(uuid.uuid5(NS, f"schematic/symbol/{ref}"))


class Ids:
    """A scoped, deterministic UUID source. One instance per generator."""

    def __init__(self, *, scope: str) -> None:
        """Start a counter scoped to one generator."""
        self.scope = scope
        self._n = 0
        self._seen = {}

    def __call__(self, *, key: str | None = None) -> str:
        """Return a stable UUID for `key`, or for the next value in this scope.

        Raises:
            ValueError: if `key` has already been used in this scope.

        """
        if key is None:
            self._n += 1
            key = f"#{self._n}"
        full = f"{self.scope}/{key}"
        # A duplicate key would mint one UUID for two objects, which KiCad treats
        # as the same entity - silent and very hard to debug. Fail loudly instead.
        if full in self._seen:
            message = f"duplicate uuid key {full!r}"
            raise ValueError(message)
        self._seen[full] = True
        return str(uuid.uuid5(NS, full))
