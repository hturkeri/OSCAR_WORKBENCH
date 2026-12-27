"""Quality / comparison worker (WP2): runs in its own process (memory isolation, cancellable) and writes ``result.json``.

CLI (the dispatcher passes everything after ``--worker``; a leading ``--worker`` token is accepted too)::

    quality       --case DIR --out result.json [--metrics a,b ..] [--patches p,q ..] [--bl-patch P] [--bins N]
                  [--worst N] [--audit]
    yplus         --case DIR --out result.json [--patches p,q ..] [--time T] [--target Y] [--nu NU]
    compare-deep  --a DIR --b DIR --out result.json

numpy and the heavy pmgui modules (``meshio_poly``, ``quality``) are imported lazily inside the run functions, never
at import time of this module.  stdout lines (``[WORKER] ...``) go to the job log, never to the MCP stdio pipe (the
runner redirects the child's output into a file).  Exit codes: 0 ok, 1 unexpected error, 2 user-level error
(``result.json`` then holds ``{"ok": false, "error_tr": ...}``)."""
from __future__ import annotations

import argparse
import json
import math
import os
import sys
import time
import traceback
from pathlib import Path

KINDS = ("quality", "yplus", "compare-deep", "tune", "checkmesh")


# ------------------------------------------------------------------------------------------------ helpers
def _log(msg: str) -> None:
    print(f"[WORKER] {msg}", flush=True)


def _err(msg_tr: str):
    from .errors import PmMcpError
    return PmMcpError(msg_tr)


def _jsonable(o):
    """Recursively convert numpy / tuple / non-finite values to plain JSON."""
    if isinstance(o, dict):
        return {str(k): _jsonable(v) for k, v in o.items()}
    if isinstance(o, (list, tuple, set)):
        return [_jsonable(v) for v in o]
    if hasattr(o, "tolist") and not isinstance(o, (str, bytes)):     # numpy array / scalar
        return _jsonable(o.tolist())
    if isinstance(o, float):
        if math.isnan(o):
            return None
        if math.isinf(o):
            return "inf" if o > 0 else "-inf"
    return o


def _split_list(values) -> list[str]:
    out: list[str] = []
    for v in values or []:
        out += [x.strip() for x in str(v).split(",") if x.strip()]
    return out


def write_json_atomic(path: Path, data: dict) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(_jsonable(data), ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, path)


def _setup(args):
    """Make ``pmlib`` ready in this fresh process: ``--repo`` / ``--mesher-dir`` hints (passed by the server) take
    precedence; without them ``pmlib`` falls back to its own defaults / environment (PM_MCP_*)."""
    from . import pmlib
    argv: list[str] = []
    if getattr(args, "repo", None):
        argv += ["--repo", args.repo]
    if getattr(args, "mesher_dir", None):
        argv += ["--mesher-dir", args.mesher_dir]
    if argv:
        from . import config
        pmlib.init(config.load_config(argv))
    return pmlib


# --------------------------------------------------------------------------------------------- quality
def _metric_entry(res, bins: int, worst_n: int) -> dict:
    md = res.metric
    s = res.summary()
    ids, vals = res.worst(worst_n)
    thr = md.thresholds or {}
    return {
        "id": md.metric_id, "display_name": md.display_name, "units": md.units, "domain": md.entity_domain,
        "good_direction": md.good_direction,
        "thresholds": {"warn": thr.get("warn"), "fail": thr.get("fail"), "source": str(thr.get("source", ""))[:160]},
        "summary": {"count": s["count"], "valid": s["valid"], "min": s["min"], "max": s["max"], "mean": s["mean"],
                    "percentiles": s["percentiles"], "beyond_warn": s["beyond_warn"], "beyond_fail": s["beyond_fail"],
                    "na": s["na"], "invalid": s["invalid"],
                    "na_breakdown": s.get("na_breakdown") or None, "invalid_breakdown": s.get("invalid_breakdown") or None},
        "histogram": res.histogram(bins).to_dict(),
        "worst": [{"id": int(i), "value": float(v)} for i, v in zip(ids, vals)],
        "elapsed_s": round(res.elapsed_s, 3),
    }


