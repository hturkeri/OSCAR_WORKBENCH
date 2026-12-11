"""Sayıların kaynağı (provenance): her değer bir deftere kaynağıyla yazılır; rapordaki sayılar denetlenir.

Kural: ajanın (LLM) yazdığı hiçbir sayı kendiliğinden doğru kabul edilmez. Bir sayı ancak şu kaynaklardan
birinden gelebilir:

    ister:<anahtar>          kullanıcının isterler dosyası (isterler.json)
    kullanici:<not>          kullanıcının sohbette açıkça verdiği değer (ajan bunu isterler dosyasına yazdırır)
    kural:<kural_id>         veri/kurallar.json (kaynağı belirtilmiş tasarım / imalat kuralı)
    literatur:<ön ayar>      bilesenler/swirler/swirler/presets.py (literatürden yeniden kurgulanmış başlangıç)
    hesap:<modül.fonksiyon>  bu paketteki ya da Swirler Designer'daki hesap
    cozucu:<ad>              sayısal çözücü (scipy) sonucu
    cfd:<vaka>/<dosya>       OpenFOAM/OSCAR çıktısı
    ag:<günlük>              polyMesher günlüğü
    kalibrasyon:<vaka>       CFD'den kalibre edilen katsayı
    optimizasyon:<çalışma>   optimizasyon geçmişi

`denetle` bir metindeki (ajanın raporu) sayıları defterlerle karşılaştırır; defterde olmayan sayı
"kaynaksız" olarak listelenir ve komut hata koduyla çıkar.
"""
from __future__ import annotations

import json
import math
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Iterable

KAYNAK_TURLERI = ("ister", "kullanici", "kural", "literatur", "hesap", "cozucu", "cfd", "ag", "kalibrasyon",
                  "optimizasyon", "varsayilan")


class KaynakHatasi(ValueError):
    pass


@dataclass
class Deger:
    ad: str
    deger: object
    birim: str = ""
    kaynak: str = ""
    aciklama: str = ""
    girdiler: list = field(default_factory=list)

    def sayi(self) -> float | None:
        if isinstance(self.deger, bool) or not isinstance(self.deger, (int, float)):
            return None
        return float(self.deger)


def kaynak_gecerli(kaynak: str) -> bool:
    tur = kaynak.split(":", 1)[0]
    return tur in KAYNAK_TURLERI and ":" in kaynak and len(kaynak.split(":", 1)[1]) > 0


