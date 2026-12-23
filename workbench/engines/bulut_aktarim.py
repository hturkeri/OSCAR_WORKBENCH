"""Sprey bulutu aktarımı: eski sonucun `<zaman>/lagrangian/<bulut>` damlacıklarını yeni vakanın `0/` klasörüne taşır.

Alan aktarımının (`alan_aktarim.aktar`) parçasıdır: hacim alanları yeni ağa enterpole edilirken domaindeki damlacık
paketleri (parcel) de aynen kopyalanır; yeni analiz boş bir domainle değil, önceki tasarımın sprey durumuyla başlar.

Neden yalnız kopya yetmez
-------------------------
OpenFOAM v2106 bir paketi iki dosyayla konumlar: `coordinates` (eski ağın hücre / tetrahedronuna göre barisentrik
koordinat; yeni ağda anlamsız) ve `positions` (v1706 biçimi: kartezyen konum + hücre numarası).  Hücre numarası eski
ağa aittir.  Bu modül:

1. `positions` dosyasını okur (ASCII / ikili, .gz); `coordinates` yazılmaz.
2. Her paketi yeni ağda içinde bulunduğu hücreye yerleştirir (en yakın 8 hücre merkezi arasından, yüz düzlemlerine
   göre en içte kalan hücre).  Yeni domainin dışına düşen paketler (ör. katılaşan bölge) atılır, sayısı raporlanır.
   Geometri takibi (taşınan delik / duvar) kuruluysa paket, alanlarla aynı ötelemeyle taşınır.
3. `positions` dosyasını yeni hücre numaralarıyla yazar ve `uniform/lagrangian/<bulut>/cloudProperties` içine
   `geometry positions;` koyar: çözücü bulutu okurken konumu yeniden bulur (`particle::locate`).
4. Paket başına diğer tüm alanları (d, U, T, nParticle, Y..., origId ...) atılan paketler çıkarılarak, değerleri
   değiştirmeden (17 anlamlı basamak) yazar.

Enjeksiyon geçmişi (`uniform/lagrangian/<bulut>/<bulut>OutputProperties`: enjekte edilen kütle, paket sayacı, başlangıç
zamanı) kopyalanmaz: yeni analiz t=0'dan başlar, enjektör konumu ve debisi yeni Kurulum'dan gelir; eski sayaç
kopyalansaydı enjeksiyon "bitti" sayılabilirdi.

Bir bulut için tek bir dosya bile işlenemezse o bulut hiç yazılmaz (eksik alanlı bulut çözücüyü durdurur);
alan aktarımı etkilenmez.
"""
from __future__ import annotations

import re
from pathlib import Path

import numpy as np
from scipy.spatial import cKDTree

from .alan_aktarim import (_BOYUT, Ag, AktarimHatasi, _AlanHatasi, _ascii_liste, _atomik_yaz, _baslik, _dosya_bul, _dtipler,
                           _ikili_liste, _iptal_mi, _oku, _oteleme)

ADAY = 8                      # yerleştirmede denenen en yakın hücre sayısı
IC_TOLERANS = 0.05            # yüz düzlemi dışına taşma payı (hücre boyutunun oranı): eğrilik / dışbükey olmayan hücre
_HASSAS = "%.17g"             # paket değerleri bire bir (çift duyarlık) yazılır

# IOField sınıfı -> (bileşen sayısı, label mi)
_ALAN_SINIFLARI = {"scalarField": (1, False), "labelField": (1, True), "vectorField": (3, False),
                   "sphericalTensorField": (1, False), "symmTensorField": (6, False), "tensorField": (9, False),
                   "boolField": (1, True)}
_ATLANAN_DOSYALAR = {"coordinates"}         # eski ağa bağlı barisentrik konum: yeni ağda geçersiz


class BulutHatasi(Exception):
    """Bir bulut aktarılamadı (bulut atlanır)."""


