#!/usr/bin/env python3
"""Run the project's own checks and report which, if any, failed.

These sit alongside ERC and DRC rather than inside them: every one exists because
something real got through, and none of it violates a clearance rule.

This used to be gen/checks.sh, sourced into the old build.sh so that a `$FAILED` string
could accumulate across `set -e`. A check must report without aborting the build,
because a check that aborts leaves fab/ holding a previous board while still
looking complete - which happened, for twelve minutes, before checks.sh existed.
Collecting results in a list says that far more plainly than a sourced shell
fragment mutating a caller's variable.
"""

from __future__ import annotations

import traceback
from typing import TYPE_CHECKING

import checkkeepout
import checklabels
import checkrules
import checksilk
import checkzones
import probe

if TYPE_CHECKING:
    from collections.abc import Callable

# (slug reported by the CLI, banner, entry point)
CHECKS: list[tuple[str, str, Callable[[], int]]] = [
    ("design-rules", "design rules", checkrules.main),
    ("zone-fill", "zone fill", checkzones.main),
    ("keepout", "keepout intrusion", checkkeepout.main),
    ("silk-containment", "silk containment", checksilk.main),
    ("label-ownership", "label ownership", checklabels.main),
    ("3d-placement", "3D model placement", probe.main),
]


def main() -> int:
    """Run every check; return 1 if any failed, naming them on stdout."""
    failed = []
    for slug, banner, run in CHECKS:
        print(f"--- {banner} ---")
        try:
            rc = run()
        except BaseException:  # ruff: ignore[blind-except] - a crashing check is a failing check
            # BaseException, not Exception: several checks call sys.exit() on bad
            # input, and SystemExit is not an Exception. Catching only Exception
            # lets it unwind through fug.build() and abort the run before the fab
            # export - the exact failure the docstring above says this prevents.
            traceback.print_exc()
            rc = 1
        if rc:
            failed.append(slug)
    if failed:
        print(f"  FAILED:{''.join(' ' + f for f in failed)}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
