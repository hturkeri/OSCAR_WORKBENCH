"""Ağ hücresi: polyMesher v30 (C++ exe + PyQt5 arayüzü).

Gerçek arayüzler (ref/Claude_Mesher_BL):
* `polyMesher.exe --list geometry.step` (ve GUI'nin kullandığı `--tessellate geometry.step cad.vtk`) stdout'a
  `BBOX`, `VOLUME`, `FACE <id> <tür> <alan> <cx> <cy> <cz> <STEP-yüz-adı>` satırlarını yazar.
* cfg'de yama `patch <ad> [type <tip>] [faces <id...>] [label <lab...>]` (polyMesher.cpp ~1242-1256, ~8460): `label`,
  STEP yüz adıyla ALT DİZE eşleşmesidir, satırlar sırayla uygulanır (sonraki ezer), eşleşmeyenler `defaultPatch`.
  Varsayılan kip `label` (`patch <ad> type <tip> label <ad>`, ad uzunluğuna göre artan sırada); ayar
  `patch_mode="faces"` eski FACE-numarası eşlemesini kullanır (`--list` zorunlu).
* `polyMesher.exe case.cfg`; stdout'ta `[STAGE]`, `[TETQ]`, `[POLYQ]`, son satır `RESULT: ...`.
* Arayüz: `python polymesher_gui.py [project.json]`. v30 kopyasında `DESIGNLOOP_SAVE_TO` kancası YOK (docs/BILESEN_EKSIKLERI.md);
  kanca varsa o dosya, yoksa GUI'nin "Projeyi kaydet" ile yazdığı project.json okunur.
"""
from __future__ import annotations

import os
import shutil
import sys
import time
from pathlib import Path

from workbench.core import fsutil
from workbench.core.registry import CellType

from . import mesher_cfg as mc
from .base import (gui_python_exe, CellEngine, EngineContext, EngineError, EngineResult, check_cancel, find_exe, guarded, launch_gui,
                   read_json_atomic, reset_dir, run_process, tool_setting, upstream_output, write_json_atomic)
from .foamtools import has_polymesh, patches_of, read_counts

STAGE = ".pm_stage"
SURF = "surface.pmsurf"
_GENERIC_LABEL = __import__("re").compile(r"^((face|f|surface|s)[_ .\-]?\d+|(scdoc|sab):.*)$", __import__("re").I)


def has_gui_modules() -> bool:
    """Workbench'in kendi ortamında polyMesher arayüzünün bağımlılıkları (PyQt5, vtk) var mı?"""
    import importlib.util
    try:
        return all(importlib.util.find_spec(m) is not None for m in ("PyQt5", "vtk"))
    except (ImportError, ValueError):
        return False


