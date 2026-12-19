"""`.pmif` v1 (dondurulmuş arayüz kaydı; docs/bolgeli_ag_sozlesmesi.md bölüm 2) üzerinde küçük yardımcılar.

Ayna kayıt: kaydın `section poly` yüzleri YAZAN bölgenin hücresinden bakışla sıralıdır; okuyan bölge karşı taraftadır ve
yüzlerini ters döngüyle kurar. Arayüzü daha önce kendisi yazmış bölge yerel olarak yeniden ağlanacaksa (komşusu
değişmedi, kayıt geçerli) kendi kaydını OKUMASI gerekir; aynı tarafta olduğu için yüz döngüleri önceden ters çevrilmiş
bir kopya (F n v0 v1 .. v(n-1) -> F n v0 v(n-1) .. v1) verilir. Noktalar, yüzey ve BL bölümleri aynen kalır; `poly`
bölümünün SHA-256'sı yeniden hesaplanır. polyMesher bu kopyayı sıradan bir kayıt olarak okur (ölçüm: 1596/1596 nokta
bit aynı, 999/999 yüz eşleşti).
"""
from __future__ import annotations

import hashlib
import os
from pathlib import Path


class PmifHatasi(RuntimeError):
    pass


def baslik_oku(yol) -> dict:
    """İlk `section` satırına kadar olan başlık alanları (patch, region, interface, scale ...)."""
    out = {}
    try:
        with open(yol, "r", encoding="utf-8", errors="replace", newline="\n") as f:
            ilk = f.readline().rstrip("\n")
            if not ilk.startswith("PMIF "):
                raise PmifHatasi(f"{yol}: PMIF kaydı değil")
            out["PMIF"] = ilk[5:].strip()
            for s in f:
                if s.startswith("section "):
                    break
                t = s.rstrip("\n").split(" ", 1)
                if t and t[0]:
                    out[t[0]] = t[1] if len(t) > 1 else ""
    except OSError as e:
        raise PmifHatasi(f"{yol}: okunamadı: {e}") from e
    return out


def ayna_yaz(kaynak, hedef) -> None:
    """kaynak kaydın poly yüz döngüleri ters çevrilmiş kopyasını hedef'e yazar (akış halinde; büyük kayıtlar için)."""
    kaynak, hedef = Path(kaynak), Path(hedef)
    tmp = hedef.with_name(hedef.name + ".tmp")
    h = None
    bolum = None
    try:
        with open(kaynak, "r", encoding="utf-8", newline="\n") as fi, open(tmp, "w", encoding="utf-8", newline="\n") as fo:
            for s in fi:
                if s.startswith("section "):
                    bolum = s.split()[1]
                    if bolum == "poly":
                        h = hashlib.sha256()
                elif s.startswith("sha256 ") or s.rstrip("\n") == "end":
                    bolum = None
                    if s.startswith("sha256 poly "):
                        if h is None:
                            raise PmifHatasi(f"{kaynak}: poly bölümü yok")
                        s = "sha256 poly " + h.hexdigest() + "\n"
                if bolum == "poly":
                    if s.startswith("F "):
                        t = s.split()
                        v = t[2:]
                        if len(v) != int(t[1]) or len(v) < 3:
                            raise PmifHatasi(f"{kaynak}: bozuk F satırı")
                        s = " ".join(t[:2] + [v[0]] + v[:0:-1]) + "\n"
                    h.update(s.encode("utf-8"))
                fo.write(s)
        if h is None:
            raise PmifHatasi(f"{kaynak}: poly bölümü yok")
        os.replace(tmp, hedef)
    except OSError as e:
        raise PmifHatasi(f"ayna kayıt yazılamadı: {e}") from e
    finally:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass
