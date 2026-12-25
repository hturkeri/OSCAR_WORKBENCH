"""Tanı çıktılarının arayüz tarafı (Qt yok, yalnız numpy): ``<vaka>/polymesher_tani.json`` okuma, küme dosyaları
(``constant/polyMesh/sets/<ad>``, OpenFOAM cellSet / faceSet) ve panelde gösterilecek metinler.

Biçim ve anlamlar: docs/tani_ciktilari.md (şema ``polymesher-tani/1``).  Hiçbir işlev hata fırlatmaz: dosya yoksa,
bozuksa ya da gösterilen ağa ait değilse ``None`` / boş değer döner ve arayüz bu paneli göstermeden bugünkü gibi
çalışır (tanı dosyası yazmayan eski arka uç)."""
import json
import math
import os
import re

import numpy as np

from .planar_view import side_dir

FILE = "polymesher_tani.json"
SCHEMA_PREFIX = "polymesher-tani/"
MAX_BYTES = 8 * 1024 * 1024
MAX_SET_BYTES = 256 * 1024 * 1024

# küme adı -> (panelde görünen ad, "değer" sütununun anlamı)
SET_TR = {
    "kotuHucreler": ("Sınır dışı hücreler", "aşım (ölçüt / sınır)"),
    "nonOrthoHucreler": ("Non-ortogonal hücreler", "non-ortogonallik [°]"),
    "carpikHucreler": ("Çarpık hücreler", "çarpıklık"),
    "gecersizHucreler": ("Geçersiz hücreler", "aşım"),
    "dusukOQHucreler": ("Ortogonal kalitesi düşük hücreler", "ortogonal kalite"),
    "nonOrthoYuzler": ("Non-ortogonal yüzler", "non-ortogonallik [°]"),
    "carpikYuzler": ("Çarpık yüzler", "çarpıklık"),
    "gecersizYuzler": ("Geçersiz yüzler", "değer"),
}
TUR_TR = {"katman": "katman", "gecis": "geçiş", "cekirdek": "çekirdek", "sinir": "sınır"}


def _num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def case_dir(polymesh_dir):
    """<vaka> of <vaka>/constant/polyMesh; constant/<region> of a region mesh constant/<region>/polyMesh."""
    return side_dir(polymesh_dir)


def read(polymesh_dir, n_cells=None, n_faces=None):
    """Tanı JSON'u (sözlük) ya da None. ``n_cells`` / ``n_faces`` verilirse dosyadaki ``sayilar.hucre`` /
    ``sayilar.yuz`` ile aynı olmalıdır (başka bir ağdan kalmış dosya kullanılmaz)."""
    try:
        path = os.path.join(case_dir(polymesh_dir), FILE)
        if not os.path.isfile(path) or os.path.getsize(path) > MAX_BYTES:
            return None
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            data = json.load(f)
    except (OSError, ValueError, TypeError, RecursionError):
        return None
    if not isinstance(data, dict) or not str(data.get("schema", "")).startswith(SCHEMA_PREFIX):
        return None
    say = data.get("sayilar")
    if not isinstance(say, dict) or not isinstance(data.get("kumeler"), list):
        return None
    for want, key in ((n_cells, "hucre"), (n_faces, "yuz")):
        have = say.get(key)
        if want is not None and _num(have) and int(have) != int(want):
            return None
    return data


def sets(data):
    """Boş olmayan, adı ve türü okunabilen kümeler: [{"ad", "tur" ('cellSet' | 'faceSet'), "sayi", ...}] (dosya sırası)."""
    out = []
    for k in (data or {}).get("kumeler", []) if isinstance(data, dict) else []:
        if (isinstance(k, dict) and isinstance(k.get("ad"), str) and re.fullmatch(r"[A-Za-z0-9_]+", k["ad"])
                and k.get("tur") in ("cellSet", "faceSet")):
            out.append(k)
    return out


