"""detjob.py kanonik kopyasını (workbench/core/detjob.py) bileşen kopyalarına birebir eşitle.

Kullanım: python scripts/sync_detjob.py [--check]   (--check: yalnız denetle; farklıysa çıkış kodu 1)
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CANON = ROOT / "workbench" / "core" / "detjob.py"
COPIES = (ROOT / "bilesenler" / "polymesher" / "pmgui" / "detjob.py",
          ROOT / "bilesenler" / "oscar" / "GUI" / "foamstudio" / "core" / "detjob.py")


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    data = CANON.read_bytes()
    bad = 0
    for p in COPIES:
        same = p.is_file() and p.read_bytes() == data
        if "--check" in argv:
            if not same:
                print(f"FARKLI: {p}")
                bad += 1
            continue
        if not p.parent.is_dir():
            print(f"ATLANDI (klasör yok): {p.parent}")
            continue
        if not same:
            p.write_bytes(data)
            print(f"eşitlendi: {p}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
