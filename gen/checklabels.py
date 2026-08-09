#!/usr/bin/env python3
"""Check that every silkscreen label actually names the thing it sits next to.

Two failure modes have bitten this board, and DRC scores neither, because a label
2 mm from the wrong part violates no clearance rule:

  1. TP1's pin legend was laid out for a vertical pin column that does not exist,
     leaving the "3V3" label nearest the GND pad.
  2. R1's reference sat midway between R1 and R2, as close to R2's pads as its own.

So test both directly:

  OWNERSHIP  - a reference designator must be nearer its own footprint's pads than
               any other footprint's, by a clear margin.
  NET        - a label whose text names a net ("SDA", "3V3", ...) must have a pad
               of THAT net as its nearest pad. This is the semantic check: it does
               not care which footprint the pad belongs to, only that the copper
               under the label carries what the label claims.
"""

from __future__ import annotations

import operator
from pathlib import Path

import geom
import paths
from geom import SILK_LAYERS as SILK
from geom import Point, to_board
from sexp import Symbol, findall, parse

# What this board carries. See inventory() for why asserting the count matters.
# Update deliberately when the design changes.
EXPECTED_REFDES = 10
EXPECTED_LABELS = 17
EXPECTED_PADS = 44

# label text -> the net it claims. SEL is tied to GND (D5); PWM is left floating.
EXPECT = {
    "GND": "GND",
    "SDA": "/SDA",
    "SCL": "/SCL",
    "3V3": "+3V3",
    "VDD": "+3V3",
    "RDY": "/RDY",
    "SEL": "GND",
    "PWM": "",
}

# A legend row is read by ALIGNMENT, not raw proximity: four labels at the header
# pitch sitting directly above four pads unmistakably name those pads, even if
# some unrelated pad happens to sit nearer diagonally. Half a pad pitch is a
# generous "lines up with" while still excluding the neighbouring column.
ALIGN_TOL_MM = 0.6

Pad = tuple[str, str, Point, str]  # refdes, pad number, position, net
Label = tuple[str, Point, str | None]  # text, position, owning refdes

# Flag only when another part's pads are strictly NEARER than the labelled part's
# own. A ratio test punishes large modules unfairly: U2's reference sits in the
# middle of the D1 Mini, 11.4 mm from its own two outer pad columns, which is
# correct and conventional even though R3 is only 14.4 mm away.


def _footprint_pads(*, footprint: list, ref: str, origin: Point, rotation: float) -> list[Pad]:
    """Every pad of one footprint, in board coordinates."""
    out = []
    for pad in findall(node=footprint, key=Symbol("pad")):
        at = geom.at_of(node=pad)
        if at is None or len(pad) < 2:  # ruff: ignore[magic-value-comparison] - (pad "number" ...)
            continue
        out.append((
            ref,
            str(pad[1]),
            to_board(local=at[0], origin=origin, rotation=rotation),
            geom.net_of(node=pad),
        ))
    return out


def _silk_text(*, node: list) -> str | None:
    """Return the string a silk text node displays, fp_text or property."""
    if not node:
        return None
    head = str(node[0])
    if head == "fp_text" and len(node) > 2:  # ruff: ignore[magic-value-comparison] - (fp_text user "text" ...)
        return str(node[2])
    if head == "property" and len(node) > 2:  # ruff: ignore[magic-value-comparison] - (property "Name" "value" ...)
        return str(node[2])
    return None


def _footprint_silk(
    *, footprint: list, ref: str, origin: Point, rotation: float
) -> tuple[list[tuple[str, Point]], list[Label]]:
    """Split one footprint's visible silk into (reference designators, labels)."""
    refs: list[tuple[str, Point]] = []
    labels: list[Label] = []
    for key in ("property", "fp_text"):
        for node in findall(node=footprint, key=Symbol(key)):
            at = geom.at_of(node=node)
            if at is None or not geom.layers_of(node=node, keep=SILK) or geom.is_hidden(node=node):
                continue
            position = to_board(local=at[0], origin=origin, rotation=rotation)
            if key == "property" and len(node) > 1 and str(node[1]) == "Reference":
                refs.append((ref, position))
                continue
            text = _silk_text(node=node)
            if text is not None:
                labels.append((text, position, ref))
    return refs, labels


def load() -> tuple[list[Pad], list[tuple[str, Point]], list[Label], set[str]]:
    """Parse the board into (pads, reference designators, labels, visible refs)."""
    board = parse(text=Path(paths.PCB).read_text(encoding="utf-8"))[0]
    pads: list[Pad] = []
    refs: list[tuple[str, Point]] = []
    labels: list[Label] = []
    visible: set[str] = set()

    if not isinstance(board, list):
        return pads, refs, labels, visible

    for footprint in findall(node=board, key=Symbol("footprint")):
        at = geom.at_of(node=footprint)
        ref = geom.property_of(node=footprint, name="Reference")
        if at is None or ref is None:
            continue
        origin, rotation = at
        pads.extend(_footprint_pads(footprint=footprint, ref=ref, origin=origin, rotation=rotation))

        own_refs, own_labels = _footprint_silk(footprint=footprint, ref=ref, origin=origin, rotation=rotation)
        refs.extend(own_refs)
        labels.extend(own_labels)
        if own_refs:
            visible.add(ref)

    labels.extend(_board_labels(board=board))
    return pads, refs, labels, visible