def set_title(k):
    """'Sınır dışı hücreler (kotuHucreler): 49' biçiminde açılır liste satırı."""
    name = k["ad"]
    n = k.get("sayi")
    return f"{SET_TR.get(name, (name,))[0]} ({name})" + (f": {int(n)}" if _num(n) else "")


def _fmt(v, digits=4):
    if not _num(v) or not math.isfinite(v):
        return "-"
    if isinstance(v, int) or (abs(v) < 1e15 and float(v) == int(v)):
        return str(int(v))
    return f"{float(v):.{digits}g}"


def _centre(v):
    if isinstance(v, list) and len(v) == 3 and all(_num(x) for x in v):
        return "(" + ", ".join(f"{float(x):.4g}" for x in v) + ")"
    return "-"


def kind_text(k):
    """'katman 47, geçiş 2, çekirdek 0' (tür sayıları) ya da ''."""
    ts = k.get("tur_sayilari")
    if not isinstance(ts, dict):
        return ""
    return ", ".join(f"{TUR_TR.get(str(a), str(a))} {int(b)}" for a, b in ts.items() if _num(b))


def box_text(k):
    """'Kutu: (x, y, z) – (x, y, z)' ya da ''."""
    b = k.get("kutu")
    if not isinstance(b, dict):
        return ""
    lo, hi = _centre(b.get("min")), _centre(b.get("max"))
    return "" if "-" in (lo, hi) else f"Kutu: {lo} – {hi}"


def worst_rows(k):
    """(başlıklar, satırlar, kimlikler): kümenin ``en_kotu`` kayıtları tablo metni olarak; bozuk kayıt atlanır.
    Hücre kümesi: Hücre, Tür, Katman, Sütun, Değer, Merkez.  Yüz kümesi: Yüz, Tür, Sahip, Komşu, Değer, Merkez."""
    face = k.get("tur") == "faceSet"
    val = SET_TR.get(k.get("ad"), ("", "değer"))[1]
    header = (["Yüz", "Tür", "Sahip", "Komşu", "Değer", "Merkez"] if face else
              ["Hücre", "Tür", "Katman", "Sütun", "Değer", "Merkez"])
    rows, ids = [], []
    for r in k.get("en_kotu") if isinstance(k.get("en_kotu"), list) else []:
        if not isinstance(r, dict) or not _num(r.get("yuz" if face else "hucre")):
            continue
        i = int(r["yuz" if face else "hucre"])
        tur = TUR_TR.get(str(r.get("tur")), str(r.get("tur", "-")))
        if face:
            komsu = r.get("komsu")
            mid = [_fmt(r.get("sahip")), _fmt(komsu) if _num(komsu) and komsu >= 0 else "-"]
        else:
            kat, sut = r.get("katman"), r.get("sutun")
            mid = [_fmt(kat) if _num(kat) and kat > 0 else "-", _fmt(sut) if _num(sut) and sut >= 0 else "-"]
        rows.append([str(i), tur] + mid + [_fmt(r.get("deger")), _centre(r.get("merkez"))])
        ids.append(i)
    return header, rows, ids, val


