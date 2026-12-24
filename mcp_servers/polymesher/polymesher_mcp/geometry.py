"""Geometry inspection helpers (WP2): ``polyMesher --tessellate`` command, cache, output parsing, patch suggestions.

The machine-readable ``BBOX / VOLUME / FACE / FACEVOL / MATCH`` lines come only from
``polyMesher --tessellate step out.vtk [face_identities.txt]`` (``--list`` is human readable).  Parsing is delegated
to ``mesher_cfg.parse_face_lines`` / ``parse_match_lines`` (loaded through ``pmlib``) plus a FACEVOL parser.

No Qt, no numpy, no ``mcp`` import.  Everything returned is JSON-serialisable."""
from __future__ import annotations

import hashlib
import json
import math
import os
import re
from pathlib import Path

CACHE_SUBDIR = "geo_cache"
_GENERIC_LABEL = re.compile(r"^((face|f|surface|s)[_ .\-]?\d+|(scdoc|sab):.*)$", re.I)
_HASH_CACHE: dict[tuple, str] = {}
_MAX_LABEL_GROUPS = 100
_MAX_IDS_PER_LABEL = 200


def _mc():
    from . import pmlib
    return pmlib.mesher_cfg()


def _err(msg_tr: str):
    from .errors import PmMcpError
    return PmMcpError(msg_tr)


def _sha256_file(path: Path, chunk: int = 1 << 20) -> str:
    st = path.stat()
    key = (str(path), st.st_size, st.st_mtime_ns)
    hit = _HASH_CACHE.get(key)
    if hit:
        return hit
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        while True:
            b = fh.read(chunk)
            if not b:
                break
            h.update(b)
    _HASH_CACHE[key] = h.hexdigest()
    if len(_HASH_CACHE) > 64:
        _HASH_CACHE.pop(next(iter(_HASH_CACHE)))
    return _HASH_CACHE[key]


def step_sha256(step: Path) -> str:
    return _sha256_file(Path(step))


# -------------------------------------------------------------------------------------------- command/cache
def tessellate_cmd(cfg, step: Path, out_vtk: Path, ident: Path | None) -> list[str]:
    """``[exe(+prefix), --tessellate, step, out.vtk, [face_identities.txt]]`` via ``cfg.polymesher_cmd``."""
    args = ["--tessellate", str(step), str(out_vtk)]
    if ident:
        args.append(str(ident))
    return list(cfg.polymesher_cmd(*args))


def _exe_fingerprint(cfg) -> str:
    """sha256 of the polyMesher executable (and of a dev prefix script), memoised by (size, mtime)."""
    h = hashlib.sha256()
    parts = [Path(p) for p in (getattr(cfg, "exe_prefix", ()) or ()) if os.path.isfile(str(p))]
    exe = Path(cfg.polymesher_exe)
    parts.append(exe)
    for p in parts:
        try:
            h.update(_sha256_file(p).encode())
        except OSError:
            h.update(str(p).encode())
    for p in (getattr(cfg, "exe_prefix", ()) or ()):
        h.update(str(p).encode())
    return h.hexdigest()


def geometry_cache_dir(cfg, step: Path, ident: Path | None = None) -> Path:
    """``state_dir/geo_cache/<sha(step)[:32]>_<sha(exe)[:16]>[_<sha(ident)[:8]>]`` (not created).

    The optional ``ident`` (face_identities.txt) is part of the key because it changes the MATCH lines."""
    key = f"{step_sha256(Path(step))[:32]}_{_exe_fingerprint(cfg)[:16]}"
    if ident:
        try:
            key += "_" + _sha256_file(Path(ident))[:8]
        except OSError:
            key += "_noident"
    return Path(cfg.state_dir) / CACHE_SUBDIR / key


