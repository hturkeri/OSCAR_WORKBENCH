"""polyMesher .cfg dosyasının yerel yeniden ağ için gereken kadarını okur ve bölge cfg'lerini yazar.

Satırlar `anahtar değer...` biçimindedir; `#` sonrası yorumdur. Burada yalnız yüz numarası / yama adı / dosya yolu taşıyan
anahtarlar yorumlanır, gerisi olduğu gibi bölge cfg'lerine aktarılır.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path


class CfgHatasi(ValueError):
    pass


@dataclass
class YamaTanimi:
    ad: str
    tip: str | None          # None: cfg'de 'type' verilmemiş
    yuzler: list
    diger: bool = False      # 'label' / 'near' seçimi içeriyor (bölgelere taşınamaz)


@dataclass
class Periyodik:
    a: str
    b: str
    tur: str                 # rotational | translational
    sayilar: list
    ham: str


@dataclass
class Cfg:
    yol: Path | None
    satirlar: list = field(default_factory=list)   # [(anahtar, [sözcükler], ham satır)]

    # ---- sorgular
    def hepsi(self, anahtar: str) -> list:
        return [s for s in self.satirlar if s[0] == anahtar]

    def son(self, anahtar: str):
        h = self.hepsi(anahtar)
        return h[-1][1] if h else None

    def sayi(self, anahtar: str, varsayilan=None):
        t = self.son(anahtar)
        try:
            return float(t[0]) if t else varsayilan
        except (ValueError, IndexError):
            return varsayilan

    @property
    def geometri(self) -> str | None:
        t = self.son("geometry")
        return t[0] if t else None

    @property
    def cikis_openfoam(self) -> str | None:
        for _, t, _ in reversed(self.hepsi("output")):
            if len(t) >= 2 and t[0] == "openfoam":
                return t[1]
        return None

    @property
    def cikis_fluent(self) -> str | None:
        for _, t, _ in reversed(self.hepsi("output")):
            if len(t) >= 2 and t[0] == "fluent":
                return t[1]
        return None

    @property
    def mesher(self) -> str:
        t = self.son("mesher")
        return t[0] if t else "gmsh"

    @property
    def varsayilan_yama(self) -> str:
        t = self.son("defaultPatch")
        return t[0] if t else "walls"

    @property
    def yamalar(self) -> list:
        out = []
        for _, t, _ in self.hepsi("patch"):
            if not t:
                raise CfgHatasi("patch: ad bekleniyor")
            y = YamaTanimi(t[0], None, [])
            kip, i = None, 1
            while i < len(t):
                w = t[i]
                if w == "type" and i + 1 < len(t):
                    y.tip = t[i + 1]
                    i += 2
                    continue
                if w in ("faces", "label"):
                    kip = w
                    if w == "label":
                        y.diger = True
                elif w == "near":
                    y.diger = True
                    i += 3
                elif kip == "faces":
                    try:
                        y.yuzler.append(int(w))
                    except ValueError:
                        raise CfgHatasi(f"patch {y.ad}: yüz numarası bekleniyor: '{w}'") from None
                i += 1
            out.append(y)
        return out

    @property
    def periyodikler(self) -> list:
        out = []
        for _, t, ham in self.hepsi("periodic"):
            if len(t) < 3:
                raise CfgHatasi("periodic: <A> <B> rotational|translational ... bekleniyor")
            try:
                out.append(Periyodik(t[0], t[1], t[2], [float(x) for x in t[3:]], ham))
            except ValueError:
                raise CfgHatasi("periodic: sayı bekleniyor") from None
        return out

    def katman(self) -> dict:
        """layers satırı: {n, buyume, kip, deger, yamalar}; yoksa n = 0."""
        k = {"n": 0, "buyume": 1.2, "kip": None, "deger": None, "deger2": None, "yamalar": []}
        t = self.son("layers")
        if not t:
            return k
        i, yama = 0, False
        while i < len(t):
            w = t[i]
            try:
                if w == "n":
                    k["n"] = int(float(t[i + 1])); i += 2; yama = False
                elif w == "growth":
                    k["buyume"] = float(t[i + 1]); i += 2; yama = False
                elif w in ("transition", "firstHeight", "firstHeightRel", "aspectRatio"):
                    k["kip"], k["deger"] = w, float(t[i + 1]); i += 2; yama = False
                elif w == "lastRatio":
                    k["kip"], k["deger"], k["deger2"] = w, float(t[i + 1]), float(t[i + 2]); i += 3; yama = False
                elif w == "patches":
                    yama = True; i += 1
                elif yama:
                    k["yamalar"].append(w); i += 1
                else:
                    i += 1
            except (IndexError, ValueError):
                raise CfgHatasi("layers: sayı bekleniyor") from None
        return k

    def katman_kalinligi(self, h: float) -> float:
        """Toplam sınır tabakası kalınlığının üst tahmini (geometri birimi); h: yerel yüzey ağ boyu."""
        k = self.katman()
        n, g = k["n"], k["buyume"]
        if n <= 0 or not k["yamalar"]:
            return 0.0
        seri = (g ** n - 1.0) / (g - 1.0) if abs(g - 1.0) > 1e-12 else float(n)
        kip, d = k["kip"], k["deger"]
        if kip == "firstHeight":
            return d * seri
        if kip == "firstHeightRel":
            return d * h * seri
        if kip == "aspectRatio":
            return (h / d if d else h) * seri
        if kip == "lastRatio":
            return max(d * seri, (k["deger2"] or 0.0) * h * n)
        t = d if kip == "transition" else 0.272   # smooth-transition: son katman = t x yerel boy
        return t * h * seri / g ** (n - 1)

    def boyutlar(self, kutu) -> dict:
        """Etkin minSize / maxSize / en büyük hücre boyu; verilmemişse polyMesher'ın varsayılanı (kutu kenarı / 1024, / 40)."""
        bb = max(kutu[3] - kutu[0], kutu[4] - kutu[1], kutu[5] - kutu[2])
        mn, mx, mc = self.sayi("minSize", 0.0), self.sayi("maxSize", 0.0), self.sayi("maxCellSize", 0.0)
        v_mn, v_mx = mn <= 0, mx <= 0
        if v_mx:
            mx = bb / 40.0
        if v_mn:
            mn = bb / 1024.0
        return {"min": mn, "max": mx, "hucre": mc if mc > 0 else mx, "min_varsayilan": v_mn, "max_varsayilan": v_mx}

    def etkin(self, haric=()) -> list:
        """Karşılaştırma için kanonik satırlar (yorumsuz, tek boşluklu); haric: atlanan anahtarlar."""
        return [" ".join([a] + t) for a, t, _ in self.satirlar if a not in haric]


def ayristir(metin: str, yol: Path | None = None) -> Cfg:
    c = Cfg(yol)
    for ham in metin.splitlines():
        s = ham.split("#", 1)[0].strip()
        if not s:
            continue
        t = s.split()
        c.satirlar.append((t[0], t[1:], s))
    return c


def oku(yol) -> Cfg:
    p = Path(yol)
    try:
        return ayristir(p.read_text(encoding="utf-8", errors="replace"), p)
    except OSError as e:
        raise CfgHatasi(f"cfg okunamadı: {p}: {e}") from e
