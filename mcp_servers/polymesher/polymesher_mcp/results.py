"""Mesh result assembly (WP2): log + run record + BL record + polyMesh check -> ``MeshResult`` (plan section 1.7).

No Qt, no numpy, no ``mcp`` import.  All returned objects are JSON-serialisable and kept small (the result of the
largest repo fixture is well below 60 KB of JSON; longer lists are cut and flagged with ``truncated``)."""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

from . import logparse
from . import tani as tani_mod

DEFAULT_INCLUDE = ("stages", "quality", "bl", "records", "warnings")
ALL_INCLUDE = DEFAULT_INCLUDE + ("planar", "volratio", "surface", "polymesh_check")
MAX_RESULT_CHARS = 58_000          # hard cap of the JSON size of one mesh_result (the contract says < 60 KB)
_RUN_RECORD_NAME = "polyMesher_kayit.json"
_BL_RECORD_NAME = "bl_kayit.json"
_MAX_RUN_RECORD_MB = 100


# ---------------------------------------------------------------------------------------------------- helpers
def _json_size(o) -> int:
    return len(json.dumps(o, ensure_ascii=False, default=str))


def _file_info(p: Path) -> dict:
    try:
        return {"exists": p.is_file(), "bytes": p.stat().st_size if p.is_file() else None}
    except OSError:
        return {"exists": False, "bytes": None}


def _num(v):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def _pick(d: dict | None, keys) -> dict:
    d = d or {}
    return {k: d[k] for k in keys if k in d}


# ------------------------------------------------------------------------------------------------ records
def summarize_run_record(path: Path) -> dict:
    """Compact view of ``polyMesher_kayit.json``.

    Keys: path, sema, sonuc, geometry, geometry_sha256, cfg_path, cfg_sha256, cfg_text (the stored ``cfg.metin``),
    ayarlar, asamalar[{ad, sure_s, durum, not}], cad_ozellik, planar{}, hacim_gecisi{}, yuzey_yeniden_kullanim.
    A file that is missing or unreadable gives ``{"path", "error_tr"}``."""
    path = Path(path)
    try:
        if path.stat().st_size > _MAX_RUN_RECORD_MB * 1024 * 1024:
            return {"path": str(path), "error_tr": f"Çalıştırma kaydı çok büyük (> {_MAX_RUN_RECORD_MB} MB), okunmadı."}
        data = json.loads(path.read_text(encoding="utf-8", errors="replace"))
    except (OSError, ValueError) as exc:
        return {"path": str(path), "error_tr": f"Çalıştırma kaydı okunamadı: {exc}"}
    if not isinstance(data, dict):
        return {"path": str(path), "error_tr": "Çalıştırma kaydı beklenen biçimde değil."}
    girdi = data.get("girdi") or {}
    cfg = data.get("cfg") or {}
    return {
        "path": str(path), "sema": data.get("sema"), "sonuc": data.get("sonuc"),
        "geometry": girdi.get("geometri"), "geometry_sha256": girdi.get("sha256"),
        "cfg_path": cfg.get("yol"), "cfg_sha256": cfg.get("sha256"), "cfg_text": cfg.get("metin"),
        "birim": data.get("birim"),
        "ayarlar": data.get("ayarlar") or {},
        "asamalar": [{"ad": a.get("ad"), "sure_s": a.get("sure_s"), "durum": a.get("durum"), "not": a.get("not", "")}
                     for a in (data.get("asamalar") or []) if isinstance(a, dict)],
        "cad_ozellik": data.get("cad_ozellik"),
        "planar": data.get("duzlem"),
        "hacim_gecisi": data.get("hacim_gecisi"),
        "yuzey_yeniden_kullanim": data.get("yuzey_yeniden_kullanim"),
    }


def record_cfg_text(path: Path) -> str | None:
    """The cfg text stored in a run record (``cfg.metin``) or None; used by ``compare_runs`` / ``diff_cfg``."""
    rec = summarize_run_record(path)
    t = rec.get("cfg_text")
    return t if isinstance(t, str) else None


