"""polyMesher cfg üretimi / ayrıştırması ve çıktı günlüğü ayrıştırması (Qt'siz).

cfg sözdizimi ref/Claude_Mesher_BL/polyMesher_header.txt, ornek/*.cfg ve polymesher_gui.py `_cfg_lines` kaynaklarından:
`patch <ad> type <tip> faces <id...>` (yüz numaraları `--list`/`--tessellate` çıktısındaki `FACE <id> <tür> <alan>
<cx> <cy> <cz> <STEP-yüz-adı>` satırlarından). Ek olarak motor `patch <ad> type <tip> label <STEP-yüz-adı...>` (alt dize
eşleşmesi) yazar; bu sözdizimi polyMesher.cpp'de vardır (docs/BILESEN_EKSIKLERI.md), ancak başvuru kopyasında
(`ref/Claude_Mesher_BL`) yalnız başlık dosyası olduğundan oradan doğrulanamaz.
"""
from __future__ import annotations

import importlib
import re
import sys
from pathlib import Path

DEFAULT_PATCH = "walls"                       # polymesher_gui.DEFAULT_ZONE
ZONE_TYPES = ("wall", "inlet", "outlet", "symmetry", "patch")
#: şablondan çıkarılan, motorun kendisinin yazdığı satırlar
OWNED_KEYS = {"geometry", "output", "patch", "defaultPatch", "surfaceOnly", "surfaceSave", "surfaceLoad"}

#: cfg anahtarı -> (görünen ad, birim); Workbench parametre anahtarı = cfg anahtarı
SCALAR_PARAMS = {
    "maxSize": ("Azami hücre boyutu", "mm"), "minSize": ("Asgari hücre boyutu", "mm"),
    "growthRate": ("Boyut büyüme oranı", ""), "curvatureAngle": ("Eğrilik açısı", "deg"),
    "faceSizeRatio": ("Komşu yüz boyut oranı", ""), "featureAngle": ("Özellik kenarı açısı", "deg"),
    "maxNonOrtho": ("Azami non-ortogonallik sınırı", "deg"), "maxSkewness": ("Azami çarpıklık sınırı", ""),
    "volumeSizeScale": ("Hacim boyut ölçeği", ""), "maxVolumeRatio": ("Komşu hacim oranı sınırı", ""),
    "narrowFaceCells": ("Dar yüz hücre sayısı", ""),
}
LAYER_PARAMS = {
    "layers_n": ("Katman sayısı", ""), "layers_growth": ("Katman kalınlık büyümesi", ""),
    "layers_firstHeight": ("İlk katman yüksekliği", "mm"), "layers_transition": ("Geçiş oranı", ""),
    "layers_aspectRatio": ("En-boy oranı", ""),
}
OUTPUT_PARAMS = (("cells", "Hücre sayısı", ""), ("orthogonal_quality_min", "En kötü ortogonal kalite", ""),
                 ("non_orthogonality_max", "Azami non-ortogonallik", "deg"), ("skewness_max", "Azami çarpıklık", ""),
                 ("tet_quality_min", "En kötü tet kalitesi", ""))


# --------------------------------------------------------------------------------------------- yama türü / ad
def zone_type_from_name(name: str) -> str:
    """polymesher_gui.zone_type_from_name ile aynı sezgi."""
    n = name.lower()
    if any(k in n for k in ("inlet", "giris", "giriş", "inflow")):
        return "inlet"
    if any(k in n for k in ("outlet", "cikis", "çıkış", "outflow")):
        return "outlet"
    if "sym" in n or "simetri" in n:
        return "symmetry"
    if any(k in n for k in ("periodic", "periyodik", "cyclic", "interface")):
        return "patch"
    return "wall"


_TR = str.maketrans({"ş": "s", "Ş": "S", "ı": "i", "İ": "I", "ç": "c", "Ç": "C", "ğ": "g", "Ğ": "G", "ö": "o", "Ö": "O",
                     "ü": "u", "Ü": "U"})


def step_name(name: str) -> str:
    """persistCAD STEP yüz adı kuralı (asciiNames): Türkçe harfler katlanır, [A-Za-z0-9_.-] dışı '_' olur."""
    s = name.translate(_TR)
    return re.sub(r"[^A-Za-z0-9_.\-]", "_", s)


def patch_token(name: str) -> str:
    """cfg/OpenFOAM yama adı olarak güvenli simge (boşluksuz)."""
    return re.sub(r"[^A-Za-z0-9_]", "_", step_name(name)) or "patch"


def label_matches(label: str, wanted: str) -> bool:
    """FACE etiketi (STEP yüz adı) istenen adlandırılmış seçimle eşleşir mi: tam (büyük/küçük harf duyarsız) ya da
    `ad.<n>` / `ad_<n>` / `ad:<n>` ek sırası."""
    a, w = label.strip().lower(), step_name(wanted).lower()
    if not a or not w:
        return False
    return a == w or re.fullmatch(re.escape(w) + r"[._:\-]\d+", a) is not None


# --------------------------------------------------------------------------------------------- cfg satırları
def split_lines(text: str) -> list[str]:
    return [l.rstrip() for l in (text or "").replace("\r\n", "\n").split("\n")]


def key_of(line: str) -> str:
    s = line.strip()
    return "" if (not s or s.startswith("#")) else s.split()[0]


def get_key(lines: list[str], key: str):
    """İlk `key ...` satırının değer simgeleri (liste) ya da None."""
    for l in lines:
        if key_of(l) == key:
            return l.split()[1:]
    return None


def set_key(lines: list[str], key: str, value) -> list[str]:
    """`key value` satırını değiştirir (yoksa ekler). value tek simge ya da simge listesi."""
    toks = [str(v) for v in value] if isinstance(value, (list, tuple)) else [str(value)]
    new = f"{key} " + " ".join(toks)
    out, done = [], False
    for l in lines:
        if key_of(l) == key:
            if not done:
                out.append(new)
                done = True
            continue
        out.append(l)
    if not done:
        out.append(new)
    return out


