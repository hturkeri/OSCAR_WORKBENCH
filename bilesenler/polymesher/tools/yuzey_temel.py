#!/usr/bin/env python3
"""Yüzey taban çizgisi sürücüsü: bir cfg değişikliğiyle (a) yalnız yüzey (surfaceOnly), (b) tam koşu (keepStages bl tet)
çalıştırır, süre / hücre / karma değerleri kaydeder, tools/yuzey_olcum.py ile ölçer, isteğe bağlı gerçek duvar
çokgenlerini VTK olarak yazar.  Backend'e dokunmaz; yalnız run/ altında çalıştırır.

  python3 tools/yuzey_temel.py --ad c18 --degisiklik curvatureAngle=18
  python3 tools/yuzey_temel.py --ad uni --degisiklik faceSizing=uniform

Çıktı: docs/yuzey_temel/<ad>/{olcum.json, kayit.json, log_yuzey.txt, log_tam.txt, cfg_tam.cfg, cfg_yuzey.cfg}
Büyük ara dosyalar (polyMesh, VTK) --sakla verilmedikçe silinir.
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUN = os.path.join(ROOT, "run")
DOCS = os.environ.get("YUZEY_DOCS", os.path.join(ROOT, "docs", "yuzey_temel"))


def sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def git(*a):
    return subprocess.run(["git", "-C", ROOT] + list(a), capture_output=True, text=True).stdout.strip()


def cfg_kur(taban, degisiklik, yuzey_only, ad, vtk=None):
    sat = [l.rstrip("\r\n") for l in open(os.path.join(RUN, taban))]
    out = []
    drop = {"output", "keepStages", "runRecord", "blRecord", "surfaceOnly"}
    drop |= {k for k in degisiklik if k != "faceSize"}
    if "faceSize" in degisiklik:
        drop.add("faceSize")
    for l in sat:
        w = l.split()
        if not w or w[0] in drop:
            continue
        if yuzey_only and w[0] == "layers":
            continue
        out.append(l)
    for k, v in degisiklik.items():
        if k == "faceSize":
            for x in v.split(";"):
                out.append("faceSize " + x.replace(":", " "))
        else:
            out.append(f"{k} {v}")
    if yuzey_only:
        out.append(f"surfaceOnly yout/{ad}/s.vtk")
    else:
        out += [f"output openfoam yout/{ad}/case", "keepStages bl tet", f"runRecord yout/{ad}/polyMesher_kayit.json",
                f"blRecord yout/{ad}/bl_kayit.json"]
    return "\n".join(out) + "\n"


def calistir(cfg_yol, log_yol):
    t0 = time.time()
    with open(log_yol, "w") as lg:
        p = subprocess.run([os.path.join(ROOT, "polyMesher"), cfg_yol], cwd=RUN, stdout=lg, stderr=subprocess.STDOUT)
    return time.time() - t0, p.returncode


def hucre_sayisi(case):
    for d in ("constant/polyMesh", "polyMesh", "."):
        f = os.path.join(case, d, "owner")
        if os.path.exists(f):
            m = re.search(r"nCells:\s*(\d+)", open(f, errors="ignore").read(2000))
            return int(m.group(1)) if m else None
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ad", required=True)
    ap.add_argument("--taban", default="new3ar.cfg")
    ap.add_argument("--degisiklik", action="append", default=[], help="anahtar=değer (faceSize için yama:h;yama:h)")
    ap.add_argument("--bolge-dosyasi", default=os.path.join(ROOT, "docs", "yuzey_temel", "bolgeler.json"))
    ap.add_argument("--sakla", action="store_true")
    ap.add_argument("--olcme-yok", action="store_true")
    ap.add_argument("--vtk", action="store_true", help="bölge çokgenlerini yuzey_temel/<ad>/vtk altına yaz")
    ap.add_argument("--kapak-yok", action="store_true")
    ap.add_argument("--sadece-yuzey", action="store_true",
                    help="tam koşu yapılmadı / başarısız: yalnız surfaceOnly koşusu + (i) ölçümü (kayit.json'a dokunmaz)")
    a = ap.parse_args()
    deg = dict(x.split("=", 1) for x in a.degisiklik)
    cikti = os.path.join(DOCS, a.ad)
    os.makedirs(cikti, exist_ok=True)
    os.makedirs(os.path.join(RUN, "yout", a.ad), exist_ok=True)
    os.makedirs(os.path.join(RUN, "yv"), exist_ok=True)
    cs, ct = os.path.join(RUN, "yv", a.ad + "_s.cfg"), os.path.join(RUN, "yv", a.ad + ".cfg")
    open(cs, "w").write(cfg_kur(a.taban, deg, True, a.ad))
    open(ct, "w").write(cfg_kur(a.taban, deg, False, a.ad))
    shutil.copy(cs, os.path.join(cikti, "cfg_yuzey.cfg"))
    shutil.copy(ct, os.path.join(cikti, "cfg_tam.cfg"))
    ts, rs = calistir(f"yv/{a.ad}_s.cfg", os.path.join(cikti, "log_yuzey.txt"))
    # yerel eğrilik şartının SONUÇ üzerinde ölçümü (tools/yuzey_egrilik.py), yüzey koşusunun VTK'sı üzerinde
    try:
        kv = {}
        for l in open(cs):
            w = l.split()
            if len(w) >= 2:
                kv[w[0]] = w[1]
        subprocess.run([sys.executable, os.path.join(ROOT, "tools", "yuzey_egrilik.py"), os.path.join(RUN, "yout", a.ad, "s.vtk"),
                        "--step", os.path.join(RUN, kv["geometry"]), "--aci", kv.get("curvatureAngle", "18"), "--hmin", kv["minSize"],
                        "--bolge-dosyasi", a.bolge_dosyasi, "--json", os.path.join(cikti, "egrilik.json")], check=True,
                       stdout=open(os.path.join(cikti, "egrilik.txt"), "w"))
    except Exception as ex:  # noqa: BLE001
        print("egrilik olcumu yapilamadi:", ex, flush=True)
    if a.sadece_yuzey:
        oc = [sys.executable, os.path.join(ROOT, "tools", "yuzey_olcum.py"), "olc", "--cfg", cs, "--calisma", RUN,
              "--ucgen", os.path.join(RUN, "yout", a.ad, "s.vtk"), "--bolge-dosyasi", a.bolge_dosyasi,
              "--json", os.path.join(cikti, "olcum.json"), "--etiket", a.ad + " (yalniz yuzey)"]
        if a.vtk:
            oc += ["--vtk-dizini", os.path.join("/tmp/yz/vtk", a.ad)]
        subprocess.run(oc, check=True)
        json.dump({"ad": a.ad, "yuzey_kosusu_sure_s": round(ts, 2)}, open(os.path.join(cikti, "kayit_yuzey.json"), "w"))
        if not a.sakla:
            shutil.rmtree(os.path.join(RUN, "yout", a.ad), ignore_errors=True)
        return
    tt, rt = calistir(f"yv/{a.ad}.cfg", os.path.join(cikti, "log_tam.txt"))
    lt = open(os.path.join(cikti, "log_tam.txt"), errors="ignore").read()
    ls = open(os.path.join(cikti, "log_yuzey.txt"), errors="ignore").read()
    m1 = re.search(r"surface: (\d+) triangles, (\d+) nodes", lt)
    m2 = re.search(r"surface mesh: (\d+) triangles", ls)
    mr = re.search(r"RESULT: ([^\n]*?)\s+\(([\d.]+)s\)", lt)
    ms = re.search(r"RESULT: ([^\n]*?)\s+\(([\d.]+)s\)", ls)
    case = os.path.join(RUN, "yout", a.ad, "case")
    kayit = {
        "ad": a.ad, "taban_cfg": a.taban, "degisiklik": deg,
        "zaman_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "backend": {"ikili_sha256": sha(os.path.join(ROOT, "polyMesher")), "git_head": git("rev-parse", "HEAD"),
                    "polyMesher_cpp_blob": git("hash-object", "polyMesher.cpp"),
                    "pm_blob": {f: git("hash-object", f) for f in ("pm_bl.hpp", "pm_blhost.hpp", "pm_blmath.hpp", "pm_surf.hpp", "pm_surfhost.hpp")},
                    "kaynak_degisti_mi": bool(git("status", "--porcelain", "--", "polyMesher.cpp", "pm_bl.hpp", "pm_blhost.hpp",
                                                  "pm_blmath.hpp"))},
        "gmsh": subprocess.run([sys.executable, "-c", "import gmsh;print(gmsh.__version__)"], capture_output=True,
                               text=True).stdout.strip(),
        "geometri_sha256": sha(os.path.join(RUN, "geometry.step")),
        "cfg_sha256": {"tam": sha(ct), "yuzey": sha(cs)},
        "yuzey_kosusu": {"sure_s": round(ts, 2), "dönüş": rs, "sonuc": ms.group(1) if ms else None,
                         "ucgen": int(m2.group(1)) if m2 else None},
        "tam_kosu": {"sure_s": round(tt, 2), "dönüş": rt, "sonuc": mr.group(1) if mr else None,
                     "backend_raporlanan_sure_s": float(mr.group(2)) if mr else None,
                     "ucgen": int(m1.group(1)) if m1 else None, "dugum_yuzey": int(m1.group(2)) if m1 else None,
                     "hucre": hucre_sayisi(case)},
        "ucgen_sayisi_ayni": (m1 is not None and m2 is not None and m1.group(1) == m2.group(1)),
    }
    json.dump(kayit, open(os.path.join(cikti, "kayit.json"), "w"), indent=1)
    print(json.dumps(kayit["tam_kosu"]), json.dumps(kayit["yuzey_kosusu"]), "ucgen_ayni:", kayit["ucgen_sayisi_ayni"], flush=True)
    if not a.olcme_yok and rt == 0 and rs == 0:
        oc = [sys.executable, os.path.join(ROOT, "tools", "yuzey_olcum.py"), "olc", "--cfg", ct, "--calisma", RUN,
              "--ucgen", os.path.join(RUN, "yout", a.ad, "s.vtk"), "--poly", case, "--bolge-dosyasi", a.bolge_dosyasi,
              "--json", os.path.join(cikti, "olcum.json"), "--etiket", a.ad]
        if not a.kapak_yok:
            oc += ["--kapak", os.path.join(RUN, "yout", a.ad, "stage_core_tets.vtk"), "--kayit",
                   os.path.join(RUN, "yout", a.ad, "bl_kayit.json")]
        if a.vtk:
            oc += ["--vtk-dizini", os.path.join("/tmp/yz/vtk", a.ad)]
        t0 = time.time()
        subprocess.run(oc, check=True)
        print("olcum", round(time.time() - t0, 1), "s", flush=True)
    if not a.sakla:
        shutil.rmtree(os.path.join(RUN, "yout", a.ad), ignore_errors=True)


if __name__ == "__main__":
    main()