_HEAD_BYTES = 256 * 1024
_HEADER_KEYS = ("sema", "asama", "birim", "olcek", "girdi", "istek", "yamalar")


def _decode_header(head: str) -> dict:
    dec = json.JSONDecoder()
    cut = head.find('"sutunlar"')
    region = head if cut < 0 else head[:cut]
    out = {}
    for key in _HEADER_KEYS:
        m = re.search(r'"' + key + r'"\s*:\s*', region)
        if not m:
            continue
        try:
            out[key], _ = dec.raw_decode(region, m.end())
        except ValueError:
            pass
    return out


def _stream_column_counts(path: Path, start_hint: int = 0) -> dict[int, int] | None:
    """Counts of the integers of ``sutunlar.yama`` (patch index per BL column) without parsing the whole file."""
    marker = re.compile(rb'"sutunlar"\s*:\s*\{\s*"yama"\s*:\s*\[')
    counts: dict[int, int] = {}
    with open(path, "rb") as fh:
        buf = fh.read(_HEAD_BYTES)
        m = marker.search(buf)
        if not m:
            return None
        pos = m.end()
        rest = buf[pos:]
        tail = b""
        while True:
            end = rest.find(b"]")
            chunk = rest if end < 0 else rest[:end]
            data = tail + chunk
            tail = b""
            if end < 0:
                # keep a possibly cut number for the next chunk
                mm = re.search(rb"-?\d*$", data)
                if mm and mm.group(0):
                    tail = mm.group(0)
                    data = data[: mm.start()]
            for tok in re.findall(rb"-?\d+", data):
                k = int(tok)
                counts[k] = counts.get(k, 0) + 1
            if end >= 0:
                return counts
            rest = fh.read(4 * 1024 * 1024)
            if not rest:
                return counts if counts else None


def summarize_bl_record(path: Path, max_mb: float = 200) -> dict:
    """Header and per-patch column counts of ``bl_kayit.json``.

    The large per-column arrays are never loaded: the header is decoded from the first 256 KB and the ``yama``
    column is counted by streaming.  Above ``max_mb`` only the header is read (``columns_per_patch`` is None)."""
    path = Path(path)
    try:
        size = path.stat().st_size
        with open(path, "rb") as fh:
            head = fh.read(_HEAD_BYTES).decode("utf-8", errors="replace")
    except OSError as exc:
        return {"path": str(path), "error_tr": f"BL kaydı okunamadı: {exc}"}
    hdr = _decode_header(head)
    patches = hdr.get("yamalar") if isinstance(hdr.get("yamalar"), list) else []
    girdi = hdr.get("girdi") if isinstance(hdr.get("girdi"), dict) else {}
    out = {"path": str(path), "size_mb": round(size / 1048576, 2), "sema": hdr.get("sema"), "asama": hdr.get("asama"),
           "birim": hdr.get("birim"), "olcek": hdr.get("olcek"), "geometry_sha256": girdi.get("sha256"),
           "request": hdr.get("istek"), "yamalar": patches, "columns": None, "columns_per_patch": None,
           "header_only": True}
    if size > max_mb * 1048576:
        out["note_tr"] = (f"BL kaydı {size / 1048576:.0f} MB (> {max_mb:g} MB): yalnız başlık okundu "
                          "(PM_MCP_MAX_JSON_MB ile artırılabilir).")
        return out
    try:
        counts = _stream_column_counts(path)
    except OSError:
        counts = None
    if counts is not None:
        names = {i: (patches[i] if 0 <= i < len(patches) else f"yama{i}") for i in counts}
        per = {names[i]: n for i, n in sorted(counts.items())}
        out.update(columns=sum(counts.values()), columns_per_patch=per, header_only=False)
    return out