def _board_labels(*, board: list) -> list[Label]:
    """Board-level silk text, which carries no footprint transform."""
    out: list[Label] = []
    for node in findall(node=board, key=Symbol("gr_text")):
        at = geom.at_of(node=node)
        if at is None or not geom.layers_of(node=node, keep=SILK) or len(node) < 2:  # ruff: ignore[magic-value-comparison]
            continue
        out.append((str(node[1]), at[0], None))
    return out


def dist(*, a: Point, b: Point) -> float:
    """Euclidean distance between two board points, in mm."""
    return geom.distance(a=a, b=b)


def _check_ownership(*, pads: list[Pad], refs: list[tuple[str, Point]], visible: set[str]) -> list[str]:
    """Every reference designator must sit nearest its own part's pads."""
    bad = []
    for ref, p in refs:
        own = [dist(a=p, b=q) for r, _, q, _ in pads if r == ref]
        # only parts that actually print a refdes can be confused with this one
        oth = sorted((dist(a=p, b=q), r) for r, _, q, _ in pads if r != ref and r in visible)
        if not own or not oth:
            continue
        if oth[0][0] < min(own):
            bad.append(
                f"OWNERSHIP  {ref!r} label at ({p[0]:.2f}, {p[1]:.2f}) is "
                f"{min(own):.2f} mm from its own pads but "
                f"{oth[0][0]:.2f} mm from {oth[0][1]}'s"
            )
    return bad


def _check_nets(*, pads: list[Pad], labels: list[Label]) -> list[str]:
    """Every label naming a net must sit on a pad of that net."""
    if not pads:
        # Nothing to measure against, and inventory() already reports the real
        # problem. Without this the min() below raises on an empty sequence.
        return []
    bad = []
    for txt, p, _owner in labels:
        if txt not in EXPECT:
            continue
        aligned = [
            (dist(a=p, b=q), r, n, nm)
            for r, n, q, nm in pads
            if abs(q[0] - p[0]) < ALIGN_TOL_MM or abs(q[1] - p[1]) < ALIGN_TOL_MM
        ]
        every = [(dist(a=p, b=q), r, n, nm) for r, n, q, nm in pads]
        near = min(aligned or every, key=operator.itemgetter(0))
        if near[3] == EXPECT[txt]:
            continue
        match = sorted((dist(a=p, b=q), r, n) for r, n, q, nm in pads if nm == EXPECT[txt])
        hint = (
            f"; nearest {EXPECT[txt] or '<no net>'} pad is {match[0][1]}.{match[0][2]} at {match[0][0]:.2f} mm"
            if match
            else ""
        )
        bad.append(
            f"NET        {txt!r} at ({p[0]:.2f}, {p[1]:.2f}) claims "
            f"{EXPECT[txt] or '<no net>'!r} but its nearest pad is "
            f"{near[1]}.{near[2]} ({near[3] or '<no net>'}) at "
            f"{near[0]:.2f} mm{hint}"
        )
    return bad


def inventory(*, pads: list[Pad], refs: list, labels: list[Label]) -> list[str]:
    """Assert the board carries the things this check inspects.

    Every other branch in this file compares what it found against what it should
    be, which says nothing at all about a board holding none of it: without this,
    an empty board reports "0 reference designators, 0 silk labels, 0 pads" and
    passes.

    _check_nets has the same shape one level down - it skips any label whose text
    is not a key of EXPECT, so a legend typo'd to "SDAA" is never checked against a
    net. Requiring every EXPECT key to be present catches that, because the typo
    makes "SDA" absent.
    """
    problems = []
    for name, found, want in (
        ("reference designators", len(refs), EXPECTED_REFDES),
        ("silk labels", len(labels), EXPECTED_LABELS),
        ("pads", len(pads), EXPECTED_PADS),
    ):
        if found != want:
            problems.append(f"INVENTORY  expected {want} {name}, found {found} (update gen/checklabels.py if intended)")
    absent = sorted(set(EXPECT) - {txt for txt, _, _ in labels})
    if absent:
        problems.append(f"INVENTORY  legend(s) missing from the board: {', '.join(absent)}")
    return problems


def main() -> int:
    """Report labels that name the wrong part or the wrong net."""
    pads, refs, labels, visible = load()
    print(f"  {len(refs)} reference designators, {len(labels)} silk labels, {len(pads)} pads")

    bad = (
        inventory(pads=pads, refs=refs, labels=labels)
        + _check_ownership(pads=pads, refs=refs, visible=visible)
        + _check_nets(pads=pads, labels=labels)
    )
    if not bad:
        print("  every refdes names its own part; every net label sits on its net")
        return 0
    print(f"  {len(bad)} problem(s):")
    for b in bad:
        print("    " + b)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