def drop_keys(lines: list[str], keys: set[str]) -> list[str]:
    return [l for l in lines if key_of(l) not in keys]


def _fmt(v) -> str:
    if isinstance(v, bool):
        return "on" if v else "off"
    if isinstance(v, int):
        return str(v)
    try:
        f = float(v)
    except (TypeError, ValueError):
        return str(v)
    return f"{f:.12g}"


def layers_index(lines: list[str]) -> int:
    for i, l in enumerate(lines):
        if key_of(l) == "layers":
            return i
    return -1


def parse_layers(line: str) -> dict:
    """`layers n 3 growth 1.2 transition 0.272 patches a b` -> {n, growth, mode, thick:[...], patches:[...]}."""
    t = line.split()[1:]
    d: dict = {"n": None, "growth": None, "mode": None, "thick": [], "patches": []}
    i = 0
    while i < len(t):
        k = t[i]
        if k == "n" and i + 1 < len(t):
            d["n"] = t[i + 1]; i += 2
        elif k == "growth" and i + 1 < len(t):
            d["growth"] = t[i + 1]; i += 2
        elif k in ("firstHeight", "firstHeightRel", "aspectRatio", "transition") and i + 1 < len(t):
            d["mode"], d["thick"] = k, [t[i + 1]]; i += 2
        elif k == "lastRatio" and i + 2 < len(t):
            d["mode"], d["thick"] = k, [t[i + 1], t[i + 2]]; i += 3
        elif k == "patches":
            d["patches"] = t[i + 1:]
            break
        else:
            i += 1
    return d


def build_layers_line(d: dict) -> str:
    parts = ["layers", "n", str(d["n"]), "growth", str(d["growth"]), d["mode"], *d["thick"]]
    if d["patches"]:
        parts += ["patches", *d["patches"]]
    return " ".join(parts)


def get_param(lines: list[str], key: str):
    """Workbench parametre anahtarının cfg'deki değeri (float) ya da None."""
    if key.startswith("layers_"):
        i = layers_index(lines)
        if i < 0:
            return None
        d = parse_layers(lines[i])
        try:
            if key == "layers_n":
                return float(d["n"])
            if key == "layers_growth":
                return float(d["growth"])
            if key == "layers_firstHeight" and d["mode"] in ("firstHeight", "lastRatio"):
                return float(d["thick"][0])
            if key == "layers_transition":
                if d["mode"] == "transition":
                    return float(d["thick"][0])
                if d["mode"] == "lastRatio":
                    return float(d["thick"][1])
            if key == "layers_aspectRatio" and d["mode"] == "aspectRatio":
                return float(d["thick"][0])
        except (TypeError, ValueError, IndexError):
            return None
        return None
    v = get_key(lines, key)
    if not v:
        return None
    try:
        return float(v[0])
    except ValueError:
        return None


def set_param(lines: list[str], key: str, value) -> list[str]:
    """Parametre değerini cfg'ye uygular (tanınmayan anahtar -> KeyError)."""
    if key.startswith("layers_"):
        i = layers_index(lines)
        if i < 0:
            raise KeyError(f"cfg'de 'layers' satırı yok: {key}")
        d = parse_layers(lines[i])
        if key == "layers_n":
            d["n"] = str(int(round(float(value))))
        elif key == "layers_growth":
            d["growth"] = _fmt(value)
        elif key == "layers_firstHeight":
            if d["mode"] == "transition":      # ilk yükseklik istendi: moda geç
                d["mode"], d["thick"] = "firstHeight", [_fmt(value)]
            elif d["mode"] in ("firstHeight", "lastRatio"):
                d["thick"][0] = _fmt(value)
            else:
                d["mode"], d["thick"] = "firstHeight", [_fmt(value)]
        elif key == "layers_transition":
            if d["mode"] == "lastRatio":
                d["thick"][1] = _fmt(value)
            else:
                d["mode"], d["thick"] = "transition", [_fmt(value)]
        elif key == "layers_aspectRatio":
            d["mode"], d["thick"] = "aspectRatio", [_fmt(value)]
        else:
            raise KeyError(key)
        out = list(lines)
        out[i] = build_layers_line(d)
        return out
    if key in SCALAR_PARAMS:
        v = int(round(float(value))) if key == "narrowFaceCells" else value
        return set_key(lines, key, _fmt(v))
    raise KeyError(key)


def apply_params(lines: list[str], params: dict) -> tuple[list[str], list[str]]:
    """params'taki tanınan anahtarları uygular -> (satırlar, uygulanamayan anahtarlar)."""
    bad = []
    for k, v in (params or {}).items():
        if k not in SCALAR_PARAMS and k not in LAYER_PARAMS:
            bad.append(k)
            continue
        try:
            lines = set_param(lines, k, v)
        except (KeyError, ValueError, TypeError):
            bad.append(k)
    return lines, bad


def template_lines(text: str) -> list[str]:
    """Şablon cfg: motorun yazdığı satırlar (geometry/output/patch/...) atılır, boş satır tekrarları sadeleştirilir."""
    out = [l for l in split_lines(text) if key_of(l) not in OWNED_KEYS]
    while out and not out[-1].strip():
        out.pop()
    return out


DEFAULT_TEMPLATE = """# MiHAD Mesher şablonu (MiHAD Workbench varsayılanı; polymesher_gui NEW_GEOMETRY_PROFILE'e eşdeğer)
scale 0.001
growthRate 1.2
curvatureAngle 18
faceSizing local
faceSizeRatio 1.5
narrowFaceCells 1
featureAngle 40
maxNonOrtho 70
maxSkewness 4
volumeSizeScale 0.8
maxVolumeRatio 20
faceTetPolish on
renumber on
tetAlgorithm hxt
layers n 3 growth 1.2 transition 0.272 patches @walls
"""


