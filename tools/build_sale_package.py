#!/usr/bin/env python3
# Part of Steward Yoola SMS. See LICENSE file for full copyright and licensing details.
"""Build the copy of the module that RBM sells, under OPL-1.

    python tools/build_sale_package.py [--price 49] [--currency EUR] [--out dist]

Writes dist/steward_sms_yoola-<version>-OPL-1.zip: the module with "license": "OPL-1" (and the price, if
given) in its manifest, file headers pointing to the OPL-1 text, and that text as LICENSE. The repository
itself stays LGPL-3, as used by Steward ERP. RBM owns the code, so it can publish it under both licences.
"""

import argparse
import ast
import re
import shutil
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MODULE = "steward_sms_yoola"
HEADER_LGPL = "# Part of Steward Yoola SMS. See LICENSE file for full copyright and licensing details."
HEADER_OPL = "# Part of Yoola SMS for Odoo. Copyright RBM Enterprise Solutions Ltd. OPL-1: see LICENSE."
XML_LGPL = "<!-- Part of Steward Yoola SMS. See LICENSE file for full copyright and licensing details. -->"
XML_OPL = "<!-- Part of Yoola SMS for Odoo. Copyright RBM Enterprise Solutions Ltd. OPL-1: see LICENSE. -->"


def build(price=None, currency="EUR", out="dist"):
    source = ROOT / MODULE
    manifest_text = (source / "__manifest__.py").read_text(encoding="utf-8")
    version = ast.literal_eval(manifest_text)["version"]
    with tempfile.TemporaryDirectory() as tmp:
        target = Path(tmp) / MODULE
        shutil.copytree(source, target, ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "tests"))
        for path in target.rglob("*"):
            if path.suffix in (".py", ".xml") and path.is_file():
                text = path.read_text(encoding="utf-8")
                path.write_text(text.replace(HEADER_LGPL, HEADER_OPL).replace(XML_LGPL, XML_OPL), encoding="utf-8")
        manifest = target / "__manifest__.py"
        text = manifest.read_text(encoding="utf-8")
        text = re.sub(r'"license": "[^"]+"', '"license": "OPL-1"', text)
        if price is not None:
            text = text.replace(
                '"installable": True,', f'"price": {price},\n    "currency": "{currency}",\n    "installable": True,'
            )
        manifest.write_text(text, encoding="utf-8")
        licence = (ROOT / "SALE-LICENSE.txt").read_text(encoding="utf-8")
        opl = licence[licence.index("\nOdoo Proprietary License v1.0\n") + 1 :]
        (target / "LICENSE").write_text(
            "Yoola SMS for Odoo\nCopyright (C) 2026 RBM Enterprise Solutions Ltd.\n\n" + opl, encoding="utf-8"
        )
        out_dir = ROOT / out
        out_dir.mkdir(exist_ok=True)
        archive = shutil.make_archive(str(out_dir / f"{MODULE}-{version}-OPL-1"), "zip", tmp, MODULE)
    print(archive)
    return archive


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--price", type=float)
    parser.add_argument("--currency", default="EUR")
    parser.add_argument("--out", default="dist")
    args = parser.parse_args()
    build(args.price, args.currency, args.out)