def _compact_audit(rap: dict) -> dict:
    """Keep the verdict and the summary blocks of ``poly_denetim.denetle``; per measure only the 'all' group stats."""
    keep = ("surum", "vaka", "sayilar", "bilgi", "hacim", "bl", "yuz_sayimlari", "capraz_openfoam", "sure_s", "sonuc")
    out = {k: rap[k] for k in keep if k in rap}
    out["sert"] = {k: {kk: vv for kk, vv in v.items() if kk != "aciklama"} if isinstance(v, dict) else v
                   for k, v in (rap.get("sert") or {}).items()}
    ol = {}
    for name, o in (rap.get("olculer") or {}).items():
        tum = ((o or {}).get("gruplar") or {}).get("tum")
        if tum:
            ol[name] = {"birim": o.get("birim"), "yon": o.get("yon"), "esikler": o.get("esikler"),
                        "tum": {k: tum.get(k) for k in ("n", "n_tanimsiz", "min", "p50", "p99", "max", "ortalama")}}
    out["olculer_ozet"] = ol
    return out


def run_quality(args) -> dict:
    pmlib = _setup(args)
    meshio = pmlib.pmgui("meshio_poly")
    Q = pmlib.pmgui("quality")
    case = Path(args.case)
    t0 = time.perf_counter()
    _log(f"mesh okunuyor: {case}")
    try:
        mesh = meshio.read_openfoam_polymesh(str(case))
    except (meshio.MeshFormatError, OSError) as exc:
        raise _err(f"polyMesh okunamadı ({case}): {exc}") from exc
    t_read = time.perf_counter() - t0
    names = [p.name for p in mesh.patches]
    patches = _split_list(args.patches)
    bad = [p for p in patches + ([args.bl_patch] if args.bl_patch else []) if p not in names and p != "internal"]
    if bad:
        raise _err("Bilinmeyen yama: " + ", ".join(bad) + ". Ağdaki yamalar: " + ", ".join(names) + ".")
    scope = Q.Scope(patches=tuple(patches), boundary_layer=(args.bl_patch,) if args.bl_patch else (),
                    label="sınır tabakası: " + args.bl_patch if args.bl_patch else "")
    _log(f"{mesh.n_cells} hücre, {mesh.n_faces} yüz, {mesh.n_points} nokta ({t_read:.1f} s); doğrulama")
    report = meshio.validate_mesh(mesh)
    rd = report.to_dict()
    issues = [{"severity": sev, "code": i["code"], "message": i["message"], "count": i["count"],
               "sample_ids": i["sample_ids"][:5], "entity": i["entity"]}
              for sev, lst in (("error", rd["errors"]), ("warning", rd["warnings"])) for i in lst][:30]
    metric_ids = _split_list(args.metrics) or list(Q.DEFAULT_METRICS)
    entries = []
    for mid in metric_ids:
        _log(f"ölçüt: {mid}")
        try:
            res = Q.evaluate(mesh, mid, scope)
            entries.append(_metric_entry(res, max(1, int(args.bins)), max(0, int(args.worst))))
        except Q.UnknownMetricError:
            entries.append({"id": mid, "error_tr": f"Bilinmeyen ölçüt: {mid} (polymesher://quality-metrics kaynağına bakın)."})
        except Exception as exc:  # noqa: BLE001 - one broken metric must not lose the others
            entries.append({"id": mid, "error_tr": f"Ölçüt hesaplanamadı: {type(exc).__name__}: {exc}"[:300]})
    audit = None
    if args.audit:
        _log("bağımsız denetim (poly_denetim)")
        try:
            pd = pmlib.mesher_tool("poly_denetim")
            audit = _compact_audit(_jsonable(pd.denetle(mesh, kimlik={"ad": case.name, "kaynak": str(case)})))
        except Exception as exc:  # noqa: BLE001
            audit = {"error_tr": f"Bağımsız denetim çalışmadı: {type(exc).__name__}: {exc}"[:300]}
    tani_blk = None
    try:  # polyMesher'in kendi tanı özeti varsa (polymesher_tani.json) hesaplanan ölçütlerin yanına kısa hali eklenir
        from . import tani as tani_mod
        tani_blk = tani_mod.tani_block(tani_mod.read_tani(case, cells=mesh.n_cells, faces=mesh.n_faces))
    except Exception:  # noqa: BLE001 - tanı yalnız ek bilgidir
        tani_blk = None
    return {
        "ok": True, "kind": "quality", "source": "computed", "case": str(case),
        "elapsed_s": round(time.perf_counter() - t0, 3),
        "mesh": {"cells": mesh.n_cells, "faces": mesh.n_faces, "internal_faces": mesh.n_internal,
                 "points": mesh.n_points,
                 "patches": [{"name": p.name, "type": p.type, "n_faces": p.size} for p in mesh.patches][:100]},
        "scope": scope.describe(),
        "validation": {"ok": bool(rd["ok"]), "issues": issues, "info": rd.get("info")},
        "metrics": entries,
        "audit": audit,
        **({"tani": tani_blk} if tani_blk is not None else {}),
    }