def regions_of(lines: list[str]) -> list[dict]:
    """cfg'deki `region <ad> fluid|solid volumes <no...> [maxSize h] ...` satırları (çok bölgeli, CHT ağı)."""
    out = []
    for ln in lines:
        t = ln.split("#", 1)[0].split()
        if len(t) < 5 or t[0] != "region":
            continue
        r = {"name": t[1], "type": t[2], "volumes": [], "maxSize": 0.0, "thicknessCells": 0}
        key = None
        for w in t[3:]:
            if w.isdigit() and key == "volumes":
                r["volumes"].append(int(w))
            elif key in ("maxSize", "thicknessCells", "minSize", "maxCellSize"):
                try:
                    r[key] = int(float(w)) if key == "thicknessCells" else float(w)
                except ValueError:
                    pass
                key = None
            else:
                key = w
        out.append(r)
    return out


def region_lines(regions: dict | None) -> list[str]:
    """polymesher_gui durumundaki `regions` ayarının cfg satırları (pmgui/cht.py cfg_lines ile aynı); kapalıysa []."""
    if not isinstance(regions, dict) or not regions.get("on"):
        return []
    L = []
    for r in regions.get("list") or []:
        s = f"region {r['name']} {r['type']} volumes " + " ".join(str(int(v)) for v in r["volumes"])
        if float(r.get("maxSize") or 0) > 0:
            s += f" maxSize {float(r['maxSize']):g}"
        if r["type"] == "solid" and int(r.get("thicknessCells") or 0) >= 2:
            s += f" thicknessCells {int(r['thicknessCells'])}"
        L.append(s)
    if float(regions.get("tol") or 0) > 0:
        L.append(f"regionTolerance {float(regions['tol']):g}")
    return L


def resolve_walls(lines: list[str], wall_names: list[str]) -> list[str]:
    """`@walls` yer tutucusunu (ya da `patches` yoksa) duvar yama adlarıyla doldurur; boşsa `patches` yan tümcesi düşer."""
    i = layers_index(lines)
    if i < 0:
        return lines
    d = parse_layers(lines[i])
    pats = []
    for p in d["patches"]:
        if p == "@walls":
            pats += [w for w in wall_names if w not in pats]
        elif p not in pats:
            pats.append(p)
    d["patches"] = pats
    if d["n"] is None or d["mode"] is None:
        return lines
    out = list(lines)
    if not pats:
        out[i] = build_layers_line({**d, "patches": []})
    else:
        out[i] = build_layers_line(d)
    return out


# --------------------------------------------------------------------------------------------- tam cfg
def build_cfg(template: list[str], *, geometry: str, patches: list[tuple[str, str, list[int]]],
              labels: dict[str, list[str]] | None = None,
              output_openfoam: str, output_fluent: str | None, bbox: list[float] | None = None,
              surface_save: str | None = None, surface_load: str | None = None,
              extra: list[str] | None = None) -> list[str]:
    """Çalıştırılabilir cfg satırları.

    patches: [(ad, tür, [yüz numaraları])]. Şablonda minSize/maxSize yoksa sınır kutusundan GUI'deki gibi
    (en uzun kenar / 1024 ve / 40) türetilir. `defaultPatch walls`: atanmamış yüzler.
    """
    lines = list(template)
    if get_key(lines, "scale") is None:
        lines = set_key(lines, "scale", "0.001")
    if bbox and len(bbox) >= 6 and (get_key(lines, "maxSize") is None or get_key(lines, "minSize") is None):
        longest = max(bbox[3] - bbox[0], bbox[4] - bbox[1], bbox[5] - bbox[2])
        if longest > 0:
            if get_key(lines, "maxSize") is None:
                lines = set_key(lines, "maxSize", _fmt(longest / 40))
            if get_key(lines, "minSize") is None:
                lines = set_key(lines, "minSize", _fmt(longest / 1024))
    out = ["# MiHAD Workbench tarafından yazıldı", f"geometry {geometry}"] + lines
    out.append(f"defaultPatch {DEFAULT_PATCH}")
    for name, ptype, ids in patches:
        # polyMesher: `patch <ad> [type <tip>] [faces id...] [label lab...]`; label = STEP yüz adı ALT DİZE eşleşmesi,
        # satırlar sırayla uygulanır (sonraki öncekini ezer).
        lab = (labels or {}).get(name)
        if lab:
            out.append(f"patch {name} type {ptype} label " + " ".join(lab))
        else:
            out.append(f"patch {name} type {ptype} faces " + " ".join(str(i) for i in sorted(ids)))
    out += list(extra or [])
    if surface_load:
        out.append(f"surfaceLoad {surface_load}")
    if surface_save:
        out.append(f"surfaceSave {surface_save}")
    out.append(f"output openfoam {output_openfoam}")
    if output_fluent:
        out.append(f"output fluent {output_fluent}")
    return out


# --------------------------------------------------------------------------------------------- --list çıktısı
def parse_match_lines(lines: list[str]) -> dict:
    """`--tessellate step vtk face_identities.txt`: `MATCH <yüz> <moniker>` / `MATCHERROR ...` (polymesher_gui)."""
    tags: dict[str, int] = {}
    err = ""
    for line in lines:
        p = line.split()
        if line.startswith("MATCH ") and len(p) == 3:
            try:
                tags[p[2]] = int(p[1])
            except ValueError:
                pass
        elif line.startswith("MATCHERROR"):
            err = line[len("MATCHERROR"):].strip()
    if not tags and not err:
        err = "arka uç MATCH satırı döndürmedi (polyMesher.exe güncel mi?)"
    return {"tags": tags, "error": err}