def bulutlar(zaman_dizini: Path) -> list[Path]:
    """`<zaman>/lagrangian/*` bulut klasörleri."""
    kok = Path(zaman_dizini) / "lagrangian"
    if not kok.is_dir():
        return []
    return sorted(d for d in kok.iterdir() if d.is_dir())


def bulut_var_mi(zaman_dizini: Path) -> bool:
    kok = Path(zaman_dizini) / "lagrangian"
    return kok.is_dir() and any(d.is_dir() for d in kok.iterdir())


# ---------------------------------------------------------------------------------------------------------------
# Okuma
# ---------------------------------------------------------------------------------------------------------------

def _liste_oku(buf: bytes, h: dict, pos: int, genislik: int, label: bool, ad: str) -> np.ndarray:
    if h.get("format") == "binary":
        ldt, sdt = _dtipler(h, ad)
        return _ikili_liste(buf, pos, ldt if label else sdt, genislik, ad)[0]
    return _ascii_liste(buf, pos, np.int64 if label else np.float64, genislik, ad)


def konumlar_oku(yol: Path) -> tuple[np.ndarray, np.ndarray, dict]:
    """v1706 `positions` dosyası -> (konum (n,3), eski hücre (n,), başlık)."""
    buf = _oku(yol)
    h, pos, _ = _baslik(buf, "positions")
    if h.get("format") == "binary":
        ldt, sdt = _dtipler(h, "positions")
        m = _BOYUT.match(buf, pos)
        if not m:
            raise _AlanHatasi("positions: liste boyutu bulunamadı")
        n = int(m.group(1))
        if n == 0:
            return np.zeros((0, 3)), np.zeros(0, np.int64), h
        s = m.end()
        if m.group(2) != b"(":
            raise _AlanHatasi(f"positions: liste boyutundan ({n}) sonra '(' yok")
        # IOPosition her paketi ayrı yazar: "(" + konum + hücre (positionsCompat1706, dolgusuz) + ")" + satır sonu
        kayit = np.dtype([("ac", "S1"), ("p", sdt, (3,)), ("c", ldt), ("ka", "S1"), ("sl", "S1")])
        s0 = s
        while buf[s:s + 1] in (b"\n", b"\r", b" ", b"\t"):
            s += 1
        if s + n * kayit.itemsize <= len(buf):
            a = np.frombuffer(buf, dtype=kayit, count=n, offset=s)
            if np.all(a["ac"] == b"(") and np.all(a["ka"] == b")"):
                return a["p"].astype(np.float64), a["c"].astype(np.int64), h
        # bitişik biçim (tek ham blok)
        duz = np.dtype([("p", sdt, (3,)), ("c", ldt)])
        if buf[s0 + n * duz.itemsize:s0 + n * duz.itemsize + 1] != b")":
            raise _AlanHatasi(f"positions: ikili liste bozuk ({n} paket bildirilmiş)")
        a = np.frombuffer(buf, dtype=duz, count=n, offset=s0)
        return a["p"].astype(np.float64), a["c"].astype(np.int64), h
    # ASCII: her satır "(x y z) celli"
    m = _BOYUT.match(buf, pos)
    if not m:
        raise _AlanHatasi("positions: liste boyutu bulunamadı")
    n = int(m.group(1))
    if n == 0:
        return np.zeros((0, 3)), np.zeros(0, np.int64), h
    if m.group(2) != b"(":
        raise _AlanHatasi(f"positions: liste boyutundan ({n}) sonra '(' yok")
    e = buf.rfind(b")")
    sayi = np.fromstring(buf[m.end():e].translate(None, b"()"), dtype=np.float64, sep=" ")
    if sayi.size != 4 * n:
        raise _AlanHatasi(f"positions: {n} paket bildirilmiş, {sayi.size // 4} okundu")
    sayi = sayi.reshape(n, 4)
    return np.ascontiguousarray(sayi[:, :3]), sayi[:, 3].astype(np.int64), h


