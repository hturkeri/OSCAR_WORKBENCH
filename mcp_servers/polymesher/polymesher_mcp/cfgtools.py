"""cfg okuma / doğrulama / üretim / düzenleme / karşılaştırma (WP3).

Kural kaynağı motorun ``readConfig`` fonksiyonudur (``polyMesher.cpp``): her kural, motorun o anahtarda
atacağı hataya ya da belgelenmiş bir sınıra dayanır. Qt ve ``mcp`` içe aktarılmaz; yollar ``Sandbox`` ile denetlenir.

Genel API (hepsi saf Python, JSON'a çevrilebilir sonuç döndürür):
``parse_cfg_text``, ``file_refs``, ``validate``, ``effective_cfg_text``, ``create_cfg_text``, ``edit_cfg_text``,
``diff_cfg_text``.
"""
from __future__ import annotations

import math
import re
from pathlib import Path
from typing import Any

try:  # WP1
    from .errors import PmMcpError
except ImportError:  # pragma: no cover
    class PmMcpError(Exception):  # type: ignore[no-redef]
        def __init__(self, message_tr: str = "", **_kw: Any) -> None:
            super().__init__(message_tr)
            self.message_tr = message_tr

from . import keyref

# tek satırda tekrarlanabilen anahtarlar: bunlarda "birden çok kez" notu verilmez
REPEATABLE = {"patch", "faceSize", "bodySize", "boi", "boiBody", "periodic", "layers", "output", "keepStages", "region"}
THREAD_KEYS = ("threads", "tetThreads", "surfaceThreads")
DEFAULT_PATCH_NAME = "walls"
KNOWN_PATCH_TYPES = ("wall", "inlet", "outlet", "symmetry", "patch", "cyclic")

# GUI'nin yeni geometri için yazdığı başlangıç cfg'si (polymesher_gui NEW_GEOMETRY_PROFILE + _cfg_lines tabanı)
GUI_NEW_GEOMETRY_TEMPLATE = """# polyMesher GUI yeni geometri profili (NEW_GEOMETRY_PROFILE)
scale 0.001
growthRate 1.2
curvatureAngle 18
faceSizing local
faceSizeRatio 1.5
featureAngle 40
maxNonOrtho 70
maxSkewness 4
threads 0
narrowFaceCells 1
layerMethod first
layerThickness local
layerKeepFirstHeight off
layerOffsetCorrection off
layerTermination full
layers n 3 growth 1.2 transition 0.272 patches @walls
maxVolumeRatio 20
volumeSizeScale 0.8
faceTetPolish on
renumber on
tetAlgorithm hxt
tetThreads 1
"""
DEFAULT_LAYERS_LINE = "layers n 3 growth 1.2 transition 0.272 patches @walls"


# ------------------------------------------------------------------------------------------------ yardımcılar
def _err_msg(exc: Exception) -> str:
    return getattr(exc, "message_tr", None) or str(exc)


def _mesher_cfg(mesher_dir: Path | None = None):
    """``mesher_cfg`` modülü: önce pmlib, olmazsa mesher_dir'den dosya yoluyla."""
    try:
        from . import pmlib
        return pmlib.mesher_cfg()
    except Exception as first:  # noqa: BLE001
        import importlib.util
        import sys
        cands: list[Path] = []
        if mesher_dir is not None:
            md = Path(mesher_dir).resolve()
            for up in (md.parent.parent, md.parent, md):
                cands.append(up / "workbench" / "engines" / "mesher_cfg.py")
        for c in cands:
            if c.is_file():
                name = "pm_mcp_mesher_cfg_wp3"
                if name in sys.modules:
                    return sys.modules[name]
                spec = importlib.util.spec_from_file_location(name, c)
                mod = importlib.util.module_from_spec(spec)  # type: ignore[arg-type]
                sys.modules[name] = mod
                spec.loader.exec_module(mod)  # type: ignore[union-attr]
                return mod
        raise PmMcpError(f"mesher_cfg.py yüklenemedi: {_err_msg(first)}") from first


def _split_text(text: str) -> list[str]:
    return (text or "").replace("\r\n", "\n").replace("\r", "\n").split("\n")


def _scan(text: str) -> list[dict[str, Any]]:
    """Anlamlı satırlar: {no, key, rest, raw}. Yorum (# sonrası) motorun yaptığı gibi atılır."""
    out: list[dict[str, Any]] = []
    for no, raw in enumerate(_split_text(text), 1):
        code = raw.split("#", 1)[0]
        s = code.strip()
        if not s:
            continue
        parts = s.split(None, 1)
        out.append({"no": no, "key": parts[0], "rest": parts[1].strip() if len(parts) > 1 else "", "raw": raw})
    return out


def _num(tok: str) -> float:
    """C++ ``s >> double`` gibi: sonlu sayı; nan/inf kabul edilmez."""
    v = float(tok)
    if not math.isfinite(v):
        raise ValueError(tok)
    return v


def _fmt_num(v: float) -> str:
    return format(v, ".12g")


def _tokens_boi_body(line_code: str) -> list[str] | None:
    """boiBody satırının tırnaklı simgeleri (motordaki ayrıştırıcıyla aynı); kapanmayan tırnakta None."""
    tok: list[str] = []
    i, n = 0, len(line_code)
    while i < n:
        if line_code[i].isspace():
            i += 1
            continue
        if line_code[i] == '"':
            e = line_code.find('"', i + 1)
            if e < 0:
                return None
            tok.append(line_code[i + 1:e])
            i = e + 1
        else:
            j = i
            while j < n and not line_code[j].isspace():
                j += 1
            tok.append(line_code[i:j])
            i = j
    return tok


def _unquote_rest(rest: str) -> str:
    v = rest.strip()
    if len(v) >= 2 and v[0] == '"' and v[-1] == '"':
        v = v[1:-1]
    return v


# ------------------------------------------------------------------------------------------------ ayrıştırma
class _Problems(list):
    def add(self, no: int, key: str, msg: str, level: str = "error", code: str | None = None) -> None:
        d = {"line": no, "key": key, "message_tr": msg}
        if code:
            d["code"] = code
        self.append((level, d))


def _parse_layers_line(toks: list[str], st: dict[str, Any], prob: _Problems, no: int) -> None:
    i, in_patches = 0, False

    def need(n: int, what: str) -> list[float] | None:
        nonlocal i
        vals: list[float] = []
        for k in range(n):
            if i + 1 + k >= len(toks):
                prob.add(no, "layers", f"layers: '{what}' için sayı bekleniyor.", code="number_expected")
                i = len(toks)
                return None
            try:
                vals.append(_num(toks[i + 1 + k]))
            except ValueError:
                prob.add(no, "layers", f"layers: '{what}' için sayı bekleniyor, '{toks[i + 1 + k]}' bulundu.", code="number_expected")
                i += 1 + n
                return None
        i += 1 + n
        return vals

    st["given"] = True
    while i < len(toks):
        w = toks[i]
        if w == "n":
            v = need(1, "n")
            if v:
                st["n_raw"] = v[0]
                st["n"] = int(v[0])
            in_patches = False
        elif w == "growth":
            v = need(1, "growth")
            if v:
                st["growth"] = v[0]
            in_patches = False
        elif w == "transition":
            v = need(1, "transition")
            if v:
                st.update(transition=v[0], mode="transition", first_height=-1.0)
            in_patches = False
        elif w == "firstHeight":
            v = need(1, "firstHeight")
            if v:
                st.update(first_height=v[0], mode="firstHeight")
            in_patches = False
        elif w == "firstHeightRel":
            v = need(1, "firstHeightRel")
            if v:
                st.update(first_height_rel=v[0], mode="firstHeightRel", first_height=-1.0)
            in_patches = False
        elif w == "aspectRatio":
            v = need(1, "aspectRatio")
            if v:
                st.update(aspect=v[0], mode="aspectRatio", first_height=-1.0)
            in_patches = False
        elif w == "lastRatio":
            v = need(2, "lastRatio")
            if v:
                st.update(last_h1=v[0], transition=v[1], mode="lastRatio", first_height=-1.0)
            in_patches = False
        elif w == "patches":
            in_patches = True
            i += 1
        elif in_patches:
            st["patches"].append(w)
            i += 1
        else:
            prob.add(no, "layers", f"layers: beklenmeyen '{w}' (n, growth, firstHeight|firstHeightRel|aspectRatio|"
                     "transition|lastRatio, patches).",
                     code="unexpected_token")
            i += 1


