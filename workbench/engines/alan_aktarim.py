"""Alan aktarımı: eski ağdaki çözümü (OpenFOAM zaman klasörü) yeni ağa başlangıç alanı olarak taşır.

Tasarım yinelemesinde CAD parametresi değişir, ağ (kısmen) yeniden üretilir; önceki CFD sonucu yeni ağda başlangıç
alanı olarak kullanılır.  Dağıtılan çalışma ortamında (v2106) mapFields yoktur; bu modül yalnız numpy + scipy ile
çalışır (Qt yok, OpenFOAM yok).

Yöntem
------
1. İki ağın polyMesh dosyaları okunur (ASCII / ikili, label 32|64, scalar 32|64, faceList / faceCompactList, .gz);
   hücre merkezleri ve hacimleri vektörel hesaplanır (OpenFOAM kestirimi: yüz noktaları ortalaması etrafında üçgen
   yelpazesi, yüz merkezleri ortalaması etrafında piramitler).
2. Hücre eşleme: `constant/polyMesh/hucreEslesme` (labelList; değer = eski hücre, -1 = yeni hücre) varsa o kullanılır;
   yoksa / geçersizse geometrik eşleme (en yakın eski merkez 1e-6 x hücre boyutu içinde VE hacimler 1e-6 bağıl
   uyumlu).  Eşleşen hücrelere değer bire bir kopyalanır.
3. Kalan hücreler: en yakın k eski hücre merkezinden ters uzaklık (1/d^2) ağırlıklı ortalama (dışbükey: yeni değer
   komşu değerlerin dışına çıkmaz).  En yakın eski merkez, o eski hücrenin boyutunun 2 katından uzaksa hücre eski
   alanın "dışında" sayılır ve en yakın değeri alır.
4. Her alan, hedefteki şablon dosyasının (başlık, dimensions, boundaryField) içine yazılır: internalField
   `nonuniform List<..>` (ASCII) olur; `value` taşıyan ve türü güncellenebilir olan yama girdilerinde `value`, yüzün
   sahibi olan hücrenin aktarılmış değerinden yazılır.  Kullanıcının verdiği sabit değerli türlere dokunulmaz.

5. Geometri takibi (`geometri_takip`, varsayılan "auto"): delik, çıkıntı gibi bir geometri parçası taşındıysa ya
   da bir duvar kendi normali boyunca kaydıysa kopyalanmayan hücreler eski alanı kendi konumlarında değil,
   geometriyle birlikte taşınmış kaynak noktasında örnekler (ayrıntı: "Geometri takibi" bölümü).
6. Duvar ayrımı (`duvar_ayir`, varsayılan açık): enterpolasyonda, örnekleme noktasıyla arasına eski ağın bir duvar
   yüzü giren komşu hücreler ağırlık dışı bırakılır; hücre boyutundan ince bir duvarın (gömlek sacı) öte yanındaki
   değer bu yana sızmaz.

Genel arayüz: `aktar(src_case, src_time, dst_case, *, dst_time="0", log=None, cancel=None, k=8,
geometri_takip="auto", etki=2.0, tasima=None, duvar_ayir=True) -> dict`, `AktarimHatasi`.  Yardımcılar: `ag_oku(case) -> Ag`, `alan_oku(dosya) -> (sınıf, dizi)`.
"""
from __future__ import annotations

import gzip
import json
import os
import re
import time
from pathlib import Path

import numpy as np
from scipy import sparse
from scipy.spatial import cKDTree

__all__ = ["AktarimHatasi", "aktar", "ag_oku", "alan_oku", "Ag"]

RAPOR_DOSYASI = "alan_aktarim.json"
ESLESME_DOSYASI = "hucreEslesme"
HASSASIYET = 10            # yazılan ASCII sayıların anlamlı basamak sayısı
ES_TOLERANS = 1e-6         # geometrik eşleme: merkez uzaklığı / hücre boyutu ve bağıl hacim farkı
DIS_KATSAYI = 2.0          # en yakın eski merkez > DIS_KATSAYI x eski hücre boyutu -> "dışarıda"
_YUZ_ADIM = 400_000        # geometri hesabında bir seferde işlenen yüz sayısı
_SORGU_ADIM = 200_000      # kd-ağacı sorgusunda bir seferde işlenen hücre sayısı
_YAZ_ADIM = 100_000        # sayı biçimlemede bir seferde işlenen satır sayısı

# vol alan sınıfı -> (List<> tür adı, bileşen sayısı)
_SINIFLAR = {"volScalarField": ("scalar", 1), "volVectorField": ("vector", 3),
             "volSymmTensorField": ("symmTensor", 6), "volTensorField": ("tensor", 9)}
_BILESEN = {"scalar": 1, "vector": 3, "symmTensor": 6, "tensor": 9, "sphericalTensor": 1, "label": 1}

# `value` girdisi sahip hücre değeriyle güncellenen yama türleri (bunların dışındakilere dokunulmaz).
_DEGER_GUNCELLENEN = {"calculated", "inletOutlet", "outletInlet", "zeroGradient", "freestream", "cyclic",
                      "cyclicAMI"}
# Kullanıcının verdiği sabit değerler: adı *WallFunction ile bitse bile asla değişmez (belgeleme + güvenlik ağı).
_DOKUNULMAZ = {"fixedValue", "uniformFixedValue", "flowRateInletVelocity", "codedFixedValue",
               "timeVaryingMappedFixedValue", "noSlip", "movingWallVelocity", "totalPressure", "fixedMean"}
_Z_ADLARI = ("Z",)
_ZVAR_ADLARI = ("Zvar", "varZ", "ZVar")


class AktarimHatasi(Exception):
    """Alan aktarımı yapılamadı (kullanılamaz girdi ya da iptal)."""


class _AlanHatasi(Exception):
    """Tek bir alan dosyası okunamadı / yazılamadı: alan atlanır, aktarım sürer."""


# ---------------------------------------------------------------------------------------------------------------
# Dosya ve başlık
# ---------------------------------------------------------------------------------------------------------------

def _dosya_bul(yol: Path) -> Path | None:
    """`yol` ya da `yol.gz` (hangisi varsa)."""
    if yol.is_file():
        return yol
    gz = yol.with_name(yol.name + ".gz")
    return gz if gz.is_file() else None


def _oku(yol: Path) -> bytes:
    if yol.name.endswith(".gz"):
        with gzip.open(yol, "rb") as fh:
            return fh.read()
    return yol.read_bytes()


def _bas_oku(yol: Path, n: int = 1 << 14) -> bytes:
    """Dosyanın yalnız başı (sınıf belirlemek için)."""
    if yol.name.endswith(".gz"):
        with gzip.open(yol, "rb") as fh:
            return fh.read(n)
    with open(yol, "rb") as fh:
        return fh.read(n)


def _atomik_yaz(yol: Path, veri: bytes) -> None:
    """Önce geçici ada yaz, sonra os.replace: yarım dosya kalmaz."""
    gecici = yol.with_name(yol.name + ".aktarim_tmp")
    try:
        if yol.name.endswith(".gz"):
            with gzip.open(gecici, "wb", compresslevel=1) as fh:
                fh.write(veri)
        else:
            with open(gecici, "wb") as fh:
                fh.write(veri)
        os.replace(gecici, yol)
    except BaseException:
        try:
            if gecici.exists():
                gecici.unlink()
        except OSError:
            pass
        raise


_ARCH = re.compile(r"\s*(LSB|MSB);label=(32|64);scalar=(32|64)\s*")


def _baslik(buf: bytes, ad: str):
    """FoamFile başlığı -> (sözlük, başlıktan sonraki konum, (başlık başı, başlık sonu))."""
    i = buf.find(b"FoamFile", 0, 1 << 16)
    o = buf.find(b"{", i) if i >= 0 else -1
    j = buf.find(b"}", o) if o >= 0 else -1
    if i < 0 or o < 0 or j < 0:
        raise _AlanHatasi(f"{ad}: FoamFile başlığı yok")
    metin = buf[o + 1:j].decode("latin-1")
    arch = re.search(r'arch\s+"([^"]*)"', metin)
    metin = re.sub(r'(arch|note)\s+"[^"]*"\s*;', "", metin)
    h = {k: v.strip().strip('"') for k, v in re.findall(r"(\w+)\s+([^;]+);", metin)}
    h["arch"] = arch.group(1) if arch else "LSB;label=32;scalar=64"
    return h, j + 1, (i, j + 1)


def _dtipler(h: dict, ad: str):
    """Başlıktaki arch -> (label dtype, scalar dtype)."""
    m = _ARCH.fullmatch(h.get("arch", ""))
    if not m:
        raise _AlanHatasi(f"{ad}: tanınmayan arch {h.get('arch')!r}")
    e = "<" if m.group(1) == "LSB" else ">"
    return np.dtype(f"{e}i{int(m.group(2)) // 8}"), np.dtype(f"{e}f{int(m.group(3)) // 8}")


def _sayilar(parca: bytes, dtype, ad: str, beklenen: int | None = None) -> np.ndarray:
    """Boşlukla ayrılmış ASCII sayılar -> dizi (tek geçiş, C hızında)."""
    try:
        a = np.fromstring(parca, dtype=dtype, sep=" ")
    except ValueError as e:
        raise _AlanHatasi(f"{ad}: sayı listesi okunamadı ({e})") from None
    if beklenen is not None and a.size != beklenen:
        raise _AlanHatasi(f"{ad}: {beklenen} sayı bekleniyordu, {a.size} okundu")
    return a


# ---------------------------------------------------------------------------------------------------------------
# polyMesh okuma
# ---------------------------------------------------------------------------------------------------------------

_BOYUT = re.compile(rb"\s*(?:(?://[^\n]*\n|/\*.*?\*/)\s*)*(\d+)\s*([({])?", re.S)
_YUZ_BAS = re.compile(rb"\s*(\d+)\s*\(")


def _ikili_liste(buf: bytes, pos: int, dtype, genislik: int, ad: str):
    """`pos` konumundaki ikili liste ("<n>\\n(" + ham baytlar + ")") -> (yerel bayt sıralı dizi, sonraki konum)."""
    m = _BOYUT.match(buf, pos)
    if not m:
        raise _AlanHatasi(f"{ad}: liste boyutu bulunamadı")
    n = int(m.group(1))
    s = m.end()
    if n == 0:  # OpenFOAM boş ikili listeyi parantezsiz yazar; "0()" da kabul
        if m.group(2):
            k = re.compile(rb"\s*[)}]").match(buf, s)
            s = k.end() if k else s
        return np.zeros(0, dtype.newbyteorder("=")), s
    if m.group(2) != b"(":
        raise _AlanHatasi(f"{ad}: liste boyutundan ({n}) sonra '(' yok")
    nb = n * genislik * dtype.itemsize
    if s + nb + 1 > len(buf) or buf[s + nb:s + nb + 1] != b")":
        raise _AlanHatasi(f"{ad}: ikili liste kesik ya da bozuk ({n} öğe bildirilmiş)")
    a = np.frombuffer(buf, dtype=dtype, count=n * genislik, offset=s).astype(dtype.newbyteorder("="))
    return a, s + nb + 1


def _ascii_liste(buf: bytes, pos: int, dtype, genislik: int, ad: str) -> np.ndarray:
    """Dosyadaki tek ASCII liste: "<n> ( ... )" ya da tekdüze "<n>{deger}"."""
    m = _BOYUT.match(buf, pos)
    if not m:
        raise _AlanHatasi(f"{ad}: liste boyutu bulunamadı")
    n = int(m.group(1))
    if n == 0:
        return np.zeros(0, dtype)
    if m.group(2) == b"{":
        j = buf.find(b"}", m.end())
        if j < 0:
            raise _AlanHatasi(f"{ad}: '}}' yok")
        v = _sayilar(buf[m.end():j].translate(None, b"()"), dtype, ad, genislik)
        return np.tile(v, n)
    if m.group(2) != b"(":
        raise _AlanHatasi(f"{ad}: liste boyutundan ({n}) sonra '(' yok")
    e = buf.rfind(b")")
    if e < m.end():
        raise _AlanHatasi(f"{ad}: liste kapanmıyor")
    parca = buf[m.end():e]
    if genislik > 1:
        parca = parca.translate(None, b"()")
    return _sayilar(parca, dtype, ad, n * genislik)


def _etiket_listesi(yol: Path, ad: str) -> np.ndarray:
    """labelList dosyası (owner, neighbour, hucreEslesme): ASCII ya da ikili; başlıksız düz liste de kabul."""
    buf = _oku(yol)
    if buf.find(b"FoamFile", 0, 1 << 16) < 0:
        return _ascii_liste(buf, 0, np.int64, 1, ad)
    h, pos, _ = _baslik(buf, ad)
    if h.get("format") == "binary":
        ldt, _s = _dtipler(h, ad)
        return _ikili_liste(buf, pos, ldt, 1, ad)[0]
    return _ascii_liste(buf, pos, np.int64, 1, ad)


def _noktalar_oku(yol: Path) -> np.ndarray:
    buf = _oku(yol)
    h, pos, _ = _baslik(buf, "points")
    if h.get("format") == "binary":
        _l, sdt = _dtipler(h, "points")
        a = _ikili_liste(buf, pos, sdt, 3, "points")[0]
    else:
        a = _ascii_liste(buf, pos, np.float64, 3, "points")
    return np.ascontiguousarray(a.reshape(-1, 3), dtype=np.float64)