def _alan_oku(yol: Path, n: int, ad: str):
    """Paket alanı -> (başlık, dizi (n, bileşen), label mi)."""
    buf = _oku(yol)
    h, pos, _ = _baslik(buf, ad)
    sinif = h.get("class", "")
    if sinif not in _ALAN_SINIFLARI:
        raise _AlanHatasi(f"{ad}: tanınmayan paket alanı sınıfı {sinif or '(yok)'}")
    gen, label = _ALAN_SINIFLARI[sinif]
    a = _liste_oku(buf, h, pos, gen, label, ad)
    if a.size != n * gen:
        raise _AlanHatasi(f"{ad}: {a.size // max(gen, 1)} değer, {n} paket")
    return h, a.reshape(n, gen), label


# ---------------------------------------------------------------------------------------------------------------
# Yazma
# ---------------------------------------------------------------------------------------------------------------

def _baslik_metni(h: dict, sinif: str, konum: str, nesne: str) -> bytes:
    return ("FoamFile\n{\n    version     2.0;\n    format      ascii;\n"
            f"    class       {sinif};\n    location    \"{konum}\";\n    object      {nesne};\n}}\n\n").encode("ascii")


def _satirlar(a: np.ndarray, label: bool) -> bytes:
    n, nc = a.shape
    s = "%d" if label else _HASSAS
    satir = s + "\n" if nc == 1 else "(" + " ".join([s] * nc) + ")\n"
    if n == 0:
        return b""
    return ((satir * n) % tuple(a.ravel().tolist())).encode("ascii")


def _liste(a: np.ndarray, label: bool) -> bytes:
    if len(a) == 0:
        return b"0()\n"
    return b"".join((f"{len(a)}\n(\n".encode("ascii"), _satirlar(a, label), b")\n"))


def _konum_metni(p: np.ndarray, hucre: np.ndarray) -> bytes:
    if len(p) == 0:
        return b"0()\n"
    satir = "(" + " ".join([_HASSAS] * 3) + ") %d\n"
    veri = np.concatenate([p, hucre[:, None].astype(np.float64)], axis=1)
    ic = (satir * len(p)) % tuple(v for r in veri.tolist() for v in (r[0], r[1], r[2], int(r[3])))
    return b"".join((f"{len(p)}\n(\n".encode("ascii"), ic.encode("ascii"), b")\n"))


# ---------------------------------------------------------------------------------------------------------------
# Yerleştirme
# ---------------------------------------------------------------------------------------------------------------

def _hucre_yuzleri(ag: Ag):
    """Hücre -> yüz (CSR) ve dışa bakan birim normaller."""
    n_ic = len(ag.komsu)
    yuz = np.concatenate([np.arange(ag.n_yuz), np.arange(n_ic)])
    hucre = np.concatenate([ag.sahip, ag.komsu])
    isaret = np.concatenate([np.ones(ag.n_yuz), -np.ones(n_ic)])
    sira = np.argsort(hucre, kind="stable")
    yuz, isaret = yuz[sira], isaret[sira]
    ofset = np.concatenate([[0], np.cumsum(np.bincount(hucre, minlength=ag.n_hucre))])
    sf = ag.yuz_alan[yuz] * isaret[:, None]
    nrm = sf / np.maximum(np.linalg.norm(sf, axis=1), 1e-300)[:, None]
    return ofset, ag.yuz_merkez[yuz], nrm


