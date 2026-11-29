#!/usr/bin/env python3
"""Yüz düzlemselliği - tolerans karşılaştırma tablosu (docs/duzlem_yuzler.md içindeki ölçüm tablosunu üretir).

Her cfg için: planarFaces off (temel çizgi) ve verilen toleranslarla planarFaces on koşulur; backend günlüğünden,
bağımsız denetimden (tools/duzlem_denetim.py) ve isteğe bağlı olarak checkMesh'ten sayılar toplanır.

kullanım: bench/duzlem_karsilastirma.py --backend ./polyMesher --is-dizini /tmp/dz [--tol 0.02,0.01,0.005]
                                        [--checkmesh] [--ek "planarSweeps 30"] run/kutu.cfg run/new3ar.cfg ...
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time

KOK = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def cfg_hazirla(cfg, hedef, ekler):
    """cfg'yi hedef dizine kopyalar (geometri ve boiBody dosyalarıyla), çıktıları yerel adlara çevirir."""
    src = os.path.dirname(os.path.abspath(cfg))
    os.makedirs(hedef, exist_ok=True)
    out = []
    for ln in open(cfg, encoding="utf-8"):
        t = ln.split()
        if not t:
            continue
        if t[0] in ("planarFaces", "facePlanarTol"):
            continue
        if t[0] == "geometry" or (t[0] == "boiBody" and t[1] == "file"):
            p = t[1] if t[0] == "geometry" else t[2]
            p = p.strip('"')
            if not os.path.exists(os.path.join(hedef, os.path.basename(p))):
                shutil.copy(os.path.join(src, p), hedef)
            ln = ln.replace(p, os.path.basename(p))
        if t[0] == "output":
            ln = "output openfoam case\n" if t[1] == "openfoam" else "output fluent mesh.msh\n"
        out.append(ln if ln.endswith("\n") else ln + "\n")
    out += [e + "\n" for e in ekler]
    with open(os.path.join(hedef, "c.cfg"), "w", encoding="utf-8") as f:
        f.writelines(out)


