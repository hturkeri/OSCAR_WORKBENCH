"""OpenFOAM polyMesh okuma / yazma (numpy, vektörel): polyMesher'ın yazdığı biçimler.

Desteklenen: ikili (`format binary; arch "LSB;label=32|64;scalar=64"`, yüzler `faceCompactList`) ve ASCII (`faceList`).
Yüzler düz dizi olarak tutulur (CSR: `yuz_bas`, `yuz_nokta`); milyonlarca hücrede Python döngüsü yoktur.
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np


class PolyMeshHatasi(RuntimeError):
    pass


@dataclass
class Yama:
    ad: str
    tip: str
    bas: int
    n: int
    ek: dict = field(default_factory=dict)  # type / nFaces / startFace dışındaki girdiler (sıra korunur)


@dataclass
class PolyMesh:
    noktalar: np.ndarray        # (nP, 3) float64
    yuz_bas: np.ndarray         # (nF + 1,) int64
    yuz_nokta: np.ndarray       # düz int64
    sahip: np.ndarray           # (nF,) int64
    komsu: np.ndarray           # (nI,) int64
    yamalar: list
    n_hucre: int
    bicim: str = "binary"       # binary | ascii

    @property
    def n_yuz(self) -> int:
        return len(self.sahip)

    @property
    def n_ic(self) -> int:
        return len(self.komsu)

    @property
    def n_nokta(self) -> int:
        return len(self.noktalar)

    def yama(self, ad: str) -> Yama:
        for y in self.yamalar:
            if y.ad == ad:
                return y
        raise KeyError(ad)

    def ozet(self) -> dict:
        return {"nokta": self.n_nokta, "yuz": self.n_yuz, "ic_yuz": self.n_ic, "hucre": self.n_hucre,
                "yamalar": {y.ad: {"tip": y.tip, "n": y.n} for y in self.yamalar}}


def polymesh_dizini(vaka) -> Path:
    p = Path(vaka)
    return p / "constant" / "polyMesh" if (p / "constant").is_dir() else p


# ------------------------------------------------------------------------------------------------ okuma
def _baslik(d: bytes):
    k = d.find(b"FoamFile")
    i = d.index(b"}", k) + 1
    h = d[:i].decode("latin-1")
    m = re.search(r"format\s+(\w+)", h)
    fmt = m.group(1) if m else "ascii"
    m = re.search(r"label=(\d+)", h)
    lab = int(m.group(1)) if m else 32
    m = re.search(r"class\s+(\w+)", h)
    return i, fmt, lab, (m.group(1) if m else "")


def _yorumsuz(d: bytes) -> bytes:
    d = re.sub(rb"/\*.*?\*/", b"", d, flags=re.S)
    return re.sub(rb"//[^\n]*", b"", d)


_SAYAC = re.compile(rb"(\d+)\s*\(")


def _ikili_liste(d: bytes, dt: str, bas: int, carpan: int = 1):
    m = _SAYAC.search(d, bas)
    if not m:
        raise PolyMeshHatasi("liste başlığı bulunamadı")
    n = int(m.group(1))
    a = np.frombuffer(d, dt, n * carpan, m.end())
    return a, m.end() + a.nbytes


def _oku(yol: Path, tur: str):
    try:
        d = yol.read_bytes()
    except OSError as e:
        raise PolyMeshHatasi(f"okunamadı: {yol}: {e}") from e
    i, fmt, lab, cls = _baslik(d)
    li = "<i4" if lab == 32 else "<i8"
    if fmt == "binary":
        if tur == "points":
            a, _ = _ikili_liste(d, "<f8", i, 3)
            return a.reshape(-1, 3).copy(), fmt
        if tur == "faces":
            if cls != "faceCompactList":
                raise PolyMeshHatasi(f"{yol}: ikili '{cls}' desteklenmiyor (faceCompactList bekleniyor)")
            off, e = _ikili_liste(d, li, i)
            flat, _ = _ikili_liste(d, li, e)
            return (off.astype(np.int64), flat.astype(np.int64)), fmt
        a, _ = _ikili_liste(d, li, i)
        return a.astype(np.int64), fmt
    govde = _yorumsuz(d[i:])
    m = _SAYAC.search(govde)
    if not m:
        raise PolyMeshHatasi(f"{yol}: liste başlığı yok")
    n = int(m.group(1))
    ic = govde[m.end():govde.rindex(b")")]
    if tur == "points":
        a = np.array(ic.replace(b"(", b" ").replace(b")", b" ").split(), dtype=np.float64)
        if len(a) != 3 * n:
            raise PolyMeshHatasi(f"{yol}: {n} nokta bekleniyor")
        return a.reshape(n, 3), fmt
    if tur == "faces":
        a = np.array(ic.replace(b"(", b" -1 ").replace(b")", b" ").split(), dtype=np.int64)
        isr = np.flatnonzero(a == -1)
        if len(isr) != n:
            raise PolyMeshHatasi(f"{yol}: {n} yüz bekleniyor, {len(isr)} bulundu")
        say = a[isr - 1]
        mask = np.ones(len(a), bool)
        mask[isr] = False
        mask[isr - 1] = False
        off = np.zeros(n + 1, np.int64)
        np.cumsum(say, out=off[1:])
        flat = a[mask]
        if len(flat) != off[-1]:
            raise PolyMeshHatasi(f"{yol}: yüz listesi tutarsız")
        return (off, flat), fmt
    a = np.array(ic.split(), dtype=np.int64)
    if len(a) != n:
        raise PolyMeshHatasi(f"{yol}: {n} etiket bekleniyor")
    return a, fmt


def sinir_oku(yol: Path) -> list:
    d = yol.read_bytes()
    i, _, _, _ = _baslik(d)
    b = _yorumsuz(d[i:]).decode("latin-1")
    out = []
    for m in re.finditer(r"([^\s{}()]+)\s*\{([^{}]*)\}", b):
        e = {}
        for k, v in re.findall(r"(\w+)\s+([^;]+);", m.group(2)):
            e[k] = v.strip()
        if "nFaces" not in e or "startFace" not in e:
            raise PolyMeshHatasi(f"{yol}: yama '{m.group(1)}' nFaces/startFace içermiyor")
        ek = {k: v for k, v in e.items() if k not in ("type", "nFaces", "startFace")}
        out.append(Yama(m.group(1), e.get("type", "patch"), int(e["startFace"]), int(e["nFaces"]), ek))
    return out


def oku(vaka) -> PolyMesh:
    """vaka: OpenFOAM vaka dizini (constant/polyMesh içerir) ya da polyMesh dizininin kendisi."""
    pm = polymesh_dizini(vaka)
    pts, fmt = _oku(pm / "points", "points")
    (off, flat), _ = _oku(pm / "faces", "faces")
    own, _ = _oku(pm / "owner", "owner")
    nb, _ = _oku(pm / "neighbour", "neighbour")
    yamalar = sinir_oku(pm / "boundary")
    if len(off) - 1 != len(own):
        raise PolyMeshHatasi(f"{pm}: yüz sayısı ({len(off) - 1}) ile owner uzunluğu ({len(own)}) farklı")
    n_h = int(max(own.max() if len(own) else -1, nb.max() if len(nb) else -1)) + 1
    return PolyMesh(pts, off, flat, own, nb, yamalar, n_h, fmt)


def etiket_listesi_oku(yol) -> np.ndarray:
    a, _ = _oku(Path(yol), "labels")
    return a


# ------------------------------------------------------------------------------------------------ yazma
def _hdr(cls: str, obj: str, ikili: bool, lab: int, not_: str = "") -> bytes:
    fmt = ('binary;\n    arch        "LSB;label=%d;scalar=64";' % lab) if ikili else "ascii;"
    return ("FoamFile\n{\n    version     2.0;\n    format      %s\n    class       %s;\n%s    location    \"constant/polyMesh\";\n"
            "    object      %s;\n}\n\n" % (fmt, cls, ('    note        "%s";\n' % not_) if not_ else "", obj)).encode()


def _atomik(yol: Path, parcalar) -> None:
    tmp = yol.with_name(yol.name + ".tmp")
    with open(tmp, "wb") as f:
        for p in parcalar:
            f.write(p)
    os.replace(tmp, yol)


def _etiket_govde(a: np.ndarray, ikili: bool, lab: int) -> list:
    a = np.asarray(a)
    if ikili:
        return [b"%d\n(" % len(a), np.ascontiguousarray(a, "<i4" if lab == 32 else "<i8").tobytes(), b")\n"]
    return [b"%d\n(\n" % len(a), "\n".join(map(str, a.tolist())).encode(), b"\n)\n"]


def etiket_listesi_yaz(yol, a, *, nesne: str, ikili: bool = True, not_: str = "", lab: int | None = None) -> None:
    a = np.asarray(a, np.int64)
    if lab is None:
        lab = 64 if (len(a) and int(np.abs(a).max()) >= 2 ** 31 - 1) else 32
    _atomik(Path(yol), [_hdr("labelList", nesne, ikili, lab, not_)] + _etiket_govde(a, ikili, lab))


def sinir_yaz(yol, yamalar) -> None:
    s = ["FoamFile\n{\n    version     2.0;\n    format      ascii;\n    class       polyBoundaryMesh;\n"
         "    location    \"constant/polyMesh\";\n    object      boundary;\n}\n\n%d\n(\n" % len(yamalar)]
    for y in yamalar:
        s.append("    %s\n    {\n        type            %s;\n" % (y.ad, y.tip))
        for k, v in y.ek.items():
            s.append("        %-15s %s;\n" % (k, v))
        s.append("        nFaces          %d;\n        startFace       %d;\n    }\n" % (y.n, y.bas))
    s.append(")\n")
    _atomik(Path(yol), ["".join(s).encode()])


def yaz(vaka, M: PolyMesh, *, bicim: str | None = None) -> Path:
    """polyMesh'i yazar (dosyalar önce .tmp, sonra yeniden adlandırma). bicim: binary | ascii (vars. M.bicim)."""
    ikili = (bicim or M.bicim) != "ascii"
    pm = Path(vaka) / "constant" / "polyMesh"
    pm.mkdir(parents=True, exist_ok=True)
    buyuk = max(M.n_nokta, M.n_yuz, M.n_hucre, len(M.yuz_nokta))
    lab = 64 if buyuk >= 2 ** 31 - 1 else 32
    li = "<i4" if lab == 32 else "<i8"
    pts = np.ascontiguousarray(M.noktalar, "<f8")
    if ikili:
        _atomik(pm / "points", [_hdr("vectorField", "points", True, lab), b"%d\n(" % len(pts), pts.tobytes(), b")\n"])
        _atomik(pm / "faces", [_hdr("faceCompactList", "faces", True, lab), b"%d\n(" % len(M.yuz_bas),
                               np.ascontiguousarray(M.yuz_bas, li).tobytes(), b")\n", b"%d\n(" % len(M.yuz_nokta),
                               np.ascontiguousarray(M.yuz_nokta, li).tobytes(), b")\n"])
    else:
        satir = "\n".join("(%s %s %s)" % (repr(x), repr(y), repr(z)) for x, y, z in pts.tolist())
        _atomik(pm / "points", [_hdr("vectorField", "points", False, lab), b"%d\n(\n" % len(pts), satir.encode(), b"\n)\n"])
        off = M.yuz_bas.tolist()
        fl = M.yuz_nokta.tolist()
        satir = "\n".join("%d(%s)" % (off[i + 1] - off[i], " ".join(map(str, fl[off[i]:off[i + 1]]))) for i in range(len(off) - 1))
        _atomik(pm / "faces", [_hdr("faceList", "faces", False, lab), b"%d\n(\n" % (len(off) - 1), satir.encode(), b"\n)\n"])
    not_ = "nPoints:%d nCells:%d nFaces:%d nInternalFaces:%d" % (M.n_nokta, M.n_hucre, M.n_yuz, M.n_ic)
    _atomik(pm / "owner", [_hdr("labelList", "owner", ikili, lab, not_)] + _etiket_govde(M.sahip, ikili, lab))
    _atomik(pm / "neighbour", [_hdr("labelList", "neighbour", ikili, lab, not_)] + _etiket_govde(M.komsu, ikili, lab))
    sinir_yaz(pm / "boundary", M.yamalar)
    return pm


