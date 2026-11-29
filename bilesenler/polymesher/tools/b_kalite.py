#!/usr/bin/env python3
"""Sinif (B) anahtarlarinin kalite karsilastirmasi: ayni cfg varsayilan ve anahtar(lar) acik kosulur, son agin kalite
sayilari yan yana yazilir.

Okunan gunluk satirlari: orthogonal quality (min, 0.10 / 0.20 alti hucre), non-orthogonality max, skewness max, RESULT,
[PLANAR] (ustu_sonra, tasima_sonrasi_ustu, en_kotu, min_flatness), [BL] final (yama basina T ve d1), [CAPTRANS] olcu=q
kapsam=kap (p50 / p90 / p99), [STAGE] sureleri.  --checkmesh: OpenFOAM checkMesh (tools/checkmesh.sh) "Mesh OK" mi.

Ornek (deponun kokunden):
  python3 tools/b_kalite.py --durum run/new3ar.cfg --varyant "planarColoring on" --varyant "optimizeColoring on" \\
      --varyant "planarColoring on; optimizeColoring on" --is-parcacigi 2 --checkmesh --md /tmp/b.md
"""
import argparse
import os
import re
import shutil
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import perf_karsilastir as pk  # noqa: E402

KV = re.compile(r"(\w+)=(\S+)")


def ozet(gunluk):
    d = {}
    for ln in gunluk.splitlines():
        s = ln.strip()
        m = re.search(r"orthogonal quality \(polyhedral, larger is better\): min ([-0-9.e]+);.*cells below 0.10: (\d+), below 0.20: (\d+)", s)
        if m:
            d["oq_min"], d["oq<0.1"], d["oq<0.2"] = float(m.group(1)), int(m.group(2)), int(m.group(3))
        m = re.match(r"non-orthogonality max ([0-9.]+)", s)
        if m:
            d["nonortho_max"] = float(m.group(1))
        m = re.match(r"skewness max ([0-9.]+)", s)
        if m:
            d["skew_max"] = float(m.group(1))
        if s.startswith("[PLANAR] yuz="):
            kv = dict(KV.findall(s))
            for k in ("ustu_once", "tasima_sonrasi_ustu", "ustu_sonra", "eklenen_yuz", "en_kotu", "min_flatness"):
                d["pl_" + k] = float(kv[k]) if "." in kv[k] else int(kv[k])
        if s.startswith("[BL] final patch="):
            kv = dict(KV.findall(s))
            d["bl_T_" + kv["patch"]] = float(kv["T"])
            d["bl_d1_" + kv["patch"]] = float(kv["d1"])
        if s.startswith("[CAPTRANS] olcu=q kapsam=kap "):
            kv = dict(KV.findall(s))
            for k in ("p50", "p90", "p99"):
                d["cap_q_" + k] = float(kv[k])
        if s.startswith("RESULT:"):
            d["sonuc"] = s[7:].split("(")[0].strip()
        m = re.match(r"\[STAGE\] (POLY|POLYQUALITY|PLANAR) end ([0-9.]+)s", s)
        if m:
            d["t_" + m.group(1)] = float(m.group(2))
    return d


def checkmesh(dizin):
    for kok, dirs, _ in os.walk(dizin):
        if os.path.basename(kok) == "polyMesh" and os.path.basename(os.path.dirname(kok)) == "constant":
            case = os.path.dirname(os.path.dirname(kok))
            r = subprocess.run(["bash", os.path.join(os.path.dirname(os.path.abspath(__file__)), "checkmesh.sh"), case],
                               stdout=subprocess.PIPE, stderr=subprocess.STDOUT, universal_newlines=True)
            if r.returncode == 0:
                return "Mesh OK"
            hatalar = []
            try:
                for ln in open(os.path.join(case, "checkMesh.log"), errors="replace"):
                    if ln.strip().startswith("***"):
                        hatalar.append(ln.strip()[3:].split(",")[0].split("(")[0].strip()[:40])
            except OSError:
                pass
            return "FAILED(%s)" % "/".join(hatalar)
    return "-"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--ikili", default="./polyMesher")
    ap.add_argument("--durum", action="append", required=True)
    ap.add_argument("--varyant", action="append", default=[], help='ek cfg satirlari ("a b; c d")')
    ap.add_argument("--is-parcacigi", type=int, default=1)
    ap.add_argument("--is-dizini", default="/tmp/b_kalite")
    ap.add_argument("--checkmesh", action="store_true")
    ap.add_argument("--md", default="")
    a = ap.parse_args()
    satirlar = []
    for durum in a.durum:
        sonuc = []
        for v in [""] + a.varyant:
            ek = [s.strip() for s in v.split(";") if s.strip()]
            d = os.path.join(a.is_dizini, "k")
            r = pk.kos(a.ikili, durum, ek, d, a.is_parcacigi, {})
            o = ozet(r["gunluk"])
            o["kod"] = r["kod"]
            if a.checkmesh:
                o["checkMesh"] = checkmesh(d)
            sonuc.append((v or "varsayilan", o))
            shutil.rmtree(d, ignore_errors=True)
            print("%s | %s | %s" % (os.path.basename(durum), v or "varsayilan", " ".join("%s=%s" % kv for kv in sorted(o.items()))), flush=True)
        anahtarlar = []
        for _, o in sonuc:
            for k in o:
                if k not in anahtarlar:
                    anahtarlar.append(k)
        satirlar.append("\n### %s\n" % os.path.basename(durum))
        satirlar.append("| olcu | " + " | ".join(v for v, _ in sonuc) + " |")
        satirlar.append("|---|" + "---|" * len(sonuc))
        for k in sorted(anahtarlar):
            satirlar.append("| %s | %s |" % (k, " | ".join(str(o.get(k, "")) for _, o in sonuc)))
    if a.md:
        with open(a.md, "a") as f:
            f.write("\n".join(satirlar) + "\n")
    print("\n".join(satirlar))


if __name__ == "__main__":
    main()
