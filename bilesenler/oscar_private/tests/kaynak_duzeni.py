#!/usr/bin/env python3
"""OSCAR Private — kaynak düzeni denetimi (src/ ağacı kategorilere göre mi, katmanlar doğru yönde mi?).

Kullanım:
    python3 -B tests/kaynak_duzeni.py                 denetle (çıkış 0: uygun, 1: ihlal var, 2: kullanım/kural dosyası hatası)
    python3 -B tests/kaynak_duzeni.py --grafik        kategori -> kategori #include grafiğini yaz (denetim de yapılır)
    python3 -B tests/kaynak_duzeni.py --json DOSYA    makine okunur sonuç
    python3 -B tests/kaynak_duzeni.py --ozet-md DOSYA Markdown özet (GitHub Actions $GITHUB_STEP_SUMMARY) bu dosyaya EKLENİR
    python3 -B tests/kaynak_duzeni.py --sessiz        yalnız ihlalleri yaz (Claude Code kancası için)

Kural dosyası: docs/kaynak_duzeni.json (kategoriler, izinli bağımlılıklar, geçici istisnalar, model kayıt yerleri).
İnsan okur belgesi: docs/KAYNAK_DUZENI.md (sınıflandırma kuralı ve "yeni dosya nereye?" karar ağacı).

Denetimler (HATA = çıkış 1; UYARI = çıkışı etkilemez):
  D1  src/ kökünde kaynak dosyası yok (her dosya bir kategori dizininde).                               HATA
  D2  her dosya kural dosyasındaki bir kategoriye düşer (en uzun önek eşleşmesi); bilinmeyen dizin =
      sınıflandırılmamış kod. Yeni kategori gerekiyorsa önce kural dosyasına ve KAYNAK_DUZENI.md'ye eklenir. HATA
  D3  src/ altında yalnız .cpp / .hpp.                                                                    HATA
  D4  yerel #include "..." src/ köküne göre yazılır ve var olan bir src dosyasını gösterir ("../" yok).     HATA
  D5  katman kuralı: A kategorisindeki dosya B kategorisinden yalnız A'nın izinli listesinde B varsa
      #include edebilir. Kural dışı kenar ancak 'gecici_istisnalar'da DOSYA ÇİFTİ olarak yazılıysa geçer
      (bilinen borç; yenisi eklenmez, mimari adımlarda azaltılır).                                         HATA
  D6  OSCAR_REGISTER_MODEL(Taban, ...) kaydı tabanın kayıt dizininde (ör. TurbulenceModel ->
      models/turbulence/). Kayıtlı bir model türü yanlış kategoriye düşerse hata.                         HATA
  D7  betik / belge / iş akışındaki 'src/<yol>.cpp|hpp' anmaları var olan dosyayı gösterir (taşımadan
      sonra bayat yol kalmasın).                                                                         HATA
  U1  artık gerekmeyen geçici istisna (kenar kalktı): listeden silin.                                       UYARI
  U2  büyük dosya (satır > 'buyuk_dosya_satir'): bölmeyi düşünün.                                          UYARI

Yalnız Python standart kütüphanesi.
"""
import json
import os
import re
import sys

OP = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(OP, "src")
KURAL = os.path.join(OP, "docs", "kaynak_duzeni.json")

INC_RE = re.compile(r'^\s*#\s*include\s*"([^"]+)"')
REG_RE = re.compile(r'OSCAR_REGISTER_MODEL\(\s*([A-Za-z_][A-Za-z0-9_]*)')
ANMA_RE = re.compile(r'(?<![A-Za-z0-9_./-])src/([A-Za-z0-9_][A-Za-z0-9_/.-]*\.(?:cpp|hpp))\b')


def kural_oku():
    try:
        with open(KURAL, encoding="utf-8") as f:
            k = json.load(f)
    except (OSError, ValueError) as e:
        print(f"HATA: kural dosyası okunamadı ({KURAL}): {e}", file=sys.stderr)
        sys.exit(2)
    kats = k.get("kategoriler", {})
    for ad, v in kats.items():
        for b in v.get("bagimlilik", []):
            if b not in kats:
                print(f"HATA: kural dosyası: '{ad}' bilinmeyen kategoriye bağımlı: '{b}'", file=sys.stderr)
                sys.exit(2)
    return k