# ------------------------------------------------------------------------------------------ compare-deep
def run_yplus(args) -> dict:
    """First layer heights and y+ of the wall patches (pmgui.yplus.check_case)."""
    pmlib = _setup(args)
    Y = pmlib.pmgui("yplus")
    t0 = time.perf_counter()
    try:
        r = Y.check_case(args.case, args.time, args.target, _split_list(args.patches) or None, args.nu, log=_log)
    except (OSError, ValueError) as exc:        # YPlusError, MeshFormatError
        raise _err(str(exc)) from exc
    return _jsonable({"ok": True, "kind": "yplus", **r, "ozet_tr": Y.report_text(r),
                      "elapsed_s": round(time.perf_counter() - t0, 2)})


def run_compare_deep(args) -> dict:
    pmlib = _setup(args)
    pk = pmlib.mesher_tool("poly_karsilastir")
    t0 = time.perf_counter()
    for label, p in (("a", args.a), ("b", args.b)):
        if not p or not Path(p).exists():
            raise _err(f"Karşılaştırma girdisi '{label}' bulunamadı: {p}")
    _log(f"karşılaştırılıyor: {args.a} <-> {args.b}")
    try:
        k = _jsonable(pk.karsilastir(str(args.a), str(args.b)))
    except (OSError, ValueError) as exc:
        raise _err(f"Karşılaştırma çalışmadı: {exc}") from exc
    a, b = _compact_audit(k["once"]), _compact_audit(k["sonra"])
    diff = {}
    for name in list(a["olculer_ozet"])[:40]:
        if name in b["olculer_ozet"]:
            diff[name] = {"a": a["olculer_ozet"][name]["tum"], "b": b["olculer_ozet"][name]["tum"]}
    return {"ok": True, "kind": "compare-deep", "a": str(args.a), "b": str(args.b),
            "elapsed_s": round(time.perf_counter() - t0, 3),
            "a_audit": {"sayilar": a.get("sayilar"), "sonuc": a.get("sonuc")},
            "b_audit": {"sayilar": b.get("sayilar"), "sonuc": b.get("sonuc")},
            "olculer_fark": diff, "sinir": k.get("sinir"), "bl": k.get("bl"), "sure_s": k.get("sure_s")}


# ------------------------------------------------------------------------------------------------- main

# ------------------------------------------------------------------------------------------------ tune
_TUNE_DROP = ("output", "surfaceSave", "surfaceLoad", "surfaceOnly", "runRecord", "blRecord", "capRecord", "threads")
_TUNE_INCLUDE = {"stages", "quality", "bl", "warnings", "planar", "volratio", "records"}


def _cfg_lines_without(text: str, keys) -> list[str]:
    out = []
    for l in text.splitlines():
        tok = l.split("#", 1)[0].split()
        if tok and tok[0] in keys:
            continue
        out.append(l)
    return out


def _cfg_outputs(text: str) -> dict:
    o = {}
    for l in text.splitlines():
        tok = l.split("#", 1)[0].split()
        if len(tok) >= 3 and tok[0] == "output":
            o[tok[1]] = tok[2]
    return o


