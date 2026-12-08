#!/usr/bin/env python3
"""OSCAR Private — İP-8b7 sürücü testi karşılaştırıcısı (tests/surucu_testi.sh kullanır; yalnız Python std).

Kullanım:
  python3 -B tests/surucu_kontrol.py bit  ETIKET A_KOK A_CIKTI A_ZAMAN  B_KOK B_CIKTI B_ZAMAN
      İki koşunun BİT-AYNILIĞI: <kök>/<zaman>/ alan dosyaları (SHA-256, oscar_written.lst hariç), <çıktı>/residuals.csv,
      <kök>/postProcessing/**/*.dat, summary.json (elapsed_s ve files hariç, sıralı anahtar). Tek satır "BIT <etiket> GEÇTİ|KALDI ...".
  python3 -B tests/surucu_kontrol.py bitdir ETIKET A_DIZIN B_DIZIN
      İki dizin ağacındaki tüm dosyalar (göreli yol + içerik) aynı mı (ör. processor*/<N>/).
  python3 -B tests/surucu_kontrol.py fark ETIKET TOL REF_KOK REF_CIKTI REF_ZAMAN KOK CIKTI ZAMAN [--iter-esit]
      Seri referansa göre sayısal fark: summary.json sayıları (mesh, patches, global; ölçek kuralı aşağıda) ve <zaman>/ alanları
      (iç alan + yama değerleri; L∞ / max|ref|, ölçek iç+yama). En büyük bağıl fark <= TOL ise GEÇTİ. --iter-esit: iterasyon sayısı aynı olmalı
      (yoksa |Δ| <= max(3, %3)). Kalıntılar yalnız mertebe (|log10 oranı| <= 1) olarak BİLGİ satırında.
Ölçek: patches[i].<anahtar> -> tüm yamalarda aynı anahtarın maks |değeri| (vektörde maks |bileşen|); global.mass_imbalance ->
  inlet_mass_flow; global.heat_imbalance -> maks |heat_rate|; mass_imbalance_rel -> 1; diğerleri kendi büyüklüğü
  (taban 1e-300). Çıkış 0 GEÇTİ, 1 KALDI, 2 kullanım.
"""
import glob
import hashlib
import json
import math
import os
import re
import sys

sys.dont_write_bytecode = True