def _yuzler_oku(yol: Path):
    """faces -> (ofset (nYuz+1,), bağlantı (nDüğüm,)); yüz i'nin noktaları bag[ofset[i]:ofset[i+1]]."""
    buf = _oku(yol)
    h, pos, _ = _baslik(buf, "faces")
    sinif = h.get("class", "")
    if h.get("format") == "binary":
        ldt, _s = _dtipler(h, "faces")
        if sinif == "faceCompactList":
            ofset, p2 = _ikili_liste(buf, pos, ldt, 1, "faces")
            bag, _p = _ikili_liste(buf, p2, ldt, 1, "faces")
            if len(ofset) == 0:
                ofset = np.zeros(1, ofset.dtype)
        else:
            # İkili faceList: her yüz ayrı küçük ikili liste ("<k>(" + ham + ")").  OpenFOAM ikili yazarken
            # faceCompactList kullandığı için nadirdir; yüz başına Python döngüsü (yavaş ama doğru).
            m = _BOYUT.match(buf, pos)
            if not m or (int(m.group(1)) > 0 and m.group(2) != b"("):
                raise _AlanHatasi("faces: ikili faceList başlangıcı okunamadı")
            n = int(m.group(1))
            p = m.end()
            w = ldt.itemsize
            boy = np.empty(n, np.int64)
            parcalar = []
            for i in range(n):
                mm = _YUZ_BAS.match(buf, p)
                if not mm:
                    raise _AlanHatasi(f"faces: {i}. yüz okunamadı (ikili faceList)")
                kk = int(mm.group(1))
                s = mm.end()
                p = s + kk * w
                if buf[p:p + 1] != b")":
                    raise _AlanHatasi(f"faces: {i}. yüz bozuk (ikili faceList)")
                parcalar.append(buf[s:p])
                boy[i] = kk
                p += 1
            bag = np.frombuffer(b"".join(parcalar), dtype=ldt).astype(ldt.newbyteorder("="))
            ofset = np.concatenate(([0], np.cumsum(boy)))
    else:
        m = _BOYUT.match(buf, pos)
        if not m:
            raise _AlanHatasi("faces: liste boyutu bulunamadı")
        e = buf.rfind(b")")
        if int(m.group(1)) == 0 or e < 0:
            return np.zeros(1, np.int64), np.zeros(0, np.int64)
        # "(" -> " -1 " işaretçisi: düz tamsayı akışında her yüzün nokta sayısı bir -1'den hemen önce gelir.
        t = buf[m.start(1):e + 1].replace(b")", b" ").replace(b"(", b" -1 ")
        dt = np.int32 if len(buf) < (1 << 31) else np.int64
        arr = _sayilar(t, dt, "faces")
        del t
        n = int(arr[0])
        isaret = np.flatnonzero(arr == -1)
        if sinif == "faceCompactList" or (len(isaret) == 2 and n + 3 < arr.size and arr[n + 3] == -1 and n > 1):
            # ASCII sıkışık biçim: "<n>(ofsetler) <m>(değerler)"
            if not (len(isaret) == 2 and isaret[0] == 1 and isaret[1] == n + 3
                    and arr.size == n + 4 + int(arr[n + 2])):
                raise _AlanHatasi("faces: ASCII faceCompactList tutarsız")
            ofset = arr[2:n + 2].astype(np.int64)
            bag = arr[n + 4:].copy()
        else:
            if len(isaret) != n + 1 or isaret[0] != 1:
                raise _AlanHatasi(f"faces: {n} yüz bildirilmiş, {max(len(isaret) - 1, 0)} yüz okundu")
            isaret = isaret[1:]
            boy = arr[isaret - 1].astype(np.int64)
            bas = np.concatenate(([3], 3 + np.cumsum(boy + 2)))
            if bas[-1] != arr.size + 1 or not np.array_equal(bas[:-1], isaret):
                raise _AlanHatasi("faces: ASCII faceList tutarsız")
            tut = np.ones(arr.size, bool)
            tut[:2] = False
            tut[isaret] = False
            tut[isaret - 1] = False
            bag = arr[tut]
            ofset = np.concatenate(([0], np.cumsum(boy)))
    ofset = np.asarray(ofset)
    if len(ofset) < 1 or ofset[0] != 0 or ofset[-1] != len(bag) or (len(ofset) > 1 and np.any(np.diff(ofset) < 3)):
        raise _AlanHatasi("faces: tutarsız yüz listesi (3'ten az noktalı yüz ya da bozuk ofset)")
    return ofset, bag


def _sinir_oku(yol: Path) -> list[dict]:
    """boundary dosyası (içerik her zaman metindir) -> [{"ad", "tur", "baslangic", "n_yuz"}]."""
    metin = _oku(yol).decode("latin-1")
    metin = re.sub(r"/\*.*?\*/", " ", metin, flags=re.S)
    metin = re.sub(r"//[^\n]*", " ", metin)
    metin = re.sub(r"FoamFile\s*\{[^}]*\}", "", metin, count=1)
    out = []
    for m in re.finditer(r"([^\s{}();]+)\s*\{([^{}]*)\}", metin):
        kv = {k: v.strip() for k, v in re.findall(r"(\w+)\s+([^;]*);", m.group(2))}
        try:
            out.append({"ad": m.group(1), "tur": kv.get("type", "patch"),
                        "baslangic": int(kv["startFace"]), "n_yuz": int(kv["nFaces"])})
        except (KeyError, ValueError):
            raise _AlanHatasi(f"boundary: '{m.group(1)}' yamasında startFace / nFaces okunamadı") from None
    return out


class Ag:
    """Okunmuş ağın aktarım için gereken özeti.

    n_hucre, n_yuz, n_ic_yuz; merkez (n,3), hacim (n,), boyut (n,) = cbrt(|hacim|);
    yamalar: [{"ad", "tur", "baslangic", "n_yuz", "sahip" (yüzün sahibi hücreler), "yuz_merkez" (n_yuz,3),
    "yuz_alan" (n_yuz,3; alan vektörü, akışkandan dışarı bakar), "yuz_yaricap" (n_yuz,; merkezden en uzak köşe)}].
    `ag_oku(case, yuzler=True)` ise tüm yüzler de tutulur (sprey parçacıklarını hücreye yerleştirmek için):
    yuz_merkez (n_yuz,3), yuz_alan (n_yuz,3; sahipten komşuya), sahip (n_yuz,), komsu (n_ic_yuz,); yoksa None.
    """
    __slots__ = ("n_hucre", "n_yuz", "n_ic_yuz", "merkez", "hacim", "boyut", "yamalar", "yuz_merkez", "yuz_alan",
                 "sahip", "komsu")


def _geometri(noktalar, ofset, bag, sahip, komsu, n_hucre):
    """Yüz merkezi / alan vektörü ve hücre merkezi / hacmi (OpenFOAM primitiveMesh kestirimi), yüz parçaları
    halinde vektörel: bellek ~ parça boyu ile sınırlı."""
    n_yuz = len(ofset) - 1
    n_ic = len(komsu)
    fc = np.empty((n_yuz, 3))
    sf = np.empty((n_yuz, 3))
    for a in range(0, n_yuz, _YUZ_ADIM):
        b = min(a + _YUZ_ADIM, n_yuz)
        o = ofset[a:b + 1].astype(np.int64)
        boy = np.diff(o)
        lo = o[:-1] - o[0]
        p = noktalar[bag[o[0]:o[-1]]]
        m = len(p)
        pa = np.add.reduceat(p, lo, axis=0) / boy[:, None]          # yüz noktalarının ortalaması
        sonraki = np.arange(1, m + 1)
        sonraki[lo[1:] - 1] = lo[:-1]
        sonraki[m - 1] = lo[-1]
        pn = p[sonraki]
        e1 = pn - p
        e2 = np.repeat(pa, boy, axis=0)
        top = p + pn + e2
        e2 -= p
        nv = np.empty_like(e1)                                       # üçgen normali (2 x alan)
        nv[:, 0] = e1[:, 1] * e2[:, 2] - e1[:, 2] * e2[:, 1]
        nv[:, 1] = e1[:, 2] * e2[:, 0] - e1[:, 0] * e2[:, 2]
        nv[:, 2] = e1[:, 0] * e2[:, 1] - e1[:, 1] * e2[:, 0]
        al = np.sqrt(np.einsum("ij,ij->i", nv, nv))
        top *= al[:, None]
        s_a = np.add.reduceat(al, lo)
        s_ac = np.add.reduceat(top, lo, axis=0)
        sf[a:b] = 0.5 * np.add.reduceat(nv, lo, axis=0)
        iyi = s_a > 1e-300
        c = pa
        c[iyi] = s_ac[iyi] / (3.0 * s_a[iyi, None])
        fc[a:b] = c
    # hücre merkezi kestirimi: yüz merkezlerinin ortalaması
    n_y = (np.bincount(sahip, minlength=n_hucre) + np.bincount(komsu, minlength=n_hucre)).astype(np.float64)
    if n_hucre and n_y.min() == 0:
        raise _AlanHatasi("yüzü olmayan hücre var (owner / neighbour tutarsız)")
    ce = np.empty((n_hucre, 3))
    for d in range(3):
        ce[:, d] = (np.bincount(sahip, weights=fc[:, d], minlength=n_hucre)
                    + np.bincount(komsu, weights=fc[:n_ic, d], minlength=n_hucre)) / n_y
    hac = np.zeros(n_hucre)
    mom = np.zeros((n_hucre, 3))
    for a in range(0, n_yuz, _YUZ_ADIM * 4):
        b = min(a + _YUZ_ADIM * 4, n_yuz)
        for hucre, isaret, b2 in ((sahip[a:b], 1.0, b), (komsu[a:min(b, n_ic)], -1.0, min(b, n_ic))):
            if b2 <= a:
                continue
            f = fc[a:b2]
            cc = ce[hucre]
            pv = isaret * np.einsum("ij,ij->i", sf[a:b2], f - cc)   # 3 x piramit hacmi
            hac += np.bincount(hucre, weights=pv, minlength=n_hucre)
            pc = 0.75 * f + 0.25 * cc
            for d in range(3):
                mom[:, d] += np.bincount(hucre, weights=pv * pc[:, d], minlength=n_hucre)
    merkez = ce
    iyi = np.abs(hac) > 1e-300
    merkez[iyi] = mom[iyi] / hac[iyi, None]
    hac /= 3.0
    return fc, sf, merkez, hac


def _sinir_yaricap(noktalar, ofset, bag, fc, n_ic):
    """Sınır yüzlerinin (n_ic .. son) yarıçapı: yüz merkezinden en uzak köşeye uzaklık."""
    n_yuz = len(ofset) - 1
    if n_yuz <= n_ic:
        return np.zeros(0)
    o = np.asarray(ofset[n_ic:], dtype=np.int64)
    boy = np.diff(o)
    v = noktalar[bag[o[0]:o[-1]]] - np.repeat(fc[n_ic:], boy, axis=0)
    return np.sqrt(np.maximum.reduceat(np.einsum("ij,ij->i", v, v), o[:-1] - o[0]))


def ag_oku(case, yuzler: bool = False) -> Ag:
    """`case/constant/polyMesh` (ya da doğrudan polyMesh klasörü) -> Ag.  Okunamazsa AktarimHatasi.
    `yuzler`: tüm yüz merkezleri / alan vektörleri ve sahip / komşu dizileri de Ag'de tutulur."""
    p = Path(case)
    d = p if p.name == "polyMesh" else p / "constant" / "polyMesh"
    yollar = {}
    for ad in ("points", "faces", "owner", "neighbour", "boundary"):
        y = _dosya_bul(d / ad)
        if y is None:
            raise AktarimHatasi(f"Ağ bulunamadı: {d} içinde '{ad}' dosyası yok.")
        yollar[ad] = y
    try:
        noktalar = _noktalar_oku(yollar["points"])
        ofset, bag = _yuzler_oku(yollar["faces"])
        sahip = _etiket_listesi(yollar["owner"], "owner")
        komsu = _etiket_listesi(yollar["neighbour"], "neighbour")
        yamalar = _sinir_oku(yollar["boundary"])
        n_yuz = len(ofset) - 1
        if len(sahip) != n_yuz:
            raise _AlanHatasi(f"owner {len(sahip)} öğe, yüz sayısı {n_yuz}")
        if len(komsu) > n_yuz:
            raise _AlanHatasi(f"neighbour {len(komsu)} öğe, yüz sayısı {n_yuz}")
        if n_yuz == 0 or len(noktalar) == 0:
            raise _AlanHatasi("ağ boş")
        if bag.min() < 0 or bag.max() >= len(noktalar):
            raise _AlanHatasi("faces: nokta indisi aralık dışında")
        if sahip.min() < 0 or (len(komsu) and komsu.min() < 0):
            raise _AlanHatasi("owner / neighbour: eksi hücre indisi")
        n_hucre = int(max(sahip.max(), komsu.max() if len(komsu) else 0)) + 1
        for y in yamalar:
            if y["baslangic"] < 0 or y["n_yuz"] < 0 or y["baslangic"] + y["n_yuz"] > n_yuz:
                raise _AlanHatasi(f"boundary: '{y['ad']}' yaması yüz aralığı dışında")
        fc, sf, merkez, hacim = _geometri(noktalar, ofset, bag, sahip, komsu, n_hucre)
        yaricap = _sinir_yaricap(noktalar, ofset, bag, fc, len(komsu))
    except _AlanHatasi as e:
        raise AktarimHatasi(f"Ağ okunamadı ({d}): {e}") from None
    except Exception as e:  # bozuk dosya hangi hatayı verirse versin çağırana tek tür hata gider
        raise AktarimHatasi(f"Ağ okunamadı ({d}): {type(e).__name__}: {e}") from None
    ag = Ag()
    ag.n_hucre = n_hucre
    ag.n_yuz = n_yuz
    ag.n_ic_yuz = len(komsu)
    ag.merkez = merkez
    ag.hacim = hacim
    ag.boyut = np.cbrt(np.abs(hacim))
    for y in yamalar:
        s = slice(y["baslangic"], y["baslangic"] + y["n_yuz"])
        y["sahip"] = np.asarray(sahip[s], dtype=np.int64)
        y["yuz_merkez"] = fc[s].copy()
        y["yuz_alan"] = sf[s].copy()
        y["yuz_yaricap"] = yaricap[y["baslangic"] - len(komsu):y["baslangic"] - len(komsu) + y["n_yuz"]].copy()
    ag.yamalar = yamalar
    if yuzler:
        ag.yuz_merkez, ag.yuz_alan = fc, sf
        ag.sahip, ag.komsu = np.asarray(sahip, np.int64), np.asarray(komsu, np.int64)
    else:
        ag.yuz_merkez = ag.yuz_alan = ag.sahip = ag.komsu = None
    return ag