def yerlestir(ag: Ag, p: np.ndarray, cancel=None, aday: int = ADAY) -> tuple[np.ndarray, np.ndarray]:
    """Her nokta için içinde bulunduğu hücre ve "dışarı taşma" ölçüsü (hücre boyutuna oranla; <= 0 içeride).

    Aday hücreler en yakın `aday` hücre merkezidir; her adayda nokta-yüz düzlemi işaretli uzaklıklarının en büyüğü
    alınır, en küçük olan aday seçilir."""
    n = len(p)
    if n == 0:
        return np.zeros(0, np.int64), np.zeros(0)
    if ag.yuz_merkez is None:
        raise ValueError("ag_oku(..., yuzler=True) gerekli")
    k = int(max(1, min(aday, ag.n_hucre)))
    _d, aday_h = cKDTree(ag.merkez).query(p, k=k, workers=-1)
    aday_h = aday_h.reshape(n, k)
    ofset, fc, nrm = _hucre_yuzleri(ag)
    en_iyi = np.full(n, np.inf)
    secilen = aday_h[:, 0].copy()
    for j in range(k):
        _iptal_mi(cancel)
        c = aday_h[:, j]
        bas, son = ofset[c], ofset[c + 1]
        boy = son - bas
        idx = np.repeat(bas - np.cumsum(np.concatenate([[0], boy[:-1]])), boy) + np.arange(boy.sum())
        pt = np.repeat(p, boy, axis=0)
        d = np.einsum("ij,ij->i", pt - fc[idx], nrm[idx])
        dis = np.maximum.reduceat(d, np.concatenate([[0], np.cumsum(boy)[:-1]])) / ag.boyut[c]
        iyi = dis < en_iyi
        en_iyi[iyi] = dis[iyi]
        secilen[iyi] = c[iyi]
    return secilen.astype(np.int64), en_iyi


def _yeni_konum(p: np.ndarray, takip) -> np.ndarray:
    """Geometri takibinin ötelemesi: yeni konum q, q - delta(q) = p (delta yeni uzayda tanımlı; sabit nokta yinelemesi,
    öteleme eğimi < 1 olduğundan yakınsar)."""
    if takip is None or not getattr(takip, "tasimalar", None) or len(p) == 0:
        return p
    q = p.copy()
    for _ in range(8):
        q = p + _oteleme(q, takip.tasimalar)
    return q


# ---------------------------------------------------------------------------------------------------------------
# Ana işlev
# ---------------------------------------------------------------------------------------------------------------