def parse_face_lines(lines: list[str]) -> dict:
    """`BBOX x0 y0 z0 x1 y1 z1`, `VOLUME id v [name ad]`, `FACE id tür alan cx cy cz etiket...`,
    `FACEVOL yüz katı [katı...]` (polymesher_gui._import_done). `volume_names`: {katı: STEP katı adı} (v33.9 arka uç),
    `facevol`: {yüz: [katı...]}."""
    faces, volumes, bbox, names, facevol = {}, [], None, {}, {}
    for line in lines:
        p = line.split()
        if not p:
            continue
        try:
            if p[0] == "BBOX" and len(p) >= 7:
                bbox = [float(x) for x in p[1:7]]
            elif p[0] == "VOLUME" and len(p) >= 3:
                volumes.append((int(p[1]), float(p[2])))
                if len(p) >= 5 and p[3] == "name":
                    names[int(p[1])] = " ".join(p[4:])
            elif p[0] == "volume" and len(p) >= 3 and p[2].startswith("V="):  # --list: `volume <id>  V=<v>  [name ad]`
                volumes.append((int(p[1]), float(p[2][2:])))
                if len(p) >= 5 and p[3] == "name":
                    names[int(p[1])] = " ".join(p[4:])
            elif p[0] == "FACE" and len(p) >= 7:
                faces[int(p[1])] = {"type": p[2], "area": float(p[3]), "com": [float(x) for x in p[4:7]],
                                    "label": " ".join(p[7:])}
            elif p[0] == "FACEVOL" and len(p) >= 3:
                facevol[int(p[1])] = [int(x) for x in p[2:]]
        except ValueError:
            continue
    return {"faces": faces, "volumes": volumes, "bbox": bbox, "volume_names": names, "facevol": facevol}


def label_patches(wanted: list[str], patch_map: dict | None = None) -> tuple[list, dict, list[str]]:
    """`label` kipi: adlandırılmış seçim adı = cfg etiketi (STEP yüz adı, alt dize eşleşmesi).

    Döner: ([(yama_adı, tür, [])], {yama_adı: [etiket]}, uyarılar). Satırlar etiket uzunluğuna göre ARTAN sırada
    (daha özgül ad sonra gelip ezer); bir etiket başka bir etiketin alt dizesiyse uyarı üretilir.
    """
    pm = patch_map or {}
    items = []
    for name in wanted:
        lab = step_name(name)
        tok = patch_token(name)
        ptype = pm.get(name) or pm.get(tok) or zone_type_from_name(name)
        if ptype not in ZONE_TYPES:
            ptype = "patch" if ptype in ("periodic", "cyclic") else "wall"
        items.append((len(lab), len(items), tok, ptype, lab))
    items.sort()
    warns = []
    for a in items:
        for b in items:
            if a is not b and a[4] != b[4] and a[4] in b[4]:
                warns.append(f"'{a[4]}' etiketi '{b[4]}' içinde alt dize: '{b[4]}' yüzleri sonraki satırla ezilir "
                             f"('{a[4]}' ile eşleşen fazladan yüz varsa kontrol edin)")
    return [(t, ty, []) for _l, _i, t, ty, _lab in items], {t: [lab] for _l, _i, t, _ty, lab in items}, warns


def replay_labels(faces: dict, patches: list, labels: dict) -> tuple[dict, list[str], list[int]]:
    """polyMesher'in sıralı etiket uygulamasını (`f.name.find(lab)`, sonraki ezer) --list yüzleri üzerinde yineler.
    Döner: ({yama: [id]}, eşleşmeyen_yamalar, atanmamış_yüzler); yüzlerde etiket yoksa doğrulama yapılamaz (boş)."""
    if not any(f.get("label") for f in faces.values()):
        return {}, [], sorted(faces)
    owner: dict[int, str] = {}
    for name, _t, _ids in patches:
        for i, f in faces.items():
            if any(l in f.get("label", "") for l in labels.get(name, [])):
                owner[i] = name
    got = {n: sorted(i for i, o in owner.items() if o == n) for n, _t, _x in patches}
    return got, [n for n, ids in got.items() if not ids], sorted(i for i in faces if i not in owner)


def assign_faces(faces: dict, wanted: list[str], patch_map: dict | None = None) -> tuple[list, list[str], list[int]]:
    """Adlandırılmış seçim adlarını FACE etiketleriyle eşler.

    Döner: ([(yama_adı, tür, [yüz id])], eşleşmeyen_adlar, atanmamış_yüz_id'leri).
    Aynı yüz iki seçime düşerse ilkinde kalır (persistCAD ile aynı öncelik).
    """
    pm = patch_map or {}
    used: set[int] = set()
    out, missing = [], []
    for name in wanted:
        ids = sorted(i for i, f in faces.items() if i not in used and label_matches(f.get("label", ""), name))
        if not ids:
            missing.append(name)
            continue
        used.update(ids)
        tok = patch_token(name)
        ptype = pm.get(name) or pm.get(tok) or zone_type_from_name(name)
        if ptype not in ZONE_TYPES:
            ptype = "patch" if ptype in ("periodic", "cyclic") else "wall"
        out.append((tok, ptype, ids))
    unassigned = sorted(i for i in faces if i not in used)
    return out, missing, unassigned


# --------------------------------------------------------------------------------------------- günlük
_NUM = r"([-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?)"
_SUMMARY_RES = [
    ("points_faces_cells", re.compile(r"points\s+(\d+)\s+faces\s+(\d+)\s+\(internal\s+(\d+)\)\s+cells\s+(\d+)")),
    ("nonOrtho", re.compile(r"non-orthogonality max " + _NUM + r" avg " + _NUM)),
    ("skewness", re.compile(r"skewness max " + _NUM)),
    ("negVolumes", re.compile(r"negative volumes (\d+)")),
    ("negPyramids", re.compile(r"negative face pyramids (\d+)")),
]
_KV = re.compile(r"(\S+?)=(\S*)")


def _kv(text: str) -> dict:
    out = {}
    for k, v in _KV.findall(text):
        try:
            out[k] = float(v) if re.search(r"[.eE]", v) else int(v)
        except ValueError:
            out[k] = v
    return out