# ---------------------------------------------------------------------------------------------------------------
# Alan dosyası çözümleme (ayraç eşleyen tarayıcı; ikili listeleri boyutuyla atlar)
# ---------------------------------------------------------------------------------------------------------------

_OZEL = re.compile(rb'[(){}\[\];"]|//|/\*|#\{|List<')
_BOSLUK = re.compile(rb"(?:\s+|//[^\n]*|/\*.*?\*/)*", re.S)
_ANAHTAR = re.compile(rb'"(?:[^"\\]|\\.)*"|[^\s{};"]+')
_DIZGI = re.compile(rb'"(?:[^"\\]|\\.)*"', re.S)
_YONERGE_ARG = re.compile(rb'[ \t]*(?:"(?:[^"\\\n]|\\.)*"|[^\s;{}]*)[ \t]*;?')
_LISTE_BAS = re.compile(rb"List<\s*([\w:]+)\s*>\s*(\d+)\s*\(")
_CIFT_KAPA = re.compile(rb"\)\s*\)")


class _Girdi:
    """Sözlük girdisi: `ad deger;`, `ad { ... }` ya da `#yonerge ...`.  [bas, son) girdinin tamamı,
    [d_bas, d_son) değer metni (`;` hariç); alt = alt girdiler (sözlükse)."""
    __slots__ = ("ad", "bas", "son", "tur", "d_bas", "d_son", "alt")

    def __init__(self, ad, bas, son, tur, d_bas, d_son, alt):
        self.ad, self.bas, self.son, self.tur, self.d_bas, self.d_son, self.alt = ad, bas, son, tur, d_bas, d_son, alt


class _Liste:
    """Dosyada görülen `List<tip> n ( ... )`: [bas, son) tüm ifade, [v_bas, v_son) dış parantezlerin içi."""
    __slots__ = ("bas", "son", "tip", "n", "v_bas", "v_son", "ikili")

    def __init__(self, bas, son, tip, n, v_bas, v_son, ikili):
        self.bas, self.son, self.tip, self.n, self.v_bas, self.v_son, self.ikili = bas, son, tip, n, v_bas, v_son, ikili


class _Tarayici:
    """OpenFOAM sözlük dosyasını (alan dosyası) girdilere ayırır.  Tek düzenli ifade değil: ayraç derinliği,
    dizgiler, yorumlar, `#{ ... #}` kod blokları, `#include` yönergeleri ve ikili `List<>` verisi izlenir."""

    def __init__(self, buf: bytes, ad: str):
        self.buf = buf
        self.ad = ad
        self.h, self.govde, self.baslik_araligi = _baslik(buf, ad)
        self.ikili = self.h.get("format") == "binary"
        self.ldt, self.sdt = _dtipler(self.h, ad)
        self.listeler: list[_Liste] = []
        self.girdiler, _ = self._girdiler(self.govde, False)

    def bul(self, ad: str, girdiler=None):
        for g in (self.girdiler if girdiler is None else girdiler):
            if g.ad == ad:
                return g
        return None

    def metin(self, g: _Girdi) -> str:
        return self.buf[g.d_bas:g.d_son].decode("latin-1").strip()

    def liste_dtipi(self, tip: str):
        """List<tip> için (ikili dtype, bileşen sayısı)."""
        nc = _BILESEN.get(tip)
        if nc is None:
            raise _AlanHatasi(f"{self.ad}: ikili List<{tip}> desteklenmiyor")
        return (self.ldt if tip == "label" else self.sdt), nc

    def _girdiler(self, pos: int, kapali: bool):
        buf = self.buf
        n = len(buf)
        out = []
        while True:
            pos = _BOSLUK.match(buf, pos).end()
            if pos >= n:
                if kapali:
                    raise _AlanHatasi(f"{self.ad}: kapanmayan '{{'")
                return out, pos
            c = buf[pos:pos + 1]
            if c == b"}":
                if not kapali:
                    raise _AlanHatasi(f"{self.ad}: fazladan '}}'")
                return out, pos + 1
            if c == b";":
                pos += 1
                continue
            m = _ANAHTAR.match(buf, pos)
            if not m:
                raise _AlanHatasi(f"{self.ad}: {pos}. baytta anahtar sözcük okunamadı")
            ad = m.group().decode("latin-1")
            bas = pos
            pos = m.end()
            if ad.startswith("#"):
                e = _YONERGE_ARG.match(buf, pos).end()
                out.append(_Girdi(ad, bas, e, "yonerge", pos, e, None))
                pos = e
                continue
            p2 = _BOSLUK.match(buf, pos).end()
            if buf[p2:p2 + 1] == b"{":
                alt, son = self._girdiler(p2 + 1, True)
                out.append(_Girdi(ad, bas, son, "sozluk", p2, son, alt))
                pos = son
            else:
                son = self._deger_sonu(p2)
                out.append(_Girdi(ad, bas, son + 1, "deger", p2, son, None))
                pos = son + 1

    def _deger_sonu(self, pos: int) -> int:
        """Değerin bittiği `;` konumu (derinlik 0)."""
        buf = self.buf
        derinlik = 0
        while True:
            m = _OZEL.search(buf, pos)
            if not m:
                raise _AlanHatasi(f"{self.ad}: değer ';' ile bitmiyor")
            t = m.group()
            if t == b";":
                if derinlik == 0:
                    return m.start()
                pos = m.end()
            elif t in (b"(", b"[", b"{"):
                derinlik += 1
                pos = m.end()
            elif t in (b")", b"]", b"}"):
                derinlik -= 1
                if derinlik < 0:
                    raise _AlanHatasi(f"{self.ad}: {m.start()}. baytta dengesiz '{t.decode()}'")
                pos = m.end()
            elif t == b'"':
                s = _DIZGI.match(buf, m.start())
                if not s:
                    raise _AlanHatasi(f"{self.ad}: kapanmayan dizgi")
                pos = s.end()
            elif t == b"//":
                e = buf.find(b"\n", m.end())
                pos = len(buf) if e < 0 else e + 1
            elif t == b"/*":
                e = buf.find(b"*/", m.end())
                if e < 0:
                    raise _AlanHatasi(f"{self.ad}: kapanmayan yorum")
                pos = e + 2
            elif t == b"#{":
                e = buf.find(b"#}", m.end())
                if e < 0:
                    raise _AlanHatasi(f"{self.ad}: kapanmayan '#{{' kod bloğu")
                pos = e + 2
            else:  # List<
                lm = _LISTE_BAS.match(buf, m.start())
                if not lm or int(lm.group(2)) == 0:
                    pos = m.end()
                    continue
                tip = lm.group(1).decode("latin-1")
                nn = int(lm.group(2))
                a = lm.end()
                if self.ikili:
                    dt, nc = self.liste_dtipi(tip)
                    b = a + nn * nc * dt.itemsize
                    if buf[b:b + 1] != b")":
                        raise _AlanHatasi(f"{self.ad}: ikili List<{tip}> {nn} kesik ya da bozuk")
                else:
                    nc = _BILESEN.get(tip)
                    if nc is None:
                        pos = m.end()       # bilinmeyen tür: genel ayraç eşlemeyle ilerle
                        continue
                    if nc == 1:
                        b = buf.find(b")", a)
                    else:
                        k = _CIFT_KAPA.search(buf, a)
                        b = k.end() - 1 if k else -1
                    if b < 0:
                        raise _AlanHatasi(f"{self.ad}: List<{tip}> {nn} kapanmıyor")
                self.listeler.append(_Liste(m.start(), b + 1, tip, nn, a, b, self.ikili))
                pos = b + 1

    def liste_coz(self, L: _Liste) -> np.ndarray:
        """Kaydedilmiş listeyi (n, bileşen) float64 (label için int64) diziye çevirir."""
        if L.ikili:
            dt, nc = self.liste_dtipi(L.tip)
            a = np.frombuffer(self.buf, dtype=dt, count=L.n * nc, offset=L.v_bas)
        else:
            nc = _BILESEN[L.tip]
            parca = self.buf[L.v_bas:L.v_son]
            if nc > 1:
                parca = parca.translate(None, b"()")
            a = _sayilar(parca, np.int64 if L.tip == "label" else np.float64, self.ad, L.n * nc)
        return np.ascontiguousarray(a.reshape(L.n, nc), dtype=np.int64 if L.tip == "label" else np.float64)

    def degerdeki_liste(self, g: _Girdi):
        for L in self.listeler:
            if g.d_bas <= L.bas and L.son <= g.d_son:
                return L
        return None


_TEKDUZE = re.compile(r"uniform\s+(.+)$", re.S)
_TEKDUZE_LISTE = re.compile(r"nonuniform\s+List<\s*(\w+)\s*>\s*(\d+)\s*\{(.*)\}\s*$", re.S)
_BOS_LISTE = re.compile(r"nonuniform\s+List<\s*(\w+)\s*>\s*0\s*(\(\s*\))?\s*$", re.S)


def _ic_alan(t: _Tarayici, n_hucre: int | None) -> np.ndarray:
    """internalField -> (n, bileşen) float64.  `uniform` değer n_hucre'ye yayılır (n_hucre None ise 1 satır)."""
    sinif = t.h.get("class", "")
    if sinif not in _SINIFLAR:
        raise _AlanHatasi(f"desteklenmeyen sınıf {sinif or '?'}")
    tip, nc = _SINIFLAR[sinif]
    g = t.bul("internalField")
    if g is None or g.tur != "deger":
        raise _AlanHatasi("internalField yok")
    L = t.degerdeki_liste(g)
    if L is not None:
        if L.tip != tip:
            raise _AlanHatasi(f"internalField List<{L.tip}>, sınıf {sinif} ile uyuşmuyor")
        return t.liste_coz(L)
    metin = t.metin(g)
    m = _TEKDUZE_LISTE.match(metin)
    if m:
        if m.group(1) != tip:
            raise _AlanHatasi(f"internalField List<{m.group(1)}>, sınıf {sinif} ile uyuşmuyor")
        v = _sayilar(m.group(3).translate({40: 32, 41: 32}).encode("latin-1"), np.float64, t.ad, nc)
        return np.tile(v, (int(m.group(2)), 1))
    if _BOS_LISTE.match(metin):
        return np.zeros((0, nc))
    m = _TEKDUZE.match(metin)
    if m and not metin.startswith("nonuniform"):
        v = _sayilar(m.group(1).translate({40: 32, 41: 32}).encode("latin-1"), np.float64, t.ad, nc)
        return np.tile(v, (1 if n_hucre is None else n_hucre, 1))
    raise _AlanHatasi("internalField biçimi tanınmadı (uniform ya da nonuniform List<> bekleniyor)")


def alan_oku(dosya, n_hucre: int | None = None):
    """Alan dosyası -> (sınıf adı, (n, bileşen) float64 dizi).  Okunamazsa AktarimHatasi."""
    yol = Path(dosya)
    try:
        t = _Tarayici(_oku(yol), yol.name)
        return t.h.get("class", ""), _ic_alan(t, n_hucre)
    except _AlanHatasi as e:
        raise AktarimHatasi(f"{yol}: {e}") from None


# ---------------------------------------------------------------------------------------------------------------
# Yazma
# ---------------------------------------------------------------------------------------------------------------