# ---------------------------------------------------------------------------------------------- sections
def _bl_patches(log: dict) -> list[dict]:
    rows = []
    for d in log.get("bl_final", []):
        ds = sorted(((int(k[1:]), v) for k, v in d.items() if re.fullmatch(r"d\d+", k) and _num(v) is not None))
        rs = sorted(((int(k[1:]), v) for k, v in d.items() if re.fullmatch(r"r\d+", k) and _num(v) is not None))
        rows.append({"patch": str(d.get("patch")), "n_requested": d.get("n_istenen"), "faces": d.get("yuz"),
                     "full": d.get("tam"), "transition": d.get("gecis"), "no_layer": d.get("katmansiz"),
                     "d": [v for _, v in ds][:12], "T": d.get("T"), "ratios": [v for _, v in rs][:11],
                     "order_violations": d.get("sira_ihlali"),
                     "nonpositive_projection": d.get("pozitif_olmayan_izdusum")})
    return rows


def _bl_request(log: dict, bl_rec: dict | None) -> dict | None:
    req = {}
    if bl_rec and isinstance(bl_rec.get("request"), dict):
        req.update(bl_rec["request"])
    pats = [{"patch": str(d.get("patch")), "n_requested": d.get("n_istenen"), "h1_requested": d.get("h1_istenen"),
             "T_requested": d.get("T_istenen"), "squeezed": d.get("sikistirilan"), "terminated": d.get("sonlandirilan")}
            for d in log.get("bl_request", [])]
    if pats:
        req["patches"] = pats[:40]
    if log.get("bl_decision"):
        req["decision"] = log["bl_decision"]
    return req or None


def _volratio(log: dict, rec: dict) -> dict | None:
    vr = log.get("volratio") or {}
    ozet = vr.get("ozet") or {}
    if ozet or vr.get("r"):
        tum = (vr.get("r") or {}).get("tum") or {}
        return {"ozet": _pick(ozet, ("asama", "hucre", "ortak_yuz", "V_min", "V_max", "pozitif_olmayan", "komsusuz",
                                     "tau", "tau_ustu_yuz", "tau_esit_ustu_hucre", "SC_max", "SC_max_kupkok")),
                "R_tum": {"p50": tum.get("p50"), "p99": tum.get("p99"), "max": tum.get("max")},
                "SC_max": ozet.get("SC_max")}
    hg = rec.get("hacim_gecisi") if isinstance(rec.get("hacim_gecisi"), dict) else None
    if hg:
        tum = ((hg.get("R_yuz") or {}).get("tum")) or {}
        sc = ((hg.get("SC_hucre") or {}).get("tum")) or {}
        return {"ozet": _pick(hg, ("hucre", "ortak_yuz", "V_min", "V_max", "pozitif_olmayan", "komsusuz", "tau",
                                   "tau_esit_ustu_hucre")),
                "R_tum": {"p50": tum.get("p50"), "p99": tum.get("p99"), "max": tum.get("max")},
                "SC_max": sc.get("max"), "source": "run_record"}
    return None


_PLANAR_KEYS = ("olcut", "tolerans", "yuz", "ustu_once", "tasima_sonrasi_ustu", "ustu_sonra", "tasinan_nokta",
                "bolunen_yuz", "eklenen_yuz", "ucgenlenen_yuz", "en_kotu_once", "en_kotu", "min_flatness_once",
                "min_flatness", "kesilemeyen_alan", "kesilmeyen_kalite", "kalite_siniri_asan", "geri_alinan")


def _planar(log: dict, rec: dict) -> dict | None:
    lp = log.get("planar")
    rp = rec.get("planar") if isinstance(rec.get("planar"), dict) else None
    if not lp and not rp:
        return None
    return {"log": lp, "record": _pick(rp, _PLANAR_KEYS) if rp else None}


def _surface(log: dict) -> dict:
    run_log = logparse._run_log()
    lines = [{"text": t, "warn": bool(w)} for t, w in run_log.surf_lines_tr(log.get("surf") or [])]
    return {"lines_tr": lines[:20], "n_lines": len(lines), "feature_edges": run_log.feature_edge_text(log.get("surf") or []) or None}