def _new_layers_state() -> dict[str, Any]:
    return {"given": False, "n": 0, "n_raw": 0.0, "growth": 1.2, "mode": "transition", "transition": 0.272,
            "first_height": -1.0, "first_height_rel": -1.0, "aspect": -1.0, "last_h1": -1.0, "patches": []}


def _layers_public(st: dict[str, Any]) -> dict[str, Any] | None:
    if not st["given"]:
        return None
    mode = st["mode"]
    if mode == "firstHeight":
        value: Any = st["first_height"]
    elif mode == "firstHeightRel":
        value = st["first_height_rel"]
    elif mode == "aspectRatio":
        value = st["aspect"]
    elif mode == "lastRatio":
        value = [st["last_h1"], st["transition"]]
    else:
        value = st["transition"]
    return {"n": st["n"], "growth": st["growth"], "mode": mode, "value": value, "patches": list(st["patches"])}


def _parse_all(text: str) -> tuple[dict[str, Any], _Problems, dict[str, Any]]:
    """(public parsed, problems, internal) - internal: layers durumu, gapCells yamaları vb."""
    prob = _Problems()
    lines = _scan(text)
    pub_lines: list[dict[str, Any]] = []
    keys: dict[str, str] = {}
    patches: list[dict[str, Any]] = []
    periodics: list[dict[str, Any]] = []
    outputs: dict[str, str | None] = {"openfoam": None, "fluent": None}
    lay = _new_layers_state()
    internal: dict[str, Any] = {"gap_patches": [], "face_sizes": [], "boi_bodies": [], "keep_stages": []}
    default_patch = DEFAULT_PATCH_NAME
    for L in lines:
        key, rest, no = L["key"], L["rest"], L["no"]
        toks = rest.split()
        pub_lines.append({"no": no, "key": key, "args": toks, "raw": L["raw"]})
        keys[key] = rest
        try:
            if key == "patch":
                if not toks:
                    prob.add(no, key, "patch: yama adı eksik.", code="patch_name")
                    continue
                p: dict[str, Any] = {"name": toks[0], "type": "wall", "faces": [], "labels": [], "near": [], "line": no}
                mode = ""
                i = 1
                while i < len(toks):
                    w = toks[i]
                    if w == "type":
                        p["type"] = toks[i + 1] if i + 1 < len(toks) else p["type"]
                        i += 2
                    elif w in ("faces", "label"):
                        mode = w
                        i += 1
                    elif w == "near":
                        try:
                            p["near"].append([_num(toks[i + 1]), _num(toks[i + 2]), _num(toks[i + 3])])
                        except (IndexError, ValueError):
                            prob.add(no, key, "patch ... near: üç sayı (x y z) bekleniyor.", code="number_expected")
                        i += 4
                    elif mode == "faces":
                        try:
                            p["faces"].append(int(w))
                        except ValueError:
                            prob.add(no, key, f"patch {p['name']}: yüz numarası tamsayı olmalı, '{w}' bulundu.", code="face_id")
                        i += 1
                    elif mode == "label":
                        p["labels"].append(w)
                        i += 1
                    else:
                        prob.add(no, key, f"patch {p['name']}: beklenmeyen '{w}' (type, faces, label ya da near ile devam edin).",
                                 code="unexpected_token")
                        i += 1
                patches.append(p)
            elif key == "defaultPatch":
                if toks:
                    default_patch = toks[0]
            elif key == "periodic":
                if len(toks) < 3:
                    prob.add(no, key, "periodic: <A> <B> rotational|translational ... bekleniyor.", code="periodic_syntax")
                    continue
                d: dict[str, Any] = {"a": toks[0], "b": toks[1], "kind": toks[2], "line": no}
                try:
                    if toks[2] == "rotational":
                        v = [_num(t) for t in toks[3:10]]
                        if len(v) < 7:
                            raise ValueError("kısa")
                        d.update(origin=v[0:3], axis=v[3:6], angle=v[6])
                    elif toks[2] == "translational":
                        v = [_num(t) for t in toks[3:6]]
                        if len(v) < 3:
                            raise ValueError("kısa")
                        d.update(shift=v)
                    else:
                        prob.add(no, key, "periodic: 'rotational' ya da 'translational' bekleniyor.", code="periodic_syntax")
                except ValueError:
                    need = "ox oy oz ax ay az açı" if toks[2] == "rotational" else "dx dy dz"
                    prob.add(no, key, f"periodic {toks[2]}: sayılar bekleniyor ({need}).", code="number_expected")
                periodics.append(d)
            elif key == "layers":
                _parse_layers_line(toks, lay, prob, no)
            elif key == "output":
                if not toks or toks[0] not in ("openfoam", "fluent"):
                    prob.add(no, key, "output: 'openfoam <klasör>' ya da 'fluent <dosya>' bekleniyor.", code="output_syntax")
                else:
                    outputs[toks[0]] = toks[1] if len(toks) > 1 else None
            elif key == "gapCells":
                if "patches" in toks:
                    internal["gap_patches"] += toks[toks.index("patches") + 1:]
            elif key == "faceSize":
                if len(toks) >= 2:
                    internal["face_sizes"].append((no, toks[0]))
            elif key == "keepStages":
                internal["keep_stages"] += toks
        except Exception as exc:  # noqa: BLE001 - ayrıştırıcı hiçbir zaman atmamalı
            prob.add(no, key, f"satır ayrıştırılamadı: {exc}", code="parse")
    pub: dict[str, Any] = {
        "lines": pub_lines, "keys": keys,
        "geometry": keys.get("geometry", "").split()[0] if keys.get("geometry", "").split() else None,
        "scale": None, "outputs": outputs,
        "patches": [{"name": p["name"], "type": p["type"], "faces": p["faces"], "labels": p["labels"]}
                    for p in patches],
        "default_patch": default_patch, "periodics": periodics, "layers": _layers_public(lay),
        "unknown_keys": [],
    }
    if "scale" in keys:
        try:
            pub["scale"] = _num(keys["scale"].split()[0])
        except (ValueError, IndexError):
            pub["scale"] = None
    internal["layers_state"] = lay
    internal["patch_defs"] = patches
    return pub, prob, internal


def parse_cfg_text(text: str, catalog: dict[str, Any] | None = None) -> dict[str, Any]:
    """cfg metnini yapılandırılmış hâle getirir (``read_cfg`` çıktısının metin dışındaki kısmı).

    ``catalog`` verilirse ``unknown_keys`` doldurulur (motorun tanımadığı anahtarlar)."""
    pub, _prob, _int = _parse_all(text)
    if catalog is not None:
        idx = keyref.index(catalog)
        seen: list[str] = []
        for L in pub["lines"]:
            e = idx.get(L["key"])
            if (e is None or e["recognised_by"] == "doc_only") and L["key"] not in seen:
                seen.append(L["key"])
        pub["unknown_keys"] = seen
    return pub


def _region_def(toks: list[str], error: Any) -> dict[str, Any] | None:
    """``region <ad> fluid|solid volumes <no ...> [minSize|maxSize|maxCellSize h] [thicknessCells n]`` -> sözlük;
    sözdizimi hatalıysa None (``error(mesaj)`` verilirse çağrılır).  Kural: polyMesher.cpp readConfig 'region'."""
    def bad(m: str) -> None:
        if error is not None:
            error("region: " + m)

    if len(toks) < 2 or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*", toks[0]) or toks[0] in ("polyMesh", "region0"):
        return bad("bölge adı harfle başlamalı, yalnız harf, rakam ve _ içermeli.")
    if toks[1] not in ("fluid", "solid"):
        return bad(f"{toks[0]}: tür 'fluid' ya da 'solid' olmalı, '{toks[1]}' bulundu.")
    r: dict[str, Any] = {"name": toks[0], "type": toks[1], "volumes": []}
    i, vol = 2, False
    while i < len(toks):
        w = toks[i]
        if w == "volumes":
            vol = True
        elif w in ("minSize", "maxSize", "maxCellSize", "thicknessCells"):
            vol = False
            i += 1
            try:
                x = _num(toks[i])
            except (IndexError, ValueError):
                return bad(f"{r['name']}: {w} için sayı bekleniyor.")
            if w == "thicknessCells" and (r["type"] != "solid" or not 2 <= x <= 50 or x != int(x)):
                return bad(f"{r['name']}: thicknessCells yalnız katı bölgede, 2 .. 50 arası tamsayı.")
            if not x > 0:
                return bad(f"{r['name']}: {w} > 0 olmalı.")
            r[w] = x
        elif vol and w.isdigit():
            r["volumes"].append(int(w))
        else:
            return bad(f"{r['name']}: beklenmeyen '{w}'.")
        i += 1
    if not r["volumes"]:
        return bad(f"{r['name']}: 'volumes <no ...>' yok (numaralar: inspect_geometry).")
    return r