class PolyMesherEngine(CellEngine):
    engine_id = "polymesher"
    cell_type = CellType.MESH
    title = "polyMesher"
    input_types = (CellType.GEOMETRY, CellType.EXTERNAL_DATA, CellType.MESH)

    # ------------------------------------------------------------------ yollar
    def mesher_dir(self, ctx) -> Path:
        return Path(tool_setting(ctx.settings, "mesher_dir"))

    def backend(self, ctx) -> str:
        env = os.environ.get("POLYMESHER", "")
        if env and os.path.isfile(env):
            return env
        return find_exe([self.mesher_dir(ctx)], "polyMesher")

    def gui_python(self, ctx) -> str:
        """polyMesher arayüzünü (PyQt5 + VTK) çalıştıracak Python. Öncelik: Seçenekler'de açıkça verilen yol >
        Workbench'in kendi ortamı (PyQt5 ve vtk içe aktarılabiliyorsa; PySide6 ile aynı ortamda durabilir, arayüz
        ayrı süreçtir) > <mesher_dir>/.venv > %USERPROFILE%/Downloads/Claude_Mesher_BL/.venv."""
        from workbench.core.settings import is_legacy_default
        p = tool_setting(ctx.settings, "mesher_python")
        if p and p not in ("python", "pythonw") and not (is_legacy_default("mesher_python", p)
                                                         and not os.path.isfile(p)):
            return gui_python_exe(p)
        if has_gui_modules():
            return gui_python_exe(sys.executable)
        dirs = [self.mesher_dir(ctx) / ".venv", Path.home() / "Downloads" / "Claude_Mesher_BL" / ".venv"]
        for d in dirs:
            for cand in (d / "Scripts" / "pythonw.exe", d / "Scripts" / "python.exe", d / "bin" / "python"):
                if cand.is_file():
                    return str(cand)
        raise EngineError("polyMesher arayüzü için Python ortamı bulunamadı (PyQt5 + vtk gerekli). Workbench klasöründeki "
                          "install_windows.bat'ı çalıştırın (PyQt5 kurar) ya da Seçenekler > polyMesher arayüzü "
                          "Python'a PyQt5 ve vtk kurulu bir python(w).exe yazın.")

    def gui_script(self, ctx) -> Path:
        gui = self.mesher_dir(ctx) / "polymesher_gui.py"
        if not gui.is_file():
            raise EngineError(f"polyMesher arayüzü bulunamadı: {gui} (Seçenekler > polyMesher dizini; gömülü kopya: "
                              "bilesenler\\polymesher)")
        return gui

    def _template(self, ctx) -> list[str]:
        txt = (ctx.cell.settings or {}).get("cfg_text")
        return mc.template_lines(txt if txt and txt.strip() else mc.DEFAULT_TEMPLATE)

    # ------------------------------------------------------------------ sözleşme
    def accepts(self, src) -> bool:
        if src.type in (CellType.GEOMETRY, CellType.MESH):
            return True
        if src.type == CellType.EXTERNAL_DATA:
            o = src.outputs or {}
            return (not o) or any(k in o for k in ("step", "foam_case", "fluent_msh"))
        return False

    def validate(self, ctx) -> list[str]:
        msgs = []
        if not os.path.isfile(self.backend(ctx)):
            msgs.append(f"polyMesher.exe bulunamadı: {self.backend(ctx)} (Seçenekler > polyMesher klasörü).")
        st = ctx.cell.settings or {}
        if st.get("cfg_text") is not None and not str(st["cfg_text"]).strip():
            msgs.append("cfg şablonu boş.")
        return msgs

    def available_parameters(self, ctx) -> list[dict]:
        lines = self._template(ctx)
        out = []
        for key, (label, unit) in {**mc.SCALAR_PARAMS, **mc.LAYER_PARAMS}.items():
            v = mc.get_param(lines, key)
            if v is None:
                continue
            out.append({"key": key, "name": label, "value": v, "unit": unit, "direction": "input"})
        metrics = (ctx.cell.outputs or {}).get("metrics", {}) or {}
        for key, label, unit in mc.OUTPUT_PARAMS:
            out.append({"key": key, "name": label, "value": metrics.get(key, 0.0), "unit": unit, "direction": "output"})
        return out

    # ------------------------------------------------------------------ yardımcılar
    def _list_faces(self, ctx, backend: str, step: Path) -> dict:
        _c, ident = upstream_output(ctx, "face_identities")
        if ident and os.path.isfile(ident):
            # SCDOC kaynağı: GUI'deki gibi --tessellate + face_identities -> "MATCH <yüz> <moniker>"
            shutil.copyfile(ident, step.parent / "face_identities.txt")
            lines: list[str] = []
            rc = run_process([backend, "--tessellate", step.name, "cad.vtk", "face_identities.txt"], cwd=step.parent,
                             log=ctx.log, cancel=ctx.cancel, capture=lines)
            check_cancel(ctx)
            info = mc.parse_face_lines(lines) if rc == 0 else {"faces": {}}
            if not info["faces"]:
                raise EngineError("polyMesher SCDOC geometrisini okuyamadı (FACE satırı yok).")
            info["match"] = mc.parse_match_lines(lines)
            return info
        lines = []
        rc = run_process([backend, "--list", step.name], cwd=step.parent, log=ctx.log, cancel=ctx.cancel, capture=lines)
        check_cancel(ctx)
        info = mc.parse_face_lines(lines) if rc == 0 else {"faces": {}}
        if not any(f.get("label") for f in info["faces"].values()):
            # GUI'nin kullandığı yol: --tessellate (aynı FACE satırları)
            lines = []
            rc = run_process([backend, "--tessellate", step.name, "cad.vtk"], cwd=step.parent, log=ctx.log,
                             cancel=ctx.cancel, capture=lines)
            check_cancel(ctx)
            info2 = mc.parse_face_lines(lines) if rc == 0 else {"faces": {}}
            if info2["faces"]:
                info = info2
        if not info["faces"]:
            raise EngineError("polyMesher geometriyi okuyamadı (FACE satırı yok): STEP dosyasını kontrol edin.")
        if not any(f.get("label") for f in info["faces"].values()):
            # Gmsh STEP yüz adlarını içe aktarmaz: persistCAD'in adlandırılmış seçimlerini geometrik olarak eşle
            info["geo_match"] = self._geometric_match(ctx, backend, step)
        return info

    def _geometric_match(self, ctx, backend: str, step: Path) -> dict:
        from .step_faces import match_named_faces, read_cad_vtk
        try:
            text = step.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return {}
        if "ADVANCED_FACE('" not in text.replace("ADVANCED_FACE('',", ""):
            return {}                                     # STEP'te adlı yüz yok
        vtk = step.parent / "cad.vtk"
        if not vtk.is_file():
            run_process([backend, "--tessellate", step.name, "cad.vtk"], cwd=step.parent, log=ctx.log,
                        cancel=ctx.cancel, capture=[])
            check_cancel(ctx)
        try:
            pts, tris, face = read_cad_vtk(vtk)
            got, warns = match_named_faces(text, pts, tris, face)
        except Exception as exc:  # noqa: BLE001 - eşleme yedektir; başarısızsa ad/etiket yolu sürer
            ctx.log(f"UYARI: STEP yüz adları geometrik olarak eşlenemedi: {exc}")
            return {}
        for w in warns:
            ctx.log("UYARI: " + w)
        if got:
            ctx.log("STEP yüz adları geometrik eşlendi: " + ", ".join(f"{n} -> {ids}" for n, ids in got.items()))
        return got

    def _wanted_names(self, ctx, faces: dict) -> list[str]:
        st = ctx.cell.settings or {}
        names: list[str] = []
        _c, ns = upstream_output(ctx, "named_selections")
        for s in ns or []:
            n = s.get("name") if isinstance(s, dict) else str(s)
            if n and n not in names:
                names.append(n)
        for n in (st.get("patch_map") or {}):
            if n not in names:
                names.append(n)
        if not names:       # adlandırılmış seçim bilgisi yok (Dış Veri STEP): STEP'teki anlamlı yüz adları
            for f in faces.values():
                lab = f.get("label", "").strip()
                if lab and not _GENERIC_LABEL.match(lab) and lab not in names:
                    names.append(lab)
        return names

    def _patches_for(self, ctx, info: dict):
        st = ctx.cell.settings or {}
        faces = info["faces"]
        if "match" in info:
            return self._patches_from_monikers(ctx, info)
        if info.get("geo_match"):
            return self._patches_from_geo(ctx, info)
        wanted = self._wanted_names(ctx, faces)
        labels: dict = {}
        if st.get("patch_mode", "label") == "label" and wanted:
            patches, labels, warns = mc.label_patches(wanted, st.get("patch_map"))
            for w in warns:
                ctx.log("UYARI: " + w)
            got, missing, unassigned = mc.replay_labels(faces, patches, labels)
            patches = [(n, t, got.get(n, [])) for n, t, _x in patches if n not in missing]
            labels = {n: l for n, l in labels.items() if n not in missing}
            if not got:          # --list etiket vermedi: doğrulanamaz, yamalar yine de yazılır
                missing = []
        else:
            patches, missing, unassigned = mc.assign_faces(faces, wanted, st.get("patch_map"))
        taken = {i for _, _, ids in patches for i in ids}
        # GUI durumundan gelen açık yüz numaralı bölgeler (adla eşleşemeyenler)
        have = {p[0] for p in patches}
        for z in st.get("zones", []) or []:
            tok = mc.patch_token(z["name"])
            ids = [i for i in z.get("faces", []) if i in faces and i not in taken]
            if tok in have or not ids:
                continue
            patches.append((tok, z.get("type", "wall"), ids))
            labels.pop(tok, None)
            taken.update(ids)
            have.add(tok)
            missing = [m for m in missing if mc.patch_token(m) != tok]
        unassigned = sorted(i for i in faces if i not in taken)
        return patches, missing, unassigned, labels

    def _apply_default_patch(self, ctx, patches, unassigned, labels):
        """Üst geometri 'default_patch' ipucu verirse (Swirler Designer: 'wall_swirler') eşleşmeyen yüzler o yamaya
        katılır — step_faces analitik olmayan yüzleri (SURFACE_OF_REVOLUTION / LINEAR_EXTRUSION) eşleyemez. İpucu
        yoksa davranış değişmez (atanmamış yüzler varsayılan 'walls' yaması)."""
        _c, hint = upstream_output(ctx, "default_patch")
        if not hint or not unassigned:
            return patches, unassigned
        tok = mc.patch_token(str(hint))
        out, done = [], False
        for n, t, ids in patches:
            if n == tok:
                ids = sorted(set(ids) | set(unassigned))
                done = True
            out.append((n, t, ids))
        if not done:
            out.append((tok, "wall", sorted(unassigned)))
        labels.pop(tok, None)
        ctx.log(f"{len(unassigned)} eşleşmeyen yüz '{tok}' yamasına katıldı (geometri ipucu)")
        return out, []

    def _patches_from_geo(self, ctx, info: dict):
        """STEP adlı yüzlerinin geometrik eşlemesinden yüz numaralı yamalar."""
        st = ctx.cell.settings or {}
        pmap = st.get("patch_map") or {}
        faces, got = info["faces"], info["geo_match"]
        wanted = self._wanted_names(ctx, faces)
        used: set[int] = set()
        patches, missing = [], []
        for name in wanted or list(got):
            tok = mc.patch_token(name)
            ids = sorted(set(got.get(name, [])) - used)
            if tok == mc.DEFAULT_PATCH:
                continue
            if not ids:
                missing.append(tok)
                continue
            used.update(ids)
            patches.append((tok, pmap.get(tok) or mc.zone_type_from_name(tok), ids))
        unassigned = sorted(i for i in faces if i not in used)
        return patches, missing, unassigned, {}

    def _patches_from_monikers(self, ctx, info: dict):
        """SCDOC adlandırılmış seçimleri -> yüz numaralı yamalar (polymesher_gui._zones_from_named_selections)."""
        st = ctx.cell.settings or {}
        faces, match = info["faces"], info["match"]
        if match.get("error"):
            raise EngineError("SCDOC yüz eşleşmesi başarısız: " + match["error"])
        tag_of = match["tags"]
        _c, ns = upstream_output(ctx, "named_selections")
        pmap = st.get("patch_map") or {}
        used: set[int] = set()
        patches, missing = [], []
        for sel in ns or []:
            if not isinstance(sel, dict):
                continue
            tok = mc.patch_token(sel.get("name", ""))
            ids = sorted({tag_of[m] for m in sel.get("monikers") or [] if m in tag_of} - used)
            if tok == mc.DEFAULT_PATCH:          # GUI: varsayılan duvar bölgesi atanmamış yüzlerdir
                continue
            if not ids:
                missing.append(tok)
                continue
            used.update(ids)
            patches.append((tok, pmap.get(tok) or mc.zone_type_from_name(tok), ids))
        unassigned = sorted(i for i in faces if i not in used)
        ctx.log("Adlandırılmış seçimler: " + ", ".join(f"{n} ({t}, {len(i)} yüz)" for n, t, i in patches))
        return patches, missing, unassigned, {}

    # ------------------------------------------------------------------ güncelle
    @guarded
    def update(self, ctx) -> EngineResult:
        st = ctx.cell.settings or {}
        _c, step_src = upstream_output(ctx, "step")
        if not step_src:
            # Dış Veri'den hazır ağ: olduğu gibi geçir
            _c2, fc = upstream_output(ctx, "foam_case")
            _c3, fm = upstream_output(ctx, "fluent_msh")
            if fc or fm:
                return self._passthrough(ctx, fc, fm)
            raise EngineError("Üst hücrede STEP geometrisi yok (önce geometriyi güncelleyin).")
        backend = self.backend(ctx)
        if not os.path.isfile(backend):
            raise EngineError(f"polyMesher.exe bulunamadı: {backend}")
        wd = ctx.workdir
        wd.mkdir(parents=True, exist_ok=True)
        step = wd / "geometry.step"
        shutil.copyfile(step_src, step)
        info = self._list_faces(ctx, backend, step)
        patches, missing, unassigned, labels = self._patches_for(ctx, info)
        patches, unassigned = self._apply_default_patch(ctx, patches, unassigned, labels)
        for m in missing:
            ctx.log(f"UYARI: adlandırılmış seçim '{m}' STEP yüz adlarında bulunamadı (yama oluşturulmadı)")
        wall_names = [n for n, t, _ in patches if t == "wall"] + ([mc.DEFAULT_PATCH] if unassigned else [])
        lines, bad = mc.apply_params(self._template(ctx), ctx.params or {})
        for k in bad:
            ctx.log(f"UYARI: parametre '{k}' cfg'ye uygulanamadı")
        lines = mc.resolve_walls(lines, wall_names)
        fluent = bool(st.get("fluent", True))
        # yüzey ağı yeniden kullanımı (polyMesher parmak izini kendisi doğrular)
        reuse = self._supports_reuse(backend)
        surface_load = None
        if reuse:
            cand = wd / SURF
            _c4, up_surf = upstream_output(ctx, "surface_file", types=(CellType.MESH,))
            if not cand.is_file() and up_surf and os.path.isfile(up_surf):
                shutil.copyfile(up_surf, cand)
            if cand.is_file():
                surface_load = SURF
        extra = list(st.get("extra_cfg", []) or [])
        user_cfg = mc.build_cfg(lines, geometry="geometry.step", patches=patches, labels=labels,
                                output_openfoam="foamCase",
                                output_fluent="mesh.msh" if fluent else None, bbox=info.get("bbox"),
                                extra=extra, surface_load=surface_load)
        (wd / "mesh.cfg").write_text("\n".join(user_cfg) + "\n", encoding="utf-8")
        stage = reset_dir(wd / STAGE)
        run_cfg = mc.build_cfg(lines, geometry="geometry.step", patches=patches, labels=labels,
                               output_openfoam=f"{STAGE}/foamCase",
                               output_fluent=f"{STAGE}/mesh.msh" if fluent else None, bbox=info.get("bbox"),
                               extra=extra, surface_load=surface_load,
                               surface_save=f"{STAGE}/{SURF}" if reuse else None)
        (stage / "mesh.cfg").write_text("\n".join(run_cfg) + "\n", encoding="utf-8")
        ctx.log(f"cfg yazıldı: {wd / 'mesh.cfg'} ({len(patches)} adlı yama, atanmamış yüz: {len(unassigned)})")
        t0 = time.monotonic()
        out_lines: list[str] = []
        rc = run_process([backend, f"{STAGE}/mesh.cfg"], cwd=wd, env=self._env(ctx), log=ctx.log, cancel=ctx.cancel,
                         capture=out_lines, log_file=wd / "polyMesher.log")
        check_cancel(ctx)
        parsed = mc.parse_mesher_log(out_lines)
        verdict = parsed["verdict"]
        if rc != 0 or not parsed["result"] or verdict in ("invalid", "unknown", None):
            why = parsed["result"] or ("; ".join(parsed["errors"][-2:]) or f"çıkış kodu {rc}")
            raise EngineError(f"polyMesher başarısız: {why}")
        if not has_polymesh(stage / "foamCase"):
            raise EngineError("polyMesher polyMesh üretmedi (foamCase/constant/polyMesh yok).")
        # sahnelenen çıktıları yerine taşı (başarısız koşu önceki çıktıyı bozmaz)
        self._commit(stage / "foamCase", wd / "foamCase")
        fluent_path = None
        if fluent and (stage / "mesh.msh").is_file():
            fsutil.replace(stage / "mesh.msh", wd / "mesh.msh")
            fluent_path = str(wd / "mesh.msh")
        surf_path = None
        if (stage / SURF).is_file():
            fsutil.replace(stage / SURF, wd / SURF)
        if (wd / SURF).is_file():
            surf_path = str(wd / SURF)
        shutil.rmtree(stage, ignore_errors=True)
        hints = {n: t for n, t, _ in patches}
        hints[mc.DEFAULT_PATCH] = "wall"
        plist = patches_of(wd / "foamCase", hints)
        counts = read_counts(wd / "foamCase")
        s = parsed["summary"]
        cells = int(s.get("cells") or counts.get("nCells") or 0)
        metrics = {"cells": float(cells)}
        if "nonOrthoMax" in s:
            metrics["non_orthogonality_max"] = s["nonOrthoMax"]
        if "skewnessMax" in s:
            metrics["skewness_max"] = s["skewnessMax"]
        if "min" in parsed["polyq"]:
            metrics["orthogonal_quality_min"] = float(parsed["polyq"]["min"])
        if parsed["tetq"] and "min" in parsed["tetq"][0]:
            metrics["tet_quality_min"] = float(parsed["tetq"][0]["min"])
        outputs = {"foam_case": str(wd / "foamCase"), "fluent_msh": fluent_path, "patches": plist, "cells": cells,
                   "step": str(step), "surface_file": surf_path, "metrics": metrics, "cfg": str(wd / "mesh.cfg"),
                   "named_selections": [{"name": n, "kind": "patch", "status": t} for n, t, _ in patches]}
        msg = f"{cells} hücre, {len(plist)} yama ({time.monotonic() - t0:.0f} s)"
        if verdict == "valid_limits_exceeded":
            msg += f"; kalite sınırları aşıldı: {parsed['result']}"
        return EngineResult(True, outputs=outputs, out_params=dict(metrics), message=msg)

    def _supports_reuse(self, backend: str) -> bool:
        try:
            with open(backend, "rb") as f:
                return b"surfaceLoad" in f.read()
        except OSError:
            return False

    def _env(self, ctx) -> dict:
        env = dict(os.environ)
        env["PATH"] = str(self.mesher_dir(ctx)) + os.pathsep + env.get("PATH", "")
        return env

    @staticmethod
    def _commit(src: Path, dst: Path) -> None:
        """Sahnelenen dizini yerine taşı; Windows kilidinde yeniden dener, kalıcı kilitte anlaşılır EngineError."""
        old = dst.with_name(dst.name + ".old")
        try:
            fsutil.rmtree(old, what="Eski ağ dizini")
            if dst.exists():
                fsutil.replace(dst, old)
            fsutil.replace(src, dst)
        except fsutil.FileLockedError as exc:
            raise EngineError(str(exc)) from exc
        shutil.rmtree(old, ignore_errors=True)   # artık: kilitliyse bir sonraki koşuda yeniden denenir

    def _passthrough(self, ctx, foam_case, fluent_msh) -> EngineResult:
        """Dış Veri'den gelen hazır ağ (polyMesh dizini / Fluent .msh): yeniden ağ üretmeden aktarır."""
        wd = ctx.workdir
        wd.mkdir(parents=True, exist_ok=True)
        out_case = None
        patches, cells = [], 0
        if foam_case:
            if not has_polymesh(foam_case):
                raise EngineError(f"polyMesh bulunamadı: {foam_case}")
            patches = patches_of(foam_case)
            cells = int(read_counts(foam_case).get("nCells", 0))
            out_case = str(foam_case)
        ctx.log("Hazır ağ aktarıldı (polyMesher çalıştırılmadı).")
        outputs = {"foam_case": out_case, "fluent_msh": str(fluent_msh) if fluent_msh else None, "patches": patches,
                   "cells": cells, "metrics": {"cells": float(cells)}}
        return EngineResult(True, outputs=outputs, out_params={"cells": float(cells)}, message="hazır ağ aktarıldı")

    # ------------------------------------------------------------------ düzenle
    def save_path(self, ctx) -> Path:
        return ctx.workdir / "edit_save.json"

    def project_path(self, ctx) -> Path:
        return ctx.workdir / "mesher_project.json"

    def edit(self, ctx):
        _c, step_src = upstream_output(ctx, "step")
        if not step_src or not os.path.isfile(step_src):
            raise EngineError("Üst hücrede STEP yok; önce Geometri hücresini güncelleyin.")
        wd = ctx.workdir
        wd.mkdir(parents=True, exist_ok=True)
        gui = self.gui_script(ctx)
        python = self.gui_python(ctx)          # ortam yoksa dosya yazmadan önce anlaşılır hata
        step = wd / "geometry.step"
        shutil.copyfile(step_src, step)
        st = ctx.cell.settings or {}
        # hücrenin güncel ayarları (parametre/DP değerleri uygulanmış) GUI durumuna; önceki GUI durumu taban
        lines, _bad = mc.apply_params(self._template(ctx), ctx.params or {})
        state = mc.state_from_cfg(lines, st.get("state") or {})
        state["volume"]["fluent"] = bool(st.get("fluent", True))
        state["geometry"] = str(step)
        state["workdir"] = str(wd / "gui")
        if not state.get("zones"):
            try:
                backend = self.backend(ctx)
                if os.path.isfile(backend):
                    info = self._list_faces(ctx, backend, step)
                    patches, _m, _u, _l = self._patches_for(ctx, info)
                    state["zones"] = [{"name": n, "type": t, "faces": ids} for n, t, ids in patches]
            except EngineError:
                pass
        write_json_atomic(self.project_path(ctx), state)
        self.save_path(ctx).unlink(missing_ok=True)
        env = dict(os.environ)
        env["DESIGNLOOP_SAVE_TO"] = str(self.save_path(ctx))
        env["PATH"] = str(self.mesher_dir(ctx)) + os.pathsep + env.get("PATH", "")   # gmsh-4.15.dll
        env["QT_API"] = "pyqt5"      # Workbench ortamında PySide6 de var: qtpy kullanan modüller PyQt5'i seçsin
        be = self.backend(ctx)
        if os.path.isfile(be):
            env["POLYMESHER"] = be
        cmd = [python, str(gui), str(self.project_path(ctx))]
        ctx.log("> " + " ".join(cmd) + f"   (DESIGNLOOP_SAVE_TO={self.save_path(ctx)})")
        return launch_gui(cmd, env=env, cwd=self.mesher_dir(ctx))

    def collect_edit(self, ctx):
        cands = [p for p in (self.save_path(ctx), self.project_path(ctx)) if p.is_file()]
        if not cands:
            return None
        cands.sort(key=lambda p: p.stat().st_mtime, reverse=True)
        for p in cands:
            state = mc.extract_state(read_json_atomic(p))
            if state:
                break
        else:
            return None
        lines, meta = mc.cfg_from_state(state, self.mesher_dir(ctx))
        keep = {k: v for k, v in state.items() if k not in ("geometry", "workdir")}
        return {"cfg_text": "\n".join(lines) + "\n", "patch_map": meta["patch_map"], "zones": meta["zones"],
                "fluent": meta["fluent"], "state": keep, "state_source": str(p)}
