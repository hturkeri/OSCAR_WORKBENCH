#!/usr/bin/env python3
"""OSCAR Private — iki regresyon koşusunu BİT DÜZEYİNDE karşılaştırır (mimari geçiş kapısı).

Kullanım:
    python3 -B tests/bit_karsilastir.py <taban_calisma_dizini> <yeni_calisma_dizini> [--ozet-md DOSYA] [--json DOSYA]

  taban_calisma_dizini  tests/regresyon.py'nin TABAN ikiliyle (ör. PR'ın hedef dalı) koştuğu çalışma dizini
  yeni_calisma_dizini   aynı vakaların YENİ ikiliyle (ör. PR) koştuğu çalışma dizini
  --ozet-md DOSYA       Markdown özet tablosu (GitHub Actions $GITHUB_STEP_SUMMARY için) bu dosyaya EKLENİR
  --json DOSYA          makine okunur sonuç (vaka -> dosya -> durum/ayrıntı)
  --yalniz-ortak        yalnız iki tarafta da çıktısı olan vakalar karşılaştırılır; yalnız bir tarafta olan vaka
                        (PR'ın eklediği yeni vaka, taban ikilinin henüz koşamadığı vaka) BİLGİ olarak listelenir

Neden: regresyon.py'nin referans karşılaştırması summary.json üzerinde (12 anlamlı basamak, bağıl 1e-8) çalışır ve
farklı makinede üretilmiş referansla kıyaslar. Mimari geçiş (Faz 0 madde 8, strangler) her PR'da "13 regresyon
koşusu bit düzeyinde aynı" kapısına dayanır; bu kapı yalnız AYNI makinede, AYNI derleyiciyle derlenmiş iki ikilinin
çıktıları karşılaştırılarak sağlam kurulur (farklı glibc/libm sürümleri son biti değiştirebilir). CI'da taban ve PR
ikilisi aynı koşucuda derlenip koşulur, sonra bu betik çağrılır.

Karşılaştırılan (her out_* vaka dizini ve döndürülmüş ağ dizinleri <vaka>_mesh/ için):
  result.vtu, boundary.vtp  ham ekli VTK XML: dosya baytı birebir aynı olmalı. Farklıysa her dizi (Float64/Int64)
                            ayrı çözülür ve farklı öğe sayısı, en büyük |Δ|, en büyük bağıl fark, en büyük ULP
                            uzaklığı raporlanır (çözülemeyen başlık farkı da fark sayılır).
  residuals.csv             bayt bayt (ilk farklı satır raporlanır).
  summary.json              elapsed_s (duvar saati) atılır; kalan JSON değerleri birebir (tür ve değer) aynı olmalı.
  diğer dosyalar            (polyMesh points/faces/owner/neighbour/boundary, OpenFOAM biçimli alanlar, ...) bayt bayt.
  Günlükler (*.log) ve vaka girdileri (<vaka>.json: yol içerir) karşılaştırılmaz.
Bir tarafta olup diğerinde olmayan çıktı dosyası FARK sayılır.

Yalnız Python standart kütüphanesi. Çıkış kodu: 0 hepsi birebir, 1 en az bir fark, 2 kullanım hatası.
"""
import json
import math
import os
import re
import struct
import sys

sys.dont_write_bytecode = True

ATLA_DOSYA = re.compile(r"\.log$")
ATLA_SUMMARY = {"elapsed_s"}
_TIP = {"Float64": ("d", 8), "Float32": ("f", 4), "Int64": ("q", 8), "Int32": ("i", 4), "UInt8": ("B", 1),
        "UInt64": ("Q", 8)}


# ---------------------------------------------------------------- VTK (ham ekli) okuyucu
def vtk_diziler(yol):
    """{(bölüm, ad): (tip, bayt)} ve başlık metni. bölüm: cell/point/points/cells/diğer."""
    ham = open(yol, "rb").read()
    i = ham.find(b"<AppendedData")
    if i < 0:
        raise ValueError("AppendedData yok")
    j = ham.index(b"_", i) + 1
    bas = ham[:i].decode("utf-8")
    out = {}
    bolum = "diğer"
    for satir in bas.splitlines():
        for etiket, ad in (("<CellData", "cell"), ("<PointData", "point"), ("<Points", "points"), ("<Cells", "cells"),
                           ("<Polys", "polys"), ("<Verts", "verts"), ("<Lines", "lines")):
            if etiket in satir:
                bolum = ad
        m = re.search(r'<DataArray type="(\w+)"(?: Name="([^"]*)")?(?: NumberOfComponents="(\d+)")? '
                      r'format="appended" offset="(\d+)"', satir)
        if not m:
            continue
        tip, ad, off = m.group(1), m.group(2) or "?", int(m.group(4))
        p = j + off
        nb = struct.unpack_from("<Q", ham, p)[0]
        out[(bolum, ad)] = (tip, ham[p + 8:p + 8 + nb])
    return out, bas


