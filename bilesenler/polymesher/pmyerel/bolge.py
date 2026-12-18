"""Tasarım bölgesi seçimi: değişen kutuyu çevreleyen, koordinat eksenine dik kesim düzlemleri (v1).

Bir eksen boyunca değişen kutu `pay` kadar genişletilir (pay = k x en büyük hücre boyu + toplam sınır tabakası kalınlığı +
ek_pay); kutunun iki yanında yeterince kalın (>= en_az_kalinlik) sabit bölge kalıyorsa oraya düzlem konur: 3 bölge (dilim)
ya da değişiklik bir uçtaysa 2 bölge. Birden çok eksen uygunsa tasarım bölgesinin payı en küçük olan seçilir.

Ret (çağıran tam ağa döner): değişen kutu yok; hiçbir eksende sabit bölge kalmıyor; tasarım bölgesi alanın `en_cok_oran`
payından büyük; periyodiklik seçilebilir ekseni bırakmıyor.
"""
from __future__ import annotations

from dataclasses import dataclass, field, asdict

import numpy as np

from .cfg import Cfg

EKSEN_ADI = "xyz"


class BolgeReddi(RuntimeError):
    """Yerel yeniden ağ için bölge seçilemedi (neden iletide)."""


@dataclass
class BolgePlani:
    eksen: int                 # 0 | 1 | 2
    konumlar: list             # kesim düzlemlerinin eksen koordinatları (artan)
    tasarim: int               # tasarım bölgesinin sırası (0 .. len(konumlar))
    pay: float = 0.0
    oran: float = 0.0          # tasarım bölgesinin eksen boyunca payı
    sabitlenmis: bool = False  # kullanıcı verdi
    aciklama: str = ""

    @property
    def n_bolge(self) -> int:
        return len(self.konumlar) + 1

    def duzlemler(self) -> list:
        """[px, py, pz, nx, ny, nz] listesi (--split ve bolgeler.json 'cut' için)."""
        out = []
        for x in self.konumlar:
            p, n = [0.0, 0.0, 0.0], [0.0, 0.0, 0.0]
            p[self.eksen], n[self.eksen] = float(x), 1.0
            out.append(p + n)
        return out

    def aralik(self, i: int, alan) -> tuple:
        """i. bölgenin eksen boyunca aralığı; alan = (alt, üst)."""
        s = [alan[0]] + list(self.konumlar) + [alan[1]]
        return s[i], s[i + 1]

    def sozluk(self) -> dict:
        d = asdict(self)
        d["eksen_adi"] = EKSEN_ADI[self.eksen]
        return d

    @staticmethod
    def sozlukten(d: dict) -> "BolgePlani":
        return BolgePlani(int(d["eksen"]), [float(x) for x in d["konumlar"]], int(d["tasarim"]), float(d.get("pay", 0.0)),
                          float(d.get("oran", 0.0)), bool(d.get("sabitlenmis", False)), d.get("aciklama", ""))


def eksen_no(e) -> int:
    if isinstance(e, str):
        if e.lower() not in ("x", "y", "z"):
            raise ValueError(f"eksen x | y | z olmalı: {e}")
        return EKSEN_ADI.index(e.lower())
    return int(e)


def izinli_eksenler(cfg: Cfg, istenen=None) -> tuple:
    """Periyodiklikle bağdaşan kesim eksenleri. Dönel periyodiklik: yalnız dönme ekseni (koordinat eksenine paralelse; düzlem
    dönüşüm altında kendine gider). Ötelemeli: öteleme vektörüne dik eksenler (çiftin iki yarısı aynı bölgede kalır)."""
    ek = [0, 1, 2] if istenen is None else [eksen_no(e) for e in istenen]
    neden = []
    for p in cfg.periyodikler:
        if p.tur == "rotational" and len(p.sayilar) >= 6:
            a = np.array(p.sayilar[3:6], float)
            a = a / max(np.linalg.norm(a), 1e-300)
            uy = [i for i in range(3) if abs(abs(a[i]) - 1.0) < 1e-9]
            ek = [e for e in ek if e in uy]
            neden.append(f"dönel periyodik {p.a}/{p.b}: yalnız dönme eksenine dik düzlem")
        elif p.tur == "translational" and len(p.sayilar) >= 3:
            v = np.array(p.sayilar[:3], float)
            v = v / max(np.linalg.norm(v), 1e-300)
            ek = [e for e in ek if abs(v[e]) < 1e-9]
            neden.append(f"ötelemeli periyodik {p.a}/{p.b}: öteleme yönüne dik eksenler")
    return ek, neden