def _json_uygun(x):
    if isinstance(x, float) and not math.isfinite(x):
        return None
    if isinstance(x, dict):
        return {k: _json_uygun(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [_json_uygun(v) for v in x]
    if hasattr(x, "item"):  # numpy skaler
        return _json_uygun(x.item())
    return x


class Defter:
    """Ad → Deger. JSON olarak saklanır (`defter.json`)."""

    BICIM = "rrs-defter/1"

    def __init__(self, baslik: str = ""):
        self.baslik = baslik
        self.kayitlar: dict[str, Deger] = {}

    # -------------------------------------------------------------- ekleme
    def ekle(self, ad: str, deger, birim: str = "", kaynak: str = "", aciklama: str = "",
             girdiler: Iterable[str] = ()) -> Deger:
        if not kaynak_gecerli(kaynak):
            raise KaynakHatasi(f"{ad}: geçersiz kaynak '{kaynak}' (izinli türler: {', '.join(KAYNAK_TURLERI)})")
        if hasattr(deger, "item"):
            deger = deger.item()
        d = Deger(ad, deger, birim, kaynak, aciklama, list(girdiler))
        self.kayitlar[ad] = d
        return d

    def birlestir(self, diger: "Defter", onek: str = "") -> None:
        for ad, d in diger.kayitlar.items():
            self.kayitlar[onek + ad] = Deger(onek + ad, d.deger, d.birim, d.kaynak, d.aciklama, d.girdiler)

    def __contains__(self, ad: str) -> bool:
        return ad in self.kayitlar

    def __getitem__(self, ad: str) -> Deger:
        return self.kayitlar[ad]

    def deger(self, ad: str, varsayilan=None):
        d = self.kayitlar.get(ad)
        return varsayilan if d is None else d.deger

    def degerler(self) -> dict:
        return {k: d.deger for k, d in self.kayitlar.items()}

    # -------------------------------------------------------------- dosya
    def sozluk(self) -> dict:
        return {"bicim": self.BICIM, "baslik": self.baslik,
                "kayitlar": [_json_uygun(asdict(d)) for d in self.kayitlar.values()]}

    def kaydet(self, yol) -> Path:
        yol = Path(yol)
        yol.parent.mkdir(parents=True, exist_ok=True)
        tmp = yol.with_suffix(yol.suffix + ".tmp")
        tmp.write_text(json.dumps(self.sozluk(), indent=1, ensure_ascii=False), encoding="utf-8")
        tmp.replace(yol)
        return yol

    @classmethod
    def yukle(cls, yol) -> "Defter":
        veri = json.loads(Path(yol).read_text(encoding="utf-8"))
        if veri.get("bicim") != cls.BICIM:
            raise KaynakHatasi(f"{yol}: defter biçimi değil")
        d = cls(veri.get("baslik", ""))
        for k in veri.get("kayitlar", []):
            d.kayitlar[k["ad"]] = Deger(k["ad"], k.get("deger"), k.get("birim", ""), k.get("kaynak", ""),
                                        k.get("aciklama", ""), k.get("girdiler", []))
        return d


# ------------------------------------------------------------------------------------------ sayı denetimi
_SAYI = re.compile(r"(?<![\w.])[-+−]?\d+(?:[.,]\d+)?(?:[eE][-+]?\d+)?(?![\w])")
_KOD = re.compile(r"`[^`]*`")


def _ayristir(s: str) -> tuple[float, int]:
    s = s.replace("−", "-").replace(",", ".")
    ondalik = len(s.split(".")[1].split("e")[0].split("E")[0]) if "." in s else 0
    return float(s), ondalik


def _eslesir(x: float, ondalik: int, adaylar: list[float], rtol: float) -> bool:
    yarim = 0.5 * 10 ** (-ondalik) if ondalik > 0 else 0.5
    for v in adaylar:
        for vv in (v, abs(v), 100.0 * v):   # oran ↔ yüzde gösterimi
            if abs(x - vv) <= yarim + 1e-12 or (vv != 0 and abs(x - vv) <= rtol * abs(vv)):
                return True
    return False


def denetle(metin: str, defterler: list[Defter], rtol: float = 2e-3, kucuk_tamsayi: int = 10) -> list[dict]:
    """Metindeki kaynaksız sayıları döndürür: [{"satir", "sayi", "baglam"}].

    Atlananlar: ters tırnak içindeki kod / dosya adları, harf ya da alt çizgiye bitişik sayılar (F2, v33, c_3),
    |n| ≤ `kucuk_tamsayi` tamsayılar (sıra numaraları, sayımlar), 1900–2100 arası tamsayılar (yıllar).
    """
    adaylar: list[float] = []
    for d in defterler:
        for k in d.kayitlar.values():
            v = k.sayi()
            if v is not None and math.isfinite(v):
                adaylar.append(v)
            elif isinstance(k.deger, (list, tuple)):
                adaylar += [float(e) for e in k.deger if isinstance(e, (int, float)) and not isinstance(e, bool)]
            elif isinstance(k.deger, str):
                # Metin değerlerin içindeki sayılar ("Inconel 625", "CH4:1") da kaynaklıdır.
                for m in _SAYI.finditer(k.deger):
                    try:
                        adaylar.append(_ayristir(m.group(0))[0])
                    except ValueError:
                        pass
    sonuc = []
    for i, satir in enumerate(metin.splitlines(), start=1):
        temiz = _KOD.sub(" ", satir)
        for m in _SAYI.finditer(temiz):
            try:
                x, ond = _ayristir(m.group(0))
            except ValueError:
                continue
            if ond == 0 and abs(x) <= kucuk_tamsayi:
                continue
            if ond == 0 and 1900 <= x <= 2100:
                continue
            if not _eslesir(x, ond, adaylar, rtol):
                sonuc.append({"satir": i, "sayi": m.group(0), "baglam": satir.strip()[:160]})
    return sonuc


def bicimle(v, ondalik: int | None = None) -> str:
    """Rapor için sayı biçimi (denetimde yeniden bulunabilecek kadar anlamlı basamak)."""
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return str(v)
    if isinstance(v, int):
        return str(v)
    if not math.isfinite(v):
        return "—"
    if ondalik is None:
        a = abs(v)
        ondalik = 0 if a >= 1000 else 1 if a >= 100 else 2 if a >= 10 else 3 if a >= 0.1 else 5
    return f"{v:.{ondalik}f}"