def parse_mesher_log(lines: list[str]) -> dict:
    """polyMesher stdout -> {complete, result, verdict, summary{cells,..}, polyq{}, tetq[], stages{}}.

    Biçimler pmgui/bl_log.py ve pmgui/rev_checks.py'den: `RESULT: ...` (son satır), `[POLYQ] metric=orthogonal_quality
    yon=high min= esik= esik_alti=`, `[TETQ] metric=... min=`, `points N faces N (internal N) cells N`,
    `non-orthogonality max X avg Y`, `skewness max X`, `[STAGE] ADI begin|end|skip|fail`.
    """
    ls = [l.strip() for l in lines if l.strip()]
    res = None
    for l in reversed(ls):
        if l.startswith("RESULT:"):
            res = l[len("RESULT:"):].strip()
            break
    complete = bool(ls) and ls[-1].startswith("RESULT:")
    verdict = None
    if res is not None:
        r = res.lower()
        if r.startswith("mesh valid, all quality limits met"):
            verdict = "valid"
        elif r.startswith("mesh valid"):
            verdict = "valid_limits_exceeded"
        elif "invalid" in r:
            verdict = "invalid"
        elif r.startswith(("surface mesh generated", "geometry imported")):
            verdict = "valid"
        else:
            verdict = "unknown"
    s: dict = {}
    for key, rx in _SUMMARY_RES:
        m = None
        for l in ls:
            mm = rx.search(l)
            if mm:
                m = mm
        if not m:
            continue
        g = m.groups()
        if key == "points_faces_cells":
            s.update(points=int(g[0]), faces=int(g[1]), internalFaces=int(g[2]), cells=int(g[3]))
        elif key == "nonOrtho":
            s.update(nonOrthoMax=float(g[0]), nonOrthoAvg=float(g[1]))
        elif key == "skewness":
            s["skewnessMax"] = float(g[0])
        elif key == "negVolumes":
            s["negativeVolumes"] = int(g[0])
        elif key == "negPyramids":
            s["negativeFacePyramids"] = int(g[0])
    polyq, tetq, stages, errors = {}, [], {}, []
    for l in ls:
        if l.startswith("[POLYQ]"):
            d = _kv(l[7:])
            if d.get("metric", "orthogonal_quality") == "orthogonal_quality" and "min" in d:
                polyq = d
        elif l.startswith("[TETQ]"):
            tetq.append(_kv(l[6:]))
        elif l.startswith("[STAGE]"):
            p = l.split()
            if len(p) >= 3:
                stages[p[1]] = p[2]
        elif l.lower().startswith("error"):
            errors.append(l)
    # çok bölgeli ağ: günlükte bölgeler art arda; özet satırları bütün bölgeleri verir
    rows = [m for m in (re.match(r"\[CHT\]\s+(\S+)\s+(akiskan|kati)\s+hucre (\d+), non-orthogonality en buyuk ([\d.]+), "
                                 r"skewness en buyuk ([\d.]+)", l) for l in ls) if m]
    if rows:
        s = {"cells": sum(int(m.group(3)) for m in rows), "nonOrthoMax": max(float(m.group(4)) for m in rows),
             "skewnessMax": max(float(m.group(5)) for m in rows)}
        polyq = min((d for d in map(lambda l: _kv(l[7:]), (l for l in ls if l.startswith("[POLYQ]")))
                     if d.get("metric", "orthogonal_quality") == "orthogonal_quality" and "min" in d),
                    key=lambda d: float(d["min"]), default={})
    return {"complete": complete, "result": res, "verdict": verdict, "summary": s, "polyq": polyq, "tetq": tetq,
            "stages": stages, "errors": errors}


# --------------------------------------------------------------------------------------------- pmgui (Qt'siz)
_PMGUI_CACHE: dict = {}


def load_pmgui(mesher_dir: str | Path):
    """mesher_dir'i sys.path'e ekleyip `pmgui.run_settings` / `pmgui.bl_settings` modüllerini (Qt'siz) yükler.
    Bulunamazsa None."""
    key = str(mesher_dir)
    if key in _PMGUI_CACHE:
        return _PMGUI_CACHE[key]
    mods = None
    if (Path(mesher_dir) / "pmgui" / "run_settings.py").is_file():
        if key not in sys.path:
            sys.path.insert(0, key)
        for name in [n for n in sys.modules if n == "pmgui" or n.startswith("pmgui.")]:
            if getattr(sys.modules[name], "__file__", "") and not str(sys.modules[name].__file__).startswith(key):
                del sys.modules[name]            # başka bir mesher kopyasından kalma modül
        try:
            mods = (importlib.import_module("pmgui.run_settings"), importlib.import_module("pmgui.bl_settings"))
        except Exception:  # noqa: BLE001
            mods = None
    _PMGUI_CACHE[key] = mods
    return mods


def load_boi_auto(mesher_dir: str | Path | None):
    """`pmgui/boi_auto.py` (BOI adlandırma kuralı; Qt'siz, yalnız standart kitaplık) mesher_dir'den, dosya yolundan
    yüklenir (sys.modules'teki başka bir pmgui kopyası karışmaz); bulunamazsa None."""
    if not mesher_dir:
        return None
    path = Path(mesher_dir) / "pmgui" / "boi_auto.py"
    if not path.is_file():
        return None
    key = str(path.resolve())
    if key not in _BOI_AUTO_CACHE:
        mod = None
        try:
            import importlib.util
            spec = importlib.util.spec_from_file_location(f"_wb_pm_boi_auto_{len(_BOI_AUTO_CACHE)}", path)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
        except Exception:  # noqa: BLE001
            mod = None
        _BOI_AUTO_CACHE[key] = mod
    return _BOI_AUTO_CACHE[key]


_BOI_AUTO_CACHE: dict = {}


def boi_body_volumes(lines: list[str]) -> set[int]:
    """Şablondaki `boiBody volume <id> <boyut>` katıları."""
    out = set()
    for l in lines:
        a = l.split()
        if len(a) >= 4 and a[0] == "boiBody" and a[1] == "volume":
            try:
                out.add(int(a[2]))
            except ValueError:
                pass
    return out