def kategori(yol, kats):
    """src'ye göreli yol -> en uzun önekle eşleşen kategori adı (yoksa None)."""
    en = None
    for ad in kats:
        if yol.startswith(ad + "/") and (en is None or len(ad) > len(en)):
            en = ad
    return en


def src_dosyalari():
    out = []
    for d, dirs, fs in os.walk(SRC):
        dirs.sort()
        for f in sorted(fs):
            out.append(os.path.relpath(os.path.join(d, f), SRC).replace(os.sep, "/"))
    return out


def anma_dosyalari(k):
    """D7 için taranacak betik / belge dosyaları (OP'ye göreli) + iş akışı."""
    out = []
    for kok in ("tests", "docs", "hpc", "."):
        p = os.path.join(OP, kok)
        if not os.path.isdir(p):
            continue
        for f in sorted(os.listdir(p)):
            fp = os.path.join(p, f)
            if os.path.isfile(fp) and f.endswith((".sh", ".py", ".md", ".bat", ".sbatch", ".pbs", ".json")):
                out.append(fp)
    sablon = os.path.join(OP, "docs", "sablon")
    if os.path.isdir(sablon):
        out += [os.path.join(sablon, f) for f in sorted(os.listdir(sablon))]
    wf = os.path.join(os.path.dirname(os.path.dirname(OP)), ".github", "workflows", "oscar-private.yml")
    if os.path.isfile(wf):
        out.append(wf)
    haric = set(k.get("anma_haric", []))
    return [p for p in out if os.path.relpath(p, OP).replace(os.sep, "/") not in haric]


def denetle(k):
    kats = k["kategoriler"]
    hatalar, uyarilar = [], []
    dosyalar = src_dosyalari()
    dosya_kumesi = set(dosyalar)
    kat_of = {}
    for y in dosyalar:
        if "/" not in y:
            hatalar.append(("D1", y, "src/ kökünde dosya: bir kategori dizinine taşıyın (docs/KAYNAK_DUZENI.md)"))
            continue
        if not y.endswith((".cpp", ".hpp")):
            hatalar.append(("D3", y, "src/ altında yalnız .cpp/.hpp bulunur"))
        c = kategori(y, kats)
        if c is None:
            hatalar.append(("D2", y, "sınıflandırılmamış dizin: dosyayı uygun kategoriye taşıyın ya da yeni kategoriyi "
                                     "docs/kaynak_duzeni.json + docs/KAYNAK_DUZENI.md'ye ekleyin"))
            continue
        kat_of[y] = c

    istisna = {}
    for e in k.get("gecici_istisnalar", []):
        istisna[(e["dosya"], e["include"])] = e
    kullanilan_istisna = set()
    grafik = {}
    satir_sinir = int(k.get("buyuk_dosya_satir", 0) or 0)
    kayit = k.get("model_kayit_yerleri", {})

    for y in dosyalar:
        if not y.endswith((".cpp", ".hpp")):
            continue
        try:
            with open(os.path.join(SRC, y), encoding="utf-8") as f:
                satirlar = f.read().splitlines()
        except UnicodeDecodeError:
            hatalar.append(("D3", y, "UTF-8 değil"))
            continue
        if satir_sinir and len(satirlar) > satir_sinir:
            uyarilar.append(("U2", y, f"{len(satirlar)} satır (> {satir_sinir}): mantıksal parçalara bölmeyi düşünün"))
        a = kat_of.get(y)
        for no, s in enumerate(satirlar, 1):
            m = INC_RE.match(s)
            if m:
                h = m.group(1)
                if h.startswith("../") or "/../" in h or h not in dosya_kumesi:
                    hatalar.append(("D4", f"{y}:{no}", f'#include "{h}": src/ köküne göre var olan bir dosya olmalı'))
                    continue
                b = kat_of.get(h)
                if a is None or b is None or a == b:
                    continue
                grafik.setdefault(a, {}).setdefault(b, 0)
                grafik[a][b] += 1
                if b in kats[a].get("bagimlilik", []):
                    continue
                if (y, h) in istisna:
                    kullanilan_istisna.add((y, h))
                    continue
                hatalar.append(("D5", f"{y}:{no}",
                                f'katman ihlali: {a} -> {b} ("{h}"). {a} yalnız şunlara bağımlı olabilir: '
                                f'{", ".join(kats[a].get("bagimlilik", [])) or "(hiçbiri)"}. Kodu doğru kategoriye '
                                f'taşıyın ya da bağımlılığı tersine çevirin (arayüz/geri çağrı)'))
            r = REG_RE.search(s)
            if r and not s.lstrip().startswith(("//", "*", "#define")):
                taban = r.group(1)
                if taban in kayit and not any(y.startswith(p) for p in kayit[taban]):
                    hatalar.append(("D6", f"{y}:{no}",
                                    f"{taban} kaydı burada olamaz; yeri: {' | '.join(kayit[taban])}"))

    for anahtar, e in istisna.items():
        if anahtar not in kullanilan_istisna:
            uyarilar.append(("U1", anahtar[0], f'geçici istisna artık gerekmiyor ("{anahtar[1]}"): '
                                               f'docs/kaynak_duzeni.json gecici_istisnalar listesinden silin'))

    yer_tutucu = k.get("anma_yer_tutucular", [])
    for p in anma_dosyalari(k):
        try:
            with open(p, encoding="utf-8") as f:
                metin = f.read()
        except (UnicodeDecodeError, OSError):
            continue
        rel = os.path.relpath(p, OP).replace(os.sep, "/")
        for no, s in enumerate(metin.splitlines(), 1):
            for m in ANMA_RE.finditer(s):
                yol = m.group(1)
                if yol not in dosya_kumesi and not any(w in yol for w in yer_tutucu):
                    hatalar.append(("D7", f"{rel}:{no}", f"bayat kaynak yolu: src/{yol} yok (taşındıysa yolu güncelleyin)"))

    return hatalar, uyarilar, grafik, len(dosyalar), len(kullanilan_istisna)


