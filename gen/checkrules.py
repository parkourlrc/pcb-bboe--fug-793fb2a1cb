#!/usr/bin/env python3
"""Check the DRC ruleset in the .kicad_pro against what this board is designed to.

`fug.kicad_pro` is the one KiCad file in this repository that no script writes.
Everything else - schematic, board, footprint - is generated, so a hand edit shows
up as a diff on the next build. The project file is committed as-is, and it holds
the constraints DRC is measured against: minimum track width, hole sizes, edge
clearance, and the severity of every rule.

That makes it the one place where a GUI session can quietly weaken the gate. Open
the board, nudge `min_track_width` down or set a rule to `ignore`, save, and DRC
still passes - because it is now being asked an easier question. Nothing else in
the build would notice, and the reproducibility check would not either: the file
is not regenerated, so it never differs from itself.

Generating the whole project file instead was considered and rejected. It is
16 kB of JSON, most of it KiCad's own UI and library state that has nothing to do
with the design and would churn on every KiCad version. Asserting the fields that
constrain the board is the part worth owning.
"""

from __future__ import annotations

import json

import paths

PROJECT = paths.PRJ / f"{paths.NAME}.kicad_pro"

# The constraints this board is designed to. DESIGN.md section 6.3 sets the track
# and hole numbers; 0.2 mm tracks and 0.4 mm holes are what the fab was told.
#
# Only the rules the design actually depends on are listed. Fields KiCad may add
# or reword between versions are deliberately not pinned - this is a gate against
# a hand edit, not a schema check.
EXPECTED_RULES: dict[str, float] = {
    "min_clearance": 0.2,
    "min_copper_edge_clearance": 0.3,
    "min_hole_clearance": 0.25,
    "min_hole_to_hole": 0.25,
    "min_through_hole_diameter": 0.3,
    "min_track_width": 0.2,
    "min_via_annular_width": 0.13,
    "min_via_diameter": 0.6,
}

# Rules that must stay at least this severe. A rule set to "ignore" is a rule that
# no longer runs, which is indistinguishable from passing it.
REQUIRED_ERRORS = (
    "annular_width",
    "clearance",
    "copper_edge_clearance",
    "hole_clearance",
    "track_width",
)


def load_rules() -> tuple[dict, dict]:
    """Return (rules, rule_severities) from the project file.

    Raises:
        SystemExit: if the project file is absent or not JSON.

    """
    if not PROJECT.is_file():
        message = f"{PROJECT.name} is missing - DRC has no ruleset to measure against"
        raise SystemExit(message)
    try:
        data = json.loads(PROJECT.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        message = f"{PROJECT.name} is not valid JSON: {exc}"
        raise SystemExit(message) from exc
    settings = data.get("board", {}).get("design_settings", {})
    return settings.get("rules", {}), settings.get("rule_severities", {})


def main() -> int:
    """Report any design rule that has drifted from what the board assumes."""
    rules, severities = load_rules()
    problems = []

    for name, expected in sorted(EXPECTED_RULES.items()):
        found = rules.get(name)
        if found is None:
            problems.append(f"{name}: absent from the project file")
        elif abs(float(found) - expected) > 1e-9:  # ruff: ignore[magic-value-comparison] - float identity
            problems.append(f"{name}: {found} mm, expected {expected} mm")

    for name in REQUIRED_ERRORS:
        severity = severities.get(name)
        if severity != "error":
            problems.append(f"severity of {name}: {severity!r}, expected 'error'")

    if problems:
        print(f"  design rules: {len(problems)} problem(s) - DRC is not testing this board")
        for problem in problems:
            print(f"    {problem}")
        print("    if the change is intended, update EXPECTED_RULES in gen/checkrules.py")
        return 1
    print(f"  design rules: {len(EXPECTED_RULES)} constraints and {len(REQUIRED_ERRORS)} severities as designed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
