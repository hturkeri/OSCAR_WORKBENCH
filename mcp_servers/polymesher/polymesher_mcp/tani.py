"""polyMesher tanı çıktısı (``<vaka>/polymesher_tani.json``, şema ``polymesher-tani/1``) okuyucusu.

polyMesher koşu sonunda sınır dışı hücre / yüz kümelerini (``constant/polyMesh/sets/*``) ve bunların özetini
(sayılar, küme başına sınırlayıcı kutu, tür sayıları, en kötü 10 kayıt) yazar; ayrıntı
``bilesenler/polymesher/docs/tani_ciktilari.md``.  Bu modül o JSON'u ``get_mesh_result`` (kısa ``tani`` bloğu) ve
``check_mesh_quality`` (ağı yeniden okumadan kötü hücre / yüz yerleri) için küçültür.

Qt, numpy ve ``mcp`` içe aktarılmaz.  Hiçbir işlev hata fırlatmaz: dosya yoksa, bozuksa, başka şemadaysa ya da
klasördeki ağa ait değilse ``None`` döner ve çağıran bugünkü (tanısız) yoluna devam eder.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

FILE_NAME = "polymesher_tani.json"
SCHEMA_PREFIX = "polymesher-tani/"
MAX_BYTES = 8 * 1024 * 1024      # gerçek dosya ~10 KB'dir; bunun üstü bu şemanın dosyası değildir
MAX_WORST = 10                   # motorun küme başına yazdığı en kötü kayıt sayısı
SET_NAMES = ("kotuHucreler", "nonOrthoHucreler", "carpikHucreler", "gecersizHucreler", "dusukOQHucreler",
             "nonOrthoYuzler", "carpikYuzler", "gecersizYuzler")
_CELL_KEYS = ("hucre", "merkez", "deger", "nonortho_derece", "carpiklik", "oq", "tur", "katman", "sutun")
_FACE_KEYS = ("yuz", "merkez", "deger", "tur", "sahip", "komsu")


def _is_num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _int(v):
    return int(v) if _is_num(v) and float(v) == int(v) else None


def _sig(v, n: int = 6):
    """Sayıyı n anlamlı basamağa indirir (yanıt küçük kalsın); sayı değilse olduğu gibi."""
    if isinstance(v, float):
        return float(f"{v:.{n}g}")
    return v


def _vec(v):
    if isinstance(v, list) and len(v) == 3 and all(_is_num(x) for x in v):
        return [_sig(float(x)) for x in v]
    return None


def case_dir_of(path: Path) -> Path:
    """Vaka klasörü: ``<vaka>``, ``<vaka>/constant`` ya da ``<vaka>/constant/polyMesh`` verilebilir."""
    p = Path(path)
    if p.name == "polyMesh" and p.parent.name == "constant":
        return p.parent.parent
    if p.name == "constant" and (p / "polyMesh").is_dir():
        return p.parent
    return p


def owner_counts(case_dir: Path) -> dict | None:
    """``constant/polyMesh/owner`` başlığındaki ``nCells`` / ``nFaces`` notu (yalnız ilk 4 KB okunur) ya da None."""
    try:
        with open(Path(case_dir) / "constant" / "polyMesh" / "owner", "rb") as fh:
            head = fh.read(4096).decode("utf-8", "replace")
    except OSError:
        return None
    m = re.search(r"nPoints:\s*(\d+)\s+nCells:\s*(\d+)\s+nFaces:\s*(\d+)\s+nInternalFaces:\s*(\d+)", head)
    if not m:
        return None
    return dict(zip(("points", "cells", "faces", "internal_faces"), map(int, m.groups())))


def read_tani(case_dir: Path | None, *, cells: int | None = None, faces: int | None = None) -> dict | None:
    """Doğrulanmış tanı JSON'u (ham sözlük) ya da None.

    Kabul koşulları: dosya var ve ``MAX_BYTES`` altında, JSON bir nesne, ``schema`` ``polymesher-tani/`` ile
    başlıyor, ``sayilar`` bir nesne, ``kumeler`` bir liste.  ``cells`` / ``faces`` verilirse (ya da ağın ``owner``
    başlığından okunabilirse) ``sayilar.hucre`` / ``sayilar.yuz`` ile aynı olmalıdır: eski bir koşudan kalmış,
    klasördeki ağa ait olmayan dosya kullanılmaz."""
    if case_dir is None:
        return None
    try:
        case_dir = case_dir_of(Path(case_dir))
        p = case_dir / FILE_NAME
        if not p.is_file() or p.stat().st_size > MAX_BYTES:
            return None
        data = json.loads(p.read_text(encoding="utf-8", errors="replace"))
    except (OSError, ValueError, RecursionError):
        return None
    if not isinstance(data, dict) or not str(data.get("schema", "")).startswith(SCHEMA_PREFIX):
        return None
    say = data.get("sayilar")
    if not isinstance(say, dict) or not isinstance(data.get("kumeler"), list):
        return None
    if cells is None or faces is None:
        oc = owner_counts(case_dir) or {}
        cells = oc.get("cells") if cells is None else cells
        faces = oc.get("faces") if faces is None else faces
    for want, key in ((cells, "hucre"), (faces, "yuz")):
        have = _int(say.get(key))
        if _is_num(want) and have is not None and int(want) != have:
            return None
    data["_path"] = str(p)
    return data


def _worst_row(row, face: bool) -> dict | None:
    if not isinstance(row, dict):
        return None
    out = {}
    for k in (_FACE_KEYS if face else _CELL_KEYS):
        if k not in row:
            continue
        v = row[k]
        if k == "merkez":
            v = _vec(v)
            if v is None:
                continue
        elif k == "tur":
            v = str(v)[:20]
        elif not _is_num(v):
            continue
        else:
            v = _sig(v)
        out[k] = v
    return out if (("yuz" if face else "hucre") in out) else None


def _set_block(k, worst_n: int) -> dict | None:
    if not isinstance(k, dict) or not isinstance(k.get("ad"), str):
        return None
    face = k.get("tur") == "faceSet"
    out = {"ad": k["ad"][:60], "tur": "faceSet" if face else "cellSet", "sayi": _int(k.get("sayi"))}
    if isinstance(k.get("olcut"), str):
        out["olcut"] = k["olcut"][:160]
    ts = k.get("tur_sayilari")
    if isinstance(ts, dict):
        out["tur_sayilari"] = {str(a)[:20]: _int(b) for a, b in list(ts.items())[:8] if _int(b) is not None}
    kutu = k.get("kutu")
    if isinstance(kutu, dict):
        lo, hi = _vec(kutu.get("min")), _vec(kutu.get("max"))
        if lo is not None and hi is not None:
            out["kutu"] = {"min": lo, "max": hi}
    rows = k.get("en_kotu") if isinstance(k.get("en_kotu"), list) else []
    good = [r for r in (_worst_row(x, face) for x in rows[:4 * MAX_WORST]) if r is not None]
    out["en_kotu"] = good[:max(0, int(worst_n))]
    return out


def tani_block(data: dict | None, worst_n: int = 3) -> dict | None:
    """Kısa ``tani`` bloğu (``get_mesh_result``): sayılar, sınırlar, katman özeti ve boş olmayan her küme için ad,
    tür, sayı, kutu, tür sayıları ve en kötü ``worst_n`` kayıt.  Eksik alanlar atlanır; kullanılamıyorsa None."""
    if not isinstance(data, dict):
        return None
    try:
        say = data.get("sayilar") if isinstance(data.get("sayilar"), dict) else {}
        out: dict = {"schema": str(data.get("schema"))[:40], "path": data.get("_path"),
                     "kip": data.get("kip") if isinstance(data.get("kip"), str) else None,
                     "birim_tr": "merkez ve kutu: yazılan points dosyasının birimi (cfg scale uygulanmış)",
                     "kume_klasoru": "constant/polyMesh/sets",
                     "sinirlar": {k: v for k, v in (data.get("sinirlar") or {}).items() if _is_num(v)}
                     if isinstance(data.get("sinirlar"), dict) else {},
                     "sayilar": {str(k): _int(v) for k, v in say.items() if _int(v) is not None}}
        kat = data.get("katman")
        if isinstance(kat, dict):
            out["katman"] = {k: kat[k] for k in ("var", "katman_hucre", "sutun", "en_buyuk_katman", "tutarli")
                             if isinstance(kat.get(k), (bool, int))}
        if isinstance(data.get("alanlar"), list) and data["alanlar"]:
            out["alanlar"] = [str(a)[:60] for a in data["alanlar"][:6]]
        if isinstance(data.get("notlar"), list) and data["notlar"]:
            out["notlar"] = [str(a)[:200] for a in data["notlar"][:5]]
        sets = [s for s in (_set_block(k, worst_n) for k in data.get("kumeler", [])[:16]) if s is not None]
        out["kumeler"] = sets
        return out
    except Exception:  # noqa: BLE001 - beklenmeyen biçim: tanısız yola düş
        return None


def quality_result(data: dict, case: Path, worst_n: int = 10) -> dict | None:
    """``check_mesh_quality`` sonucunun tanı JSON'undan kurulan hali (ağ okunmaz, ölçüt hesaplanmaz)."""
    blk = tani_block(data, worst_n=min(max(0, int(worst_n)), MAX_WORST))
    if blk is None:
        return None
    say = blk["sayilar"]
    return {
        "ok": True, "kind": "quality", "source": "tani_json", "case": str(case),
        "source_tr": ("Kötü hücre / yüz yerleri polyMesher'in yazdığı polymesher_tani.json dosyasından okundu; ağ "
                      "yeniden okunmadı, ölçüt hesaplanmadı (histogram ve yüzdelikler yok). Tam ölçüt hesabı için "
                      "source='compute' verin."),
        "mesh": {"cells": say.get("hucre"), "faces": say.get("yuz"), "internal_faces": say.get("ic_yuz")},
        "limits": blk["sinirlar"],
        "bad_cells": say.get("kotuHucreler"),
        "worst_n": {"requested": int(worst_n), "max_available": MAX_WORST},
        "tani": blk,
    }