def main(argv):
    grafik_yaz = "--grafik" in argv
    sessiz = "--sessiz" in argv
    json_yol = md_yol = None
    for i, a in enumerate(argv):
        if a == "--json" and i + 1 < len(argv):
            json_yol = argv[i + 1]
        if a == "--ozet-md" and i + 1 < len(argv):
            md_yol = argv[i + 1]
    k = kural_oku()
    hatalar, uyarilar, grafik, n, nist = denetle(k)

    if grafik_yaz:
        print("Kategori -> kategori #include sayıları:")
        for a in sorted(grafik):
            for b in sorted(grafik[a]):
                izin = "izinli" if b in k["kategoriler"][a].get("bagimlilik", []) else "İSTİSNA"
                print(f"  {a:26s} -> {b:26s} {grafik[a][b]:4d}  {izin}")
    if not sessiz or hatalar:
        print(f"OSCAR Private kaynak düzeni: {n} dosya, {len(k['kategoriler'])} kategori, "
              f"{len(hatalar)} hata, {len(uyarilar)} uyarı, {nist} geçici istisna kullanımda")
    for kod, yer, msj in hatalar:
        print(f"  [HATA {kod}] {yer}: {msj}")
    if not sessiz:
        for kod, yer, msj in uyarilar:
            print(f"  [UYARI {kod}] {yer}: {msj}")
    if hatalar:
        print("Düzeltme: docs/KAYNAK_DUZENI.md (karar ağacı) ve .claude/skills/oscar-private-kaynak-duzeni/SKILL.md")
    if json_yol:
        with open(json_yol, "w", encoding="utf-8") as f:
            json.dump({"dosya": n, "hatalar": hatalar, "uyarilar": uyarilar, "grafik": grafik}, f,
                      ensure_ascii=False, indent=1)
    if md_yol:
        with open(md_yol, "a", encoding="utf-8") as f:
            f.write(f"### Kaynak düzeni: {'GEÇTİ' if not hatalar else 'GEÇMEDİ'}\n\n"
                    f"{n} dosya, {len(hatalar)} hata, {len(uyarilar)} uyarı, {nist} geçici istisna.\n\n")
            if hatalar or uyarilar:
                f.write("| tür | yer | açıklama |\n|---|---|---|\n")
                for kod, yer, msj in hatalar:
                    f.write(f"| HATA {kod} | `{yer}` | {msj.replace('|', '/')} |\n")
                for kod, yer, msj in uyarilar:
                    f.write(f"| uyarı {kod} | `{yer}` | {msj.replace('|', '/')} |\n")
                f.write("\nKural: `bilesenler/oscar_private/docs/KAYNAK_DUZENI.md`\n\n")
    return 1 if hatalar else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