def run_tune(args) -> dict:
    """Logdan otomatik ayar iyileştirme döngüsü: temel koşu + her turda tek değişiklik; en iyisi korunur."""
    import shutil
    import subprocess
    from . import cfgtools, results, tuner
    from .config import load_config
    from . import procutil, guikanal

    cfg_path = Path(args.cfg).resolve()
    if not cfg_path.is_file():
        raise _err(f"cfg bulunamadı: {cfg_path}")
    cargv: list[str] = []
    for flag, val in (("--repo", args.repo), ("--mesher-dir", args.mesher_dir), ("--state-dir", args.state_dir),
                      ("--work-dir", args.work_dir), ("--polymesher", args.polymesher)):
        if val:
            cargv += [flag, val]
    scfg = load_config(cargv)
    base_text = cfg_path.read_text(encoding="utf-8", errors="replace")
    cfg_dir = cfg_path.parent
    out_dir = Path(args.out).parent
    durum_p = out_dir / "tune_durum.json"
    backend = args.backend
    if backend == "auto":
        backend = "gui" if guikanal.active(scfg.state_dir) else "headless"
    max_iter = max(1, int(args.max_iter))
    threads = max(1, int(args.threads or scfg.max_threads))
    iters: list[dict] = []
    t0 = time.time()

    def yaz_durum(best=None, bitti=False):
        write_json_atomic(durum_p, _jsonable({"backend": backend, "cfg": str(cfg_path), "max_iter": max_iter,
                                              "turlar": iters, "en_iyi": best, "bitti": bitti,
                                              "gecen_s": round(time.time() - t0, 1)}))

    def gui_msg(text):
        if backend == "gui":
            guikanal.console(scfg.state_dir, "[OTOMATİK AYAR] " + text)

    # --- tek koşu ------------------------------------------------------------------------------
    def kos_headless(i: int, text: str) -> dict:
        tdir = cfg_dir / "_ayar" / f"tur_{i}"
        if tdir.exists():
            shutil.rmtree(tdir, ignore_errors=True)
        tdir.mkdir(parents=True, exist_ok=True)
        rel = tdir.relative_to(cfg_dir).as_posix()
        lines = _cfg_lines_without(text, _TUNE_DROP)
        lines += [f"output openfoam {rel}/foamCase", f"output fluent {rel}/mesh.msh", f"threads {threads}"]
        surf = (cfg_dir / "_ayar" / "surface.pmsurf")
        lines.append(f"surfaceLoad _ayar/surface.pmsurf" if surf.is_file() else "surfaceSave _ayar/surface.pmsurf")
        vcfg = tdir / "mesh.cfg"
        vcfg.write_text("\n".join(lines) + "\n", encoding="utf-8")
        log_p = tdir / "log.txt"
        cmd = scfg.polymesher_cmd(f"{rel}/mesh.cfg")
        env = dict(os.environ)
        env["PATH"] = str(scfg.polymesher_exe.parent) + os.pathsep + env.get("PATH", "")
        kw = procutil.child_popen_kwargs(scfg.job_priority)
        kw.pop("start_new_session", None)   # iptalde koşucunun süreç grubu polyMesher'ı da kapsasın
        with open(log_p, "wb") as fh:
            p = subprocess.Popen(cmd, cwd=str(cfg_dir), stdin=subprocess.DEVNULL, stdout=fh, stderr=subprocess.STDOUT,
                                 env=env, close_fds=True, **kw)
            rc = p.wait(timeout=args.run_timeout)
        res = results.mesh_result(log_path=log_p, foam_case=tdir / "foamCase", fluent_msh=tdir / "mesh.msh",
                                  cfg_text=vcfg.read_text(encoding="utf-8"), include=_TUNE_INCLUDE, cwd=cfg_dir,
                                  finished=True)
        return {"res": res, "log": str(log_p), "foam": str(tdir / "foamCase"), "msh": str(tdir / "mesh.msh"),
                "cfg": str(vcfg), "rc": rc}

    def kos_gui(i: int, text: str) -> dict:
        vcfg = cfg_path if i == 0 else cfg_dir / f"{cfg_path.stem}.tur{i}.cfg"
        if i:
            vcfg.write_text(text, encoding="utf-8")
        guikanal.request_patient(scfg.state_dir, {"action": "load_cfg", "cfg_path": str(vcfg)}, 60.0)
        st = guikanal.wait_idle(scfg.state_dir, float(args.run_timeout), need_geometry=True)
        # durum yanıtı yalnız son 5 koşuyu listeler: yeni koşu, uzunlukla değil koşu numarasıyla anlaşılır
        id_once = max([int(r.get("id") or 0) for r in (st.get("runs") or [])] or [0])
        guikanal.request_patient(scfg.state_dir, {"action": "generate_volume"}, 60.0)
        end = time.monotonic() + float(args.run_timeout)
        while time.monotonic() < end:
            time.sleep(1.0)
            _, st = guikanal.request_patient(scfg.state_dir, {"action": "status", "lines": 3}, 30.0, 3600.0)
            runs = st.get("runs") or []
            son = runs[-1] if runs else {}
            if not st.get("busy") and int(son.get("id") or 0) > id_once and son.get("ended"):
                break
        else:
            raise _err("Arayüzdeki hacim ağı koşusu zaman aşımına uğradı.")
        run = (st.get("runs") or [])[-1]
        if st.get("last_error"):
            _log(f"arayüz hatası: {st['last_error']}")
        wd = Path(run["workdir"])
        outs = _cfg_outputs(text)
        foam = wd / outs.get("openfoam", "foamCase")
        msh = wd / outs.get("fluent", "mesh.msh")
        res = results.mesh_result(log_path=Path(run["log_path"]), foam_case=foam, fluent_msh=msh, cfg_text=text,
                                  include=_TUNE_INCLUDE, cwd=wd, finished=True)
        return {"res": res, "log": run["log_path"], "foam": str(foam), "msh": str(msh), "cfg": str(vcfg),
                "rc": 0 if run.get("ok") else 1}

    kos = kos_gui if backend == "gui" else kos_headless

    # --- döngü ---------------------------------------------------------------------------------
    gui_msg(f"başladı: {cfg_path.name}, en çok {max_iter} tur (temel koşu dahil)")
    best_text, best_changes = base_text, {}
    tried: set = set()
    base_cells = None
    best = None
    i = 0
    while i < max_iter:
        if i == 0:
            cand = {"id": "temel", "set": {}, "neden_tr": "temel koşu (kullanıcının ayarları)"}
        else:
            m_best = best["olculer"]
            keys = cfgtools.parse_cfg_text(best_text)["keys"]
            # aynı öneri aynı en-iyi temelde bir kez denenir; temel değişince (kabul edilen tur) yeniden denenebilir
            props = tuner.propose(m_best, tuner.current_settings(keys), {k for (k, b) in tried if b == best["tur"]})
            if not props:
                _log("öneri kalmadı; döngü bitti")
                gui_msg("önerilecek başka ayar kalmadı")
                break
            cand = props[0]
            tried.add((cand["id"], best["tur"]))
        text = tuner.apply_changes(best_text, cand["set"]) if cand["set"] else best_text
        _log(f"tur {i}/{max_iter - 1}: {cand['neden_tr']}")
        gui_msg(f"tur {i}: {cand['neden_tr']}")
        t1 = time.time()
        r = kos(i, text)
        m = tuner.metrics(r["res"])
        if base_cells is None:
            base_cells = m.get("cells") or None
        puan = tuner.score(m, base_cells, args.cell_growth)
        changes = dict(best_changes, **cand["set"])
        it = {"tur": i, "id": cand["id"], "degisiklik": changes, "bu_tur": cand["set"], "neden_tr": cand["neden_tr"],
              "puan": puan, "olculer": m, "teshis": tuner.diagnose(m), "log_path": r["log"], "foam_case": r["foam"],
              "fluent_msh": r["msh"], "cfg_path": r["cfg"], "sure_s": round(time.time() - t1, 2)}
        better = best is None or puan < best["puan"] - tuner.IMPROVE_EPS
        it["kabul"] = bool(better)
        iters.append(it)
        if better:
            best, best_text, best_changes = it, text, changes
        msg = (f"tur {i}: {m.get('result_line') or m.get('verdict')}; puan {puan}"
               f" ({'KABUL' if better else 'geri alındı'}); hacim oranı {m.get('vr_max')}, OQ min {m.get('oq_min')}, "
               f"non-ortho {m.get('non_ortho_max')}, çarpıklık {m.get('skewness_max')}, hücre {m.get('cells')}")
        _log(msg)
        gui_msg(msg)
        yaz_durum(best)
        i += 1

    # --- sonuç ---------------------------------------------------------------------------------
    ayarli = None
    if best and best["tur"] != 0:
        ayarli = cfg_dir / f"{cfg_path.stem}.ayarli.cfg"
        ayarli.write_text(tuner.apply_changes(base_text, best["degisiklik"]), encoding="utf-8")
    kopyalanan = []
    if backend == "headless" and best:
        outs = _cfg_outputs(base_text)
        for kind, src in (("openfoam", Path(best["foam_case"])), ("fluent", Path(best["fluent_msh"]))):
            dst_rel = outs.get(kind)
            if not dst_rel or not src.exists():
                continue
            dst = (cfg_dir / dst_rel)
            try:
                if dst.is_dir():
                    shutil.rmtree(dst)
                elif dst.exists():
                    dst.unlink()
                (shutil.copytree if src.is_dir() else shutil.copy2)(src, dst)
                kopyalanan.append(str(dst))
            except OSError as exc:
                _log(f"çıktı kopyalanamadı ({dst}): {exc}")
    elif backend == "gui" and best and iters and iters[-1]["tur"] != best["tur"]:
        # arayüz en iyi turu göstersin: en iyi ayarlarla son kez üret
        _log("arayüzde en iyi ayarlarla son üretim")
        gui_msg(f"en iyi tur {best['tur']} arayüzde yeniden üretiliyor")
        r = kos(max_iter + 1, best_text)
        best = dict(best, log_path=r["log"], foam_case=r["foam"], fluent_msh=r["msh"])
    ozet = tuner.summary_tr(iters, best or {"tur": 0})
    gui_msg("bitti: " + ozet)
    yaz_durum(best, bitti=True)
    return {"ok": True, "kind": "tune", "backend": backend, "cfg": str(cfg_path), "turlar": iters, "en_iyi": best,
            "ayarli_cfg": str(ayarli) if ayarli else None, "kopyalanan_ciktilar": kopyalanan, "ozet_tr": ozet,
            "korunan_ilke_tr": "Yalnız ağ kalitesi düğmeleri değiştirildi (" + ", ".join(tuner.TUNABLE) + "); "
                               "geometri, yamalar, periyodik ve katman tanımına dokunulmadı.",
            "sure_s": round(time.time() - t0, 1)}