def _bicimle(a: np.ndarray) -> bytes:
    """(n, bileşen) dizi -> satır başına bir değer ("x" ya da "(x y z)"), HASSASIYET anlamlı basamak.
    Tek C düzeyi biçimleme çağrısı / parça: 2 milyon skaler ~0.4 s."""
    n, nc = a.shape
    s = f"%.{HASSASIYET}g"
    satir = s + "\n" if nc == 1 else "(" + " ".join([s] * nc) + ")\n"
    parcalar = []
    for i in range(0, n, _YAZ_ADIM):
        c = a[i:i + _YAZ_ADIM]
        parcalar.append(((satir * len(c)) % tuple(c.ravel().tolist())).encode("ascii"))
    return b"".join(parcalar)


def _liste_metni(tip: str, a: np.ndarray) -> bytes:
    """`List<tip> n ( ... )` (ASCII); boş liste `List<tip> 0()`."""
    if len(a) == 0:
        return f"List<{tip}> 0()".encode("ascii")
    return b"".join((f"List<{tip}> \n{len(a)}\n(\n".encode("ascii"), _bicimle(a), b")\n"))


def _deger_guncellenir(tur: str) -> bool:
    """Yama türünün `value` girdisi sahip hücre değeriyle yazılabilir mi?  Emin olunmayan tür: hayır."""
    if tur in _DOKUNULMAZ:
        return False
    return tur in _DEGER_GUNCELLENEN or tur.endswith("WallFunction")


_IC_ALAN_MAKRO = re.compile(rb"\$(?:\{:?internalField\}|:?internalField(?![\w.:]))")


def _deger_araliklari(girdiler, haric):
    """Tüm (iç içe) `ad deger;` girdilerinin değer aralıkları [d_bas, d_son); `haric` girdisi atlanır."""
    for gi in girdiler:
        if gi is haric:
            continue
        if gi.tur == "sozluk":
            yield from _deger_araliklari(gi.alt, haric)
        elif gi.tur == "deger":
            yield gi.d_bas, gi.d_son


def _sablona_yaz(sablon: bytes, ad: str, sinif: str, yeni: np.ndarray, ag: Ag):
    """Şablon dosyasının metnini korur; internalField ve güncellenebilir yama `value` girdilerini değiştirir.
    -> (yeni dosya içeriği, value'su güncellenen yama adları)."""
    t = _Tarayici(sablon, ad)
    if t.h.get("class") != sinif:
        raise _AlanHatasi(f"şablon sınıfı {t.h.get('class')}, kaynak sınıfı {sinif}")
    tip = _SINIFLAR[sinif][0]
    g = t.bul("internalField")
    if g is None:
        raise _AlanHatasi("şablonda internalField yok")
    degisim = [(g.bas, g.son, b"internalField   nonuniform " + _liste_metni(tip, yeni) + b";")]
    # Şablondaki `$internalField` makroları (ör. `value $internalField;`, `inletValue $internalField;`) şablonun
    # ÖZGÜN internalField değeriyle açılır: internalField hücre sayısı uzunluğunda listeye dönüştüğünde makro
    # yama girdisine o listeyi taşır ve OpenFOAM dosyayı okurken durur (gerçek simpleFoam ile doğrulandı).
    makro_degeri = sablon[g.d_bas:g.d_son].strip() if g.tur == "deger" and t.degerdeki_liste(g) is None else None
    guncellenen = []
    sinir = t.bul("boundaryField")
    if sinir is not None and sinir.tur == "sozluk":
        yamalar = {y["ad"]: y for y in ag.yamalar}
        for yg in sinir.alt:
            y = yamalar.get(yg.ad)
            if y is None or yg.tur != "sozluk":
                continue                      # düzenli ifadeli / gruplu ad, #include vb.: olduğu gibi kalır
            tg = t.bul("type", yg.alt)
            vg = t.bul("value", yg.alt)
            if tg is None or vg is None or tg.tur != "deger" or vg.tur != "deger":
                continue
            if not _deger_guncellenir(t.metin(tg)):
                continue
            degisim.append((vg.bas, vg.son,
                            b"value           nonuniform " + _liste_metni(tip, yeni[y["sahip"]]) + b";"))
            guncellenen.append(yg.ad)
    if makro_degeri:
        for bas, son in _deger_araliklari(t.girdiler, g):
            if any(b0 <= bas and son <= s0 for b0, s0, _ in degisim):
                continue                      # girdinin tamamı zaten yeniden yazılıyor (güncellenen `value`)
            listeler = [(L.bas, L.son) for L in t.listeler if bas <= L.bas and L.son <= son]
            for m in _IC_ALAN_MAKRO.finditer(sablon, bas, son):
                if not any(lb <= m.start() < ls for lb, ls in listeler):
                    degisim.append((m.start(), m.end(), makro_degeri))
    if t.ikili:
        # Şablon ikili yazılmışsa çıktı ASCII'ye çevrilir: başlık + değiştirilmeyen ikili listeler.
        for L in t.listeler:
            if L.ikili and not any(b0 <= L.bas and L.son <= s0 for b0, s0, _ in degisim):
                degisim.append((L.bas, L.son, _liste_metni(L.tip, t.liste_coz(L))))
        b0, s0 = t.baslik_araligi
        degisim.append((b0, s0, re.sub(rb"(format\s+)binary", rb"\1ascii", sablon[b0:s0])))
    degisim.sort(key=lambda d: d[0])
    parcalar = []
    pos = 0
    for b0, s0, yeni_metin in degisim:
        if b0 < pos:
            raise _AlanHatasi("şablon girdileri çakışıyor")
        parcalar.append(sablon[pos:b0])
        parcalar.append(yeni_metin)
        pos = s0
    parcalar.append(sablon[pos:])
    return b"".join(parcalar), guncellenen


# ---------------------------------------------------------------------------------------------------------------
# Hücre eşleme ve enterpolasyon
# ---------------------------------------------------------------------------------------------------------------

class _Esleme:
    """Yeni hücre -> eski hücre(ler): doğrudan kopya, k komşudan ağırlıklı ortalama (seyrek matris), en yakın."""
    __slots__ = ("n_yeni", "kopya_yeni", "kopya_eski", "enterp_yeni", "agirlik", "dis_yeni", "dis_eski", "yontem",
                 "n_duvar_ayrilan")

    def uygula(self, f: np.ndarray) -> np.ndarray:
        out = np.empty((self.n_yeni, f.shape[1]))
        if len(self.kopya_yeni):
            out[self.kopya_yeni] = f[self.kopya_eski]
        if len(self.enterp_yeni):
            out[self.enterp_yeni] = self.agirlik @ f
        if len(self.dis_yeni):
            out[self.dis_yeni] = f[self.dis_eski]
        return out


def _iptal_mi(cancel) -> None:
    if cancel is not None and cancel.is_set():
        raise AktarimHatasi("iptal")


class _DuvarAyirici:
    """Eski ağın duvar yüzleri (merkez, akışkana bakan normal, yarıçap) ve kd-ağacı."""
    __slots__ = ("c", "n", "r", "r_ust", "agac")


def _duvar_ayirici(eski: Ag):
    c, n, r = [], [], []
    for y in eski.yamalar:
        if y["tur"] != "wall" or y["n_yuz"] == 0 or "yuz_alan" not in y:
            continue
        sf = y["yuz_alan"]
        a = np.sqrt(np.einsum("ij,ij->i", sf, sf))
        iyi = a > 1e-300
        c.append(y["yuz_merkez"][iyi])
        n.append(-sf[iyi] / a[iyi, None])
        r.append(y["yuz_yaricap"][iyi])
    if not c:
        return None
    da = _DuvarAyirici()
    da.c, da.n, da.r = np.concatenate(c), np.concatenate(n), np.concatenate(r)
    if len(da.c) == 0:
        return None
    da.r_ust = float(da.r.max())
    da.agac = cKDTree(da.c, balanced_tree=False)
    return da


def _duvar_ardini_ele(da: _DuvarAyirici, nokta, merkez, ind, d, w) -> int:
    """İnce duvarın (gömlek, kanat) öte yanındaki eski hücreleri enterpolasyondan çıkarır (w yerinde sıfırlanır).

    En yakın k merkez duvarı tanımaz: hücre boyu duvar kalınlığından büyükse halka kanal hücresi oda hücrelerinden
    değer alırdı.  Yakınında (komşuların ulaştığı uzaklık içinde) duvar yüzü bulunan her örnekleme noktası için,
    noktayı komşu eski hücre merkezine bağlayan doğru parçası bir duvar yüzünü kesiyorsa o komşunun ağırlığı
    sıfırlanır.  Kesişim, parçanın orta noktasına en yakın duvar yüzünün düzlemiyle sınanır (iki uç düzlemin ayrı
    yanlarında ve kesişim noktası yüzün yarıçapı + yarım parça boyu içinde).  Bütün komşuları elenen noktaya
    (eski alanın dışındaki yeni bölge) dokunulmaz.  -> en az bir komşusu elenen hücre sayısı."""
    # Üst sınır: duvar yüzü komşuların ulaştığı uzaklıktan uzaksa aranmaz (iç hücrelerin çoğu hemen elenir).
    df, jf = da.agac.query(nokta, k=1, distance_upper_bound=float(d[:, -1].max()) + da.r_ust, workers=-1)
    yakin = np.flatnonzero(np.isfinite(df))
    yakin = yakin[df[yakin] < d[yakin, -1] + da.r[jf[yakin]]]
    if len(yakin) == 0:
        return 0
    k = ind.shape[1]
    p0 = np.repeat(nokta[yakin], k, axis=0)
    p1 = merkez[ind[yakin]].reshape(-1, 3)
    yari = 0.5 * d[yakin].ravel()
    dm, jm = da.agac.query(0.5 * (p0 + p1), k=1, distance_upper_bound=float(yari.max()) + da.r_ust, workers=-1)
    aday = np.flatnonzero(np.isfinite(dm))
    ele = np.zeros(len(p0), bool)
    if len(aday):
        cf, nf = da.c[jm[aday]], da.n[jm[aday]]
        a = np.einsum("ij,ij->i", p0[aday] - cf, nf)
        b = np.einsum("ij,ij->i", p1[aday] - cf, nf)
        karsi = a * b < 0.0
        t = a / np.where(karsi, a - b, 1.0)
        q = p0[aday] + t[:, None] * (p1[aday] - p0[aday]) - cf
        ele[aday] = karsi & (np.sqrt(np.einsum("ij,ij->i", q, q)) < da.r[jm[aday]] + yari[aday])
    ele = ele.reshape(len(yakin), k)
    ele &= ~ele.all(axis=1)[:, None]
    sat = ele.any(axis=1)
    if sat.any():
        ws = w[yakin[sat]]
        ws[ele[sat]] = 0.0
        w[yakin[sat]] = ws
    return int(sat.sum())


def _esleme_dosyasi(dst: Path, eski: Ag, yeni: Ag, log):
    """constant/polyMesh/hucreEslesme -> eski hücre indisleri (n_yeni,) ya da None (yok / geçersiz)."""
    yol = _dosya_bul(dst / "constant" / "polyMesh" / ESLESME_DOSYASI)
    if yol is None:
        return None
    try:
        e = np.asarray(_etiket_listesi(yol, ESLESME_DOSYASI), dtype=np.int64)
    except (_AlanHatasi, OSError, EOFError, ValueError) as h:
        log(f"UYARI: {ESLESME_DOSYASI} okunamadı ({h}); geometrik eşlemeye geçiliyor.")
        return None
    if len(e) != yeni.n_hucre:
        log(f"UYARI: {ESLESME_DOSYASI} uzunluğu {len(e)}, yeni ağ {yeni.n_hucre} hücre; geometrik eşlemeye "
            f"geçiliyor.")
        return None
    if len(e) and (e.min() < -1 or e.max() >= eski.n_hucre):
        log(f"UYARI: {ESLESME_DOSYASI} içinde aralık dışı indis var (eski ağ {eski.n_hucre} hücre); geometrik "
            f"eşlemeye geçiliyor.")
        return None
    return e


