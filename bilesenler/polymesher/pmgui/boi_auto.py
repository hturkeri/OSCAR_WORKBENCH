"""Etki gövdesi (BOI) adlandırma kuralı: geometrinin ``BOI...`` adlı katıları akış hacmi değil, ağ boyutlandırmada
kullanılan etki gövdeleridir (no Qt: unit-testable; polymesher_gui ve Workbench'in GUI'siz zinciri ortak kullanır).

Kural (polyMesher.cpp isBoiSolidName ile aynı): katı adı ``BOI`` ile başlar (büyük/küçük harf fark etmez) ve ardından
ad biter ya da ``_``, ``-`` veya boşluk gelir: ``BOI``, ``BOI_FlameTube``, ``boi-swirler``, ``BOI 2``; ``BOIler`` değil.

Katı adları arka ucun ``--tessellate`` / ``--list`` çıktısından gelir (v33.9):
    ``VOLUME <id> <hacim> name <katı adı>``   /   ``volume <id>  V=<hacim>  name <katı adı>``
ve yüz -> katı eşlemesi ``FACEVOL <yüz> <katı> [<katı> ...]`` satırlarından.

Otomatik BOI girdisi, GUI durumundaki yerel boyut girdisidir:
    {"kind": "boi", "source": "volume", "body": <id>, "size": <boyut>, "name": <katı adı>, "auto": True}
Boyut otomatik varsayılandır (``default_size``: 0.5 x maxSize, en az minSize); kullanıcı ayarlamalıdır.
"""
from __future__ import annotations

import re

_BOI_RE = re.compile(r"^boi($|[_\- ])", re.I)

AUTO_SIZE_FACTOR = 0.5  # otomatik BOI boyutu = AUTO_SIZE_FACTOR x maxSize (en az minSize)


def is_boi_name(name) -> bool:
    """Katı adı etki gövdesi adlandırma kuralına uyuyor mu?"""
    return bool(name) and bool(_BOI_RE.match(str(name).strip()))


def parse_volume_names(lines) -> dict:
    """``VOLUME <id> <V> name <ad>`` ve ``volume <id>  V=<V>  name <ad>`` satırlarından {katı: ad}; ad yoksa girdi yok."""
    out = {}
    for line in lines:
        p = str(line).split()
        if len(p) >= 5 and p[0] in ("VOLUME", "volume") and "name" in p[3:]:
            k = p.index("name", 3)
            try:
                out[int(p[1])] = " ".join(p[k + 1:])
            except ValueError:
                continue
    return {k: v for k, v in out.items() if v}


_STEP_SOLID_RE = re.compile(r"MANIFOLD_SOLID_BREP\s*\(\s*'((?:[^']|'')*)'", re.IGNORECASE)


def step_solid_names(path) -> list:
    """STEP metnindeki MANIFOLD_SOLID_BREP adları, dosya sırasıyla (okunamazsa boş liste)."""
    try:
        with open(path, "r", encoding="latin-1", errors="replace") as f:
            text = f.read()
    except OSError:
        return []
    return [m.group(1).replace("''", "'").strip() for m in _STEP_SOLID_RE.finditer(text)]


def fallback_volume_names(path, volume_ids) -> dict:
    """Arka uç katı adı vermediğinde (v33.9 öncesi exe) STEP metninden adlar: yalnız katı sayısı hacim sayısına eşitse,
    dosya sırası = hacim numarası sırası varsayımıyla. Eşleşme kurulamazsa boş sözlük."""
    ids = sorted(int(v) for v in volume_ids or [])
    names = step_solid_names(path) if ids and path else []
    if len(ids) < 2 or len(names) != len(ids):
        return {}
    return {v: n for v, n in zip(ids, names) if n}


def parse_facevol_all(lines) -> dict:
    """``FACEVOL <yüz> <katı> [<katı> ...]`` -> {yüz: [katı, ...]} (paylaşılan yüz: birden çok katı)."""
    out = {}
    for line in lines:
        p = str(line).split()
        if len(p) >= 3 and p[0] == "FACEVOL":
            try:
                out[int(p[1])] = [int(x) for x in p[2:]]
            except ValueError:
                continue
    return out


def boi_faces(facevol_all: dict, boi_ids) -> set:
    """BOI katılarının yüzleri: sınırladığı katıların HEPSİ BOI olan yüzler (akış katısıyla paylaşılan yüz akışın
    sınırıdır, arka uç onu silmez)."""
    ids = set(int(i) for i in boi_ids)
    if not ids:
        return set()
    return {int(f) for f, vs in facevol_all.items() if vs and all(int(v) in ids for v in vs)}


