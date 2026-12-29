"""Komut satırı:

  python -m combustor validate  requirements/ornek.json
  python -m combustor run       requirements/ornek.json -o runs/ornek
  python -m combustor sweep     requirements/ornek.json -p design_options.k_liner_area_ratio=0.6,0.65,0.7
  python -m combustor compare-cfd runs/ornek/tasarim.json cfd_results.json
  python -m combustor analyze   requirements/aerojet_cc_r02.json [--mitcad models/X.mitcad] -o runs/aerojet
  python -m combustor tune      requirements/aerojet_cc_r02.json --out-mitcad models/AeroJET-CC-R03.mitcad
  python -m combustor mitcad-info models/AeroJET-CC-R02.mitcad
"""
from __future__ import annotations

import argparse
import copy
import json
import sys

from . import pipeline
from . import requirements as rq


def _set(d, path, val):
    ks = path.split(".")
    for k in ks[:-1]:
        d = d.setdefault(k, {})
    d[ks[-1]] = val


def main(argv=None):
    ap = argparse.ArgumentParser(prog="combustor", description="Gaz türbini yanma odası 1D tasarım sistemi")
    sub = ap.add_subparsers(dest="cmd", required=True)
    v = sub.add_parser("validate")
    v.add_argument("req")
    rn = sub.add_parser("run")
    rn.add_argument("req")
    rn.add_argument("-o", "--out", default=None)
    rn.add_argument("-s", "--set", action="append", default=[], help="anahtar.yol=değer (JSON) ile isteri geçersiz kıl")
    sw = sub.add_parser("sweep")
    sw.add_argument("req")
    sw.add_argument("-p", "--param", required=True, help="anahtar.yol=v1,v2,...")
    sw.add_argument("-o", "--out", default=None, help="sonuç JSON dosyası")
    cc = sub.add_parser("compare-cfd")
    cc.add_argument("design_json")
    cc.add_argument("cfd_json")
    an = sub.add_parser("analyze", help="mevcut MitCad geometrisini isterlere göre değerlendir")
    an.add_argument("req")
    an.add_argument("--mitcad", default=None)
    an.add_argument("-o", "--out", default=None)
    an.add_argument("-s", "--set", action="append", default=[])
    tu = sub.add_parser("tune", help="delik çaplarını hedeflere göre ayarla, yeni .mitcad yaz")
    tu.add_argument("req")
    tu.add_argument("--mitcad", default=None)
    tu.add_argument("--out-mitcad", required=True)
    tu.add_argument("-s", "--set", action="append", default=[])
    au = sub.add_parser("audit", help="çıktıyı kapalı form denklemlerle bağımsız yeniden hesapla (el sağlaması)")
    au.add_argument("run_dir")
    au.add_argument("--tol", type=float, default=0.01)
    mi = sub.add_parser("mitcad-info", help="MitCad dosyasının yayınlanmış parametreleri ve delik sıraları")
    mi.add_argument("path")
    mh = sub.add_parser("move-holes", help="delik sıralarını x ve/veya θ yönünde kaydır, yeni .mitcad yaz")
    mh.add_argument("path")
    mh.add_argument("--out", required=True)
    mh.add_argument("--row", action="append", required=True,
                    help="SIRA:anahtar=değer,... ör. OL3:dx=2,dtheta_adim=0.5 (anahtarlar: x, dx, theta, dtheta, dtheta_adim)")
    rf = sub.add_parser("reverse-flow", help="ters akışlı annular oda (turboşaft): alan, hacim, S/V, dönüş kanalı kaybı")
    for k in ("r_mean", "H", "L", "H_t", "R_c"):
        rf.add_argument(f"--{k}", type=float, required=True, help="m")
    for k in ("r_turn", "H_t_exit", "m_gas", "T4", "P4"):
        rf.add_argument(f"--{k}", type=float, default=None, help="m, kg/s, K, Pa")
    a = ap.parse_args(argv)
    if sys.stdout.encoding and sys.stdout.encoding.lower() not in ("utf-8", "utf8"):
        try:
            sys.stdout.reconfigure(encoding="utf-8")
        except Exception:
            pass

    if a.cmd == "audit":
        from . import audit as au_mod
        out = au_mod.audit(a.run_dir, a.tol)
        au_mod.write(out, a.run_dir)
        print(f"Sayısal denetim: {out['kontrol_sayisi']} kontrol, {out['basarisiz']} başarısız "
              f"-> {a.run_dir}/denetim_sayisal.md")
        for r in out["kontroller"]:
            if not r["gecti"]:
                print(f"   ✗ {r['ad']}: {r['yeniden_hesap']:.6g} vs {r['raporlanan']:.6g} ({100*r['bagil_fark']:.2f}%)")
        return 0 if out["basarisiz"] == 0 else 1

    if a.cmd == "validate":
        req = rq.load(a.req)
        errs = rq.validate(req)
        print("GEÇERLİ" if not errs else "HATALAR:\n- " + "\n- ".join(errs))
        return 0 if not errs else 1

    if a.cmd == "run":
        req = rq.load(a.req)
        for s in a.set:
            k, val = s.split("=", 1)
            _set(req, k, json.loads(val))
        d = pipeline.design(req)
        out = a.out or f"runs/{d['proje']}"
        files = pipeline.write_outputs(d, out)
        oz = d["ozet"]
        print(f"Tasarım tamamlandı: {out}")
        print(f"  A_ref={d['boyutlar']['A_ref']:.4f} m2, H={d['boyutlar']['H_liner']*1e3:.1f} mm, "
              f"L={d['boyutlar']['L_liner']*1e3:.1f} mm, f_cool={d['hava_dagilimi']['f_cool']:.3f}, "
              f"T_metal_max={d['duvar']['T_metal_max']:.0f} K, PF={d['boyutlar']['pattern_factor']:.3f}")
        print(f"  Kontroller: {oz['kontrol_sayisi']}, başarısız: {len(oz['basarisiz'])}, uyarı: {len(oz['uyarilar'])}")
        for n in oz["basarisiz"]:
            print("   ✗", n)
        for n in oz["uyarilar"]:
            print("   ⚠", n)
        print("  Dosyalar:", ", ".join(files))
        return 0

    if a.cmd == "sweep":
        base = rq.load(a.req)
        key, vals = a.param.split("=", 1)
        rows = []
        for vs in vals.split(","):
            req = copy.deepcopy(base)
            val = json.loads(vs)
            _set(req, key, val)
            try:
                d = pipeline.design(req)
                rows.append({key: val, "A_ref": d["boyutlar"]["A_ref"], "L_liner": d["boyutlar"]["L_liner"],
                             "H": d["boyutlar"]["H_liner"], "f_cool": d["hava_dagilimi"]["f_cool"],
                             "T_metal_max": d["duvar"]["T_metal_max"], "PF": d["boyutlar"]["pattern_factor"],
                             "EI_NOx": d["performans"][0]["EI_NOx_lefebvre"], "toplam_L": d["geometri"]["toplam_eksenel_uzunluk"],
                             "basarisiz": len(d["ozet"]["basarisiz"])})
            except Exception as e:  # noqa: BLE001
                rows.append({key: val, "hata": str(e)})
        txt = json.dumps(rows, ensure_ascii=False, indent=1)
        if a.out:
            open(a.out, "w", encoding="utf-8").write(txt)
        print(txt)
        return 0

    if a.cmd in ("analyze", "tune"):
        from . import analyze as an_mod
        req = json.load(open(a.req, encoding="utf-8"))
        for s_ in a.set:
            k, val = s_.split("=", 1)
            _set(req, k, json.loads(val))
        path = a.mitcad or req.get("geometry_source", {}).get("mitcad")
        if not path:
            print("MitCad dosyası verilmedi (--mitcad ya da geometry_source.mitcad)")
            return 1
        if a.cmd == "analyze":
            d = an_mod.analyze(req, path)
            out = a.out or f"runs/{d['proje']}_analiz"
            files = an_mod.write_outputs(d, out)
            g, sp = d["boyutlar"], d["hava_dagilimi"]
            print(f"Analiz: {out}")
            print(f"  ΔP_L/P3={g['dPL_P3']:.4f}  φ_pz={sp['phi_pz']:.3f}  PF={g['pattern_factor']:.3f}  "
                  f"T_metal_max={d['duvar']['T_metal_max']:.0f} K")
            for n in d["ozet"]["basarisiz"]:
                print("   ✗", n)
            for n in d["ozet"]["uyarilar"]:
                print("   ⚠", n)
            for n in d["notlar"]:
                print("   Not:", n)
            print("  Dosyalar:", ", ".join(files))
        else:
            res = an_mod.tune(req, path, a.out_mitcad)
            print(json.dumps(res, ensure_ascii=False, indent=1))
        return 0

    if a.cmd == "reverse-flow":
        from .geometry.reverse_flow import reverse_flow
        kw = {k: getattr(a, k) for k in ("r_turn", "H_t_exit", "m_gas", "T4", "P4")}
        print(json.dumps(reverse_flow(a.r_mean, a.H, a.L, a.H_t, a.R_c, **kw), ensure_ascii=False, indent=1))
        return 0

    if a.cmd == "mitcad-info":
        from .geometry import mitcad_io
        md = mitcad_io.read(a.path)
        print(f"Sektör açısı: {md['sector_deg']}°, bastırılmış özellikler: {md['suppressed']}")
        for k, v in md["published"].items():
            print(f"  {k:24s} {v:10.4g}  {md['meta'][k]['comment'] or ''}")
        return 0

    if a.cmd == "move-holes":
        from .geometry import mitcad_io
        md = mitcad_io.read(a.path)
        mv = {}
        for r_ in a.row:
            ad, kv = r_.split(":", 1)
            mv[ad] = {k: float(v) for k, v in (t.split("=") for t in kv.split(","))}
        print(json.dumps(mitcad_io.move_rows(md, mv, a.out, note=f"move-holes {a.row}"), ensure_ascii=False, indent=1))
        return 0

    if a.cmd == "compare-cfd":
        from .tools.adapters import compare_cfd
        d = json.load(open(a.design_json, encoding="utf-8"))
        print(json.dumps(compare_cfd(d, a.cfd_json), ensure_ascii=False, indent=1))
        return 0


if __name__ == "__main__":
    sys.exit(main())