def _esle(eski: Ag, yeni: Ag, dst: Path, k: int, log, cancel, takip=None, duvar=None) -> _Esleme:
    n = yeni.n_hucre
    k = max(1, min(int(k), eski.n_hucre))
    agac = cKDTree(eski.merkez, balanced_tree=False)
    es = _Esleme()
    es.n_yeni = n
    harita = _esleme_dosyasi(dst, eski, yeni, log)
    if harita is not None:
        es.yontem = "hucreEslesme"
    else:
        es.yontem = "geometrik"
        harita = np.full(n, -1, np.int64)
        for a in range(0, n, _SORGU_ADIM):
            _iptal_mi(cancel)
            b = min(a + _SORGU_ADIM, n)
            d0, i0 = agac.query(yeni.merkez[a:b], k=1, workers=-1)
            v_y = yeni.hacim[a:b]
            v_e = eski.hacim[i0]
            ayni = (d0 <= ES_TOLERANS * yeni.boyut[a:b]) & \
                   (np.abs(v_y - v_e) <= ES_TOLERANS * np.maximum(np.abs(v_y), np.abs(v_e)))
            harita[a:b][ayni] = i0[ayni]
    es.kopya_yeni = np.flatnonzero(harita >= 0)
    es.kopya_eski = harita[es.kopya_yeni]
    kalan = np.flatnonzero(harita < 0)
    del harita
    # Geometri takibi: kopyalanmayan hücreler eski alanı kendi merkezlerinde değil, kaynak noktalarında örnekler.
    kaynak = _takip_kaynak(takip, eski, kalan, cancel) if takip is not None and len(kalan) else None
    e_yeni, e_ind, e_w, d_yeni, d_eski = [], [], [], [], []
    es.n_duvar_ayrilan = 0
    for a in range(0, len(kalan), _SORGU_ADIM):
        _iptal_mi(cancel)
        hucre = kalan[a:a + _SORGU_ADIM]
        nokta = yeni.merkez[hucre] if kaynak is None else kaynak[a:a + _SORGU_ADIM].copy()
        d, ind = agac.query(nokta, k=k, workers=-1)
        d = d.reshape(len(hucre), k)
        ind = ind.reshape(len(hucre), k)
        dis = d[:, 0] > DIS_KATSAYI * eski.boyut[ind[:, 0]]
        if kaynak is not None and dis.any():
            # Kaynak nokta eski alanın dışına düştü: bu hücreler kendi merkezlerinde örneklenir (eski davranış).
            geri = np.flatnonzero(dis & (takip.tas[a:a + _SORGU_ADIM] | takip.duv[a:a + _SORGU_ADIM]))
            if len(geri):
                d2, i2 = agac.query(yeni.merkez[hucre[geri]], k=k, workers=-1)
                d[geri] = d2.reshape(len(geri), k)
                ind[geri] = i2.reshape(len(geri), k)
                nokta[geri] = yeni.merkez[hucre[geri]]
                dis = d[:, 0] > DIS_KATSAYI * eski.boyut[ind[:, 0]]
                takip.tas[a + geri] = False
                takip.duv[a + geri] = False
                takip.n_geri += len(geri)
        d_yeni.append(hucre[dis])
        d_eski.append(ind[dis, 0])
        ic = ~dis
        d = d[ic]
        # 1/d^2 ağırlık; çakışan merkezde (d ~ 0) ağırlığın tamamı o hücreye gider
        alt = (1e-12 * yeni.boyut[hucre[ic]]) ** 2
        w = 1.0 / np.maximum(d * d, np.maximum(alt, 1e-300)[:, None])
        if duvar is not None and k > 1 and len(w):
            es.n_duvar_ayrilan += _duvar_ardini_ele(duvar, nokta[ic], eski.merkez, ind[ic], d, w)
        w /= w.sum(axis=1, keepdims=True)
        e_yeni.append(hucre[ic])
        e_ind.append(ind[ic].astype(np.int32 if eski.n_hucre < (1 << 31) else np.int64))
        e_w.append(w)
    bos = np.zeros(0, np.int64)
    es.enterp_yeni = np.concatenate(e_yeni) if e_yeni else bos
    es.dis_yeni = np.concatenate(d_yeni) if d_yeni else bos
    es.dis_eski = np.concatenate(d_eski) if d_eski else bos
    m = len(es.enterp_yeni)
    if m:
        ind = np.concatenate(e_ind).ravel()
        w = np.concatenate(e_w).ravel()
        es.agirlik = sparse.csr_matrix((w, ind, np.arange(0, m * k + 1, k, dtype=np.int64)),
                                       shape=(m, eski.n_hucre))
    else:
        es.agirlik = None
    if kaynak is not None:
        takip.n_tasinan = int(np.count_nonzero(takip.tas))
        takip.n_duvar = int(np.count_nonzero(takip.duv))
    return es


def _sayi(x) -> float | None:
    x = float(x)
    return x if np.isfinite(x) else None


# ---------------------------------------------------------------------------------------------------------------
# Geometri takibi: kaynak noktayı değişen geometriyle birlikte taşıma (geri çekme, pull-back)
# ---------------------------------------------------------------------------------------------------------------
#
# Kopyalanmayan her YENİ hücre merkezi x için eski alan x'te değil, s(x) noktasında örneklenir:
#   1. İki ağın sınır yüzleri karşılaştırılır.  Altında eski sınır yüzü bulunmayan yeni yüzler "taşınmış", altında
#      yeni yüz bulunmayan eski yüzler "boşalmış" sayılır (aynı yüzeyin farklı üçgenlenmesi işaretlenmez).
#   2. Taşınmış ve boşalmış yüzler ayrı ayrı kümelenir; her yeni küme, biçimi (alan, yayılım, normal dağılımı)
#      benzeyen boşalmış kümeyle eşlenir: t = yeni ağırlık merkezi - eski ağırlık merkezi (katı öteleme).
#   3. Öteleme alanı: delta(x) = t * w(kümenin yeni yüzlerine uzaklık); w kümenin yakınında 1, etki yarıçapında 0
#      (düzgün, katlanmasız).  s = x - delta(x).  Aday çiftlerden yalnız "taşınmış yüzleri eski sınırın üzerine
#      düşüren" alt küme kullanılır (delik taşınınca hem delik çeperi hem eski deliği kapatan duvar parçası küme
#      olur; ikincisi birincinin ötelemesiyle zaten açıklanır ve ters yönde ikinci bir öteleme eklenmez).
#   4. Duvar uzaklığı korunur: x'in yeni duvara uzaklığı y, s'nin (aynı yöne bakan) eski duvara uzaklığı y_e ise
#      s, eski duvar normali boyunca (y - y_e) kadar kaydırılır (duvar yakınında tam, uzaklaştıkça sönerek).
#      Kendi normali boyunca taşınan duvarlar (çap / yükseklik değişimi) yalnız bu adımla izlenir.
# Vektör alanları ötelenir, DÖNDÜRÜLMEZ.  Kopyalanan hücreler bire bir kopya kalır.

ETKI = 2.0                 # etki yarıçapı = küme yarı boyu + ETKI x max(küme boyu, |öteleme|)
_ESLI_TURLER = {"cyclic", "cyclicAMI", "cyclicACMI", "cyclicSlip", "nonuniformTransformCyclic", "processor",
                "processorCyclic", "empty", "wedge", "symmetry", "symmetryPlane"}
_NORMAL_ESIK = 0.8         # "aynı yöne bakan" yüz: birim normallerin iç çarpımı
_DUZLEM_TOL = 0.5          # "üzerinde": noktanın yüz düzlemine uzaklığı / yerel yüz boyu
_KOMSU_YUZ = 8             # sınır yüzü aramalarında bakılan en yakın yüz sayısı
_DUVAR_TAM = 2.0           # duvar düzeltmesi: y <= _DUVAR_TAM x yüz boyu içinde tam
_DUVAR_SONME = 4.0         # ... sonra max(_DUVAR_SONME x yüz boyu, 3 x |düzeltme|) içinde sıfıra iner
_NORMAL_UST = 10.0         # normal doğrultuda izlenen en büyük duvar kayması / yüz boyu
_EN_COK_CIFT = 200         # değerlendirilen en çok küme çifti (alanı büyük olanlar)


class _Sinir:
    """Bir ağın gerçek sınır yüzleri (eşli / boş / simetri yamaları hariç): merkez c, akışkana bakan birim normal
    n, alan, yarıçap r, yüz boyu h = sqrt(alan), duvar (tür wall) mı, yama sırası, eğrilik kestirimi."""
    __slots__ = ("c", "n", "alan", "r", "h", "duvar", "yama", "egrilik", "agac")

    def __len__(self):
        return len(self.c)


def _sinir_kur(ag: Ag, yama_no: dict) -> _Sinir:
    c, n, al, r, dv, ym = [], [], [], [], [], []
    for y in ag.yamalar:
        if y["tur"] in _ESLI_TURLER or y["n_yuz"] == 0 or "yuz_alan" not in y:
            continue
        sf = y["yuz_alan"]
        a = np.sqrt(np.einsum("ij,ij->i", sf, sf))
        iyi = a > 1e-300
        c.append(y["yuz_merkez"][iyi])
        n.append(-sf[iyi] / a[iyi, None])
        al.append(a[iyi])
        r.append(y["yuz_yaricap"][iyi])
        duvar = y["tur"] == "wall"
        dv.append(np.full(int(iyi.sum()), duvar))
        # duvarlar tek sınıf (yama adı değişse de aynı yüzey); duvar olmayan yamalar adlarıyla ayrılır
        ym.append(np.full(int(iyi.sum()), 0 if duvar else yama_no.setdefault(y["ad"], len(yama_no) + 1)))
    s = _Sinir()
    if not c:
        s.c = s.n = np.zeros((0, 3))
        s.alan = s.r = s.h = s.egrilik = np.zeros(0)
        s.duvar = np.zeros(0, bool)
        s.yama = np.zeros(0, np.int64)
        s.agac = None
        return s
    s.c, s.n, s.alan, s.r = np.concatenate(c), np.concatenate(n), np.concatenate(al), np.concatenate(r)
    s.h = np.sqrt(s.alan)
    s.duvar, s.yama = np.concatenate(dv), np.concatenate(ym)
    s.agac = cKDTree(s.c, balanced_tree=False)
    # Eğrilik kestirimi: komşu yüzlerle normal farkı / merkez uzaklığı (keskin kenarın öte yanı sayılmaz).
    kk = min(13, len(s))
    if kk > 1:
        d, j = s.agac.query(s.c, k=kk, workers=-1)
        dot = np.einsum("ij,ikj->ik", s.n, s.n[j[:, 1:]])
        fark = np.sqrt(np.maximum(2.0 - 2.0 * dot, 0.0)) / np.maximum(d[:, 1:], 1e-300)
        s.egrilik = np.where(dot > 0.5, fark, 0.0).max(axis=1)
    else:
        s.egrilik = np.zeros(len(s))
    return s


def _ustunde(c, n, h, r, yama, hedef: _Sinir, tol=_DUZLEM_TOL):
    """(c, n, ...) yüzleri `hedef` sınırının üzerinde mi?  -> bool dizisi.  Üzerinde: aynı sınıftan (duvar / aynı
    adlı yama), aynı yöne bakan bir hedef yüzünün düzlemine tol x yüz boyundan yakın ve o yüzün yarıçapı içinde."""
    if len(c) == 0 or len(hedef) == 0:
        return np.zeros(len(c), bool)
    kk = min(_KOMSU_YUZ, len(hedef))
    out = np.zeros(len(c), bool)
    for a in range(0, len(c), _SORGU_ADIM):
        b = min(a + _SORGU_ADIM, len(c))
        d, j = hedef.agac.query(c[a:b], k=kk, workers=-1)
        d = d.reshape(b - a, kk)
        j = j.reshape(b - a, kk)
        nh = hedef.n[j]
        dot = np.einsum("ij,ikj->ik", n[a:b], nh)
        dn = np.einsum("ikj,ikj->ik", c[a:b, None, :] - hedef.c[j], nh)
        dt = np.sqrt(np.maximum(d * d - dn * dn, 0.0))
        hh = np.maximum(h[a:b, None], hedef.h[j])
        rr = np.maximum(r[a:b, None], hedef.r[j])
        out[a:b] = ((dot > _NORMAL_ESIK) & (np.abs(dn) < tol * hh) & (dt < rr)
                    & (yama[a:b, None] == hedef.yama[j])).any(axis=1)
    return out


_YONLER = np.array([[1, 0, 0], [-1, 0, 0], [0, 1, 0], [0, -1, 0], [0, 0, 1], [0, 0, -1]]
                   + [[i, j, k] for i in (1, -1) for j in (1, -1) for k in (1, -1)], float)
_YONLER /= np.linalg.norm(_YONLER, axis=1, keepdims=True)
_YON_ESIK = 0.30           # cos(72.5 derece): 37 derece (aynı yöne bakma) + 35.3 derece (en yakın yöne en büyük açı)


class _YonluArama:
    """"Verilen normalle aynı yöne bakan en yakın duvar yüzü" araması.  Düz en-yakın-komşu araması, köşe yakınında
    başka yöne bakan duvarın yüzleriyle dolar; bu yüzden yüzler 14 yön kümesine (6 eksen + 8 köşegen) ayrılır ve
    her sorgu kendi normaline en yakın yönün ağacında yapılır (ağaçlar ilk kullanımda kurulur)."""

    def __init__(self, s: _Sinir):
        self.s = s
        self.duvar = np.flatnonzero(s.duvar)
        self.agaclar: dict = {}

    def ara(self, p, n, esik=_NORMAL_ESIK):
        """p noktaları ve n normalleri -> (yüz indisi (bulunamazsa -1), bulundu mu).  esik: normallerin iç çarpımı
        için alt sınır (>= _NORMAL_ESIK olmalı: yön kümeleri ona göre kurulur)."""
        s = self.s
        yuz = np.full(len(p), -1, np.int64)
        if len(self.duvar) == 0 or len(p) == 0:
            return yuz, yuz >= 0
        yon = (n @ _YONLER.T).argmax(axis=1)
        for b in np.unique(yon):
            if b not in self.agaclar:
                ind = self.duvar[s.n[self.duvar] @ _YONLER[b] > _YON_ESIK]
                self.agaclar[b] = (ind, cKDTree(s.c[ind], balanced_tree=False) if len(ind) else None)
            ind, agac = self.agaclar[b]
            if agac is None:
                continue
            q = np.flatnonzero(yon == b)
            kk = min(_KOMSU_YUZ, len(ind))
            for a in range(0, len(q), _SORGU_ADIM):
                i = q[a:a + _SORGU_ADIM]
                d, j = agac.query(p[i], k=kk, workers=-1)
                d = d.reshape(len(i), kk)
                j = ind[j.reshape(len(i), kk)]
                d = np.where(np.einsum("ij,ikj->ik", n[i], s.n[j]) > esik, d, np.inf)
                sec = d.argmin(axis=1)
                sat = np.arange(len(i))
                var = np.isfinite(d[sat, sec])
                yuz[i[var]] = j[sat, sec][var]
        return yuz, yuz >= 0