# ----------------------------------------------------------------------------------------------- parsing
def parse_tessellate_output(lines: list[str], *, ident_given: bool = False) -> dict:
    """``--tessellate`` stdout -> {bbox, volumes[(id, volume)], faces{id: {type, area, com, label}}, facevol{face: [vol ids]},
    match{tags, error}|None, warnings[], result_line}.  ``match`` is None unless MATCH/MATCHERROR lines are present
    or ``ident_given`` (a face-identities file was passed, so a missing MATCH answer is itself an error)."""
    mc = _mc()
    lines = [str(l).rstrip("\r\n") for l in lines]
    info = mc.parse_face_lines(lines)
    facevol: dict[int, list[int]] = {}
    warnings: list[str] = []
    result = None
    has_match = False
    for l in lines:
        p = l.split()
        if not p:
            continue
        if p[0] == "FACEVOL" and len(p) >= 3:
            try:
                facevol[int(p[1])] = [int(x) for x in p[2:]]
            except ValueError:
                pass
        elif p[0] in ("MATCH", "MATCHERROR"):
            has_match = True
        elif l.startswith("UYARI:") or l.startswith("WARNING:"):
            warnings.append(l[:300])
        elif l.startswith("RESULT:"):
            result = l[7:].strip()
    match = mc.parse_match_lines(lines) if (has_match or ident_given) else None
    return {"bbox": info["bbox"], "volumes": [(int(i), float(v)) for i, v in info["volumes"]],
            "volume_names": dict(info.get("volume_names") or {}),
            "faces": info["faces"], "facevol": facevol, "match": match, "warnings": warnings[:20],
            "result_line": result}


def _norm(parsed: dict) -> dict:
    """Parsed dict with int face keys (a JSON round trip makes them strings)."""
    out = dict(parsed)
    out["faces"] = {int(k): v for k, v in (parsed.get("faces") or {}).items()}
    out["facevol"] = {int(k): [int(x) for x in v] for k, v in (parsed.get("facevol") or {}).items()}
    out["volumes"] = [(int(a), float(b)) for a, b in (parsed.get("volumes") or [])]
    out["volume_names"] = {int(k): str(v) for k, v in (parsed.get("volume_names") or {}).items()}
    return out