def sha_file(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def summary_norm(p):
    d = json.load(open(p))
    d.pop("elapsed_s", None)
    d.pop("files", None)
    return hashlib.sha256(json.dumps(d, sort_keys=True).encode()).hexdigest()


def run_files(kok, cikti, zaman):
    """{ad: sha} — karşılaştırılan dosyalar."""
    out = {}
    td = os.path.join(kok, zaman)
    for f in sorted(os.listdir(td)) if os.path.isdir(td) else []:
        fp = os.path.join(td, f)
        if os.path.isfile(fp) and f != "oscar_written.lst" and not f.endswith(".oscar_tmp"):
            out["alan/" + f] = sha_file(fp)
    rc = os.path.join(cikti, "residuals.csv")
    if os.path.isfile(rc):
        out["residuals.csv"] = sha_file(rc)
    sm = os.path.join(cikti, "summary.json")
    if os.path.isfile(sm):
        out["summary(-elapsed,-files)"] = summary_norm(sm)
    for f in sorted(glob.glob(os.path.join(kok, "postProcessing", "**", "*.dat"), recursive=True)):
        out["pp/" + os.path.relpath(f, os.path.join(kok, "postProcessing"))] = sha_file(f)
    return out


def tree_files(d):
    out = {}
    for r, _, fs in os.walk(d):
        for f in fs:
            p = os.path.join(r, f)
            out[os.path.relpath(p, d)] = sha_file(p)
    return out


def cmp_maps(etiket, a, b, enaz):
    eksik = sorted(set(a) ^ set(b))
    fark = sorted(k for k in set(a) & set(b) if a[k] != b[k])
    ok = not eksik and not fark and len(a) >= enaz
    print("BIT %s %s: %d dosya%s%s" % (etiket, "GEÇTİ" if ok else "KALDI", len(set(a) & set(b)),
                                          ("; farklı: " + ",".join(fark[:6])) if fark else "",
                                          ("; yalnız birinde: " + ",".join(eksik[:6])) if eksik else ""))
    return 0 if ok else 1


# ------------------------------------------------------------------ OpenFOAM ascii alan okuyucu (yalnız bu çözücünün yazdığı biçim)
NUM = re.compile(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?|nan|inf", re.I)


def read_list(txt, pos):
    """pos: 'nonuniform List<...>' sonrası. Döner (değer listesi (düz), ncomp, yeni pos)."""
    m = re.compile(r"List<(scalar|vector)>\s*(\d+)\s*\(").search(txt, pos)
    ncomp = 1 if m.group(1) == "scalar" else 3
    n = int(m.group(2))
    i = m.end()
    if n == 0:
        return [], ncomp, txt.index(")", i) + 1
    depth, j = 1, i
    while depth:
        c = txt[j]
        if c == "(":
            depth += 1
        elif c == ")":
            depth -= 1
        j += 1
    vals = [float(x) for x in NUM.findall(txt[i:j - 1])]
    if len(vals) != n * ncomp:
        raise ValueError("liste boyu %d != %d" % (len(vals), n * ncomp))
    return vals, ncomp, j


def read_field(p):
    txt = open(p, errors="replace").read()
    if "format      binary" in txt[:600] or "format binary" in txt[:600]:
        raise ValueError("ikili alan desteklenmez: " + p)
    out = {}
    k = txt.index("internalField")
    v, nc, pos = read_list(txt, k)
    out["internal"] = (v, nc)
    bf = txt.index("boundaryField", pos)
    for m in re.finditer(r"\n\s{4}(\S+)\s*\n\s{4}\{([^}]*?)value\s+nonuniform", txt[bf:]):
        name = m.group(1)
        vv, nc2, _ = read_list(txt, bf + m.end())
        out["b:" + name] = (vv, nc2)
    return out


def field_diff(a, b):
    """max bağıl fark (ölçek: referans alanın iç + yama değerlerinin maks |değer|ı; vektörde maks |v|)."""
    worst = 0.0
    scale = 0.0
    for key, (va, nc) in a.items():
        if nc == 1:
            scale = max(scale, max((abs(x) for x in va), default=0.0))
        else:
            scale = max(scale, max((math.sqrt(va[i] ** 2 + va[i + 1] ** 2 + va[i + 2] ** 2) for i in range(0, len(va), 3)),
                                   default=0.0))
    scale = max(scale, 1e-300)
    for key in a:
        if key not in b:
            return float("inf"), key + " yok"
        x, y = a[key][0], b[key][0]
        if len(x) != len(y):
            return float("inf"), key + " boyut"
        d = max((abs(p - q) for p, q in zip(x, y)), default=0.0)
        worst = max(worst, d / scale)
    return worst, ""


def flat_summary(d):
    """[(anahtar, değer, ölçek)]"""
    out = []
    for k, v in d.get("mesh", {}).items():
        out.append(("mesh." + k, float(v), abs(float(v))))
    pats = d.get("patches", [])
    keys = set()
    for p in pats:
        keys |= set(k for k, v in p.items() if isinstance(v, (int, float, list)) and not isinstance(v, bool))
    for k in sorted(keys):
        sc = 0.0
        for p in pats:
            v = p.get(k)
            if isinstance(v, list):
                sc = max(sc, max(abs(float(x)) for x in v))
            elif isinstance(v, (int, float)):
                sc = max(sc, abs(float(v)))
        for p in pats:
            v = p.get(k)
            if v is None:
                continue
            if isinstance(v, list):
                for i, x in enumerate(v):
                    out.append(("patches.%s.%s[%d]" % (p["name"], k, i), float(x), sc))
            else:
                out.append(("patches.%s.%s" % (p["name"], k), float(v), sc))
    g = d.get("global", {})
    qmax = max([abs(float(p.get("heat_rate", 0.0))) for p in pats] + [0.0])
    for k, v in g.items():
        if k == "mass_imbalance":
            sc = abs(float(g.get("inlet_mass_flow", 0.0)))
        elif k == "mass_imbalance_rel":
            sc = 1.0
        elif k == "heat_imbalance":
            sc = qmax
        else:
            sc = abs(float(v))
        out.append(("global." + k, float(v), sc))
    return out


def cmd_fark(argv):
    etiket, tol = argv[0], float(argv[1])
    rk, rc, rz, k, c, z = argv[2:8]
    iter_esit = "--iter-esit" in argv[8:]
    a = json.load(open(os.path.join(rc, "summary.json")))
    b = json.load(open(os.path.join(c, "summary.json")))
    worst, wk = 0.0, ""
    if a.get("status") == "error" or b.get("status") == "error":
        print("FARK %s KALDI: summary status=error" % etiket)
        return 1
    fa = {x[0]: x for x in flat_summary(a)}
    fb = {x[0]: x for x in flat_summary(b)}
    if set(fa) != set(fb):
        print("FARK %s KALDI: summary anahtarları farklı: %s" % (etiket, sorted(set(fa) ^ set(fb))[:5]))
        return 1
    for key, (_, x, sc) in fa.items():
        y = fb[key][1]
        r = abs(x - y) / max(sc, 1e-300) if x != y else 0.0
        if r > worst:
            worst, wk = r, key
    sworst, swk = worst, wk
    # alanlar
    fworst, fwk = 0.0, ""
    ta, tb = os.path.join(rk, rz), os.path.join(k, z)
    names = sorted(f for f in os.listdir(ta) if os.path.isfile(os.path.join(ta, f)) and f != "oscar_written.lst") \
        if os.path.isdir(ta) else []
    for f in names:
        if not os.path.isfile(os.path.join(tb, f)):
            print("FARK %s KALDI: alan %s yok" % (etiket, f))
            return 1
        r, why = field_diff(read_field(os.path.join(ta, f)), read_field(os.path.join(tb, f)))
        if why:
            print("FARK %s KALDI: alan %s: %s" % (etiket, f, why))
            return 1
        if r > fworst:
            fworst, fwk = r, f
    ia, ib = a.get("iterations", 0), b.get("iterations", 0)
    iok = ia == ib if iter_esit else abs(ia - ib) <= max(3, 0.03 * max(ia, ib))
    rmax = 0.0
    for kk, va in a.get("residuals", {}).items():
        vb = b.get("residuals", {}).get(kk)
        if vb is not None and va > 0 and vb > 0:
            rmax = max(rmax, abs(math.log10(va / vb)))
    ok = max(sworst, fworst) <= tol and iok and len(names) > 0
    print("FARK %s %s: özet %.3e (%s), alan %.3e (%s; %d alan), iterasyon %d/%d, kalıntı mertebe |log10| %.2f, tol %.0e" %
          (etiket, "GEÇTİ" if ok else "KALDI", sworst, swk, fworst, fwk, len(names), ia, ib, rmax, tol))
    return 0 if ok else 1


def main(argv):
    if len(argv) < 2:
        print(__doc__)
        return 2
    c = argv[1]
    if c == "bit" and len(argv) == 9:
        a = run_files(argv[3], argv[4], argv[5])
        b = run_files(argv[6], argv[7], argv[8])
        return cmp_maps(argv[2], a, b, 3)
    if c == "bitdir" and len(argv) == 5:
        return cmp_maps(argv[2], tree_files(argv[3]), tree_files(argv[4]), 1)
    if c == "fark" and len(argv) >= 10:
        return cmd_fark(argv[2:])
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
