"""
Komut satırı (GUI'siz) model üretimi ve dışa aktarım — toplu/parametrik çalışmalar için.

Örnekler:
  python tools/build_cli.py --preset 0 --out cikti --formats step,stl
  python tools/build_cli.py --params swirler.json --set sec_angle=65 --set sec_n=10 --openfoam --out case1
  python tools/build_cli.py --preset 0 --drawing --material "Inconel 625" --out resim   # teknik resim PDF + DXF
  python tools/build_cli.py --list-params
  python tools/build_cli.py --sweep sec_angle=50:70:5 --out tarama     # yalnız hesap (CSV), CAD yok
"""
from __future__ import annotations

import argparse
import csv
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

from swirler.design import compute  # noqa: E402
from swirler.params import SPECS, coerce, load_json, save_json  # noqa: E402
from swirler.presets import get_preset, preset_names  # noqa: E402


def _parse_set(p, items):
    d = dict(p)
    for it in items or []:
        k, v = it.split("=", 1)
        d[k.strip()] = v.strip() if not _num(v) else float(v)
    return coerce(d)


def _num(s):
    try:
        float(s)
        return True
    except ValueError:
        return False


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--preset", type=int, default=0, help="ön ayar indeksi: " +
                    ", ".join(f"{i}={n}" for i, n in enumerate(preset_names())))
    ap.add_argument("--params", help="parametre dosyası (.json); verilirse ön ayarın yerine geçer")
    ap.add_argument("--set", action="append", help="anahtar=değer (birden çok kez)")
    ap.add_argument("--out", default="swirler_out", help="çıktı klasörü")
    ap.add_argument("--formats", default="step", help="step,iges,stl,brep (virgülle)")
    ap.add_argument("--bodies", default="hardware,nozzle,liner",
                    help="hardware,nozzle,liner,fluid_internal,fluid_cfd (olmayan gövdeler atlanır)")
    ap.add_argument("--openfoam", action="store_true", help="OpenFOAM yamalı STL paketi yaz")
    ap.add_argument("--png", action="store_true", help="ekran dışı 3B önizleme (VTK) kaydet")
    ap.add_argument("--drawing", action="store_true", help="teknik resim yaz (PDF 3 sayfa + sayfa başına DXF)")
    ap.add_argument("--material", default="Hastelloy X", help="teknik resim malzemesi")
    ap.add_argument("--method", default="machined", choices=["machined", "am"], help="teknik resim imalat yöntemi")
    ap.add_argument("--sweep", help="anahtar=başlangıç:bitiş:adım — yalnız tasarım hesabı, CSV yazar")
    ap.add_argument("--list-params", action="store_true")
    a = ap.parse_args()

    if a.list_params:
        for s in SPECS:
            ch = f"  seçenekler: {[c[0] for c in s.choices]}" if s.choices else ""
            print(f"{s.key:<20s} {str(s.default):<10s} {s.unit:<4s} {s.group} / {s.label}{ch}")
        return 0

    p = load_json(a.params) if a.params else get_preset(preset_names()[a.preset])
    p = _parse_set(p, a.set)
    os.makedirs(a.out, exist_ok=True)

    if a.sweep:
        key, rng = a.sweep.split("=")
        lo, hi, st = (float(x) for x in rng.split(":"))
        rows, n = [], int(round((hi - lo) / st)) + 1
        for i in range(n):
            q = p.copy()
            q[key] = lo + i * st
            q = coerce(q)
            r = compute(q)
            row = {key: q[key], "errors": int(r.has_errors)}
            row.update({k: v for k, v in r.values.items() if isinstance(v, (int, float))})
            rows.append(row)
        path = os.path.join(a.out, f"sweep_{key}.csv")
        with open(path, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
            w.writeheader()
            w.writerows(rows)
        print(f"Tarama yazıldı: {path}")
        return 0

    rep = compute(p)
    print(rep.as_text())
    if rep.has_errors:
        print("\nGeometri hataları var; CAD üretilmedi.")
        return 2

    from swirler.export import export_bodies, write_openfoam_package
    from swirler.geometry import build_model, triangulate, half_section
    from swirler.occ_compat import quiet_occ

    quiet_occ()
    m = build_model(p, with_cfd=True, progress=lambda s, f: print(f"  [{int(f*100):3d}%] {s}"))
    print("Model:", {k: round(v, 3) for k, v in m.info.items()})
    for fmt in [f.strip() for f in a.formats.split(",") if f.strip()]:
        for path in export_bodies(a.out, m, fmt, a.bodies.split(",")):
            print("  yazıldı:", path)
    save_json(os.path.join(a.out, "parameters.json"), p)
    with open(os.path.join(a.out, "rapor.txt"), "w", encoding="utf-8") as f:
        f.write(rep.as_text() + "\n")
    if a.openfoam:
        counts = write_openfoam_package(os.path.join(a.out, "openfoam"), m)
        print("  OpenFOAM yamaları:", counts)
    if a.drawing:
        from swirler.drawing import DrawingOptions, export_dxf_all, export_pdf, make_drawing

        sheets = make_drawing(m, DrawingOptions(material=a.material, method=a.method), rep)
        export_pdf(os.path.join(a.out, "teknik_resim.pdf"), sheets)
        for path in export_dxf_all(os.path.join(a.out, "teknik_resim.dxf"), sheets):
            print("  yazıldı:", path)
        print("  yazıldı:", os.path.join(a.out, "teknik_resim.pdf"))
    if a.png:
        from gui.vtk_utils import render_offscreen

        lin = 0.0015 * 2 * m.st.r_env_max
        meshes = {"hardware": triangulate(m.hardware, lin, 10)}
        if m.nozzle is not None:
            meshes["nozzle"] = triangulate(m.nozzle, lin, 10)
        render_offscreen(meshes, os.path.join(a.out, "onizleme_iso.png"), view="iso")
        sec = {"hardware": triangulate(half_section(m.hardware), lin, 10)}
        render_offscreen(sec, os.path.join(a.out, "onizleme_kesit.png"), view="side")
        print("  önizleme PNG yazıldı")
    return 0


if __name__ == "__main__":
    sys.exit(main())