def _normal_aciklar(a: _Sinir, ind, hedef: _Sinir, arama: _YonluArama):
    """a'nın `ind` yüzlerinden hangileri hedef duvarın kendi normali boyunca kaymasıyla açıklanır?  Açıklanır:
    normali neredeyse aynı (20 derece içinde) en yakın hedef duvar yüzü, teğet doğrultuda yüzün yarıçapı içinde ve
    normal doğrultuda en çok _NORMAL_UST x yüz boyu uzakta.  Çoğu yüzü böyle olan küme öteleme adayı olmaz; duvar
    adımı izler (çap / yükseklik değişimi, kendi normali boyunca taşınan basamak yüzü)."""
    out = np.zeros(len(ind), bool)
    dv = np.flatnonzero(a.duvar[ind])
    if len(dv) == 0:
        return out
    i = ind[dv]
    j, var = arama.ara(a.c[i], a.n[i], 0.94)
    v = a.c[i] - hedef.c[j]
    dn = np.einsum("ij,ij->i", v, hedef.n[j])
    dt = np.sqrt(np.maximum(np.einsum("ij,ij->i", v, v) - dn * dn, 0.0))
    out[dv] = var & (dt < np.maximum(a.r[i], hedef.r[j])) & \
        (np.abs(dn) <= _NORMAL_UST * np.maximum(a.h[i], hedef.h[j]))
    return out


def _duvar_kaymasi(yeni: _Sinir, eski: _Sinir, arama: _YonluArama, tasimalar=()):
    """Her yeni DUVAR yüzü için aynı yöne bakan en yakın eski duvar yüzüne göre normal doğrultudaki kayma e
    (bulunamazsa inf) ve üçgenleme gürültüsü eşiği (eğrilik x yarıçap^2 mertebesi).  Yüz merkezi önce seçilen
    ötelemelerle geri çekilir: ötelemeyle açıklanan yüzler (taşınan delik çeperi) "kaymış" sayılmaz.
    -> (yeni duvar yüzlerinin indisleri, e, eşik)."""
    yi = np.flatnonzero(yeni.duvar)
    e = np.full(len(yi), np.inf)
    esik = np.zeros(len(yi))
    if len(yi) == 0 or len(arama.duvar) == 0:
        return yi, e, esik
    c = yeni.c[yi] - _oteleme(yeni.c[yi], tasimalar) if tasimalar else yeni.c[yi]
    js, var = arama.ara(c, yeni.n[yi])
    v = c - eski.c[js]
    dn = np.einsum("ij,ij->i", v, eski.n[js])
    var &= np.abs(dn) <= _NORMAL_UST * np.maximum(yeni.h[yi], eski.h[js])
    e[var] = dn[var]
    esik = _gurultu_esigi(yeni.h[yi], yeni.r[yi], yeni.egrilik[yi], eski.r[js], eski.egrilik[js],
                          np.einsum("ij,ij->i", yeni.n[yi], eski.n[js]),
                          np.sqrt(np.maximum(np.einsum("ij,ij->i", v, v) - dn * dn, 0.0)))
    return yi, e, esik


def _gurultu_esigi(h_y, r_y, k_y, r_e, k_e, dot, teget):
    """Aynı (eğri) yüzeyin iki farklı üçgenlenmesinde düzleme-uzaklık farkının üst sınırı: eğrilik x yarıçap^2
    (yüzün kendi kirişi) + iki yüzün normalleri arasındaki açı x teğet uzaklık (eğrilik komşulardan
    kestirilemediğinde de eğri yüzeyi yakalar).  Düz duvarda ~1e-3 x yüz boyu."""
    aci = np.sqrt(np.maximum(2.0 - 2.0 * dot, 0.0))
    return 1e-3 * h_y + 1.5 * np.maximum(k_y, k_e) * (r_y * r_y + r_e * r_e) + aci * (teget + r_y + r_e)


def _yumusak(u):
    """Düzgün basamak: u<=0 -> 0, u>=1 -> 1."""
    u = np.clip(u, 0.0, 1.0)
    return u * u * (3.0 - 2.0 * u)


def _kumele(c, r, nrm, yama):
    """Yüz merkezlerini yarıçap çizgesinin bağlı bileşenlerine ayırır -> (küme sayısı, etiketler).  Keskin kenarın
    iki yanı (normaller arası açı > 60 derece) ve farklı sınıftan yüzler (duvar / adlı yama) ayrı kümedir: delik
    çeperi ile deliğin açıldığı duvar, giriş yaması ile çevresindeki duvar karışmaz."""
    n = len(c)
    if n == 0:
        return 0, np.zeros(0, np.int64)
    kk = min(9, n)
    if kk < 2:
        return 1, np.zeros(n, np.int64)
    d, j = cKDTree(c).query(c, k=kk, workers=-1)
    i = np.repeat(np.arange(n), kk - 1)
    j = j[:, 1:].ravel()
    bagli = (d[:, 1:].ravel() < 1.5 * (r[i] + r[j])) & (np.einsum("ij,ij->i", nrm[i], nrm[j]) > 0.5) \
        & (yama[i] == yama[j])
    g = sparse.coo_matrix((np.ones(int(bagli.sum())), (i[bagli], j[bagli])), shape=(n, n))
    return sparse.csgraph.connected_components(g, directed=False)


def _kume_ozet(s: _Sinir, ind):
    """Küme tanımlayıcıları: alan, ağırlık merkezi, eksen yönlü yayılım (std), normal tensörü ve ortalama normal."""
    a = s.alan[ind]
    top = float(a.sum())
    c = (a[:, None] * s.c[ind]).sum(0) / top
    v = s.c[ind] - c
    yay = np.sqrt((a[:, None] * v * v).sum(0) / top)
    nn = np.einsum("i,ij,ik->jk", a, s.n[ind], s.n[ind]) / top
    m = (a[:, None] * s.n[ind]).sum(0) / top
    alt, ust = s.c[ind].min(0), s.c[ind].max(0)
    return {"ind": ind, "sinif": int(s.yama[ind[0]]), "alan": top, "merkez": c, "yayilim": yay, "nn": nn, "m": m,
            "boy": float(np.linalg.norm(ust - alt)) + 2.0 * float(np.median(s.r[ind])), "n_yuz": int(len(ind))}


class _Tasima:
    """Bir öteleme: `agac` (kümenin yeni yüz merkezleri ya da tek merkez), t, düz bölge r0, etki yarıçapı R."""
    __slots__ = ("agac", "t", "r0", "R", "alt", "ust", "bilgi")

    def agirlik(self, p):
        """p noktalarında ağırlık w (0..1); etki kutusunun dışındakiler sorgulanmaz."""
        w = np.zeros(len(p))
        ic = np.flatnonzero(np.all((p >= self.alt) & (p <= self.ust), axis=1))
        for a in range(0, len(ic), _SORGU_ADIM):
            i = ic[a:a + _SORGU_ADIM]
            d, _j = self.agac.query(p[i], k=1, distance_upper_bound=self.R, workers=-1)
            w[i] = 1.0 - _yumusak((d - self.r0) / (self.R - self.r0))     # d = inf -> 0
        return w


def _tasima_kur(noktalar, t, boy, etki, bilgi, r0=None) -> _Tasima:
    ts = _Tasima()
    ts.agac = cKDTree(noktalar)
    ts.t = np.asarray(t, float)
    tb = float(np.linalg.norm(ts.t))
    ts.r0 = 0.5 * boy if r0 is None else float(r0)
    # Katlanmama: |t| x en büyük eğim (1.5 / (R - r0)) < 1  ->  R - r0 > 1.5 |t|
    ts.R = ts.r0 + max(float(etki) * max(boy, tb), 1.6 * tb, 1e-300)
    ts.alt = noktalar.min(0) - ts.R
    ts.ust = noktalar.max(0) + ts.R
    bilgi["etki_yaricapi"] = _sayi(ts.R)
    ts.bilgi = bilgi
    return ts


def _oteleme(p, tasimalar, agirliklar=None):
    """delta(p) = sum(w_i t_i) / max(1, sum(w_i)): tek kümenin etkisinde t x w, çakışmada ağırlıklı ortalama."""
    top = np.zeros((len(p), 3))
    wt = np.zeros(len(p))
    for i, ts in enumerate(tasimalar):
        w = ts.agirlik(p) if agirliklar is None else agirliklar[i]
        top += w[:, None] * ts.t
        wt += w
    return top / np.maximum(wt, 1.0)[:, None]


def _aday_ciftler(sy: _Sinir, se: _Sinir, tas_y, bos_e, log):
    """Taşınmış yeni yüz kümeleri ile boşalmış eski yüz kümelerini biçim benzerliğiyle eşler
    -> [(yeni küme özeti, eski küme özeti)]."""
    from scipy.optimize import linear_sum_assignment
    kumeler = []
    for s, ind in ((sy, tas_y), (se, bos_e)):
        nk, et = _kumele(s.c[ind], s.r[ind], s.n[ind], s.yama[ind])
        sira = np.argsort(et, kind="stable")
        sinir = np.flatnonzero(np.diff(et[sira])) + 1
        parcalar = np.split(ind[sira], sinir) if nk else []
        ozet = [_kume_ozet(s, q) for q in parcalar if len(q) >= 3]
        ozet.sort(key=lambda o: -o["alan"])
        if len(ozet) > _EN_COK_CIFT:
            log(f"UYARI: geometri takibi: {len(ozet)} yüz kümesi var; en büyük {_EN_COK_CIFT} küme değerlendirildi.")
            ozet = ozet[:_EN_COK_CIFT]
        kumeler.append(ozet)
    ky, ke = kumeler
    if not ky or not ke:
        return []
    BUYUK = 1e30
    maliyet = np.full((len(ky), len(ke)), BUYUK)
    for i, a in enumerate(ky):
        for j, b in enumerate(ke):
            oran = a["alan"] / b["alan"]
            if a["sinif"] != b["sinif"] or not 0.5 <= oran <= 2.0:
                continue
            f_n = float(np.linalg.norm(a["nn"] - b["nn"]))
            f_m = float(np.linalg.norm(a["m"] - b["m"]))
            f_y = float(np.abs(a["yayilim"] - b["yayilim"]).max() / max(a["yayilim"].max(), b["yayilim"].max(),
                                                                         1e-300))
            if f_n > 0.35 or f_m > 0.5 or f_y > 0.35:
                continue
            uzak = float(np.linalg.norm(a["merkez"] - b["merkez"]))
            maliyet[i, j] = (uzak + 1e-3 * a["boy"]) * (1.0 + abs(np.log(oran)) + f_n + f_m + f_y)
    ii, jj = linear_sum_assignment(maliyet)
    return [(ky[i], ke[j]) for i, j in zip(ii, jj) if maliyet[i, j] < BUYUK]


class _Takip:
    """Geometri takibinin sonucu: `kaynak(hucreler)` kopyalanmayan hücreler için örnekleme noktalarını verir."""
    __slots__ = ("yeni", "sy", "se", "tasimalar", "duvar_yuz", "duvar_e", "duvar_har", "n_tasinan", "n_duvar",
                 "n_geri", "tas", "duv", "arama")

    def bos_mu(self) -> bool:
        return not self.tasimalar and self.duvar_yuz is None