# ------------------------------------------------------------------------------------------------ dosya başvuruları
def _ref(role: str, raw: str, mode: str, cfg_dir: Path, line: int) -> dict[str, Any]:
    p = Path(raw).expanduser()
    res = p if p.is_absolute() else Path(cfg_dir) / p
    return {"role": role, "raw": raw, "resolved": str(res), "mode": mode, "exists": res.exists(), "allowed": None,
            "line": line}


def file_refs(parsed: dict[str, Any], cfg_dir: Path, sandbox: Any = None) -> list[dict[str, Any]]:
    """cfg'nin işaret ettiği dosyalar: okunan (geometry, boiBody file, surfaceLoad) ve yazılan (output openfoam/fluent,
    surfaceSave, surfaceOnly, blRecord, runRecord, capRecord). ``off`` değerleri atlanır. ``sandbox`` verilirse
    ``allowed`` (kök denetimi) doldurulur."""
    refs: list[dict[str, Any]] = []
    for L in parsed["lines"]:
        key, no = L["key"], L["no"]
        code = L["raw"].split("#", 1)[0]
        parts = code.strip().split(None, 1)
        rest = parts[1].strip() if len(parts) > 1 else ""
        toks = L["args"]
        if key == "geometry" and toks:
            refs.append(_ref("geometry", toks[0], "r", cfg_dir, no))
        elif key == "boiBody":
            tk = _tokens_boi_body(code)
            if tk and len(tk) == 4 and tk[1] == "file" and tk[2]:
                refs.append(_ref("boiBody_file", tk[2], "r", cfg_dir, no))
        elif key == "surfaceLoad" and rest:
            refs.append(_ref("surfaceLoad", _unquote_rest(rest), "r", cfg_dir, no))
        elif key == "surfaceSave" and rest:
            refs.append(_ref("surfaceSave", _unquote_rest(rest), "w", cfg_dir, no))
        elif key == "output" and len(toks) >= 2 and toks[0] in ("openfoam", "fluent"):
            refs.append(_ref(f"output_{toks[0]}", toks[1], "w", cfg_dir, no))
        elif key in ("surfaceOnly", "blRecord", "runRecord", "capRecord") and toks:
            if toks[0].lower() != "off" or key == "surfaceOnly":
                refs.append(_ref(key, toks[0], "w", cfg_dir, no))
    if sandbox is not None:
        for r in refs:
            try:
                sandbox.resolve(r["raw"], base=Path(cfg_dir), write=(r["mode"] == "w"))
                r["allowed"] = True
            except Exception:  # noqa: BLE001
                r["allowed"] = False
    return refs


# ------------------------------------------------------------------------------------------------ doğrulama
def _check_generic(e: dict[str, Any], key: str, toks: list[str], no: int, out: list[tuple[str, dict]]) -> None:
    """Katalogdaki türe göre (onoff / enum / number / int) denetim."""
    P = _Problems()
    typ = e["type"]
    if typ in ("onoff", "enum"):
        if not toks:
            P.add(no, key, f"{key}: değer eksik ({' | '.join(e['values'])}).", code="value_missing")
        else:
            v = toks[0].lower() if key == "meshFormat" else toks[0]
            if v not in e["values"]:
                P.add(no, key, f"{key}: '{toks[0]}' geçersiz; {' | '.join(e['values'])} olmalı.", code="enum")
            elif len(toks) > 1:
                P.add(no, key, f"{key}: fazladan değer yok sayılır ('{' '.join(toks[1:])}').", "warning", "extra_tokens")
    elif typ in ("number", "int"):
        if not toks:
            P.add(no, key, f"{key}: sayı eksik.", code="number_expected")
        else:
            try:
                v = _num(toks[0])
            except ValueError:
                P.add(no, key, f"{key}: sayı bekleniyor, '{toks[0]}' bulundu.", code="number_expected")
            else:
                if typ == "int" and v != int(v):
                    P.add(no, key, f"{key}: tamsayı beklenir, ondalık kısım atılır ({toks[0]}).", "warning", "int_truncated")
                lo, hi = e.get("min"), e.get("max")
                lx, hx = e.get("min_exclusive"), e.get("max_exclusive")
                bad = False
                if lo is not None and (v <= lo if lx else v < lo):
                    bad = True
                if hi is not None and (v >= hi if hx else v > hi):
                    bad = True
                if bad:
                    a = ("(" if lx else "[") + (str(lo) if lo is not None else "-∞") + ", " + \
                        (str(hi) if hi is not None else "∞") + (")" if hx else "]")
                    extra = ""
                    if key == "growthRate":
                        extra = " (hedef uzunluk sınırdan uzaklaşırken küçülemez)"
                    P.add(no, key, f"{key}: {toks[0]} aralık dışında; {a} içinde olmalı{extra}.", code="range")
                elif len(toks) > 1:
                    P.add(no, key, f"{key}: fazladan değer yok sayılır ('{' '.join(toks[1:])}').", "warning", "extra_tokens")
    out.extend(P)