def pay_hesapla(cfg: Cfg, kutu, k: float, ek_pay: float = 0.0) -> dict:
    b = cfg.boyutlar(kutu)
    h = max(b["max"], b["hucre"])
    bl = cfg.katman_kalinligi(b["max"])
    return {"pay": k * h + bl + ek_pay, "hucre_boyu": h, "katman_kalinligi": bl, "k": k, "ek_pay": ek_pay}


def bolge_sec(degisen_kutu, alan_kutusu, cfg: Cfg, *, eksenler=None, k: float = 2.0, ek_pay: float = 0.0,
              en_cok_oran: float = 0.6, en_az_kalinlik_k: float = 2.0) -> BolgePlani:
    """degisen_kutu: fark['degisen_kutu']; alan_kutusu: modelin sınır kutusu (eski ∪ yeni). BolgeReddi atabilir."""
    if degisen_kutu is None:
        raise BolgeReddi("geometride değişen yüz yok")
    ek, per_neden = izinli_eksenler(cfg, eksenler)
    if not ek:
        raise BolgeReddi("periyodiklikle bağdaşan kesim ekseni yok (" + "; ".join(per_neden) + ")")
    ph = pay_hesapla(cfg, alan_kutusu, k, ek_pay)
    pay, h = ph["pay"], ph["hucre_boyu"]
    en_az = max(en_az_kalinlik_k * h, pay)
    aday, neden = [], []
    for e in ek:
        d0, d1 = alan_kutusu[e], alan_kutusu[e + 3]
        boy = d1 - d0
        if boy <= 0:
            continue
        lo, hi = degisen_kutu[e] - pay, degisen_kutu[e + 3] + pay
        konum = []
        if lo - d0 >= en_az:
            konum.append(lo)
        else:
            lo = d0
        if d1 - hi >= en_az:
            konum.append(hi)
        else:
            hi = d1
        if not konum:
            neden.append(f"{EKSEN_ADI[e]}: değişiklik (pay {pay:.4g} ile) eksen boyunca alanın tamamını kaplıyor")
            continue
        oran = (hi - lo) / boy
        if oran > en_cok_oran:
            neden.append(f"{EKSEN_ADI[e]}: tasarım bölgesi alanın %{100 * oran:.0f}'i (sınır %{100 * en_cok_oran:.0f})")
            continue
        tasarim = 1 if (len(konum) == 2 or lo > d0) else 0
        aday.append(BolgePlani(e, [float(x) for x in konum], tasarim, pay, oran, False,
                               f"{EKSEN_ADI[e]} eksenine dik {len(konum)} düzlem; pay {pay:.4g} = {k:g} x {h:.4g} + BL {ph['katman_kalinligi']:.4g}"
                               + (f" + {ek_pay:g}" if ek_pay else "")))
    if not aday:
        raise BolgeReddi("değişiklik yerelleştirilemedi: " + "; ".join(neden))
    aday.sort(key=lambda p: (p.oran, p.eksen))
    return aday[0]