def apply_auto_boi(info: dict, lines: list[str], patches: list, unassigned: list[int],
                   mesher_dir: str | Path | None, step_path: str | Path | None = None) -> tuple[list[str], list, list[int], list[str]]:
    """GUI'siz zincirde BOI adlandırma kuralı (polymesher_gui._auto_boi_from_names ile aynı, pmgui.boi_auto):
    adı BOI... olan ve şablonda `boiBody volume` olarak verilmemiş katılar için `boiBody volume <id> <boyut>` satırı
    eklenir (boyut: 0.5 x maxSize, en az minSize); BOI katılarının yüzleri yamalardan ve atanmamış yüzlerden çıkar
    (akışın sınırı değiller; arka uç yüz numaralı yamada BOI yüzünü hata sayar). Son akış katısı BOI yapılmaz.
    Döner: (şablon satırları, yamalar, atanmamış yüzler, günlük iletileri)."""
    ba = load_boi_auto(mesher_dir)
    if ba is None:
        return lines, patches, unassigned, []
    have = boi_body_volumes(lines)
    vols = [int(v) for v, _ in info.get("volumes") or []]
    mx, mn = get_param(lines, "maxSize"), get_param(lines, "minSize")
    bbox = info.get("bbox")
    if bbox and len(bbox) >= 6:
        longest = max(bbox[3] - bbox[0], bbox[4] - bbox[1], bbox[5] - bbox[2])
        if not mx or mx <= 0:               # 0 / yok: arka uçtaki gibi en uzun kenar / 40 ve / 1024
            mx = longest / 40
        if not mn or mn <= 0:
            mn = longest / 1024
    names = info.get("volume_names") or {}
    logs = []
    if not names and step_path and len(vols) > 1 and hasattr(ba, "fallback_volume_names"):
        # v33.9 öncesi arka uç katı adı yazmaz: STEP metninden (katı sayısı eşitse, dosya sırasıyla)
        names = ba.fallback_volume_names(step_path, vols)
        if names:
            logs.append("NOT: katı adları STEP dosyasından okundu (arka uç ad vermedi): " +
                        ", ".join(f"{v} {n}" for v, n in sorted(names.items())))
    entries, note = ba.auto_boi_entries(names, vols, have, mx or 0.0, mn or 0.0)
    if note:
        logs.append("UYARI: " + note)
    ids = have | {int(e["body"]) for e in entries}
    bf = ba.boi_faces(info.get("facevol") or {}, ids)
    patches, removed = ba.strip_patch_faces(patches, bf)
    unassigned = [i for i in unassigned if i not in bf]
    if removed:
        logs.append("NOT: etki gövdesi yüzleri yamalardan çıkarıldı (akış sınırı değiller): " +
                    "; ".join(f"{n}: {', '.join(map(str, f))}" for n, f in removed.items()))
    if entries:
        lines = list(lines) + [ba.cfg_line(e) for e in entries]
        logs.append(ba.describe(entries))
    return lines, patches, unassigned, logs


def cfg_from_state(state: dict, mesher_dir: str | Path | None = None) -> tuple[list[str], dict]:
    """polymesher_gui durumundan (project.json / DESIGNLOOP_SAVE_TO) şablon cfg satırları + yama türü eşlemesi.

    `MainWindow._cfg_lines` mantığının geometry/patch(faces)/output/surface* dışındaki kısmı; cfg anahtarlarını
    üreten `pmgui.run_settings` / `pmgui.bl_settings` mesher_dir'den içe aktarılır (yoksa kaba yedek).
    Dönüş: (satırlar, {"patch_map": {ad: tür}, "zones": [{"name","type","faces"}]}).
    """
    s = state
    sizing, volume, layers = s.get("sizing", {}), s.get("volume", {}), s.get("layers", {})
    unit = {"mm": 1e-3, "m": 1.0, "cm": 1e-2, "in": 0.0254}.get(s.get("unit", "mm"), 1e-3)
    zones = s.get("zones", []) or []
    periodics = s.get("periodics", []) or []
    per = {p[k] for p in periodics for k in ("a", "b")}
    wall_names = [z["name"] for z in zones if z.get("type") == "wall" and z["name"] not in per]
    L = [f"scale {unit:g}", f"minSize {sizing.get('minSize', 0):g}", f"maxSize {sizing.get('maxSize', 0):g}",
         f"growthRate {sizing.get('growth', 1.2):g}", f"curvatureAngle {sizing.get('curvAngle', 18):g}",
         f"faceSizing {sizing.get('faceSizing', 'auto')}", f"faceSizeRatio {sizing.get('faceSizeRatio', 1.5):g}",
         f"featureAngle {volume.get('featureAngle', 40):g}", f"maxNonOrtho {volume.get('maxNonOrtho', 70):g}",
         f"maxSkewness {volume.get('maxSkew', 4):g}"]
    if float(volume.get("maxCellSize", 0.0) or 0.0) > 0:
        L.append(f"maxCellSize {volume['maxCellSize']:g}")
    if float(volume.get("splitAngle", 0.0) or 0.0) > 0:  # keskin kenar hücre bölme eşiği (GUI ile aynı)
        L.append(f"splitAngle {volume['splitAngle']:g}")
    mods = load_pmgui(mesher_dir) if mesher_dir else None
    if mods:
        rs, bl = mods
        L += rs.surface_cfg_lines(sizing, wall_names + [DEFAULT_PATCH])
    for p in periodics:
        if p.get("kind") == "rotational":
            L.append("periodic {a} {b} rotational {o[0]:g} {o[1]:g} {o[2]:g} {x[0]:g} {x[1]:g} {x[2]:g} {ang:g}".format(
                a=p["a"], b=p["b"], o=p["origin"], x=p["axis"], ang=p["angle"]))
        else:
            L.append("periodic {a} {b} translational {t[0]:g} {t[1]:g} {t[2]:g}".format(a=p["a"], b=p["b"], t=p["shift"]))
    for l in s.get("local", []) or []:
        if l.get("kind") == "face":
            L.append(f"faceSize {l['zone']} {l['size']:g}")
        elif l.get("kind") == "body":
            L.append(f"bodySize {l['body']} {l['size']:g}")
        else:
            src = l.get("source", "box")
            if src == "file":
                L.append(f"boiBody file \"{l['file']}\" {l['size']:g}")
            elif src == "volume":
                L.append(f"boiBody volume {int(l['body'])} {l['size']:g}")
            else:
                L.append("boi " + " ".join(f"{v:g}" for v in l["box"]) + f" {l['size']:g}")
    if mods:
        layers_n = bl.normalize_layers(layers)
        chosen = [z for z in layers_n.get("zones", []) if z in wall_names + [DEFAULT_PATCH]]
        walls_all = wall_names + [DEFAULT_PATCH]
        use = chosen or walls_all
        ll = bl.layer_cfg_lines(layers_n, ["@walls"] if set(use) == set(walls_all) else use, bool(periodics))
        L += ll
        L += rs.volume_cfg_lines(volume, sizing, layers_n, use, bool(periodics))
    L.append(f"faceTetPolish {'on' if volume.get('faceTetPolish', True) else 'off'}")
    L.append(f"renumber {'on' if volume.get('renumber', True) else 'off'}")
    L.append(f"tetAlgorithm {volume.get('tetAlgorithm', 'hxt')}")
    L.append(f"tetThreads {volume.get('tetThreads', 1)}")
    L.append(f"threads {volume.get('threads', 0)}")
    L += region_lines(s.get("regions"))
    meta = {"patch_map": {z["name"]: z["type"] for z in zones},
            "zones": [{"name": z["name"], "type": z["type"], "faces": list(z.get("faces", []))} for z in zones],
            "fluent": bool(volume.get("fluent", True))}
    return L, meta