def _check_special(key: str, toks: list[str], no: int, line_code: str, P: _Problems) -> bool:
    """Karmaşık sözdizimli anahtarlar. True: işlendi (genel denetim atlanır)."""
    def isnum(t: str) -> bool:
        try:
            _num(t)
            return True
        except ValueError:
            return False

    if key == "geometry":
        if not toks:
            P.add(no, key, "geometry: dosya adı eksik.", code="value_missing")
        elif len(toks) > 1:
            P.add(no, key, "geometry: yalnız ilk simge okunur (boşluklu yol kullanılamaz): "
                           f"'{toks[0]}' alınacak, '{' '.join(toks[1:])}' atılır.", code="geometry_spaces")
        return True
    if key in ("surfaceOnly", "blRecord", "runRecord", "capRecord", "defaultPatch"):
        if not toks:
            P.add(no, key, f"{key}: değer eksik.", code="value_missing")
        elif len(toks) > 1:
            P.add(no, key, f"{key}: yalnız ilk simge okunur ('{toks[0]}').", "warning", "extra_tokens")
        return True
    if key in ("surfaceSave", "surfaceLoad"):
        if not toks:
            P.add(no, key, f"{key}: dosya adı eksik.", code="value_missing")
        return True
    if key == "output":
        if not toks or toks[0] not in ("openfoam", "fluent"):
            pass  # ayrıştırma aşamasında bildirildi
        elif len(toks) < 2:
            P.add(no, key, f"output {toks[0]}: yol eksik.", "warning", "value_missing")
        return True
    if key == "patch":
        return True  # ayrıştırma aşamasında denetlendi
    if key == "periodic":
        return True
    if key == "layers":
        return True
    if key == "gapCells":
        if not toks or not isnum(toks[0]):
            P.add(no, key, "gapCells: <N> [patches <duvar yaması> ...] bekleniyor.", code="number_expected")
        else:
            if _num(toks[0]) < 0:
                P.add(no, key, "gapCells: N >= 0 olmalı (0 = kapalı).", code="range")
            if len(toks) > 1 and toks[1] != "patches":
                P.add(no, key, "gapCells: <N> [patches <duvar yaması> ...] biçiminde olmalı.", code="syntax")
        return True
    if key == "narrowFaceSpread":
        if not toks or not isnum(toks[0]):
            P.add(no, key, "narrowFaceSpread: <n> [aspect <A>] [maxGrowth <g>] bekleniyor.", code="number_expected")
            return True
        n = _num(toks[0])
        if not (n >= 0) or n != math.floor(n) or n > 100:
            P.add(no, key, "narrowFaceSpread: n = 0 (kapalı) ya da 1..100 arası tamsayı olmalı.", code="range")
        i = 1
        while i < len(toks):
            w = toks[i]
            if w in ("aspect", "maxGrowth") and i + 1 < len(toks) and isnum(toks[i + 1]):
                if _num(toks[i + 1]) < 1:
                    P.add(no, key, f"narrowFaceSpread ... {w}: değer >= 1 olmalı.", code="range")
                i += 2
            else:
                P.add(no, key, f"narrowFaceSpread <n> [aspect <A>] [maxGrowth <g>]: bilinmeyen sözcük '{w}'.", code="syntax")
                break
        return True
    if key == "layerConstant":
        form = "layerConstant on|off [lastRatio <oran>] [maxGrowth <g>] [sharpEdges drop|keep]"
        if not toks or toks[0] not in ("on", "off"):
            P.add(no, key, f"{form} bekleniyor.", code="enum")
            return True
        i = 1
        while i < len(toks):
            w = toks[i]
            v = toks[i + 1] if i + 1 < len(toks) else ""
            if w in ("lastRatio", "maxGrowth"):
                if not isnum(v):
                    P.add(no, key, f"layerConstant {w}: sayı bekleniyor.", code="number_expected")
                    break
            elif w == "sharpEdges":
                if v not in ("drop", "keep"):
                    P.add(no, key, "layerConstant sharpEdges: drop | keep olmalı.", code="enum")
                    break
            else:
                P.add(no, key, f"{form}: bilinmeyen sözcük '{w}'.", code="syntax")
                break
            i += 2
        return True
    if key == "layerThicknessSmooth":
        if not toks:
            P.add(no, key, "layerThicknessSmooth: <eğim>|off [up <f>] bekleniyor.", code="value_missing")
        elif toks[0] != "off":
            if not isnum(toks[0]) or _num(toks[0]) < 0:
                P.add(no, key, "layerThicknessSmooth: eğim >= 0 bir sayı ya da off olmalı.", code="range")
            if len(toks) > 1:
                if toks[1] != "up" or len(toks) < 3 or not isnum(toks[2]) or _num(toks[2]) < 1:
                    P.add(no, key, "layerThicknessSmooth <eğim> [up <f >= 1>] biçiminde olmalı.", code="syntax")
        return True
    if key == "layerNarrowEdges":
        if not toks:
            P.add(no, key, "layerNarrowEdges: <lambda>|off bekleniyor.", code="value_missing")
        elif toks[0] != "off" and (not isnum(toks[0]) or _num(toks[0]) < 0):
            P.add(no, key, "layerNarrowEdges: lambda >= 0 bir sayı ya da off olmalı.", code="range")
        return True
    if key == "layerJunctionThinning":
        if not toks or toks[0] not in ("on", "off", "auto"):
            P.add(no, key, "layerJunctionThinning: auto|on|off [end e] [passes n] [factor f] [rings r] bekleniyor.", code="enum")
            return True
        i = 1
        while i < len(toks):
            w = toks[i]
            if i + 1 >= len(toks) or not isnum(toks[i + 1]):
                P.add(no, key, f"layerJunctionThinning: '{w}' sonrasında değer eksik.", code="number_expected")
                break
            x = _num(toks[i + 1])
            ok = ((w == "factor" and 0 < x < 1) or (w == "passes" and 1 <= x <= 10) or (w == "rings" and 0 <= x <= 10)
                  or (w == "end" and 0 <= x < 1))
            if not ok:
                P.add(no, key, "layerJunctionThinning: factor (0,1), passes 1..10, rings 0..10, end [0,1) aralığında olmalı.",
                      code="range")
                break
            i += 2
        return True
    if key == "surfaceGrowth":
        if not toks:
            P.add(no, key, "surfaceGrowth: <g>|off bekleniyor.", code="value_missing")
        elif toks[0] != "off" and (not isnum(toks[0]) or _num(toks[0]) < 1):
            P.add(no, key, "surfaceGrowth: uzunluk oranı >= 1 olmalı ya da off.", code="range")
        return True
    if key == "maxVolumeRatio":
        if not toks:
            P.add(no, key, "maxVolumeRatio: <tau>|off bekleniyor.", code="value_missing")
        elif toks[0] != "off":
            if not isnum(toks[0]):
                P.add(no, key, "maxVolumeRatio: sayı ya da off bekleniyor.", code="number_expected")
            else:
                v = _num(toks[0])
                if v != 0 and not v > 1:
                    P.add(no, key, "maxVolumeRatio: komşu hacim oranı >= 1 olduğundan sınır 1'den büyük olmalı (ya da 0 / off).",
                          code="range")
        return True
    if key == "keepStages":
        for w in toks:
            if w not in ("bl", "tet", "none"):
                P.add(no, key, f"keepStages: bl | tet | none bekleniyor, '{w}' bulundu.", code="enum")
        return True
    if key == "faceSize":
        if len(toks) < 2 or not isnum(toks[1]):
            P.add(no, key, "faceSize <yama> <boyut> bekleniyor.", code="syntax")
        return True
    if key == "bodySize":
        if len(toks) < 2 or not isnum(toks[0]) or not isnum(toks[1]):
            P.add(no, key, "bodySize <hacim-no> <boyut> bekleniyor.", code="syntax")
        return True
    if key == "region":
        _region_def(toks, lambda m: P.add(no, key, m, code="region_syntax"))
        return True
    if key == "boi":
        if len(toks) < 7 or not all(isnum(t) for t in toks[:7]):
            P.add(no, key, "boi x0 y0 z0 x1 y1 z1 <boyut>: yedi sayı bekleniyor.", code="syntax")
        return True
    if key == "boiBody":
        tk = _tokens_boi_body(line_code)
        if tk is None:
            P.add(no, key, "boiBody: kapanmayan tırnak.", code="syntax")
        elif len(tk) != 4 or tk[1] not in ("file", "volume"):
            P.add(no, key, "boiBody: 'boiBody file <yol> <boyut>' ya da 'boiBody volume <no> <boyut>' bekleniyor.", code="syntax")
        else:
            if not isnum(tk[3]) or _num(tk[3]) <= 0:
                P.add(no, key, f"boiBody: boyut > 0 bir sayı olmalı, '{tk[3]}' bulundu.", code="range")
            if tk[1] == "volume":
                try:
                    if int(tk[2]) <= 0:
                        raise ValueError
                except ValueError:
                    P.add(no, key, f"boiBody volume: hacim numarası (pozitif tamsayı) bekleniyor, '{tk[2]}' bulundu.", code="syntax")
            elif not tk[2]:
                P.add(no, key, "boiBody file: dosya adı boş.", code="value_missing")
        return True
    if key == "capSizeReach":
        if len(toks) < 2 or not isnum(toks[0]) or not isnum(toks[1]):
            P.add(no, key, "capSizeReach <tam> <bitiş>: iki sayı bekleniyor.", code="number_expected")
        elif not _num(toks[1]) > _num(toks[0]):
            P.add(no, key, "capSizeReach: bitiş, tam değerden büyük olmalı.", code="range")
        return True
    return False