def _bulut_yaz(kaynak: Path, hedef_zaman: Path, ad: str, ag: Ag, takip, log, cancel) -> dict:
    hedef_bulut = hedef_zaman / "lagrangian" / ad
    konum_yolu = _dosya_bul(kaynak / "positions")
    if konum_yolu is None:
        raise _AlanHatasi("positions dosyası yok (çözücü writeLagrangianPositions kapalı yazmış); "
                          "coordinates eski ağa bağlı olduğundan kullanılamaz")
    p, _eski_hucre, h_poz = konumlar_oku(konum_yolu)
    n = len(p)
    # paket alanları önce okunur: biri okunamazsa bulut hiç yazılmaz
    alanlar = []
    for f in sorted(kaynak.iterdir()):
        if not f.is_file() or f.name.endswith(".aktarim_tmp"):
            continue
        dad = f.name[:-3] if f.name.endswith(".gz") else f.name
        if dad in ("positions",) or dad in _ATLANAN_DOSYALAR:
            continue
        if f.name.endswith(".gz") and (kaynak / dad).is_file():
            continue
        h, a, label = _alan_oku(f, n, dad)
        alanlar.append((dad, h.get("class", ""), a, label))
    _iptal_mi(cancel)
    q = _yeni_konum(p, takip)
    n_otelenen = int(np.count_nonzero(np.any(q != p, axis=1))) if n else 0
    hucre, dis = yerlestir(ag, q, cancel)
    tut = dis <= IC_TOLERANS
    n_tut = int(tut.sum())
    konum = f"{hedef_zaman.name}/lagrangian/{ad}"
    sinif_poz = h_poz.get("class", "Cloud<basicSprayParcel>")
    yazilacak = [("positions", _baslik_metni(h_poz, sinif_poz, konum, "positions") + _konum_metni(q[tut], hucre[tut]))]
    for dad, sinif, a, label in alanlar:
        yazilacak.append((dad, _baslik_metni({}, sinif, konum, dad) + _liste(a[tut], label)))
    hedef_bulut.mkdir(parents=True, exist_ok=True)
    for eski in hedef_bulut.iterdir():          # Kurulum'dan kalmış bulut dosyası karışmasın
        if eski.is_file():
            eski.unlink()
    try:
        for dad, veri in yazilacak:
            _atomik_yaz(hedef_bulut / dad, veri)
    except BaseException:
        for f in hedef_bulut.iterdir():         # yarım bulut çözücüyü durdurur: hiç yazılmamış sayılır
            if f.is_file():
                f.unlink()
        raise
    # bulut özellikleri: konumlar v1706 biçiminde (kartezyen + hücre) okunur, paket sayacı korunur
    sayac = n
    eski_ozellik = _dosya_bul(kaynak.parent.parent / "uniform" / "lagrangian" / ad / "cloudProperties")
    if eski_ozellik is not None:
        sayilar = [int(x) for x in re.findall(rb"particleCount\s+(\d+)\s*;", _oku(eski_ozellik))]
        if sayilar:
            sayac = max(sayac, max(sayilar))
    uni = hedef_zaman / "uniform" / "lagrangian" / ad
    uni.mkdir(parents=True, exist_ok=True)
    _atomik_yaz(uni / "cloudProperties",
                _baslik_metni({}, "dictionary", f"{hedef_zaman.name}/uniform/lagrangian/{ad}", "cloudProperties")
                + f"geometry        positions;\n\nprocessor0\n{{\n    particleCount   {sayac};\n}}\n".encode("ascii"))
    for gecmis in uni.glob(f"{ad}OutputProperties*"):     # enjeksiyon sayacı yeni analizde sıfırdan başlar
        gecmis.unlink()
    rapor = {"ad": ad, "n_eski": n, "n_yeni": n_tut, "n_disarida": n - n_tut, "n_otelenen": n_otelenen,
             "alanlar": [a[0] for a in alanlar]}
    log(f"  sprey bulutu {ad}: {n_tut} / {n} paket aktarıldı" + (f", {n - n_tut} paket yeni domainin dışında kaldı"
                                                                 if n - n_tut else "")
        + (f", {n_otelenen} paket geometriyle taşındı" if n_otelenen else "") + f" ({len(alanlar)} paket alanı)")
    return rapor


def aktar_bulutlar(zaman_dizini: Path, dst_case: Path, dst_time: str, ag: Ag, takip=None, log=None,
                   cancel=None) -> tuple[list, list]:
    """Kaynak zaman klasöründeki tüm bulutları hedef vakanın `dst_time` klasörüne aktarır.

    Dönüş: (aktarılan bulut raporları, atlanan [{"ad", "neden"}]).  İptal dışında hata yükseltmez."""
    log = log or (lambda _m: None)
    hedef_zaman = Path(dst_case) / str(dst_time)
    raporlar, atlanan = [], []
    for kaynak in bulutlar(zaman_dizini):
        _iptal_mi(cancel)
        ad = kaynak.name
        try:
            raporlar.append(_bulut_yaz(kaynak, hedef_zaman, ad, ag, takip, log, cancel))
        except _AlanHatasi as e:
            atlanan.append({"ad": f"lagrangian/{ad}", "neden": str(e)})
            log(f"UYARI: sprey bulutu {ad} aktarılmadı: {e}")
        except AktarimHatasi:
            raise                               # iptal
        except Exception as e:  # noqa: BLE001 - bulut aktarımı alanları bozmaz
            atlanan.append({"ad": f"lagrangian/{ad}", "neden": f"{type(e).__name__}: {e}"})
            log(f"UYARI: sprey bulutu {ad} aktarılmadı: {type(e).__name__}: {e}")
    return raporlar, atlanan
