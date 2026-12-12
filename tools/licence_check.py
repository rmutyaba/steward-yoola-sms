#!/usr/bin/env python3
# Part of Steward ERP. See LICENSE file for full copyright and licensing details.
"""Fail the build if any add-on in the core product carries a forbidden licence.

The core product must stay free of AGPL and proprietary code (SRS NFR-13), so it
can be hosted as SaaS and white-labelled. Run: python tools/licence_check.py [addons_dir]
"""

import ast
import sys
from pathlib import Path

ALLOWED = {"LGPL-3", "MIT", "Apache-2.0", "BSD-2-Clause", "BSD-3-Clause"}


def manifest_licence(path):
    manifest = ast.literal_eval(path.read_text(encoding="utf-8"))
    return manifest.get("license")


def main(addons_dir="addons"):
    problems = []
    manifests = sorted(Path(addons_dir).glob("*/__manifest__.py"))
    for path in manifests:
        licence = manifest_licence(path)
        if licence not in ALLOWED:
            problems.append(f"{path.parent.name}: licence {licence!r} is not allowed in the core")
    for line in problems:
        print(f"LICENCE ERROR {line}")
    print(f"Checked {len(manifests)} add-ons, {len(problems)} problem(s).")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