def validate(text: str, *, cfg_dir: Path, sandbox: Any, catalog: dict[str, Any], max_threads: int) -> dict[str, Any]:
    """cfg metnini motorun ``readConfig`` kurallarına göre denetler.

    Döner: ``{ok, errors[{line,key,message_tr,code?}], warnings[...], notes[...], effective_changes[]}``.
    ``sandbox`` None ise yol kök denetimi atlanır; dosya varlığı denetimi ``cfg_dir`` içindir."""
    cfg_dir = Path(cfg_dir)
    idx = keyref.index(catalog)
    pub, prob, internal = _parse_all(text)
    problems: list[tuple[str, dict]] = list(prob)
    lay: dict[str, Any] = internal["layers_state"]

    def add(no: int, key: str, msg: str, level: str = "error", code: str | None = None) -> None:
        d = {"line": no, "key": key, "message_tr": msg}
        if code:
            d["code"] = code
        problems.append((level, d))

    if text.startswith("﻿"):
        add(1, "", "Dosya UTF-8 BOM ile başlıyor: motor ilk anahtarı tanımaz. BOM'suz kaydedin.", code="bom")
    lines = _scan(text)
    count: dict[str, list[int]] = {}
    for L in lines:
        key, no = L["key"], L["no"]
        toks = L["rest"].split()
        code_part = L["raw"].split("#", 1)[0]
        count.setdefault(key, []).append(no)
        e = idx.get(key)
        if e is None:
            hint = keyref.suggest(key, catalog)
            extra = f" Bunu mu demek istediniz: {', '.join(hint)}?" if hint else ""
            add(no, key, f"Bilinmeyen anahtar '{key}': motor 'unknown keyword' hatasıyla durur.{extra}", code="unknown_key")
            continue
        if e["recognised_by"] == "doc_only":
            add(no, key, f"'{key}' yalnız belgelerde geçiyor, motorun ayrıştırıcılarında yok: motor reddedebilir.",
                "warning", "doc_only_key")
            continue
        if e.get("legacy"):
            add(no, key, f"'{key}' yalnız eski katman yöntemi (layerMethod legacy) içindir; BL-önce yönteminde yok sayılır.",
                "note", "legacy_key")
        P = _Problems()
        if not _check_special(key, toks, no, code_part, P):
            tmp: list[tuple[str, dict]] = []
            _check_generic(e, key, toks, no, tmp)
            problems.extend(tmp)
        problems.extend(P)

    keys = pub["keys"]

    def fval(k: str) -> float | None:
        try:
            return _num(keys[k].split()[0])
        except (KeyError, ValueError, IndexError):
            return None

    # --- zorunlu / tekrar
    if "geometry" not in keys:
        add(1, "geometry", "'geometry' anahtarı yok: motor 'config: geometry missing' hatasıyla durur.", code="geometry_key")
    for k, nos in count.items():
        if len(nos) > 1 and k not in REPEATABLE and k in idx:
            add(nos[-1], k, f"'{k}' {len(nos)} kez yazılmış (satır {', '.join(map(str, nos))}); sonuncusu geçerlidir.",
                "note", "duplicate_key")
    names = [p["name"] for p in pub["patches"]]
    patch_types = {p["name"]: p["type"] for p in pub["patches"]}
    default_patch = pub["default_patch"]
    all_patch_names = set(names) | {default_patch}
    # --- çok bölgeli (CHT) ağ: ortak duvarların otomatik adları da yama adıdır
    regions = [(L["no"], r) for L in lines if L["key"] == "region" for r in [_region_def(L["rest"].split(), None)] if r]
    if regions:
        rn = [r["name"] for _, r in regions]
        all_patch_names |= {f"{a}_to_{b}" for a in rn + list(all_patch_names) for b in rn if a != b}
        no_r = regions[0][0]
        if keys.get("mesher", "").split()[:1] != ["mimesh"]:
            add(no_r, "region", "region: çok bölgeli ağ 'mesher mimesh' ister.", code="region_mesher")
        if not any(L["key"] == "output" and L["rest"].split()[:1] == ["openfoam"] for L in lines):
            add(no_r, "region", "region: çok bölgeli ağ 'output openfoam <klasör>' ister.", code="region_output")
        if {r["type"] for _, r in regions} != {"fluid", "solid"}:
            add(no_r, "region", "region: en az bir fluid ve bir solid bölge gerekir.", code="region_kinds")
        owner: dict[int, str] = {}
        for no, r in regions:
            if rn.count(r["name"]) > 1:
                add(no, "region", f"region {r['name']}: aynı ad iki kez.", code="region_twice")
            for v in r["volumes"]:
                if owner.setdefault(v, r["name"]) != r["name"]:
                    add(no, "region", f"region {r['name']}: hacim {v} zaten {owner[v]} bölgesinde.", code="region_volume")
        if any(L["key"] == "output" and L["rest"].split()[:1] == ["fluent"] for L in lines):
            add(no_r, "region", "Çok bölgeli ağda Fluent .msh yazılmaz; 'output fluent' atlanır.", "note", "region_fluent")
    if not any(L["key"] == "output" for L in lines) and not any(L["key"] == "surfaceOnly" for L in lines):
        add(1, "output", "Çıktı satırı yok: OpenFOAM ağı 'polyCase' klasörüne yazılır.", "note", "no_output")
    if "surfaceOnly" in keys:
        if any(L["key"] == "output" for L in lines):
            add(count["surfaceOnly"][0], "surfaceOnly", "surfaceOnly verildi: yalnız yüzey ağı üretilir, output satırları kullanılmaz.",
                "note", "surface_only")
    # --- boyutlar
    mn, mx, mc = fval("minSize"), fval("maxSize"), fval("maxCellSize")
    if mn is not None and mx is not None and mx > 0 and mn > mx:
        add(count.get("minSize", [1])[-1], "minSize", f"minSize ({keys['minSize']}) maxSize'dan ({keys['maxSize']}) büyük olamaz.",
            code="min_gt_max")
    if mc is not None and mn is not None and mn > 0 and 0 < mc < mn:
        add(count["maxCellSize"][-1], "maxCellSize", "maxCellSize minSize'ın altında: motor 'maxCellSize is below minSize' hatasıyla durur.",
            code="maxcell_lt_min")
    for k in ("minSize", "maxSize"):
        v = fval(k)
        if v is not None and v < 0:
            add(count[k][-1], k, f"{k} negatif olamaz.", code="range")
    sc = fval("scale")
    if sc is not None and sc <= 0:
        add(count["scale"][-1], "scale", "scale > 0 olmalı (mm CAD için 0.001).", code="range")
    if "scale" not in keys:
        add(1, "scale", "'scale' yok: varsayılan 1 (geometri birimi metre sayılır). mm CAD için 'scale 0.001' yazın.",
            "note", "no_scale")
    # --- yamalar
    seen_names: dict[str, int] = {}
    for p in internal["patch_defs"]:
        if not p["faces"] and not p["labels"] and not p["near"]:
            add(p["line"], "patch", f"patch {p['name']}: faces / label / near yok; yama hiçbir yüz almaz.", "warning", "empty_patch")
        if p["type"] not in KNOWN_PATCH_TYPES:
            add(p["line"], "patch", f"patch {p['name']}: tür '{p['type']}' olağan türler arasında değil "
                                    f"({', '.join(KNOWN_PATCH_TYPES)}); OpenFOAM'a olduğu gibi yazılır.", "note", "patch_type")
        if p["name"] in seen_names and p["type"] != patch_types.get(p["name"]):
            add(p["line"], "patch", f"patch {p['name']} yeniden tanımlanmış: ilk satırın türü kullanılır.", "note", "patch_redefined")
        seen_names.setdefault(p["name"], p["line"])
    # --- periodic
    per_patch: set[str] = set()
    for d in pub["periodics"]:
        for side in ("a", "b"):
            if d[side] not in all_patch_names:
                add(d["line"], "periodic", f"periodic: '{d[side]}' adlı bir patch satırı yok.", "warning", "unknown_patch")
            per_patch.add(d[side])
    # --- gapCells / faceSize yama adları
    for n in internal["gap_patches"]:
        if n not in all_patch_names:
            add(count.get("gapCells", [1])[-1], "gapCells", f"gapCells patches: '{n}' adlı yama yok (motor 'unknown patch' hatası verir).",
                code="unknown_patch")
    for no, n in internal["face_sizes"]:
        if n not in all_patch_names:
            add(no, "faceSize", f"faceSize: '{n}' adlı yama yok (motor 'unknown patch' hatası verir).", code="unknown_patch")
    # --- katmanlar
    method_vals = keys.get("layerMethod", "").split()
    legacy = bool(method_vals) and method_vals[0] == "legacy"
    if lay["given"]:
        no_l = count["layers"][-1]
        if lay["n"] <= 0:
            add(no_l, "layers", f"layers: n > 0 olmalı (n = {lay['n_raw']:g}); n <= 0 iken katman üretilmez.", code="layers_n")
        if lay["growth"] < 1:
            add(no_l, "layers", f"layers: growth >= 1 olmalı (growth = {lay['growth']:g}).", code="layers_growth")
        mode = lay["mode"]
        val = {"firstHeight": lay["first_height"], "firstHeightRel": lay["first_height_rel"], "aspectRatio": lay["aspect"], "transition": lay["transition"],
               "lastRatio": lay["transition"]}[mode]
        if not val > 0:
            add(no_l, "layers", f"layers: {mode} değeri > 0 olmalı ({val:g}).", code="layers_value")
        if mode == "lastRatio" and not lay["last_h1"] > 0:
            add(no_l, "layers", f"layers lastRatio: h1 > 0 olmalı ({lay['last_h1']:g}).", code="layers_value")
        if mode in ("firstHeightRel", "aspectRatio", "lastRatio") and legacy:
            add(no_l, "layers", f"layers {mode}: yalnız layerMethod first ile kullanılabilir (layerMethod legacy bu kipi bilmez).",
                code="layers_legacy_mode")
        if not lay["patches"]:
            add(no_l, "layers", "layers: 'patches' yok; hiçbir duvara katman verilmez (motor bunu loga yazar).", "warning", "layers_no_patches")
        for n in lay["patches"]:
            if n == "@walls":
                add(no_l, "layers", "layers patches @walls: yer tutucu motor tarafından çözülmez; create_cfg ile üretin ya da duvar "
                                    "yamalarını açıkça yazın.", "warning", "walls_placeholder")
            elif n not in all_patch_names:
                add(no_l, "layers", f"layers: '{n}' adlı yama yok (motor 'layers: unknown patch' hatasıyla durur).", code="unknown_patch")
            elif n in patch_types and patch_types[n] != "wall":
                add(no_l, "layers", f"layers: '{n}' yaması '{patch_types[n]}' türünde; katman yalnız wall yamalarında büyür.",
                    code="layers_not_wall")
            elif n in per_patch:
                add(no_l, "layers", f"layers: periyodik yama '{n}' katman taşıyamaz.", code="layers_periodic")
        if pub["periodics"]:
            if legacy:
                add(count["periodic"][0], "periodic", "Periyodik yamalar + katman: eski yöntem (layerMethod legacy) kullanılıyor "
                                                      "(BL-önce yöntemi periyodik yamaları henüz desteklemez); doğru ayar.", "note", "periodic_layers")
            elif method_vals and method_vals[0] == "first":
                add(count["periodic"][0], "periodic", "Periyodik yamalar + layerMethod first: BL-önce yöntemi periyodik yamaları "
                                                      "desteklemez; 'layerMethod legacy' gerekir (bl_settings.effective_method).",
                    "warning", "periodic_layers")
            else:
                add(count["periodic"][0], "periodic", "Periyodik yamalar + katman: layerMethod yazılmadığı için motor eski "
                                                      "yönteme (legacy) düşer; aspectRatio / lastRatio bu durumda kullanılamaz.",
                    "warning", "periodic_layers")
    # --- yüzey boyutu notları
    nfs = keys.get("narrowFaceSpread", "").split()
    if nfs:
        try:
            if _num(nfs[0]) > 0 and not (fval("narrowFaceCells") or 0) > 0:
                add(count["narrowFaceSpread"][0], "narrowFaceSpread", "narrowFaceSpread, narrowFaceCells > 0 olmadan etkisizdir "
                                                                      "(motor 'NOTE' basar).", "note", "narrow_spread")
        except ValueError:
            pass
    sz = keys.get("sizeFieldMode", "").split()
    if sz and sz[0] == "field" and keys.get("sizeGrowth", "envelope").split()[:1] in ([], ["envelope"]):
        add(count["sizeFieldMode"][0], "sizeFieldMode", "sizeFieldMode field, sizeGrowth envelope ile etkisizdir.", "note", "size_field")
    # --- dosya başvuruları
    refs = file_refs(pub, cfg_dir)
    for r in refs:
        p = Path(r["resolved"])
        if sandbox is not None:
            try:
                sandbox.resolve(r["raw"], base=cfg_dir, write=(r["mode"] == "w"))
            except Exception as exc:  # noqa: BLE001
                role = {"output_openfoam": "output openfoam", "output_fluent": "output fluent", "boiBody_file": "boiBody file"}.get(r["role"], r["role"])
                add(r["line"], r["role"].split("_")[0], f"{role} yolu izin verilen köklerin dışında / yazılamaz: {_err_msg(exc)}",
                    code="path_denied")
                continue
        if r["mode"] == "r" and not r["exists"]:
            if r["role"] == "surfaceLoad":
                add(r["line"], "surfaceLoad", f"surfaceLoad dosyası yok ({r['raw']}): motor yüzeyi normal şekilde ağlar.", "note", "input_missing_optional")
            else:
                role = "geometry" if r["role"] == "geometry" else "boiBody"
                add(r["line"], role, f"{r['role']} dosyası bulunamadı: {p}", code="input_missing")
        elif r["mode"] == "r" and p.is_dir():
            add(r["line"], r["role"], f"{r['role']} bir dosya olmalı, klasör bulundu: {p}", code="input_not_file")
    # --- iş parçacığı sınırı (iş başlatılırken uygulanacak)
    try:
        _eff, changes = effective_cfg_text(text, max_threads=max_threads, mode="volume", surface_reuse="off", cfg_dir=cfg_dir)
    except Exception:  # noqa: BLE001
        changes = []
    thread_changes = [c for c in changes if c["key"] in THREAD_KEYS]
    errors = [d for lv, d in problems if lv == "error"]
    warnings = [d for lv, d in problems if lv == "warning"]
    notes = [d for lv, d in problems if lv == "note"]
    key_ = lambda d: (d["line"], d["key"])  # noqa: E731
    errors.sort(key=key_), warnings.sort(key=key_), notes.sort(key=key_)
    return {"ok": not errors, "errors": errors, "warnings": warnings, "notes": notes, "effective_changes": thread_changes}