def store_parsed(cache_dir: Path, lines: list[str], *, ident_given: bool = False) -> dict:
    """Write ``out.txt`` and ``parsed.json`` into ``cache_dir`` and return the parsed dict.  ``parsed.json`` is written
    atomically and only when the output holds FACE lines (a failed tessellation must not poison the cache)."""
    cache_dir = Path(cache_dir)
    cache_dir.mkdir(parents=True, exist_ok=True)
    parsed = parse_tessellate_output(lines, ident_given=ident_given)
    (cache_dir / "out.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    if parsed["faces"]:
        tmp = cache_dir / "parsed.json.tmp"
        tmp.write_text(json.dumps(parsed, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, cache_dir / "parsed.json")
    return parsed


def load_parsed(cache_dir: Path) -> dict | None:
    """The cached parse result of ``store_parsed`` (int face keys) or None."""
    p = Path(cache_dir) / "parsed.json"
    try:
        return _norm(json.loads(p.read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return None


# ------------------------------------------------------------------------------------------------ summary
def _g(v: float) -> float:
    return float(f"{v:.6g}")


def suggest_regions(parsed: dict, cad_vtk: Path | None = None) -> dict | None:
    """Proposed regions of a multi-region (CHT) mesh, or None when no two solids touch (pmgui.bolge_oneri, shared with
    the GUI).  Contact is measured on the triangles of ``cad_vtk`` (needs numpy), else taken from equal / shared faces."""
    from . import pmlib
    from .errors import PmMcpError
    p = _norm(parsed)
    names, faces, facevol = p["volume_names"], p["faces"], p["facevol"]
    vols = [(i, v) for i, v in p["volumes"] if not re.match(r"^boi($|[_\- ])", names.get(i, "").strip(), re.I)]
    if len(vols) < 2 or not facevol:
        return None
    try:
        bo = pmlib.pmgui("bolge_oneri")
    except PmMcpError:  # an older polyMesher folder
        return None
    try:
        contact = bo.contacts(*bo.read_cad_vtk(cad_vtk), faces, facevol, [i for i, _ in vols])
    except (ImportError, OSError, TypeError, KeyError, ValueError, IndexError):
        contact = bo.contacts_from_faces(faces, facevol)
    hint = bo.hint(vols, contact)
    if not hint:
        return None
    rows = bo.suggest(vols, names, facevol, (), {f: x.get("label", "") for f, x in faces.items()}, contact)
    regions: dict[str, dict] = {}
    for r in rows:
        regions.setdefault(r["name"], {"type": r["type"], "volumes": []})["volumes"].append(r["volume"])
    return {"solids": rows, "unsure": [r["volume"] for r in rows if not r["sure"]],
            "region_lines": [f"region {n} {r['type']} volumes " + " ".join(map(str, r["volumes"])) for n, r in regions.items()],
            "hint_tr": hint + " Bu bir öneridir: region satırlarını cfg'ye yazmadan önce türleri kullanıcıya onaylatın."}


def geometry_summary(parsed: dict, max_faces: int, cad_vtk: Path | None = None) -> dict:
    """The data part of the ``inspect_geometry`` answer (the server adds cached, step_sha256 and cad_vtk)."""
    parsed = _norm(parsed)
    faces = parsed["faces"]
    bbox = parsed.get("bbox")
    extent = diagonal = sizes = None
    if bbox and len(bbox) >= 6:
        extent = [_g(bbox[3] - bbox[0]), _g(bbox[4] - bbox[1]), _g(bbox[5] - bbox[2])]
        diagonal = _g(math.sqrt(sum(e * e for e in extent)))
        longest = max(extent)
        if longest > 0:   # same rule as mesher_cfg.build_cfg: longest bounding-box edge / 1024 and / 40
            sizes = {"minSize": _g(longest / 1024), "maxSize": _g(longest / 40)}
    ids = sorted(faces)
    max_faces = max(0, int(max_faces))
    shown = ids[:max_faces]
    rows = [{"id": i, "type": faces[i]["type"], "area": faces[i]["area"], "center": faces[i]["com"],
             "label": faces[i].get("label", ""), "volumes": parsed["facevol"].get(i, [])} for i in shown]
    groups: dict[str, list[int]] = {}
    for i in ids:
        lab = faces[i].get("label", "").strip()
        if lab:
            groups.setdefault(lab, []).append(i)
    n_labels = len(groups)
    lg = {k: v[:_MAX_IDS_PER_LABEL] for k, v in list(groups.items())[:_MAX_LABEL_GROUPS]}
    lg_trunc = n_labels > _MAX_LABEL_GROUPS or any(len(v) > _MAX_IDS_PER_LABEL for v in groups.values())
    types: dict[str, int] = {}
    for f in faces.values():
        types[f["type"]] = types.get(f["type"], 0) + 1
    warnings_tr = [f"Arka uç uyarısı: {w}" for w in parsed.get("warnings", [])]
    if not faces:
        warnings_tr.append("FACE satırı yok: polyMesher geometriyi okuyamadı (STEP dosyasını ve polyMesher sürümünü kontrol edin).")
    elif not groups:
        warnings_tr.append("Yüzlerde STEP adı yok (Gmsh STEP yüz adlarını içe aktarmaz): yama atamak için "
                           "'face_identities.txt' verin ya da 'faces' kipinde yüz numaralarını kullanın.")
    for i, n in sorted(parsed["volume_names"].items()):   # BOI adlandırma kuralı (pmgui.boi_auto.is_boi_name)
        if len(parsed["volumes"]) > 1 and re.match(r"^boi($|[_\- ])", n.strip(), re.I):
            warnings_tr.append(f"Katı {i} '{n}' adı BOI ile başlıyor: akış hacmi değil etki gövdesidir; cfg'ye "
                               f"'boiBody volume {i} <boyut>' ekleyin ve yüzlerini yamalara koymayın (GUI ve Workbench "
                               "bunu otomatik yapar).")
    m = parsed.get("match")
    return {"bbox": bbox, "extent": extent, "diagonal": diagonal, "suggested_sizes": sizes,
            "volumes": [dict({"id": i, "volume": v}, **({"name": parsed["volume_names"][i]} if i in parsed["volume_names"] else {}))
                        for i, v in parsed["volumes"]],
            "n_faces": len(faces), "face_types": types, "labels_present": bool(groups),
            "faces": rows, "truncated": len(ids) > len(shown), "n_labels": n_labels,
            "label_groups": lg, "label_groups_truncated": lg_trunc,
            "match": ({"tags": m.get("tags", {}), "error": m.get("error", "")} if m else None),
            "result_line": parsed.get("result_line"), "warnings_tr": warnings_tr,
            "region_suggestion": suggest_regions(parsed, cad_vtk)}


# ---------------------------------------------------------------------------------------------- patches
def _distinct_labels(faces: dict) -> list[str]:
    seen: list[str] = []
    for i in sorted(faces):
        lab = faces[i].get("label", "").strip()
        if lab and not _GENERIC_LABEL.match(lab) and lab not in seen:
            seen.append(lab)
    return seen


def suggest_patches(parsed: dict, names: list[str] | None, patch_types: dict | None, mode: str) -> dict:
    """Patch lines for a cfg from the inspected geometry.

    mode ``label``: one ``patch <n> type <t> label <step name>`` line per name (substring match on the STEP face name,
    later lines override earlier ones), verified against the face labels with ``mesher_cfg.replay_labels``;
    mode ``faces``: ``patch <n> type <t> faces <ids>`` from ``mesher_cfg.assign_faces``.
    ``names`` defaults to the distinct non-generic STEP labels."""
    if mode not in ("label", "faces"):
        raise _err(f"Geçersiz mod '{mode}': 'label' veya 'faces' olmalı.")
    mc = _mc()
    parsed = _norm(parsed)
    faces = parsed["faces"]
    if not faces:
        raise _err("Geometride yüz bilgisi yok: önce inspect_geometry çalıştırın.")
    pt = dict(patch_types or {})
    warnings: list[str] = []
    default_names = names is None
    wanted = list(names) if names else _distinct_labels(faces)
    if not wanted:
        warnings.append("Yama adı üretilemedi: STEP yüz adı yok ve 'names' verilmedi. Adları 'names' ile verin.")
    tok = {mc.patch_token(n): n for n in wanted}
    out_patches: list[dict] = []
    lines: list[str] = []
    unmatched: list[str] = []
    unassigned: list[int] = []
    if mode == "label":
        plist, labels, warns = mc.label_patches(wanted, pt)
        warnings += list(warns)
        got, unmatched_tok, unassigned = mc.replay_labels(faces, plist, labels)
        verifiable = bool(got) or any(f.get("label") for f in faces.values())
        if not verifiable:
            warnings.append("Yüzlerde STEP adı yok: 'label' kipi doğrulanamadı (polyMesher etiketi yüzlerde bulamaz). "
                            "'faces' kipini deneyin.")
        unmatched = [tok.get(t, t) for t in unmatched_tok]
        for name, ptype, _ in plist:
            lab = labels.get(name, [])
            lines.append(f"patch {name} type {ptype} label " + " ".join(lab))
            out_patches.append({"name": name, "type": ptype, "faces": got.get(name, []), "labels": list(lab)})
    else:
        plist, missing, unassigned = mc.assign_faces(faces, wanted, pt)
        unmatched = list(missing)
        for name, ptype, ids in plist:
            lines.append(f"patch {name} type {ptype} faces " + " ".join(str(i) for i in sorted(ids)))
            out_patches.append({"name": name, "type": ptype, "faces": sorted(ids), "labels": []})
    if unmatched:
        warnings.append("Eşleşmeyen ad(lar): " + ", ".join(unmatched) + " (hiçbir yüz bu adla eşleşmedi).")
    if unassigned and not (mode == "label" and not verifiable_labels(faces)):
        warnings.append(f"{len(unassigned)} yüz hiçbir yamaya atanmadı; 'defaultPatch walls' bunları 'walls' yamasına koyar.")
    return {"mode": mode, "patch_lines": lines, "patches": out_patches, "unmatched_names": unmatched,
            "unassigned_faces": unassigned[:200], "n_unassigned": len(unassigned),
            "unassigned_truncated": len(unassigned) > 200, "default_patch": "walls",
            "names_from_geometry": default_names, "warnings_tr": warnings}


def verifiable_labels(faces: dict) -> bool:
    return any(f.get("label") for f in faces.values())