def _ulp_sirasi(x):
    """Float64 bit desenini işaretli tamsayı sırasına çevirir (komşu float'lar ardışık tamsayı)."""
    b = struct.unpack("<q", struct.pack("<d", x))[0]
    return b if b >= 0 else -(b & 0x7FFFFFFFFFFFFFFF)


def dizi_farki(tip, a, b):
    """İki ham dizinin farkı: dict(n, n_fark, maks_abs, maks_bagil, maks_ulp)."""
    if tip not in _TIP:
        return {"n": None, "n_fark": None, "not": "bilinmeyen tip %s" % tip}
    kod, boy = _TIP[tip]
    if len(a) != len(b):
        return {"n": (len(b) // boy, len(a) // boy), "n_fark": None, "not": "öğe sayısı farklı"}
    n = len(a) // boy
    va = struct.unpack("<%d%s" % (n, kod), a)
    vb = struct.unpack("<%d%s" % (n, kod), b)
    nf, mabs, mbag, mulp = 0, 0.0, 0.0, 0
    for x, y in zip(va, vb):
        if x == y and (kod not in "df" or struct.pack("<d", x) == struct.pack("<d", y)):
            continue
        nf += 1
        if isinstance(x, float) and (math.isnan(x) or math.isnan(y)):
            mabs = mbag = float("nan")
            continue
        d = abs(x - y)
        mabs = max(mabs, d)
        s = max(abs(x), abs(y))
        if s > 0:
            mbag = max(mbag, d / s)
        if kod == "d":
            mulp = max(mulp, abs(_ulp_sirasi(x) - _ulp_sirasi(y)))
    return {"n": n, "n_fark": nf, "maks_abs": mabs, "maks_bagil": mbag, "maks_ulp": mulp if kod == "d" else None}


def vtk_karsilastir(ta, ye):
    """(birebir mi, ayrıntı satırları)."""
    if open(ta, "rb").read() == open(ye, "rb").read():
        return True, []
    sat = []
    try:
        da, ba = vtk_diziler(ta)
        db, bb = vtk_diziler(ye)
    except Exception as ex:
        return False, ["çözülemedi: %s" % ex]
    if ba != bb:
        sat.append("XML başlığı farklı (dizi düzeni / boyutlar)")
    for k in sorted(set(da) | set(db)):
        if k not in da or k not in db:
            sat.append("%s/%s: %s" % (k[0], k[1], "yalnız tabanda" if k in da else "yalnız yenide"))
            continue
        (t1, a), (t2, b) = da[k], db[k]
        if t1 == t2 and a == b:
            continue
        if t1 != t2:
            sat.append("%s/%s: tip %s -> %s" % (k[0], k[1], t1, t2))
            continue
        f = dizi_farki(t1, a, b)
        if f.get("n_fark") is None:
            sat.append("%s/%s: %s %s" % (k[0], k[1], f.get("not", ""), f.get("n", "")))
        else:
            sat.append("%s/%s: %d/%d öğe farklı, maks|Δ|=%.3e, maks bağıl=%.3e%s" % (
                k[0], k[1], f["n_fark"], f["n"], f["maks_abs"], f["maks_bagil"],
                (", maks ULP=%d" % f["maks_ulp"]) if f["maks_ulp"] is not None else ""))
    if not sat:
        sat.append("dizi verisi aynı, dosya baytı farklı (başlık/dolgu)")
    return False, sat


# ---------------------------------------------------------------- diğer dosya türleri
def _duz(o, ad=""):
    if isinstance(o, dict):
        r = {}
        for k, v in o.items():
            r.update(_duz(v, ad + "/" + k))
        return r
    if isinstance(o, list):
        r = {}
        for i, v in enumerate(o):
            r.update(_duz(v, "%s[%d]" % (ad, i)))
        return r
    return {ad: o}


def summary_karsilastir(ta, ye):
    a = json.load(open(ta, encoding="utf-8"))
    b = json.load(open(ye, encoding="utf-8"))
    for s in (a, b):
        for k in ATLA_SUMMARY:
            s.pop(k, None)
    fa, fb = _duz(a), _duz(b)
    sat = []
    for k in sorted(set(fa) | set(fb)):
        x, y = fa.get(k, "(yok)"), fb.get(k, "(yok)")
        if type(x) is not type(y) or x != y:
            sat.append("%s: %r -> %r" % (k, x, y))
    return not sat, sat[:20] + (["... (%d alan daha)" % (len(sat) - 20)] if len(sat) > 20 else [])


def metin_karsilastir(ta, ye):
    a, b = open(ta, "rb").read(), open(ye, "rb").read()
    if a == b:
        return True, []
    la, lb = a.split(b"\n"), b.split(b"\n")
    for i, (x, y) in enumerate(zip(la, lb)):
        if x != y:
            return False, ["ilk fark satır %d: %r -> %r" % (i + 1, x[:120].decode("utf-8", "replace"),
                                                             y[:120].decode("utf-8", "replace"))]
    return False, ["satır sayısı %d -> %d" % (len(la), len(lb))]


def dosya_karsilastir(ta, ye):
    ad = os.path.basename(ta)
    if ad.endswith((".vtu", ".vtp")):
        return vtk_karsilastir(ta, ye)
    if ad == "summary.json":
        return summary_karsilastir(ta, ye)
    return metin_karsilastir(ta, ye)


# ---------------------------------------------------------------- koşu dizinleri
def ciktilar(kok):
    """{vaka: {göreli dosya yolu: mutlak yol}}: out_<vaka>/ ve <vaka>_mesh/ altındaki tüm dosyalar."""
    r = {}
    for d in sorted(os.listdir(kok)):
        p = os.path.join(kok, d)
        if not os.path.isdir(p):
            continue
        if d.startswith("out_"):
            vaka = d[4:]
        elif d.endswith("_mesh"):
            vaka = d[:-5] + " (ağ)"
        else:
            continue
        dosyalar = {}
        for kokd, _, adlar in os.walk(p):
            for a in adlar:
                if ATLA_DOSYA.search(a):
                    continue
                m = os.path.join(kokd, a)
                dosyalar[os.path.relpath(m, kok)] = m
        r[vaka] = dosyalar
    return r


def main(argv):
    pos, ozet_md, json_out, ortak = [], None, None, False
    i = 0
    while i < len(argv):
        if argv[i] == "--ozet-md" and i + 1 < len(argv):
            ozet_md = argv[i + 1]; i += 2; continue
        if argv[i] == "--json" and i + 1 < len(argv):
            json_out = argv[i + 1]; i += 2; continue
        if argv[i] == "--yalniz-ortak":
            ortak = True; i += 1; continue
        if argv[i].startswith("-"):
            print(__doc__); return 2
        pos.append(argv[i]); i += 1
    if len(pos) != 2 or not all(os.path.isdir(p) for p in pos):
        print(__doc__)
        return 2
    taban, yeni = ciktilar(pos[0]), ciktilar(pos[1])
    if not taban and not yeni:
        print("HATA: iki dizinde de out_* vaka çıktısı yok")
        return 2
    sonuc = {}
    tablo = []   # (vaka, dosya sayısı, farklı sayısı, durum)
    genel = True
    for vaka in sorted(set(taban) | set(yeni)):
        ta, ye = taban.get(vaka, {}), yeni.get(vaka, {})
        if ortak and not (ta and ye):
            tablo.append((vaka, len(ta) + len(ye), 0, "BİLGİ: yalnız " + ("tabanda" if ta else "yenide")))
            continue
        sv = {}
        nf = 0
        for rel in sorted(set(ta) | set(ye)):
            if rel not in ta or rel not in ye:
                ok, ay = False, ["yalnız %s" % ("tabanda" if rel in ta else "yenide")]
            else:
                ok, ay = dosya_karsilastir(ta[rel], ye[rel])
            sv[rel] = {"birebir": ok, "ayrinti": ay}
            if not ok:
                nf += 1
        n = len(set(ta) | set(ye))
        durum = "BİREBİR" if nf == 0 and ta and ye else "FARK"
        genel = genel and durum == "BİREBİR"
        sonuc[vaka] = sv
        tablo.append((vaka, n, nf, durum))

    print("Bit düzeyinde karşılaştırma\n  taban: %s\n  yeni : %s\n" % (os.path.abspath(pos[0]), os.path.abspath(pos[1])))
    print("%-30s %7s %7s  %s" % ("vaka", "dosya", "farklı", "durum"))
    for vaka, n, nf, durum in tablo:
        print("%-30s %7d %7d  %s" % (vaka, n, nf, durum))
    for vaka, sv in sonuc.items():
        for rel, d in sv.items():
            if not d["birebir"]:
                print("\n  FARK %s" % rel)
                for s in d["ayrinti"]:
                    print("      " + s)
    if not any(d in ("BİREBİR", "FARK") for _, _, _, d in tablo):
        print("\nHATA: iki tarafta ortak vaka yok; hiçbir şey karşılaştırılmadı")
        genel = False
    print("\nGENEL (bit düzeyi): " + ("BİREBİR" if genel else "FARK VAR"))

    if ozet_md:
        with open(ozet_md, "a", encoding="utf-8") as f:
            f.write("### OSCAR Private: bit düzeyinde eşdeğerlik (taban ↔ PR)\n\n")
            f.write("| vaka | dosya | farklı | durum |\n|---|---:|---:|---|\n")
            for vaka, n, nf, durum in tablo:
                f.write("| %s | %d | %d | %s |\n" % (vaka, n, nf, "✅ birebir" if durum == "BİREBİR" else
                                                      ("ℹ️ " + durum if durum.startswith("BİLGİ") else "❌ fark")))
            for vaka, sv in sonuc.items():
                for rel, d in sv.items():
                    if not d["birebir"]:
                        f.write("\n**%s**\n\n" % rel + "".join("- `%s`\n" % s for s in d["ayrinti"]))
            f.write("\n**Genel:** %s\n\n" % ("birebir" if genel else "FARK VAR"))
    if json_out:
        with open(json_out, "w", encoding="utf-8") as f:
            json.dump({"birebir": genel, "vakalar": sonuc}, f, indent=1, ensure_ascii=False)
    return 0 if genel else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