def summary_text(data):
    """Panelin üst satırı: sınır dışı hücre sayısı (türleriyle), sınır üstü yüzler, düşük OQ hücreleri."""
    say = data.get("sayilar") if isinstance(data.get("sayilar"), dict) else {}
    lim = data.get("sinirlar") if isinstance(data.get("sinirlar"), dict) else {}
    by = {k["ad"]: k for k in sets(data)}
    parts = []
    n = say.get("kotuHucreler")
    if _num(n):
        kt = kind_text(by["kotuHucreler"]) if "kotuHucreler" in by else ""
        parts.append(f"Sınır dışı hücre: {int(n)}" + (f" ({kt})" if kt else ""))
    for key, lkey, text in (("nonOrthoYuzler", "maxNonOrtho", "{}° üstü yüz"), ("carpikYuzler", "maxSkewness", "çarpıklığı {} üstü yüz")):
        if _num(say.get(key)) and (say[key] or key in by):
            lab = text.format(_fmt(lim.get(lkey))) if _num(lim.get(lkey)) else SET_TR[key][0]
            parts.append(f"{lab}: {int(say[key])}")
    if _num(say.get("gecersizYuzler")) and say["gecersizYuzler"]:
        parts.append(f"geçersiz yüz: {int(say['gecersizYuzler'])}")
    if _num(say.get("dusukOQHucreler")):
        thr = f" < {_fmt(lim.get('oq_esik'))}" if _num(lim.get("oq_esik")) else " düşük"
        parts.append(f"ortogonal kalitesi{thr} hücre: {int(say['dusukOQHucreler'])}")
    return "; ".join(parts)


def read_set(polymesh_dir, name, n_max=None):
    """Kimlikler (int64, artan) of ``<polyMesh>/sets/<name>`` (ASCII cellSet / faceSet) ya da None: dosya yok, ikili,
    bildirilen sayı tutmuyor ya da bir kimlik [0, n_max) dışında."""
    if not re.fullmatch(r"[A-Za-z0-9_]+", name or ""):
        return None
    path = os.path.join(polymesh_dir, "sets", name)
    try:
        if not os.path.isfile(path) or os.path.getsize(path) > MAX_SET_BYTES:
            return None
        with open(path, "rb") as f:
            raw = f.read()
        h = raw.index(b"}", raw.index(b"FoamFile")) + 1
        if re.search(rb"format\s+binary\s*;", raw[:h]):
            return None
        body = re.sub(rb"//[^\n]*", b" ", raw[h:])
        a = body.index(b"(")
        n = int(body[:a].split()[-1])
        ids = np.array(body[a + 1:body.rindex(b")")].split(), dtype=np.int64)
    except (OSError, ValueError, IndexError):
        return None
    if len(ids) != n or (n and (ids.min() < 0 or (n_max is not None and ids.max() >= n_max))):
        return None
    return np.unique(ids)


def cell_set_faces(mesh, cells):
    """Bir hücre kümesinin dış yüzleri (ağ yüz numaraları): bir yanı kümede, öbür yanı küme dışında olan iç yüzler
    ve sahibi kümede olan sınır yüzleri.  ``mesh``: owner, neigh, n_int, n_faces, n_cells alanları olan ağ."""
    inside = np.zeros(mesh.n_cells, dtype=bool)
    inside[np.asarray(cells, dtype=np.int64)] = True
    own = inside[mesh.owner]
    ni = mesh.n_int
    cut = own[:ni] != inside[mesh.neigh[:ni]]
    return np.concatenate([np.flatnonzero(cut), ni + np.flatnonzero(own[ni:])])


def highlight_faces(mesh, polymesh_dir, k, only=None):
    """Gösterilecek yüz numaraları: yüz kümesinde kümenin yüzleri, hücre kümesinde ``cell_set_faces``.  ``only``
    (kimlik listesi) verilirse yalnız o hücreler / yüzler (tablodan seçilen kayıt).  Küme dosyası okunamazsa JSON'daki
    ``en_kotu`` kimliklerine düşülür; hiçbiri yoksa boş dizi."""
    face = k.get("tur") == "faceSet"
    n_max = mesh.n_faces if face else mesh.n_cells
    if only is not None:
        ids = np.asarray([i for i in only if 0 <= int(i) < n_max], dtype=np.int64)
    else:
        ids = read_set(polymesh_dir, k["ad"], n_max)
        if ids is None:
            ids = np.asarray([i for i in worst_rows(k)[2] if 0 <= i < n_max], dtype=np.int64)
    if not len(ids):
        return np.zeros(0, dtype=np.int64)
    return np.unique(ids) if face else cell_set_faces(mesh, ids)