def default_size(max_size, min_size) -> float:
    """Otomatik BOI boyutu: 0.5 x maxSize, en az minSize (maxSize bilinmiyorsa minSize; ikisi de yoksa 0)."""
    mx = float(max_size or 0.0)
    mn = float(min_size or 0.0)
    if mx <= 0:
        return mn if mn > 0 else 0.0
    return max(AUTO_SIZE_FACTOR * mx, mn)


def auto_boi_volumes(volume_names: dict, volume_ids, existing_boi_ids=()) -> tuple[list[int], str]:
    """Adı BOI kuralına uyan ve henüz BOI olmayan katılar (artan sırada) + not.

    Son akış katısı asla BOI yapılmaz: geometride ağlanacak katı kalmayacaksa hiçbiri eklenmez ve not döner."""
    ids = sorted(int(v) for v in volume_ids)
    have = set(int(v) for v in existing_boi_ids)
    if len(ids) <= 1:
        return [], ""
    cand = [v for v in ids if v not in have and is_boi_name(volume_names.get(v, ""))]
    if not cand:
        return [], ""
    fluid = [v for v in ids if v not in have and v not in cand]
    if not fluid:
        names = ", ".join(f"{v} '{volume_names.get(v, '')}'" for v in cand)
        return [], (f"BOI adlı katılar ({names}) otomatik etki gövdesi yapılmadı: ağlanacak akış katısı kalmazdı. "
                    "Akış hacmi katısının adı BOI ile başlamamalı.")
    return cand, ""


def auto_boi_entries(volume_names: dict, volume_ids, existing_boi_ids, max_size, min_size) -> tuple[list[dict], str]:
    """Otomatik eklenecek yerel boyut girdileri (GUI durumu biçiminde) + not (eklenemediyse)."""
    add, note = auto_boi_volumes(volume_names, volume_ids, existing_boi_ids)
    size = default_size(max_size, min_size)
    return [{"kind": "boi", "source": "volume", "body": v, "size": size, "name": volume_names.get(v, ""), "auto": True}
            for v in add], note


def strip_faces(zones: list, faces) -> tuple[list, dict]:
    """Bölgelerden verilen yüzleri çıkarır; boş kalan bölge düşer. Döner: (yeni bölgeler, {bölge: [çıkarılan yüzler]})."""
    faces = set(int(f) for f in faces)
    out, removed = [], {}
    for z in zones or []:
        got = [f for f in z.get("faces", []) if int(f) in faces]
        if got:
            removed[z["name"]] = sorted(int(f) for f in got)
            z = dict(z, faces=[f for f in z.get("faces", []) if int(f) not in faces])
        if z.get("faces") or z["name"] not in removed:
            out.append(z)
    return out, removed


def strip_patch_faces(patches: list, faces) -> tuple[list, dict]:
    """``(ad, tür, [yüz])`` yamalarından yüzleri çıkarır (Workbench). Yüz numarasız (etiket kipi) yama korunur; yüzleri
    yalnız BOI yüzlerinden oluşan yama düşer. Döner: (yeni yamalar, {yama: [çıkarılan yüzler]})."""
    faces = set(int(f) for f in faces)
    out, removed = [], {}
    for name, ptype, ids in patches or []:
        got = [i for i in ids if int(i) in faces]
        if got:
            removed[name] = sorted(int(i) for i in got)
            ids = [i for i in ids if int(i) not in faces]
            if not ids:
                continue
        out.append((name, ptype, ids))
    return out, removed


def cfg_line(entry: dict) -> str:
    """Yerel boyut girdisinin cfg satırı (``boiBody volume <id> <boyut>``)."""
    return f"boiBody volume {int(entry['body'])} {float(entry['size']):g}"


def describe(entries: list[dict]) -> str:
    """Kullanıcıya gösterilen kısa açıklama (günlük / ipucu)."""
    parts = [f"'{e.get('name') or e['body']}' (gövde {int(e['body'])}, boyut {float(e['size']):g})" for e in entries]
    return ("Adı BOI ile başlayan katılar akış hacmi değil, etki gövdesi (BOI) olarak eklendi: " + ", ".join(parts) +
            ". Bu katılar ağlanmaz, yüzleri sınır olmaz; içlerinde hücre boyutu en çok verilen boyuttur. Boyut otomatik "
            "varsayılandır (0.5 x en büyük boyut, en az en küçük boyut): Yerel Boyutlandırma'da ayarlayın.")