# ------------------------------------------------------------------------------------------- checkMesh
def run_checkmesh(args) -> dict:
    """OpenFOAM checkMesh (MiHAD CFD çalışma zamanı) bu vakada: log.checkMesh ve polyMesh/sets vakaya yazılır."""
    from . import checkmesh
    from .errors import PmMcpError
    case = Path(args.case)
    if not (case / "constant" / "polyMesh" / "faces").is_file() and not (case / "constant" / "polyMesh" / "faces.gz").is_file():
        raise PmMcpError(f"Vakada polyMesh yok: {case / 'constant' / 'polyMesh'}", code="not_found")
    if not (case / "system" / "controlDict").is_file():
        raise PmMcpError(f"Vakada system/controlDict yok (checkMesh bir OpenFOAM vakası ister): {case}", code="invalid")
    repo = Path(args.repo) if args.repo else Path(__file__).resolve().parents[3]
    inst, tried = checkmesh.find_installation(repo, args.foam_root)
    if inst is None:
        raise PmMcpError("checkMesh içeren MiHAD CFD / OpenFOAM çalışma zamanı bulunamadı. Denenen: " + "; ".join(tried or ["(yok)"])
                         + ". foam_root ya da PM_MCP_FOAM_ROOT ile verin.", code="no_runtime")
    cm_args = [a for a in str(args.cm_args or "").split() if a]
    t0 = time.time()
    rc, lines = checkmesh.run(case, inst, cm_args, case / "log.checkMesh")
    res = checkmesh.parse(lines)
    res.update({"ok": True, "kind": "checkmesh", "case": str(case), "return_code": rc, "args": cm_args,
                "log": str(case / "log.checkMesh"), "sets_dir": str(case / "constant" / "polyMesh" / "sets"),
                "runtime": {"root": str(inst.root), "version": inst.version}, "sure_s": round(time.time() - t0, 1)})
    if not res.get("finished"):
        res["ozet_tr"] = f"checkMesh tamamlanmadı (dönüş kodu {rc}); log: {case / 'log.checkMesh'}"
    return res