def extract_state(data) -> dict | None:
    """DESIGNLOOP_SAVE_TO / project.json içeriğinden GUI durumunu (zones/sizing/layers/volume) çıkarır.

    Kabul edilen biçimler: durumun kendisi; {"state": {...}}; {"project": {...}}; {"format":..., "state"/"data": {...}}.
    """
    if not isinstance(data, dict):
        return None
    for cand in (data, data.get("state"), data.get("project"), data.get("data"), data.get("model")):
        if isinstance(cand, dict) and ("sizing" in cand or "zones" in cand) and ("layers" in cand or "volume" in cand):
            return cand
    return None


# --------------------------------------------------------------------------------------------- cfg -> GUI durumu
_ONOFF = {"on": True, "off": False, "1": True, "0": False, "true": True, "false": False}


def state_from_cfg(lines: list[str], base: dict | None = None) -> dict:
    """Şablon cfg satırlarından polymesher_gui proje durumu (yalnız GUI'de karşılığı olan anahtarlar).

    polyMesher arayüzü hücrenin güncel ayarlarıyla (parametre değerleri uygulanmış) açılsın diye; bilinmeyen
    anahtarlar GUI varsayılanında kalır. `base` (önceki GUI durumu) varsa üzerine yazılır."""
    st: dict = {k: (dict(v) if isinstance(v, dict) else v) for k, v in (base or {}).items()}
    sz, vol, lay = st.setdefault("sizing", {}), st.setdefault("volume", {}), st.setdefault("layers", {})

    def f(x):
        try:
            return float(x)
        except (TypeError, ValueError):
            return None

    num_map = {"minSize": (sz, "minSize"), "maxSize": (sz, "maxSize"), "growthRate": (sz, "growth"),
               "curvatureAngle": (sz, "curvAngle"), "faceSizeRatio": (sz, "faceSizeRatio"),
               "narrowFaceCells": (sz, "narrowFaceCells"), "narrowFaceSpread": (sz, "narrowFaceSpread"),
               "featureAngle": (vol, "featureAngle"), "maxNonOrtho": (vol, "maxNonOrtho"),
               "maxSkewness": (vol, "maxSkew"), "maxVolumeRatio": (vol, "maxVolumeRatio"),
               "volumeSizeScale": (vol, "volumeSizeScale"), "maxCellSize": (vol, "maxCellSize")}
    int_map = {"threads": (vol, "threads"), "tetThreads": (vol, "tetThreads")}
    for line in lines:
        t = line.split()
        if not t or t[0].startswith("#"):
            continue
        k, a = t[0], t[1:]
        if k == "scale" and a:
            st["unit"] = {1e-3: "mm", 1.0: "m", 1e-2: "cm", 0.0254: "in"}.get(f(a[0]), st.get("unit", "mm"))
        elif k in num_map and a and f(a[0]) is not None:
            d, key = num_map[k]
            d[key] = f(a[0])
        elif k in int_map and a and f(a[0]) is not None:
            d, key = int_map[k]
            d[key] = int(f(a[0]))
        elif k == "faceSizing" and a:
            sz["faceSizing"] = a[0]
        elif k == "gapCells" and a and f(a[0]) is not None:
            sz["gapCells"] = f(a[0])
        elif k == "tetAlgorithm" and a:
            vol["tetAlgorithm"] = a[0]
        elif k in ("faceTetPolish", "renumber", "planarFaces", "edgeMerge", "smallFace", "cadFeatures") and a and a[0] in _ONOFF:
            vol[k] = _ONOFF[a[0]]
        elif k == "featureEdges" and a:
            vol["featureEdges"] = a[0]
        elif k == "meshFormat" and a:
            vol["meshFormat"] = a[0]
        elif k == "layers":
            d = parse_layers(line)
            lay["enabled"] = True
            if d["n"] is not None and f(d["n"]) is not None:
                lay["n"] = int(f(d["n"]))
            if d["growth"] is not None and f(d["growth"]) is not None:
                lay["growth"] = f(d["growth"])
            if d["mode"] in ("transition", "firstHeight", "firstHeightRel", "aspectRatio") and d["thick"] and f(d["thick"][0]) is not None:
                lay["mode"] = d["mode"]
                lay[d["mode"]] = f(d["thick"][0])
            elif d["mode"] == "lastRatio" and len(d["thick"]) >= 2 and None not in (f(d["thick"][0]), f(d["thick"][1])):
                # GUI (pmgui/bl_settings.py): `lastRatio <firstHeight> <transition>`
                lay["mode"] = "lastRatio"
                lay["firstHeight"], lay["transition"] = f(d["thick"][0]), f(d["thick"][1])
            if d["patches"]:
                lay["zones"] = [p for p in d["patches"] if not p.startswith("@")]
        elif k == "layerMethod" and a:
            lay["layerMethod"] = a[0]
        elif k == "layerThickness" and a:
            lay["thickness"] = a[0]
        elif k == "layerKeepFirstHeight" and a:
            lay["keepFirstHeight"] = a[0] != "off"
            if a[0] in ("on", "grow"):
                lay["keepFirstMode"] = a[0]
        elif k == "layerOffsetCorrection" and a and a[0] in _ONOFF:
            lay["offsetCorrection"] = _ONOFF[a[0]]
        elif k == "layerTermination" and a:
            lay["termination"] = a[0]
    reg = regions_of(lines)
    if reg or (st.get("regions") or {}).get("on"):
        keep = ("name", "type", "volumes", "maxSize", "thicknessCells")
        st["regions"] = {"on": bool(reg), "tol": f((get_key(lines, "regionTolerance") or [0])[0]) or 0.0,
                         "list": [{k: r[k] for k in keep} for r in reg] or list(st["regions"].get("list") or [])}
        # GUI'nin henüz onaylanmamış önerisi cfg'den değiştirilmediyse öneri olarak kalır
        old = (base or {}).get("regions") or {}
        same = [[(r["name"], r["type"], list(r["volumes"])) for r in x or []] for x in (reg, old.get("list"))]
        if reg and old.get("pending") and same[0] == same[1]:
            st["regions"]["pending"] = True
    return st


