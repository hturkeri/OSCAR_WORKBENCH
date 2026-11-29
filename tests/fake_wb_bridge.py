"""Testler için sahte `wb_bridge.py` (sözleşme: docs/SWIRLER_ENTEGRASYON.md §2) — OCP/PyQt5 gerektirmez.

Gerçek köprüyle aynı komut satırı ve JSON biçimleri; model `workbench.engines.fake` içindeki analitik sahte swirler.
Testler bunu `<geçici swirler_dir>/tools/wb_bridge.py` olarak kopyalar (MTAGWB_ROOT ortam değişkeni Workbench kökü).
"""
from __future__ import annotations

import argparse
import json
import os
import sys

sys.path.insert(0, os.environ.get("MTAGWB_ROOT") or os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from workbench.engines import fake as F  # noqa: E402


def _val(v: str):
    try:
        return float(v)
    except ValueError:
        return v


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("describe")
    d.add_argument("--out", required=True)
    b = sub.add_parser("build")
    b.add_argument("--params", required=True)
    b.add_argument("--set", action="append", default=[])
    b.add_argument("--out-dir", required=True)
    b.add_argument("--no-cad", action="store_true")
    i = sub.add_parser("init")
    i.add_argument("--preset", type=int, default=0)
    i.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    if os.environ.get("FAKE_BRIDGE_FAIL") == a.cmd:
        print("sahte köprü: istenen hata", file=sys.stderr)
        return 1
    log = os.environ.get("FAKE_BRIDGE_LOG")
    if log:
        with open(log, "a", encoding="utf-8") as fh:
            fh.write(json.dumps({"cmd": a.cmd, "argv": sys.argv[1:]}) + "\n")
    if a.cmd == "describe":
        with open(a.out, "w", encoding="utf-8") as fh:
            json.dump(F.fake_swirler_spec(), fh, ensure_ascii=False)
        return 0
    if a.cmd == "init":
        from workbench.engines.swirler_design import write_design
        write_design(a.out, F.fake_swirler_preset(a.preset), {"preset": a.preset})
        return 0
    from workbench.engines.swirler_design import read_design
    sets = {}
    for it in a.set:
        k, v = it.split("=", 1)
        sets[k.strip()] = _val(v.strip())
    rc, _res = F.fake_swirler_build(read_design(a.params), sets, a.out_dir, a.no_cad)
    print(f"sahte swirler build: rc={rc}")
    return rc


if __name__ == "__main__":
    sys.exit(main())