def hucre_bolgesi_yaz(yol, bolgeler: dict) -> None:
    """cellZones dosyası (ASCII): bolgeler = {ad: hücre indisleri}."""
    s = ["FoamFile\n{\n    version     2.0;\n    format      ascii;\n    class       regIOobject;\n"
         "    location    \"constant/polyMesh\";\n    object      cellZones;\n}\n\n%d\n(\n" % len(bolgeler)]
    for ad, idx in bolgeler.items():
        idx = np.asarray(idx, np.int64)
        s.append("%s\n{\n    type cellZone;\n    cellLabels      List<label>\n%d\n(\n" % (ad, len(idx)))
        s.append("\n".join(map(str, idx.tolist())))
        s.append("\n)\n;\n}\n")
    s.append(")\n")
    _atomik(Path(yol), ["".join(s).encode()])


# ------------------------------------------------------------------------------------------------ yardımcılar
def satir_sec(bas: np.ndarray, duz: np.ndarray, idx: np.ndarray):
    """CSR'den satır seçimi: (yeni_bas, yeni_duz); idx sırasıyla."""
    idx = np.asarray(idx, np.int64)
    uz = bas[idx + 1] - bas[idx]
    yb = np.zeros(len(idx) + 1, np.int64)
    np.cumsum(uz, out=yb[1:])
    konum = np.repeat(bas[idx] - yb[:-1], uz) + np.arange(int(yb[-1]), dtype=np.int64)
    return yb, duz[konum]