def state_from_run_cfg(lines: list[str], base: dict | None = None,
                       patches: list[tuple[str, str, list[int]]] | None = None) -> dict:
    """KOŞULAN cfg'den (mesh.cfg: build_cfg çıktısı) polymesher_gui proje durumu: state_from_cfg'nin skaler
    ayarlarına ek olarak bölgeler (patch), yerel boyutlar (faceSize, bodySize, boi, boiBody), periyodikler ve
    katmanların açık/kapalı olduğu. İzleme penceresi koşan işin TÜM ayarlarını göstersin diye
    (mesh_polymesher.watch). `patches` [(ad, tür, [yüz no])] verilirse bölgeler oradan alınır (label ile yazılan
    yamaların yüz numaraları cfg'de yoktur); verilmezse cfg'deki `patch ... faces ...` satırlarından.
    cfg'de karşılığı olmayan anahtarlar `base`'den (önceki GUI durumu) kalır; BOI adları kutusu aynı olan
    `base` girdisinden alınır."""
    clean = [ln.split("#", 1)[0].rstrip() for ln in lines]
    clean = [ln for ln in clean if ln.strip()]
    st = state_from_cfg(clean, base)

    def f(x):
        try:
            return float(x)
        except (TypeError, ValueError):
            return None

    base_local = list((base or {}).get("local") or [])
    zones, periodics, local = [], [], []
    has_layers = False
    for ln in clean:
        t = ln.split()
        k, a = t[0], t[1:]
        if k == "patch" and a and patches is None:
            z = {"name": a[0], "type": "wall", "faces": []}
            mode = None
            for w in a[1:]:
                if w in ("type", "faces", "label"):
                    mode = w
                elif mode == "type":
                    z["type"] = w
                elif mode == "faces" and f(w) is not None:
                    z["faces"].append(int(f(w)))
            zones.append(z)
        elif k == "periodic" and len(a) >= 3:
            sp = {"a": a[0], "b": a[1], "kind": a[2]}
            v = [f(x) for x in a[3:] if f(x) is not None]
            if a[2] == "rotational" and len(v) >= 7:
                sp.update(origin=v[0:3], axis=v[3:6], angle=v[6], shift=[0.0, 0.0, 0.0])
            elif a[2] == "translational" and len(v) >= 3:
                sp.update(shift=v[0:3], origin=[0.0, 0.0, 0.0], axis=[0.0, 0.0, 1.0], angle=0.0)
            periodics.append(sp)
        elif k == "faceSize" and len(a) >= 2 and f(a[1]) is not None:
            local.append({"kind": "face", "zone": a[0], "size": f(a[1])})
        elif k == "bodySize" and len(a) >= 2 and f(a[0]) is not None and f(a[1]) is not None:
            local.append({"kind": "body", "body": int(f(a[0])), "size": f(a[1])})
        elif k == "boi" and len(a) >= 7 and all(f(x) is not None for x in a[:7]):
            box = [f(x) for x in a[:6]]
            item = {"kind": "boi", "source": "box", "box": box, "size": f(a[6])}
            for b in base_local:
                if b.get("kind") == "boi" and b.get("name") and b.get("box") and \
                        all(abs(float(p) - q) <= 1e-9 * max(1.0, abs(q)) for p, q in zip(b["box"], box)):
                    item["name"] = b["name"]
                    break
            local.append(item)
        elif k == "boiBody" and len(a) >= 3:
            if a[0] == "volume" and f(a[1]) is not None and f(a[-1]) is not None:
                local.append({"kind": "boi", "source": "volume", "body": int(f(a[1])), "size": f(a[-1])})
            elif a[0] == "file" and f(a[-1]) is not None:
                local.append({"kind": "boi", "source": "file", "file": " ".join(a[1:-1]).strip('"'),
                              "size": f(a[-1])})
        elif k == "layers":
            has_layers = True
    if patches is not None:
        zones = [{"name": n, "type": t, "faces": sorted(int(i) for i in ids)} for n, t, ids in patches]
    else:   # `label` ile yazılan yamaların yüz numarası cfg'de yok: aynı adlı önceki bölgeninkiler
        prev = {z.get("name"): z for z in ((base or {}).get("zones") or []) if isinstance(z, dict)}
        for z in zones:
            if not z["faces"] and z["name"] in prev:
                z["faces"] = list(prev[z["name"]].get("faces") or [])
    if zones:
        st["zones"] = zones
    st["periodics"] = periodics
    st["local"] = local
    st.setdefault("layers", {})["enabled"] = has_layers
    return st