def sabit_plan(eksen, konumlar, tasarim: int | None = None, degisen_kutu=None) -> BolgePlani:
    """Kullanıcının sabitlediği düzlemler. tasarim verilmezse: değişen kutuyu içeren bölge; o da yoksa ortadaki bölge."""
    e = eksen_no(eksen)
    kon = sorted(float(x) for x in konumlar)
    if not kon:
        raise BolgeReddi("sabit bölge için en az bir düzlem konumu gerekir")
    if any(b - a <= 0 for a, b in zip(kon, kon[1:])):
        raise BolgeReddi("sabit düzlem konumları birbirinden farklı olmalı")
    if tasarim is None:
        if degisen_kutu is not None:
            sin = [-np.inf] + kon + [np.inf]
            ic = [i for i in range(len(kon) + 1) if sin[i] <= degisen_kutu[e] and degisen_kutu[e + 3] <= sin[i + 1]]
            if not ic:
                raise BolgeReddi("değişiklik sabitlenmiş düzlemlerden birini kesiyor")
            tasarim = ic[0]
        else:
            tasarim = len(kon) // 2 if len(kon) > 1 else 1
    if not 0 <= tasarim <= len(kon):
        raise BolgeReddi(f"tasarım bölgesi sırası 0..{len(kon)} aralığında olmalı")
    return BolgePlani(e, kon, int(tasarim), 0.0, 0.0, True, f"kullanıcı düzlemleri ({EKSEN_ADI[e]} = {', '.join('%g' % x for x in kon)})")


def duzlem_mesafesi(plan: BolgePlani, degisen_kutu) -> float:
    """Değişen kutunun kesim düzlemlerine en küçük uzaklığı (düzlem kutuyu kesiyorsa negatif)."""
    e = plan.eksen
    lo, hi = degisen_kutu[e], degisen_kutu[e + 3]
    return min(max(lo - x, x - hi) for x in plan.konumlar)


def roller(n_bolge: int, tasarim: int, degisen=None, onceki: list | None = None) -> list:
    """Bölge başına [(arayüz adı, 'yaz' | 'oku')]. Arayüz i (ad arayuz_<i+1>) bölge i ile i+1 arasındadır.

    İlk kuruluş (degisen None ya da hepsi): tasarım bölgesi bütün arayüzlerini OKUR; diğer arayüzlerde tasarım bölgesinden
    uzak olan yazar. Yerel koşu: değişmeyen bölgelerin rolleri `onceki` ile aynı kalır (cfg'leri, dolayısıyla parmak izleri
    değişmesin); değişen bölge değişmeyen komşusunun arayüzünü — onu daha önce kendisi yazmış olsa bile — kayıttan OKUR."""
    hepsi = degisen is None or len(set(degisen)) >= n_bolge or onceki is None
    out = [[] for _ in range(n_bolge)]
    for i in range(n_bolge - 1):
        ad = f"arayuz_{i + 1}"
        ilk_yazan = i if i + 1 <= tasarim else i + 1
        if hepsi:
            yazan = ilk_yazan
        else:
            di, dj = i in degisen, (i + 1) in degisen
            if not di and not dj:
                out[i].append((ad, dict(onceki[i])[ad]))
                out[i + 1].append((ad, dict(onceki[i + 1])[ad]))
                continue
            if di and dj:
                yazan = ilk_yazan
            else:  # yalnız biri değişti: o okur; değişmeyen eski rolünü korur
                d, s = (i, i + 1) if di else (i + 1, i)
                out[d].append((ad, "oku"))
                out[s].append((ad, dict(onceki[s])[ad]))
                continue
        okuyan = i + 1 if yazan == i else i
        out[yazan].append((ad, "yaz"))
        out[okuyan].append((ad, "oku"))
    return out


def ag_sirasi(rol: list, aglanacak) -> list:
    """Ağlanacak bölgelerin sırası: bir bölge, okuduğu arayüzü bu koşuda yazan bölgeden sonra gelir."""
    aglanacak = sorted(set(aglanacak))
    yazan = {}
    for r in aglanacak:
        for ad, ne in rol[r]:
            if ne == "yaz":
                yazan[ad] = r
    sira, kalan = [], list(aglanacak)
    while kalan:
        ilerledi = False
        for r in list(kalan):
            if all(yazan.get(ad, r) == r or yazan[ad] in sira for ad, ne in rol[r] if ne == "oku"):
                sira.append(r)
                kalan.remove(r)
                ilerledi = True
        if not ilerledi:
            raise BolgeReddi("arayüz rolleri döngüsel (ağ sırası kurulamadı)")
    return sira