def _parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="worker", description="polyMesher MCP worker")
    ap.add_argument("kind", choices=KINDS)
    ap.add_argument("--out", required=True, help="result.json yolu")
    ap.add_argument("--case")
    ap.add_argument("--metrics", nargs="*", default=[])
    ap.add_argument("--patches", nargs="*", default=[])
    ap.add_argument("--bl-patch", default=None)
    ap.add_argument("--bins", type=int, default=10)
    ap.add_argument("--worst", type=int, default=10)
    ap.add_argument("--audit", action="store_true")
    ap.add_argument("--time", default=None)
    ap.add_argument("--target", type=float, default=1.0)
    ap.add_argument("--nu", type=float, default=None)
    ap.add_argument("--a")
    ap.add_argument("--b")
    ap.add_argument("--repo")
    ap.add_argument("--mesher-dir")
    ap.add_argument("--cfg")
    ap.add_argument("--state-dir")
    ap.add_argument("--work-dir")
    ap.add_argument("--polymesher")
    ap.add_argument("--backend", choices=["auto", "gui", "headless"], default="auto")
    ap.add_argument("--max-iter", type=int, default=4)
    ap.add_argument("--threads", type=int, default=0)
    ap.add_argument("--cell-growth", type=float, default=1.6)
    ap.add_argument("--run-timeout", type=float, default=24 * 3600.0)
    ap.add_argument("--foam-root", default=None)
    ap.add_argument("--cm-args", default="", help="checkMesh argümanları, boşlukla ayrılmış (ör. '-allGeometry -allTopology')")
    return ap