def _takip_kur(eski: Ag, yeni: Ag, etki: float, tasima, log, cancel):
    """Sınır karşılaştırması -> _Takip (taşınan küme ve duvar kayması yoksa None: takip kapalı, ek maliyet yok)."""
    yama_no: dict = {}
    sy = _sinir_kur(yeni, yama_no)
    se = _sinir_kur(eski, yama_no)
    tk = _Takip()
    tk.yeni, tk.sy, tk.se = yeni, sy, se
    tk.tasimalar = []
    tk.duvar_yuz = None
    tk.n_tasinan = tk.n_duvar = tk.n_geri = 0
    tk.tas = tk.duv = None
    tk.arama = _YonluArama(se)
    if tasima is not None:
        for g in tasima:
            try:
                ce = np.asarray(g["eski_merkez"], float).reshape(3)
                cy = np.asarray(g["yeni_merkez"], float).reshape(3)
                yr = float(g["yaricap"])
            except (KeyError, TypeError, ValueError) as h:
                raise AktarimHatasi(f"tasima girdisi geçersiz ({h}): 'eski_merkez', 'yeni_merkez' (3 sayı) ve "
                                    f"'yaricap' gerekli.") from None
            if not (np.all(np.isfinite(ce)) and np.all(np.isfinite(cy)) and np.isfinite(yr) and yr > 0):
                raise AktarimHatasi("tasima girdisi geçersiz: sonlu merkezler ve pozitif yarıçap gerekli.")
            t = cy - ce
            bilgi = {"eski_merkez": [_sayi(v) for v in ce], "yeni_merkez": [_sayi(v) for v in cy],
                     "oteleme": [_sayi(v) for v in t], "n_yuz": 0, "alan": None, "kaynak": "verilen"}
            tk.tasimalar.append(_tasima_kur(cy[None, :], t, 2.0 * yr, etki, bilgi, r0=yr))
    elif len(sy) and len(se):
        _iptal_mi(cancel)
        tas_y = np.flatnonzero(~_ustunde(sy.c, sy.n, sy.h, sy.r, sy.yama, se))
        bos_e = np.flatnonzero(~_ustunde(se.c, se.n, se.h, se.r, se.yama, sy))
        _iptal_mi(cancel)
        if len(tas_y) and len(bos_e):
            adaylar = []
            for a, b in _aday_ciftler(sy, se, tas_y, bos_e, log):
                t = a["merkez"] - b["merkez"]
                tb = float(np.linalg.norm(t))
                if tb < 0.5 * float(np.median(sy.r[a["ind"]])):
                    continue                  # yerinde duran (yalnız boyutu değişen) küme: duvar adımı izler
                mb = float(np.linalg.norm(a["m"]))
                if mb > 0.9 and abs(float(t @ a["m"])) > 0.9 * tb * mb:
                    continue                  # kendi normali boyunca taşınan düz duvar: duvar adımı izler
                nor = _normal_aciklar(sy, a["ind"], se, tk.arama)
                if float(sy.alan[a["ind"]][nor].sum()) > 0.5 * a["alan"]:
                    continue                  # yüzlerin çoğu duvarın normal kaymasıyla açıklanıyor (boyut değişimi)
                bilgi = {"eski_merkez": [_sayi(v) for v in b["merkez"]],
                         "yeni_merkez": [_sayi(v) for v in a["merkez"]], "oteleme": [_sayi(v) for v in t],
                         "n_yuz": a["n_yuz"], "alan": _sayi(a["alan"]), "kaynak": "otomatik"}
                adaylar.append((a, _tasima_kur(sy.c[a["ind"]], t, a["boy"], etki, bilgi)))
            tk.tasimalar = _cift_sec(sy, se, tas_y, adaylar, tk.arama)
    # Duvar kayması: yalnız kayan (ya da karşılığı olmayan) yeni duvar yüzlerinin yakınındaki hücreler düzeltilir.
    if len(sy) and len(se):
        yi, e, esik = _duvar_kaymasi(sy, se, tk.arama, tk.tasimalar)
        hareketli = ~(np.abs(e) <= esik)
        if hareketli.any() or tk.tasimalar:
            tk.duvar_yuz, tk.duvar_e, tk.duvar_har = yi, e, hareketli
    return None if tk.bos_mu() else tk


def _cift_sec(sy: _Sinir, se: _Sinir, tas_y, adaylar, arama: _YonluArama):
    """Aday ötelemelerden, yeni sınırı eski sınırın üzerine düşüren alt kümeyi seçer (açgözlü).

    Ölçüt (etki bölgesindeki yeni sınır yüzleri geri çekilir: c - delta): taşınmış yüzlerden eski sınırın üzerine
    düşmeyenlerin alanı + yerinde duran duvar yüzlerinden eski duvarın ARKASINA (eski katının içine) düşenlerin
    alanı.  Açık sınırın (giriş / çıkış) ötesine kayan yüzler sayılmaz: orada kaynak noktası zaten kendi konumuna
    döner.  Bir aday bu alanı kendi küme alanının en az onda biri kadar azaltıyorsa eklenir.
    Böylece (a) taşınan delik çeperi seçilince eski deliği kapatan duvar parçası için ters yönde ikinci bir öteleme
    eklenmez (zaten açıklanmıştır), (b) kendi kümesini açıklasa da çevresindeki duvarı eski katının içine çeken
    öteleme (boyutu değişen çıkıntının kenar şeritleri) reddedilir."""
    if not adaylar:
        return []
    ws = [ts.agirlik(sy.c) for _a, ts in adaylar]
    ilgili = np.zeros(len(sy), bool)
    for w in ws:
        ilgili |= w > 0.0
    ilgili = np.flatnonzero(ilgili)
    if len(ilgili) == 0:
        return []
    c, n, h, r, ym, al = (v[ilgili] for v in (sy.c, sy.n, sy.h, sy.r, sy.yama, sy.alan))
    ws = [w[ilgili] for w in ws]

    tasinmis = np.zeros(len(sy), bool)
    tasinmis[tas_y] = True
    tasinmis = tasinmis[ilgili]
    duran = np.flatnonzero(~tasinmis & sy.duvar[ilgili])

    def aciklanmayan(secili):
        d = _oteleme(c, [adaylar[i][1] for i in secili], [ws[i] for i in secili])
        kotu = tasinmis & ~_ustunde(c - d, n, h, r, ym, se)
        q = duran[np.einsum("ij,ij->i", d[duran], d[duran]) > 0.0]
        if len(q):
            cg = c[q] - d[q]
            j, var = arama.ara(cg, n[q])
            v = cg - se.c[j]
            dn = np.einsum("ij,ij->i", v, se.n[j])
            dt = np.sqrt(np.maximum(np.einsum("ij,ij->i", v, v) - dn * dn, 0.0))
            kotu[q] = var & (dn < -_DUZLEM_TOL * np.maximum(h[q], se.h[j])) & (dt < np.maximum(r[q], se.r[j]))
        return float(al[kotu].sum())

    u = float(al[tasinmis].sum())                   # öteleme yokken: eski sınırın üzerinde olmayan yüzler
    tek = [aciklanmayan([i]) for i in range(len(adaylar))]
    secili: list[int] = []
    for i in np.argsort(tek, kind="stable"):
        u2 = aciklanmayan(secili + [int(i)])
        if u - u2 > 0.1 * adaylar[i][0]["alan"]:
            secili.append(int(i))
            u = u2
    return [adaylar[i][1] for i in secili]


def _takip_kaynak(tk: _Takip, eski: Ag, hucreler: np.ndarray, cancel) -> np.ndarray:
    """Kopyalanmayan `hucreler` için eski alandaki örnekleme noktaları s (len, 3)."""
    x = tk.yeni.merkez[hucreler]
    s = x.copy()
    tk.tas = np.zeros(len(x), bool)
    tk.duv = np.zeros(len(x), bool)
    if tk.tasimalar:
        _iptal_mi(cancel)
        d = _oteleme(x, tk.tasimalar)
        tk.tas = np.einsum("ij,ij->i", d, d) > 0.0
        s -= d
    if tk.duvar_yuz is None or len(tk.duvar_yuz) == 0:
        return s
    sy, se = tk.sy, tk.se
    yi = tk.duvar_yuz
    if len(tk.arama.duvar) == 0:
        return s

    def duzelt(i, fy, d):
        """i hücrelerinin kaynağını, fy yeni duvar yüzlerine göre duvar uzaklığı korunacak biçimde kaydırır."""
        n_y = sy.n[fy]
        y = np.einsum("ij,ij->i", x[i] - sy.c[fy], n_y)         # yeni duvara uzaklık
        fe, var = tk.arama.ara(s[i], n_y)                       # aynı yöne bakan en yakın eski duvar yüzü
        n_e = se.n[fe]
        v = s[i] - se.c[fe]
        y_e = np.einsum("ij,ij->i", v, n_e)                     # eski duvara (işaretli) uzaklık
        c = np.where(var, y - y_e, 0.0)
        c[np.abs(c) > _NORMAL_UST * np.maximum(sy.h[fy], se.h[fe])] = 0.0     # uzak, ilgisiz duvar: düzeltme yok
        esik = _gurultu_esigi(sy.h[fy], sy.r[fy], sy.egrilik[fy], se.r[fe], se.egrilik[fe],
                              np.einsum("ij,ij->i", n_y, n_e),
                              np.sqrt(np.maximum(np.einsum("ij,ij->i", v, v) - y_e * y_e, 0.0)))
        c *= _yumusak((np.abs(c) - esik) / np.maximum(esik, 1e-300))      # gürültü altı: düzeltme yok
        h = sy.h[fy]
        uzak = np.maximum(y, d - sy.r[fy])                      # yüzün yanında kalan hücre: gerçek uzaklık
        c *= 1.0 - _yumusak((uzak - _DUVAR_TAM * h) / np.maximum(_DUVAR_SONME * h, 3.0 * np.abs(c)))
        uygula = c != 0.0
        s[i[uygula]] += c[uygula, None] * n_e[uygula]
        tk.duv[i[uygula]] = True

    # Kayan (ya da karşılığı olmayan) yeni duvar yüzlerinin yakınındaki hücreler o yüze göre düzeltilir.  Kayma,
    # yüz merkezi ötelemeyle geri çekildikten sonra ölçüldüğünden (bkz. _duvar_kaymasi) ötelemenin duvara teğet
    # olmadığı yerler de (eğri duvar üzerinde taşınan delik) buraya düşer.
    hy = yi[tk.duvar_har]
    if len(hy):
        e_mut = np.where(np.isfinite(tk.duvar_e), np.abs(tk.duvar_e), 0.0)[tk.duvar_har]
        ulas = (_DUVAR_TAM + _DUVAR_SONME) * sy.h[hy] + 3.0 * e_mut + sy.r[hy]
        ust = float(ulas.max())
        ic = np.flatnonzero(np.all((x >= sy.c[hy].min(0) - ust) & (x <= sy.c[hy].max(0) + ust), axis=1))
        agac_h = cKDTree(sy.c[hy], balanced_tree=False)
        for a in range(0, len(ic), _SORGU_ADIM):
            _iptal_mi(cancel)
            i = ic[a:a + _SORGU_ADIM]
            d, j = agac_h.query(x[i], k=1, distance_upper_bound=ust, workers=-1)
            var = np.isfinite(d)
            var[var] = d[var] <= ulas[j[var]]
            if var.any():
                duzelt(i[var], hy[j[var]], d[var])
    return s


# ---------------------------------------------------------------------------------------------------------------
# Ana işlev
# ---------------------------------------------------------------------------------------------------------------

def _istatistik(f: np.ndarray, hacim: np.ndarray):
    """Hacim ağırlıklı ortalama (vektör / tensörde bileşen bileşen liste) ve en küçük / en büyük (büyüklük)."""
    top = float(hacim.sum())
    ort = (hacim @ f) / top if top != 0 else f.mean(axis=0)
    if f.shape[1] == 1:
        return _sayi(ort[0]), _sayi(f.min()), _sayi(f.max())
    buyukluk = np.sqrt(np.einsum("ij,ij->i", f, f))
    return [_sayi(v) for v in ort], _sayi(buyukluk.min()), _sayi(buyukluk.max())


def _zaman_klasoru(src: Path, src_time) -> tuple[Path, str]:
    """Kaynak zaman klasörü; src_time None / "latestTime" / "son" ise en büyük sayısal klasör."""
    if src_time is None or str(src_time) in ("latestTime", "son"):
        adaylar = []
        if src.is_dir():
            for p in src.iterdir():
                if p.is_dir():
                    try:
                        adaylar.append((float(p.name), p))
                    except ValueError:
                        pass
        if not adaylar:
            raise AktarimHatasi(f"Kaynak vakada zaman klasörü yok: {src}")
        p = max(adaylar, key=lambda a: a[0])[1]
        return p, p.name
    p = src / str(src_time)
    if not p.is_dir():
        raise AktarimHatasi(f"Kaynak zaman klasörü yok: {p}")
    return p, str(src_time)


def _islemci_zamani(src: Path, src_time: str) -> str | None:
    """processor*/ altında `src_time`'dan büyük sayısal zaman klasörü varsa en büyüğünün adı (yoksa None).
    Birleştirilmemiş paralel sonuçta kök dizinde yalnız 0/ bulunur; "son" seçimi sessizce başlangıç alanını alır."""
    try:
        secilen = float(src_time)
    except ValueError:
        return None
    en = None
    try:
        for d in src.glob("processor*"):
            if not d.is_dir():
                continue
            for p in d.iterdir():
                try:
                    z = float(p.name)
                except ValueError:
                    continue
                if z > secilen and p.is_dir() and (en is None or z > en[0]):
                    en = (z, p.name)
    except OSError:
        return None
    return en[1] if en else None


def _kaynak_alanlari(zaman_dizini: Path, atlanan: list):
    """Zaman klasöründeki vol alan dosyaları -> [(ad, yol, sınıf)]; diğerleri nedenleriyle `atlanan`a."""
    adaylar = {}
    for p in sorted(zaman_dizini.iterdir()):
        if not p.is_file() or p.name.endswith(".aktarim_tmp"):
            continue                          # uniform/, lagrangian/ gibi klasörler alan değildir
        ad = p.name[:-3] if p.name.endswith(".gz") else p.name
        if ad in adaylar and p.name.endswith(".gz"):
            continue
        adaylar[ad] = p
    out = []
    for ad, p in adaylar.items():
        try:
            bas = _bas_oku(p)
            h, _pos, _a = _baslik(bas, ad)
        except (_AlanHatasi, OSError, EOFError) as e:
            atlanan.append({"ad": ad, "neden": f"okunamadı: {e}"})
            continue
        sinif = h.get("class", "")
        if sinif not in _SINIFLAR:
            atlanan.append({"ad": ad, "neden": f"hacim alanı değil ({sinif or 'sınıf yok'})"})
        elif ad.endswith("Mean"):
            atlanan.append({"ad": ad, "neden": "zaman ortalaması alanı (Mean / Prime2Mean)"})
        else:
            out.append((ad, p, sinif))
    return out