def _stages_from_record(rec: dict) -> list[dict]:
    bl = logparse._bl_log()
    state = {"tamam": "done", "bekliyor": "pending", "atlandi": "skipped", "basarisiz": "failed"}
    rows = []
    for a in rec.get("asamalar", []):
        st = state.get(a.get("durum"), "pending")
        rows.append({"name": a.get("ad"), "title_tr": bl.STAGE_TR.get(a.get("ad"), a.get("ad")), "state": st,
                     "state_tr": logparse.STATE_TR.get(st, st), "seconds": a.get("sure_s") if st == "done" else None,
                     "note": a.get("not", ""), "cpu_s": None, "threads": None, "reason": ""})
    return rows


def _record_verdict(sonuc: str | None) -> str | None:
    if not sonuc:
        return None
    if sonuc == "tamam":
        return "valid"
    if sonuc == "basarisiz:CHECK":
        return "invalid"
    if sonuc.startswith("basarisiz"):
        return "failed"
    return None


# ----------------------------------------------------------------------------------------------- main API
# check_polymesh ASCII dosyalarda satır sayar (faces/owner çok GB olabilir); bu eşiğin üstünde atlanır.
POLYMESH_CHECK_MAX_BYTES = 500 * 1024 * 1024


def _polymesh_check_guarded(pm_dir: Path, max_bytes: int | None = None) -> dict:
    """check_polymesh, ama en büyük ağ dosyası `max_bytes` (varsayılan POLYMESH_CHECK_MAX_BYTES) üstündeyse satır
    sayımı atlanır (senkron araç çağrısını dakikalarca bloklamasın). Atlanınca owner başlığındaki nPoints/nCells
    notundan sayılar yine okunur."""
    limit = POLYMESH_CHECK_MAX_BYTES if max_bytes is None else int(max_bytes)
    biggest = 0
    for nm in ("points", "faces", "owner", "neighbour"):
        try:
            biggest = max(biggest, (pm_dir / nm).stat().st_size)
        except OSError:
            pass
    if biggest > limit:
        out: dict = {"ok": None, "skipped": True, "problems": [],
                     "warnings": [f"polyMesh denetimi atlandı: en büyük dosya {biggest / 1048576:.0f} MB "
                                  f"(eşik {limit / 1048576:.0f} MB); satır sayımı çok uzun sürerdi. "
                                  "Hücre sayısı için log / run record'a bakın."],
                     "size_mb": round(biggest / 1048576, 1), "nPoints": None, "nCells": None, "nFaces": None,
                     "nInternalFaces": None, "patches": []}
        try:
            with open(pm_dir / "owner", "rb") as fh:
                head = fh.read(4096).decode("utf-8", "replace")
            m = re.search(r"nPoints:(\d+)\s+nCells:(\d+)\s+nFaces:(\d+)\s+nInternalFaces:(\d+)", head)
            if m:
                out.update(zip(("nPoints", "nCells", "nFaces", "nInternalFaces"), map(int, m.groups())))
        except OSError:
            pass
        return out
    return logparse._rev_checks().check_polymesh(str(pm_dir))