def main(argv: list[str]) -> int:
    argv = list(argv)
    if argv and argv[0] == "--worker":
        argv = argv[1:]
    try:
        args, _extra = _parser().parse_known_args(argv)
    except SystemExit as exc:           # argparse error: keep the contract (return code, no exception)
        return int(exc.code or 2)
    out = Path(args.out)
    try:
        if args.kind == "quality":
            if not args.case:
                raise _err("--case gerekli.")
            result = run_quality(args)
        elif args.kind == "yplus":
            if not args.case:
                raise _err("--case gerekli.")
            result = run_yplus(args)
        elif args.kind == "checkmesh":
            if not args.case:
                raise _err("--case gerekli.")
            result = run_checkmesh(args)
        elif args.kind == "tune":
            if not args.cfg:
                raise _err("--cfg gerekli.")
            result = run_tune(args)
        else:
            result = run_compare_deep(args)
        write_json_atomic(out, result)
        _log(f"tamam: {out}")
        return 0
    except Exception as exc:  # noqa: BLE001
        from .errors import PmMcpError
        user = isinstance(exc, PmMcpError)
        msg = getattr(exc, "message_tr", None) or str(exc)
        payload = {"ok": False, "kind": args.kind, "error_tr": msg if user else f"Beklenmeyen hata: {type(exc).__name__}: {msg}"}
        if not user:
            payload["traceback"] = traceback.format_exc()[-2000:]
        try:
            write_json_atomic(out, payload)
        except OSError:
            pass
        print(f"[WORKER] hata: {payload['error_tr']}", flush=True)
        return 2 if user else 1


if __name__ == "__main__":      # pragma: no cover
    sys.exit(main(sys.argv[1:]))
