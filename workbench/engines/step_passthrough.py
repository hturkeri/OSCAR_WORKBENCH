"""persistCAD 'Bağlı gövde' (External) üreticisi: var olan bir STEP'i olduğu gibi verir (salt görüntüleme).

    python -m workbench.engines.step_passthrough <kaynak.step> --in <girdi.json> --out <çıktı.step>

persistCAD sonuna `--in/--out` ekler; yan dosya `<çıktı>.json` = {"ok", "errors", "warnings", "faces"}.
"""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path


def main(argv: list[str] | None = None) -> int:
    a = list(sys.argv[1:] if argv is None else argv)
    src = a[0] if a and not a[0].startswith("--") else ""
    out = a[a.index("--out") + 1] if "--out" in a and a.index("--out") + 1 < len(a) else ""
    if not out:
        print("kullanım: step_passthrough <kaynak.step> --in <girdi.json> --out <çıktı.step>", file=sys.stderr)
        return 1
    side = Path(out).with_suffix(".json")
    try:
        shutil.copyfile(src, out)
        res = {"ok": True, "errors": [], "warnings": ["Workbench: salt görüntüleme (geometri Swirler Designer'dan)"],
               "faces": []}
        rc = 0
    except OSError as exc:
        res = {"ok": False, "errors": [f"STEP kopyalanamadı: {src} ({exc})"], "warnings": [], "faces": []}
        rc = 1
    side.write_text(json.dumps(res, ensure_ascii=False), encoding="utf-8")
    return rc


if __name__ == "__main__":
    sys.exit(main())