def kos(backend, hedef, checkmesh):
    t0 = time.time()
    r = subprocess.run([os.path.abspath(backend), "c.cfg"], cwd=hedef, capture_output=True, text=True)
    sure = time.time() - t0
    log = r.stdout + r.stderr
    open(os.path.join(hedef, "log.txt"), "w").write(log)
    o = {"sure_s": round(sure, 2), "rc": r.returncode}

    def bul(pat, tip=float, grup=1):
        m = re.search(pat, log)
        return tip(m.group(grup)) if m else None

    o["sonuc"] = bul(r"RESULT: (.*?)\s+\(", str)
    o["nokta"] = bul(r"  points (\d+)", int)
    o["yuz"] = bul(r"  points \d+  faces (\d+)", int)
    o["hucre"] = bul(r"cells (\d+)\n", int)
    o["nonortho_max"] = bul(r"non-orthogonality max ([\d.]+)")
    o["nonortho_ort"] = bul(r"non-orthogonality max [\d.]+ avg ([\d.]+)")
    o["skew_max"] = bul(r"skewness max ([\d.]+)")
    o["oq_min"] = bul(r"\[POLYQ\].*? min=(\S+)")
    o["oq_01_alti"] = bul(r"\[POLYQ\].*esik_alti=(\d+)", int)
    o["oq_025_alti"] = bul(r"below 0.25: (\d+)", int)
    o["sinir_alti_hucre"] = bul(r"cells below the limits: (\d+)", int)
    o["hacim"] = bul(r"\n  volume (\S+)")
    m = re.search(r"\[PLANAR\] (.*)", log)
    if m:
        o["planar"] = dict(kv.split("=", 1) for kv in m.group(1).split())
    m = re.search(r"\[STAGE\] PLANAR end ([\d.]+)s", log)
    o["planar_s"] = float(m.group(1)) if m else 0.0
    o["bl"] = re.findall(r"\[BL\] final patch=(\S+) .*? d1=(\S+) .*? T=(\S+)", log)
    case = os.path.join(hedef, "case")
    if os.path.isdir(case):
        d = subprocess.run([sys.executable, os.path.join(KOK, "tools", "duzlem_denetim.py"), case, "--json", os.path.join(hedef, "duzlem.json")],
                           capture_output=True, text=True)
        if os.path.exists(os.path.join(hedef, "duzlem.json")):
            o["denetim"] = json.load(open(os.path.join(hedef, "duzlem.json")))["gruplar"]["hepsi"]
        if checkmesh:
            for ad, ek in (("checkmesh", ["-noAllGeometry"]), ("checkmesh_all", [])):
                if ad == "checkmesh":
                    c = subprocess.run(["bash", "-c", f". /usr/share/openfoam/etc/bashrc >/dev/null 2>&1; bash {KOK}/tools/checkmesh.sh {case} >/dev/null; "
                                        f"checkMesh -case {case}"], capture_output=True, text=True)
                else:
                    c = subprocess.run(["bash", "-c", f". /usr/share/openfoam/etc/bashrc >/dev/null 2>&1; checkMesh -case {case} -allGeometry -allTopology"],
                                       capture_output=True, text=True)
                txt = c.stdout
                open(os.path.join(hedef, ad + ".log"), "w").write(txt)
                ok = "Mesh OK." in txt
                fail = re.search(r"Failed (\d+) mesh checks", txt)
                o[ad] = "Mesh OK." if ok else (fail.group(0) if fail else "?")
                o[ad + "_uyari"] = [ln.strip() for ln in txt.splitlines() if ln.lstrip().startswith("*")]
    return o


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cfg", nargs="+")
    ap.add_argument("--backend", default="./polyMesher")
    ap.add_argument("--is-dizini", default="/tmp/duzlem")
    ap.add_argument("--tol", default="0.02,0.01,0.005")
    ap.add_argument("--checkmesh", action="store_true")
    ap.add_argument("--ek", action="append", default=[])
    ap.add_argument("--json")
    a = ap.parse_args()
    tols = [x for x in a.tol.split(",") if x]
    hepsi = {}
    for cfg in a.cfg:
        ad = os.path.splitext(os.path.basename(cfg))[0]
        hepsi[ad] = {}
        for etiket, ek in [("kapali", ["planarFaces off"])] + [(t, ["planarFaces on", "facePlanarTol " + t]) for t in tols]:
            hedef = os.path.join(a.is_dizini, ad, etiket)
            cfg_hazirla(cfg, hedef, a.ek + ek)
            o = kos(a.backend, hedef, a.checkmesh)
            hepsi[ad][etiket] = o
            p = o.get("planar", {})
            d = o.get("denetim", {})
            print(f"{ad:10s} tol={etiket:7s} yüz={o['yuz']} hücre={o['hucre']} üstü_önce={p.get('ustu_once', '-')} taşıma_sonrası={p.get('tasima_sonrasi_ustu', '-')} "
                  f"bölünen={p.get('bolunen_yuz', '-')} eklenen={p.get('eklenen_yuz', '-')} üstü_sonra={p.get('ustu_sonra', '-')} "
                  f"kesilmeyen={p.get('kesilmeyen_kalite', '-')}+{p.get('kesilemeyen_alan', '-')} enkötüW={d.get('en_kotu_W', 0):.4f} "
                  f"minflat={d.get('en_dusuk_flatness', 0):.4f} nonortho={o['nonortho_max']}/{o['nonortho_ort']} skew={o['skew_max']} "
                  f"OQmin={o['oq_min']} OQ<0.1={o['oq_01_alti']} OQ<0.25={o['oq_025_alti']} sınır_altı={o['sinir_alti_hucre']} "
                  f"checkMesh={o.get('checkmesh', '-')} / {o.get('checkmesh_all', '-')} süre={o['sure_s']}s (PLANAR {o['planar_s']}s) {o['sonuc']}", flush=True)
            for u in o.get("checkmesh_all_uyari", []):
                print("      ", u)
    if a.json:
        json.dump(hepsi, open(a.json, "w"), indent=1)


if __name__ == "__main__":
    main()