def aktar(src_case, src_time, dst_case, *, dst_time="0", log=None, cancel=None, k=8,
          geometri_takip="auto", etki=ETKI, tasima=None, duvar_ayir=True, bulut=True) -> dict:
    """Eski vakadaki (`src_case`, `src_time`) hacim alanlarını yeni vakanın (`dst_case`) ağına aktarır.

    Hedefte `dst_time` klasöründe aynı adlı dosyası (şablon: doğru sınır koşullarını taşır) olan her
    volScalar / volVector / volSymmTensor / volTensor alanı yazılır; rapor `dst_case/alan_aktarim.json`
    dosyasına da yazılır ve döndürülür.  `log`: çağrılabilir(str); `cancel`: threading.Event (alanlar arasında
    denetlenir, kuruluysa AktarimHatasi("iptal")).  `k`: enterpolasyonda kullanılan en yakın eski hücre sayısı.
    `geometri_takip`: "auto" / True = sınır yüzlerinden taşınan geometri (delik, çıkıntı ...) ya da kayan duvar
    saptanırsa kopyalanmayan hücrelerin kaynak noktası geometriyle birlikte taşınır (hiçbir şey saptanmazsa sonuç
    kapalı ile aynıdır); False / "off" = her hücre kendi konumunda örneklenir.  `etki`: ötelemenin etki yarıçapı
    katsayısı (küme yarı boyu + etki x max(küme boyu, |öteleme|)).  `tasima`: otomatik saptama yerine verilen
    ötelemeler, [{"eski_merkez": (x, y, z), "yeni_merkez": (x, y, z), "yaricap": r}, ...] (CAD değişikliğini bilen
    araç için); verilirse küme saptama atlanır.  Vektör alanları ötelenir, döndürülmez.
    `duvar_ayir`: True = örnekleme noktasıyla arasına eski ağın duvar yüzü giren komşular enterpolasyona katılmaz
    (ince duvarın öte yanından değer alınmaz; rapor `n_duvar_ayrilan`); False = yalnız uzaklığa bakılır.
    `bulut`: True = kaynak zamandaki sprey bulutları (`lagrangian/<bulut>`, damlacık paketleri) de yeni vakaya
    aktarılır (`bulut_aktarim.py`; rapor `bulutlar`); bir bulut aktarılamazsa yalnız o bulut atlanır.
    Kullanılamaz girdi (ağ yok, alan yok, okunamayan biçim) -> AktarimHatasi.
    """
    t0 = time.time()
    kullanici_log = log
    if isinstance(geometri_takip, str):
        gt = geometri_takip.strip().lower()
        if gt not in ("auto", "otomatik", "on", "acik", "açık", "off", "kapali", "kapalı"):
            raise AktarimHatasi(f"geometri_takip geçersiz: {geometri_takip!r} ('auto' ya da 'off').")
        takip_iste = gt not in ("off", "kapali", "kapalı")
    else:
        takip_iste = bool(geometri_takip)
    try:
        etki = float(etki)
    except (TypeError, ValueError):
        raise AktarimHatasi(f"etki geçersiz: {etki!r} (pozitif sayı).") from None
    if not np.isfinite(etki) or etki <= 0:
        raise AktarimHatasi(f"etki geçersiz: {etki!r} (pozitif sayı).")

    def log(mesaj: str) -> None:  # noqa: F811 - kullanıcının log'u yoksa sessiz
        if mesaj.startswith("UYARI"):
            uyarilar.append(mesaj)
        if kullanici_log is not None:
            try:
                kullanici_log(mesaj)
            except Exception:
                pass

    uyarilar: list[str] = []
    atlanan: list[dict] = []
    src = Path(src_case)
    dst = Path(dst_case)
    _iptal_mi(cancel)
    zaman_dizini, src_time = _zaman_klasoru(src, src_time)
    hedef_dizini = dst / str(dst_time)
    if not hedef_dizini.is_dir():
        raise AktarimHatasi(f"Hedef zaman klasörü yok: {hedef_dizini} (önce vaka dosyaları yazılmalı).")
    yeni_zaman = _islemci_zamani(src, src_time)
    if yeni_zaman is not None:
        log(f"UYARI: kaynak vakanın processor* klasörlerinde daha yeni bir zaman ({yeni_zaman}) var; t={src_time} "
            f"aktarılıyor. Paralel sonuç birleştirilmeden (reconstructPar) aktarılamaz.")
    kaynaklar = _kaynak_alanlari(zaman_dizini, atlanan)
    if not kaynaklar:
        ek = " (ayrıştırılmış vaka ise önce birleştirilmeli: processor* klasörleri okunmaz)" \
            if any(src.glob("processor*")) else ""
        raise AktarimHatasi(f"Kaynakta aktarılacak hacim alanı yok: {zaman_dizini}{ek}")

    log(f"Alan aktarımı: eski ağ okunuyor ({src})")
    eski = ag_oku(src)
    _iptal_mi(cancel)
    from . import bulut_aktarim
    bulut_var = bool(bulut) and bulut_aktarim.bulut_var_mi(zaman_dizini)
    log(f"Alan aktarımı: yeni ağ okunuyor ({dst})")
    yeni = ag_oku(dst, yuzler=bulut_var)
    _iptal_mi(cancel)
    takip = None
    if takip_iste:
        try:
            takip = _takip_kur(eski, yeni, etki, tasima, log, cancel)
        except AktarimHatasi:
            raise
        except Exception as e:  # takip bir iyileştirmedir: hata aktarımı durdurmaz, eski davranışa dönülür
            log(f"UYARI: geometri takibi kurulamadı ({type(e).__name__}: {e}); hücreler kendi konumunda örneklenecek.")
        if takip is not None:
            for ts in takip.tasimalar:
                b = ts.bilgi
                log("Alan aktarımı: geometri takibi: taşınan bölge ({}) öteleme = ({:.6g} {:.6g} {:.6g}), {} yüz, "
                    "etki yarıçapı {:.6g}".format(b["kaynak"], *b["oteleme"], b["n_yuz"], b["etki_yaricapi"]))
    log(f"Alan aktarımı: hücre eşleme ({eski.n_hucre} eski, {yeni.n_hucre} yeni hücre)")
    es = _esle(eski, yeni, dst, k, log, cancel, takip, _duvar_ayirici(eski) if duvar_ayir else None)
    takip_kullanildi = takip is not None and (takip.n_tasinan > 0 or takip.n_duvar > 0)
    if takip is not None:
        log(f"Alan aktarımı: geometri takibi: {takip.n_tasinan} hücrenin kaynağı ötelendi, {takip.n_duvar} hücrede "
            f"duvar uzaklığı korundu" + (f", {takip.n_geri} hücre eski alanın dışına düşüp kendi konumunda "
                                         f"örneklendi" if takip.n_geri else ""))
    log(f"Alan aktarımı: eşleme = {es.yontem}; {len(es.kopya_yeni)} hücre doğrudan kopya, "
        f"{len(es.enterp_yeni)} hücre enterpolasyon, {len(es.dis_yeni)} hücre eski alanın dışında (en yakın değer)")

    # Z, Zvar'dan önce işlenir (Zvar <= Z(1-Z) kırpması için aktarılmış Z saklanır).
    kaynaklar.sort(key=lambda a: (a[0] not in _Z_ADLARI, a[0]))
    zvar_var = any(a[0] in _ZVAR_ADLARI for a in kaynaklar)
    z_yeni = None
    alanlar = []
    for ad, yol, sinif in kaynaklar:
        _iptal_mi(cancel)
        sablon_yolu = _dosya_bul(hedef_dizini / ad)
        if sablon_yolu is None:
            atlanan.append({"ad": ad, "neden": "hedefte şablon yok"})
            continue
        try:
            f = _ic_alan(_Tarayici(_oku(yol), ad), eski.n_hucre)
            if len(f) != eski.n_hucre:
                raise _AlanHatasi(f"uzunluk {len(f)}, eski ağ {eski.n_hucre} hücre")
            g = es.uygula(f)
            kirpilan = 0
            if f.shape[1] == 1:
                alt, ust = float(f.min()), float(f.max())
                if np.isfinite(alt) and np.isfinite(ust):
                    # Ağırlıklar dışbükey olduğundan taşma yalnız yuvarlama düzeyindedir; sessizce kırpılır,
                    # yuvarlamayı aşan (beklenmeyen) taşma sayılır.
                    pay = 1e-12 * max(abs(alt), abs(ust))
                    kirpilan += int(np.count_nonzero((g < alt - pay) | (g > ust + pay)))
                    np.clip(g, alt, ust, out=g)
                if ad in _ZVAR_ADLARI and z_yeni is not None:
                    sinir = np.maximum(z_yeni * (1.0 - z_yeni), 0.0)
                    kirpilan += int(np.count_nonzero((g < 0.0) | (g > sinir + 1e-12)))
                    np.clip(g, 0.0, sinir, out=g)
            veri, yamalar = _sablona_yaz(_oku(sablon_yolu), ad, sinif, g, yeni)
            _atomik_yaz(sablon_yolu, veri)
            del veri
            if ad in _Z_ADLARI and zvar_var and f.shape[1] == 1:
                z_yeni = g
            e_ort, e_min, e_max = _istatistik(f, eski.hacim)
            y_ort, y_min, y_max = _istatistik(g, yeni.hacim)
            alanlar.append({"ad": ad, "sinif": sinif, "eski_ort": e_ort, "yeni_ort": y_ort, "eski_min": e_min,
                            "eski_max": e_max, "yeni_min": y_min, "yeni_max": y_max, "kirpilan": kirpilan,
                            "sinir_guncellenen": yamalar})
            log(f"  {ad}: aktarıldı ({sinif}" + (f", {kirpilan} hücre kırpıldı" if kirpilan else "") + ")")
        except AktarimHatasi:
            raise
        except _AlanHatasi as e:
            atlanan.append({"ad": ad, "neden": str(e)})
            log(f"UYARI: {ad} atlandı: {e}")
        except Exception as e:  # tek alan hatası aktarımı durdurmaz; hedef dosya özgün haliyle kalır
            atlanan.append({"ad": ad, "neden": f"{type(e).__name__}: {e}"})
            log(f"UYARI: {ad} atlandı: {type(e).__name__}: {e}")

    bulut_rapor = []
    if bulut_var:
        log("Alan aktarımı: sprey bulutları (damlacık paketleri) aktarılıyor")
        bulut_rapor, b_atlanan = bulut_aktarim.aktar_bulutlar(zaman_dizini, dst, str(dst_time), yeni, takip, log,
                                                              cancel)
        atlanan += b_atlanan

    aktarilan = {a["ad"] for a in alanlar}
    hedefte_kalan = sorted(
        (p.name[:-3] if p.name.endswith(".gz") else p.name) for p in hedef_dizini.iterdir()
        if p.is_file() and not p.name.endswith(".aktarim_tmp")
        and (p.name[:-3] if p.name.endswith(".gz") else p.name) not in aktarilan)
    if not alanlar:
        log("UYARI: hiçbir alan aktarılmadı (ayrıntı: atlanan listesi).")
    rapor = {
        "kaynak": str(src), "kaynak_zaman": str(src_time), "hedef": str(dst), "hedef_zaman": str(dst_time),
        "n_hucre_eski": int(eski.n_hucre), "n_hucre_yeni": int(yeni.n_hucre),
        "n_kopya": int(len(es.kopya_yeni)), "n_enterpolasyon": int(len(es.enterp_yeni)),
        "n_disarida": int(len(es.dis_yeni)), "eslesme": es.yontem, "k": int(max(1, min(int(k), eski.n_hucre))),
        "n_duvar_ayrilan": int(es.n_duvar_ayrilan),
        "geometri_takip": bool(takip_kullanildi),
        "tasinan": [ts.bilgi for ts in takip.tasimalar] if takip is not None else [],
        "n_tasinan_hucre": int(takip.n_tasinan) if takip is not None else 0,
        "n_duvar_duzeltme": int(takip.n_duvar) if takip is not None else 0,
        "n_takip_geri_donen": int(takip.n_geri) if takip is not None else 0,
        "alanlar": alanlar, "bulutlar": bulut_rapor, "atlanan": atlanan, "aktarilmayan_hedef": hedefte_kalan, "uyarilar": uyarilar,
        "sure_s": round(time.time() - t0, 3),
    }
    try:
        _atomik_yaz(dst / RAPOR_DOSYASI, json.dumps(rapor, ensure_ascii=False, indent=1).encode("utf-8"))
    except OSError as e:
        log(f"UYARI: {RAPOR_DOSYASI} yazılamadı: {e}")
    log(f"Alan aktarımı bitti: {len(alanlar)} alan aktarıldı, {len(atlanan)} atlandı, {rapor['sure_s']} s")
    return rapor