def read_regions(foam_case: Path | None) -> dict | None:
    """``constant/cht_ag.json`` of a multi-region (CHT) mesh, or None."""
    if foam_case is None:
        return None
    try:
        d = json.loads((foam_case / "constant" / "cht_ag.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return d if isinstance(d, dict) and d.get("schema") == "polymesher-cht/1" and d.get("regions") else None


def _polymesh_dir(foam_case: Path | None) -> Path | None:
    if foam_case is None:
        return None
    for cand in (foam_case, foam_case / "polyMesh", foam_case / "constant" / "polyMesh"):
        if (cand / "faces").is_file() or (cand / "owner").is_file():
            return cand
    return None


def _resolve_record(name: str, rel_from_log: str | None, foam_case: Path | None, cwd: Path | None,
                    log_path: Path | None) -> Path | None:
    cands: list[Path] = []
    if foam_case is not None:
        cands.append(foam_case / name)
    if rel_from_log:
        rp = Path(rel_from_log)
        if rp.is_absolute():
            cands.append(rp)
        else:
            if cwd is not None:
                cands.append(cwd / rp)
            if log_path is not None:
                cands.append(log_path.parent / rp)
    for c in cands:
        try:
            if c.is_file():
                return c
        except OSError:
            continue
    return None


def _fit(res: dict, limit: int = MAX_RESULT_CHARS) -> dict:
    """Cut the bulkiest parts until the JSON is below ``limit`` characters."""
    if _json_size(res) <= limit:
        return res
    cut: list[str] = []
    steps = [("run_record.asamalar", lambda r: r.get("run_record") and r["run_record"].update(asamalar=[])),
             ("surface", lambda r: r.update(surface=None)),
             ("tani.en_kotu", lambda r: [k.update(en_kotu=k.get("en_kotu", [])[:1])
                                         for k in (r.get("tani") or {}).get("kumeler", [])]),
             ("planar", lambda r: r.update(planar=None)),
             ("bl.request", lambda r: r.get("bl") and r["bl"].update(request=None)),
             ("quality.tetq", lambda r: r.get("quality") and r["quality"].update(tetq=[])),
             ("bl.patches", lambda r: r.get("bl") and r["bl"].update(patches=r["bl"]["patches"][:10])),
             ("warnings_tr", lambda r: r.update(warnings_tr=r["warnings_tr"][:5])),
             ("stages.note", lambda r: [s.update(note=s["note"][:40]) for s in r.get("stages") or []])]
    for name, fn in steps:
        fn(res)
        cut.append(name)
        if _json_size(res) <= limit:
            break
    res["truncated"] = True
    res["truncated_keys"] = cut
    return res


def mesh_result(*, log_path: Path | None, foam_case: Path | None, fluent_msh: Path | None,
                cfg_text: str | None = None, include: set[str] | None = None,
                job_id: str | None = None, cwd: Path | None = None, run_record: Path | None = None,
                bl_record: Path | None = None, finished: bool | None = None, max_json_mb: float = 200,
                polymesh_check_max_bytes: int | None = None) -> dict:
    """Assemble the ``MeshResult`` of plan section 1.7.

    ``include`` selects the optional sections (default: stages, quality, bl, records, warnings; also planar, volratio,
    surface, polymesh_check).  Extra keyword arguments beyond the plan: ``job_id`` (copied to ``source``), ``cwd``
    (the job's working directory: base of the relative ``[RECORD]``/``[BLRECORD]`` paths of the log), explicit
    record paths, ``finished`` (the process ended: a stage left running is reported as failed) and ``max_json_mb``
    (see ``summarize_bl_record``).

    With the ``quality`` section and a ``<foam_case>/polymesher_tani.json`` that belongs to the mesh (schema
    ``polymesher-tani/1``, same cell count), the result also has the short ``tani`` block of ``tani.tani_block``
    (counts, per set: name, count, bounding box, kind counts, the 3 worst cells / faces).  Without the file (older
    polyMesher, clean mesh with ``diagSets auto``, ``diagSets off``) the key is absent and nothing else changes."""
    inc = set(DEFAULT_INCLUDE) if include is None else {str(x) for x in include}
    log_path = Path(log_path) if log_path else None
    foam_case = Path(foam_case) if foam_case else None
    fluent_msh = Path(fluent_msh) if fluent_msh else None
    cwd = Path(cwd) if cwd else None

    log = logparse.parse_log_file(log_path, finished=finished) if log_path and log_path.is_file() else \
        logparse.parse_log_lines([])
    rr_path = Path(run_record) if run_record else _resolve_record(_RUN_RECORD_NAME, log["records"]["run"], foam_case, cwd, log_path)
    br_path = Path(bl_record) if bl_record else _resolve_record(_BL_RECORD_NAME, log["records"]["bl"], foam_case, cwd, log_path)
    rec = summarize_run_record(rr_path) if rr_path else {}
    bl_rec = summarize_bl_record(br_path, max_json_mb) if (br_path and ("bl" in inc or "records" in inc)) else None
    pm_dir = _polymesh_dir(foam_case)

    check = None
    if pm_dir is not None and ("polymesh_check" in inc or not log["mesh"]["cells"]):
        try:
            check = _polymesh_check_guarded(pm_dir, polymesh_check_max_bytes)
        except Exception as exc:  # noqa: BLE001 - a broken mesh dir must not break the result
            check = {"ok": False, "problems": [f"kontrol çalıştırılamadı: {exc}"], "warnings": []}

    # verdict / timing
    verdict = log["verdict"]
    if verdict is None and not log["has_stages"] and not log["result_line"] and not log["errors"]:
        verdict = _record_verdict(rec.get("sonuc")) if rec else None   # no usable log: fall back to the record
    total = log["total_seconds"]
    if total is None and rec.get("asamalar"):
        secs = [a["sure_s"] for a in rec["asamalar"] if isinstance(a.get("sure_s"), (int, float))]
        total = round(sum(secs), 3) if secs else None

    # mesh
    mesh = dict(log["mesh"])
    if mesh.get("cells") is None:
        if check and check.get("nCells") is not None:
            mesh.update(points=check.get("nPoints"), faces=check.get("nFaces"), internal_faces=check.get("nInternalFaces"),
                        cells=check.get("nCells"))
        elif isinstance(rec.get("hacim_gecisi"), dict) and rec["hacim_gecisi"].get("hucre") is not None:
            mesh["cells"] = rec["hacim_gecisi"]["hucre"]

    cht = read_regions(foam_case)
    if cht:   # multi-region run: the log holds the regions one after another, the summary file all of them
        mesh = {k: None for k in mesh}
        mesh["cells"] = sum(int(r["cells"]) for r in cht["regions"])

    # quality (+ limit fallbacks: run record settings, then cfg text)
    q = log["quality"]
    if cht:
        q["non_ortho_max"] = max(r["maxNonOrtho"] for r in cht["regions"])
        q["skewness_max"] = max(r["maxSkewness"] for r in cht["regions"])
        q["non_ortho_avg"] = None
    lim = q["limits"]
    if lim["maxNonOrtho"] is None or lim["maxSkewness"] is None:
        ay = rec.get("ayarlar") or {}
        for k in ("maxNonOrtho", "maxSkewness"):
            if lim[k] is None and _num(ay.get(k)) is not None:
                lim[k] = ay[k]
        text = cfg_text or rec.get("cfg_text")
        if text and (lim["maxNonOrtho"] is None or lim["maxSkewness"] is None):
            mc = logparse._mesher_cfg()
            lines = mc.split_lines(text)
            for k in ("maxNonOrtho", "maxSkewness"):
                toks = mc.get_key(lines, k) if lim[k] is None else None
                try:
                    if toks:
                        lim[k] = float(toks[0])
                except ValueError:
                    pass

    bl_section = None
    if "bl" in inc:
        bl_section = {"request": _bl_request(log, bl_rec), "patches": _bl_patches(log)[:40],
                      "record": ({"yamalar": bl_rec.get("yamalar"), "columns_per_patch": bl_rec.get("columns_per_patch"),
                                  "columns": bl_rec.get("columns"), "sema": bl_rec.get("sema"),
                                  "size_mb": bl_rec.get("size_mb"), "header_only": bl_rec.get("header_only"),
                                  **({"error_tr": bl_rec["error_tr"]} if "error_tr" in bl_rec else {}),
                                  **({"note_tr": bl_rec["note_tr"]} if "note_tr" in bl_rec else {})}
                                 if bl_rec else None)}

    run_rec_out = None
    if "records" in inc and rec:
        run_rec_out = {"sema": rec.get("sema"), "sonuc": rec.get("sonuc"), "geometry": rec.get("geometry"),
                       "geometry_sha256": rec.get("geometry_sha256"), "cfg_sha256": rec.get("cfg_sha256"),
                       "cfg_text_available": isinstance(rec.get("cfg_text"), str),
                       "asamalar": rec.get("asamalar", [])[:30], "cad_ozellik": rec.get("cad_ozellik"),
                       **({"error_tr": rec["error_tr"]} if "error_tr" in rec else {})}

    foam_pm = (pm_dir if pm_dir is not None else (foam_case / "constant" / "polyMesh" if foam_case else None))
    files: dict[str, dict] = {}
    if log_path:
        files["log"] = _file_info(log_path)
    if fluent_msh:
        files["fluent_msh"] = _file_info(fluent_msh)
    if rr_path:
        files[_RUN_RECORD_NAME] = _file_info(rr_path)
    elif foam_case:
        files[_RUN_RECORD_NAME] = _file_info(foam_case / _RUN_RECORD_NAME)
    if br_path:
        files[_BL_RECORD_NAME] = _file_info(br_path)
    elif foam_case:
        files[_BL_RECORD_NAME] = _file_info(foam_case / _BL_RECORD_NAME)
    if foam_pm:
        for n in ("points", "faces", "owner", "neighbour", "boundary"):
            files[f"polyMesh/{n}"] = _file_info(foam_pm / n)

    res = {
        "source": {"job_id": job_id, "log_path": str(log_path) if log_path else None,
                   "foam_case": str(foam_case) if foam_case else None,
                   "fluent_msh": str(fluent_msh) if fluent_msh else None,
                   "run_record": str(rr_path) if rr_path else None, "bl_record": str(br_path) if br_path else None},
        "verdict": verdict, "result_line": log["result_line"], "complete": log["complete"], "total_seconds": total,
        "stages": (log["stages"] or _stages_from_record(rec)) if "stages" in inc else None,
        "pass_count": log["pass_count"],
        "mesh": mesh,
        "quality": ({**{k: q[k] for k in ("non_ortho_max", "non_ortho_avg", "skewness_max", "oq_min", "oq_threshold",
                                           "oq_below", "negative_volumes", "negative_face_pyramids", "tetq", "limits",
                                           "violations")}, "checkmesh": q.get("checkmesh")} if "quality" in inc else None),
        "bl": bl_section,
        "planar": _planar(log, rec) if "planar" in inc else None,
        "volratio": _volratio(log, rec) if "volratio" in inc else None,
        "auto_repair": ({"bl": log["auto_bl"] or None, "surf": log["auto_surf"] or None}
                        if (log["auto_bl"] or log["auto_surf"]) else None),
        "surface_reuse": log["surface_reuse"] or (rec.get("yuzey_yeniden_kullanim") if rec else None),
        "feature_edges": None,
        "surface": None,
        "warnings_tr": log["warnings_tr"] if "warnings" in inc else None,
        "errors": log["errors"],
        "write_failure_tr": log["write_failure_tr"],
        "run_record": run_rec_out,
        "polymesh_check": check if "polymesh_check" in inc else None,
        "files": files,
        "record_verdict": _record_verdict(rec.get("sonuc")) if rec else None,
    }
    if "surface" in inc:
        s = _surface(log)
        res["feature_edges"] = s.pop("feature_edges")
        res["surface"] = s
    if cht:
        res["regions"] = [{k: r.get(k) for k in ("name", "type", "mesh", "result", "cells", "maxNonOrtho", "maxSkewness")}
                          for r in cht["regions"]]
        res["interfaces"] = cht["interfaces"][:60]
        if cht.get("solidThickness"):   # cells across the metal behind every shared wall
            res["solid_thickness"] = cht["solidThickness"][:60]
        res["conformal"] = cht.get("conformal")
        res["files"]["cht_ag.json"] = _file_info(foam_case / "constant" / "cht_ag.json")
    if log.get("log_truncated"):
        res["log_truncated"] = True
    if "quality" in inc and foam_case is not None:
        blk = tani_mod.tani_block(tani_mod.read_tani(foam_case, cells=mesh.get("cells"), faces=mesh.get("faces")))
        if blk is not None:
            res["tani"] = blk
            res["files"][tani_mod.FILE_NAME] = _file_info(Path(blk["path"]))
    return _fit(res)