# ------------------------------------------------------------------------------------------------ etkin cfg
def _replace_args(raw: str, key: str, new_args: str) -> str:
    """Satırdaki anahtarın değerini değiştirir; satır başı girintisi ve sondaki yorum korunur."""
    code = raw.split("#", 1)[0]
    m = re.match(r"^(\s*)(\S+)", code)
    lead = m.group(1) if m else ""
    tail = raw[len(code.rstrip()):] if "#" in raw else ""
    return f"{lead}{key} {new_args}{tail}"


def effective_cfg_text(text: str, *, max_threads: int, mode: str, surface_reuse: str, cfg_dir: Path) -> tuple[str, list[dict[str, Any]]]:
    """İş için fiilen kullanılacak cfg: iş parçacığı sınırı, yüzey kipi, yüzey yeniden kullanımı.

    Döner ``(metin, değişiklikler[{key, old, new, reason_tr}])``; değişiklik yoksa metin aynen döner."""
    cap = max(1, int(max_threads))
    if mode not in ("volume", "surface"):
        raise PmMcpError(f"Geçersiz kip '{mode}': volume ya da surface olmalı.")
    if surface_reuse not in ("off", "load", "save", "auto"):
        raise PmMcpError(f"Geçersiz surface_reuse '{surface_reuse}': off, load, save ya da auto olmalı.")
    nl = "\r\n" if "\r\n" in text else "\n"
    had_nl = text.endswith("\n")
    lines = _split_text(text)
    if had_nl and lines and lines[-1] == "":
        lines.pop()
    changes: list[dict[str, Any]] = []
    present: dict[str, int] = {}
    for i, raw in enumerate(lines):
        code = raw.split("#", 1)[0].split()
        if not code:
            continue
        key = code[0]
        present[key] = present.get(key, 0) + 1
        if key in THREAD_KEYS and len(code) > 1:
            try:
                v = _num(code[1])
            except ValueError:
                continue
            iv = int(v)
            if key == "threads":
                if iv == 0 or iv > cap:
                    lines[i] = _replace_args(raw, key, str(cap))
                    changes.append({"key": key, "old": code[1], "new": str(cap),
                                    "reason_tr": ("0 = tüm çekirdek; " if iv == 0 else "") + f"sunucu iş parçacığı sınırına ({cap}) çekildi (ağı etkilemez)."})
            else:
                if iv == 0 or iv > cap:
                    lines[i] = _replace_args(raw, key, str(cap))
                    changes.append({"key": key, "old": code[1], "new": str(cap),
                                    "reason_tr": f"sunucu iş parçacığı sınırına ({cap}) indirildi (yalnız düşürülür)."})
    if "threads" not in present:
        lines.append(f"threads {cap}")
        changes.append({"key": "threads", "old": None, "new": str(cap),
                        "reason_tr": f"yazılmamıştı (varsayılan 0 = tüm çekirdek); sunucu sınırı {cap} eklendi."})
    if mode == "surface":
        kept = []
        dropped = False
        for raw in lines:
            code = raw.split("#", 1)[0].split()
            if code and code[0] == "output":
                dropped = True
                changes.append({"key": "output", "old": " ".join(code[1:]), "new": None,
                                "reason_tr": "yüzey kipinde çıktı satırları kaldırılır."})
                continue
            kept.append(raw)
        lines = kept
        if "surfaceOnly" not in present:
            lines.append("surfaceOnly surface.vtk")
            changes.append({"key": "surfaceOnly", "old": None, "new": "surface.vtk", "reason_tr": "yüzey kipi: yalnız yüzey ağı."})
    cfg_dir = Path(cfg_dir)
    sv_name = None
    for raw in lines:
        c = raw.split("#", 1)[0].strip()
        for k in ("surfaceSave", "surfaceLoad"):
            if c.startswith(k + " ") or c.startswith(k + "\t"):
                sv_name = _unquote_rest(c[len(k):])
    sname = sv_name or "surface.pmsurf"
    want = surface_reuse
    if want == "auto":
        want = "load" if (cfg_dir / sname).is_file() else "save"
    if want in ("load", "save"):
        k = "surfaceLoad" if want == "load" else "surfaceSave"
        if k not in present:
            lines.append(f"{k} {sname}")
            changes.append({"key": k, "old": None, "new": sname, "reason_tr": "yüzey ağı yeniden kullanımı."})
    if not changes:
        return text, []
    out = nl.join(lines) + (nl if had_nl else "")
    return out, changes


# ------------------------------------------------------------------------------------------------ üretim
def _clean_token(s: str, what: str) -> str:
    s = str(s).strip()
    if not s or any(c.isspace() for c in s) or "#" in s:
        raise PmMcpError(f"{what} boşluk ya da '#' içeremez ve boş olamaz: '{s}'.")
    return s


def _template_text(template: str, mc) -> str:
    t = template or "workbench_default"
    if t == "workbench_default":
        return mc.DEFAULT_TEMPLATE
    if t == "gui_new_geometry":
        return GUI_NEW_GEOMETRY_TEMPLATE
    if "\n" in t:
        return t
    p = Path(t).expanduser()
    if not p.is_file():
        raise PmMcpError(f"Şablon bulunamadı: '{template}' (workbench_default, gui_new_geometry ya da var olan bir cfg yolu verin).")
    data = p.read_bytes()
    for enc in ("utf-8", "cp1254"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


def create_cfg_text(*, geometry: str, patches: list[dict[str, Any]] | None = None, template: str = "workbench_default",
                    params: dict[str, Any] | None = None, layer_patches: list[str] | None = None,
                    extra_lines: list[str] | None = None, output_openfoam: str = "foamCase",
                    output_fluent: str | None = "mesh.msh", mesher_dir: Path | None = None,
                    include_default_patch: bool = False, bbox: list[float] | None = None,
                    surface_load: str | None = None, surface_save: str | None = None) -> str:
    """Sıfırdan cfg metni; ``mesher_cfg.template_lines / apply_params / resolve_walls / build_cfg`` zinciri
    (Workbench'in kullandığıyla aynı), sonda satır sonu ile.

    ``include_default_patch``: atanmamış yüz kalacaksa ``walls`` varsayılan yaması da ``@walls`` kapsamına girer.
    ``bbox``: ``[x0,y0,z0,x1,y1,z1]`` verilirse şablonda yoksa minSize/maxSize bu kutudan türetilir."""
    mc = _mesher_cfg(mesher_dir)
    geometry = _clean_token(geometry, "geometry yolu")
    plist: list[tuple[str, str, list[int]]] = []
    labels: dict[str, list[str]] = {}
    for p in patches or []:
        name = _clean_token(p.get("name", ""), "Yama adı")
        ptype = p.get("type") or mc.zone_type_from_name(name)
        ptype = _clean_token(ptype, f"Yama '{name}' türü")
        faces = [int(x) for x in (p.get("faces") or [])]
        labs = [_clean_token(x, f"Yama '{name}' etiketi") for x in (p.get("labels") or [])]
        if not faces and not labs:
            raise PmMcpError(f"Yama '{name}' için faces ya da labels verilmeli.")
        if faces and labs:
            raise PmMcpError(f"Yama '{name}': faces ve labels birlikte verilemez (birini seçin).")
        if any(f <= 0 for f in faces):
            raise PmMcpError(f"Yama '{name}': yüz numaraları pozitif olmalı.")
        plist.append((name, ptype, faces))
        if labs:
            labels[name] = labs
    lines = mc.template_lines(_template_text(template, mc))
    params = dict(params or {})
    if any(str(k).startswith("layers_") for k in params) and mc.layers_index(lines) < 0:
        lines = lines + [DEFAULT_LAYERS_LINE]
    lines, bad = mc.apply_params(lines, params)
    if bad:
        allowed = ", ".join(list(mc.SCALAR_PARAMS) + list(mc.LAYER_PARAMS))
        raise PmMcpError(f"Uygulanamayan parametre(ler): {', '.join(bad)}. Desteklenenler: {allowed}. "
                         "Diğer anahtarlar için extra_lines kullanın.")
    wall_names = [n for n, t, _ in plist if t == "wall"] + ([mc.DEFAULT_PATCH] if include_default_patch else [])
    if layer_patches is not None:
        lp = [_clean_token(x, "layer_patches öğesi") for x in layer_patches]
        i = mc.layers_index(lines)
        if i < 0:
            lines = lines + [DEFAULT_LAYERS_LINE]
            i = mc.layers_index(lines)
        d = mc.parse_layers(lines[i])
        d["patches"] = lp
        if d["n"] is not None and d["mode"] is not None:
            lines = list(lines)
            lines[i] = mc.build_layers_line(d)
    lines = mc.resolve_walls(lines, wall_names)
    extra: list[str] = []
    for x in extra_lines or []:
        x = str(x).strip("\r\n")
        if "\n" in x:
            raise PmMcpError("extra_lines öğeleri tek satır olmalı.")
        if x.strip():
            extra.append(x.strip())
    out = mc.build_cfg(lines, geometry=geometry, patches=plist, labels=labels or None,
                       output_openfoam=_clean_token(output_openfoam, "output openfoam yolu"),
                       output_fluent=_clean_token(output_fluent, "output fluent yolu") if output_fluent else None,
                       bbox=bbox, surface_load=surface_load, surface_save=surface_save, extra=extra)
    return "\n".join(out) + "\n"


# ------------------------------------------------------------------------------------------------ düzenleme
def _value_text(v: Any, key: str) -> str:
    if isinstance(v, bool):
        return "on" if v else "off"
    if isinstance(v, int):
        return str(v)
    if isinstance(v, float):
        if not math.isfinite(v):
            raise PmMcpError(f"'{key}' için sonlu bir sayı verin.")
        return _fmt_num(v)
    if isinstance(v, (list, tuple)):
        return " ".join(_value_text(x, key) for x in v)
    if isinstance(v, str):
        s = v.strip()
        if not s:
            raise PmMcpError(f"'{key}' değeri boş olamaz (kaldırmak için remove kullanın).")
        if "#" in s or "\n" in s or "\r" in s:
            raise PmMcpError(f"'{key}' değeri '#' ya da satır sonu içeremez.")
        return s
    raise PmMcpError(f"'{key}' için desteklenmeyen değer türü: {type(v).__name__}.")


def _norm_ws(s: str | None) -> str | None:
    return None if s is None else " ".join(s.split())


def edit_cfg_text(text: str, set: dict[str, Any] | None = None, remove: list[str] | None = None,  # noqa: A002
                  append: list[str] | None = None) -> tuple[str, list[dict[str, Any]]]:
    """cfg metnini düzenler; yorumlar ve satır sırası korunur.

    * ``set``: ``{anahtar: değer}`` - ilk satır yerinde değiştirilir (yinelenenler silinir), yoksa sona eklenir.
      ``bool`` -> on/off. ``layers_n / layers_growth / layers_firstHeight / layers_transition / layers_aspectRatio``
      ``layers`` satırına işlenir (``mesher_cfg.set_param``), ``layers_patches`` yama listesini değiştirir.
    * ``remove``: anahtarın tüm satırlarını siler.
    * ``append``: olduğu gibi eklenen ham satırlar (patch, boi gibi tekrarlı anahtarlar için).

    Döner ``(yeni_metin, değişiklikler[{key, old, new, action}])``."""
    mc = _mesher_cfg()
    nl = "\r\n" if "\r\n" in text else "\n"
    had_final_nl = text.endswith("\n") or not text
    lines = _split_text(text)
    if lines and lines[-1] == "" and had_final_nl:
        lines = lines[:-1]
    changes: list[dict[str, Any]] = []

    def key_of(raw: str) -> str:
        s = raw.split("#", 1)[0].split()
        return s[0] if s else ""

    def args_of(raw: str) -> str:
        parts = raw.split("#", 1)[0].strip().split(None, 1)
        return parts[1].strip() if len(parts) > 1 else ""

    for key in (remove or []):
        k = str(key).strip()
        if not k:
            continue
        if k.startswith("layers_"):
            raise PmMcpError("layers_* parametreleri kaldırılamaz; 'layers' satırını kaldırmak için remove=['layers'] kullanın.")
        olds = [args_of(r) for r in lines if key_of(r) == k]
        if not olds:
            continue
        lines = [r for r in lines if key_of(r) != k]
        for o in olds:
            changes.append({"key": k, "old": o, "new": None, "action": "remove"})

    for key, value in (set or {}).items():
        k = str(key).strip()
        if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*", k):
            raise PmMcpError(f"Geçersiz anahtar adı: '{key}'.")
        if k.startswith("layers_"):
            i = mc.layers_index(lines)
            if i < 0:
                raise PmMcpError(f"cfg'de 'layers' satırı yok: {k} uygulanamaz (önce append ile bir 'layers' satırı ekleyin).")
            old_line = lines[i]
            code = old_line.split("#", 1)[0].rstrip()
            suffix = old_line[len(code):]
            work = list(lines)
            work[i] = code  # mesher_cfg.parse_layers yorumu ayırmaz: yorumsuz çalış
            old_d = mc.parse_layers(code)
            if k == "layers_patches":
                pats = value.split() if isinstance(value, str) else [str(x) for x in value]
                if not pats:
                    raise PmMcpError("layers_patches boş olamaz.")
                d = dict(old_d)
                d["patches"] = pats
                if d["n"] is None or d["mode"] is None:
                    raise PmMcpError("layers satırında n / kalınlık kipi yok: layers_patches uygulanamaz.")
                new_line = mc.build_layers_line(d)
            else:
                try:
                    new_lines = mc.set_param(work, k, value)
                except KeyError as exc:
                    raise PmMcpError(f"Bilinmeyen katman parametresi: {k} (layers_n, layers_growth, layers_firstHeight, "
                                     f"layers_transition, layers_aspectRatio, layers_patches).") from exc
                except (ValueError, TypeError) as exc:
                    raise PmMcpError(f"'{k}' için geçersiz değer: {value!r}.") from exc
                new_line = new_lines[i]
            if _norm_ws(new_line) != _norm_ws(code):
                lines[i] = new_line + suffix
                changes.append({"key": k, "old": args_of(old_line), "new": args_of(lines[i]), "action": "set"})
            continue
        new_args = _value_text(value, k)
        idxs = [i for i, r in enumerate(lines) if key_of(r) == k]
        if not idxs:
            lines.append(f"{k} {new_args}")
            changes.append({"key": k, "old": None, "new": new_args, "action": "add"})
            continue
        old = args_of(lines[idxs[0]])
        if _norm_ws(old) == _norm_ws(new_args) and len(idxs) == 1:
            continue
        lines[idxs[0]] = _replace_args(lines[idxs[0]], k, new_args)
        for j in reversed(idxs[1:]):
            del lines[j]
        changes.append({"key": k, "old": old, "new": new_args, "action": "set"})

    for raw in (append or []):
        s = str(raw).strip("\r\n")
        if "\n" in s or "\r" in s:
            raise PmMcpError("append öğeleri tek satır olmalı.")
        if not s.strip():
            continue
        s = s.rstrip()
        lines.append(s)
        toks = s.split("#", 1)[0].split()
        changes.append({"key": toks[0] if toks else "#", "old": None, "new": " ".join(toks[1:]) if toks else s, "action": "append"})
    out = nl.join(lines) + (nl if had_final_nl and lines else "")
    return out, changes


# ------------------------------------------------------------------------------------------------ karşılaştırma
def _rules(rules: dict[str, Any] | None) -> dict[str, tuple[str, ...]]:
    if rules is not None:
        return {k: tuple(v) for k, v in rules.items()}
    try:
        from . import pmlib
        return {k: tuple(v) for k, v in pmlib.pmgui("rev_deps").CFG_RULES.items()}
    except Exception:  # noqa: BLE001
        return {}


def _kinds_of(key: str, rules: dict[str, tuple[str, ...]], catalog: dict[str, Any] | None) -> tuple[str, ...]:
    if key in rules:
        return rules[key]
    if not rules and catalog is not None:
        e = keyref.index(catalog).get(key)
        if e is not None:
            return {"all": ("geometry", "surface", "volume"), "surface+volume": ("surface", "volume"), "volume": ("volume",),
                    "none": (), "surface": ("surface",)}.get(e["affects"], ("geometry", "surface", "volume"))
    return ("geometry", "surface", "volume")  # rev_deps: sınıflandırılmamış anahtar her şeyi etkiler


def _group(text: str) -> dict[str, list[str]]:
    g: dict[str, list[str]] = {}
    for L in _scan(text):
        g.setdefault(L["key"], []).append(" ".join(L["rest"].split()))
    return g


def _affects_label(kinds: tuple[str, ...]) -> str:
    s = set(kinds)
    if s >= {"surface", "volume"}:
        return "all" if "geometry" in s else "surface+volume"
    if s == {"volume"}:
        return "volume"
    if s == {"surface"}:
        return "surface"
    if not s:
        return "none"
    return "+".join(kinds)


def diff_cfg_text(a: str, b: str, *, rules: dict[str, Any] | None = None, catalog: dict[str, Any] | None = None) -> dict[str, Any]:
    """İki cfg'nin anahtar bazlı farkı ve hangi çıktıları geçersiz kıldığı (``rev_deps.CFG_RULES`` ile aynı sınıflar).

    Döner ``{added[], removed[], changed[{key, old, new, affects}], invalidates{surface[], volume[]}, surface_reusable}``.
    Aynı anahtarın birden çok satırı (patch, boi ...) liste olarak karşılaştırılır."""
    r = _rules(rules)
    ga, gb = _group(a), _group(b)
    added: list[dict[str, Any]] = []
    removed: list[dict[str, Any]] = []
    changed: list[dict[str, Any]] = []
    inv: dict[str, list[str]] = {"surface": [], "volume": []}
    for k in sorted(set(ga) | set(gb)):
        kinds = _kinds_of(k, r, catalog)
        va, vb = ga.get(k), gb.get(k)
        if va == vb:
            continue
        aff = _affects_label(kinds)
        if va is None:
            added.append({"key": k, "value": vb[0] if len(vb) == 1 else vb, "affects": aff})
        elif vb is None:
            removed.append({"key": k, "value": va[0] if len(va) == 1 else va, "affects": aff})
        else:
            changed.append({"key": k, "old": va[0] if len(va) == 1 else va, "new": vb[0] if len(vb) == 1 else vb, "affects": aff})
        for kind in ("surface", "volume"):
            if kind in kinds:
                inv[kind].append(k)
    return {"added": added, "removed": removed, "changed": changed, "invalidates": inv,
            "surface_reusable": not inv["surface"],
            "summary_tr": ("Fark yok." if not (added or removed or changed) else
                           f"{len(added)} eklendi, {len(removed)} kaldırıldı, {len(changed)} değişti; yüzey ağını "
                           + ("geçersiz kılar" if inv["surface"] else "etkilemez (yeniden kullanılabilir)")
                           + ", hacim ağını " + ("geçersiz kılar." if inv["volume"] else "etkilemez."))}
