"""Kurulum (Setup) hücresi: OSCAR Private vakası (`oscar-private-case/1`, bkz. bilesenler/oscar_private/docs/SOZLESME.md).

Ağ: üst hücrenin `foam_case` polyMesh dizini vaka dizinine KOPYALANIR (`case/constant/polyMesh`). Gerekçe: Çözüm hücresi
vakayı kendi dizinine kopyaladığından ve üst Ağ hücresi yeniden üretilebileceğinden vaka kendi kendine yeterli (taşınabilir,
yeniden üretilebilir) olmalı; başvuru (yol) kullanmak Ağ yeniden üretilince eski Kurulum çıktısını sessizce bozardı.
Sınır koşulları: hücre ayarı `settings["case"]` (sözleşmedeki vaka bölümleri; `boundaries.<yama>` sözleşme anahtarlarıyla)
> yama adı / mesher tür ipuçları (inlet/outlet/wall/symmetry/empty) ; parametreler en üstte.
"""
from __future__ import annotations

from pathlib import Path

from workbench.core import fsutil
from workbench.core.registry import CellType

from .base import (CellEngine, EngineContext, EngineError, EngineResult, check_cancel, guarded, gui_python_exe, launch_gui,
                   read_json_atomic, run_process, upstream_output, write_json_atomic)
from .foamtools import has_polymesh, polymesh_dir, read_boundary, read_counts
from .oscar_private_common import (CASE_FILE, RESULTS_SUBDIR, SOLVER_NAME, accepts_private, build_case,
                                   case_parameter_records, cells_from_check_output, count_cells_from_mesh, last_error_line, solver_exe,
                                   solver_missing_message)

import os
import shutil
import sys

EDIT_SAVE = "edit_save.json"            # düzenleyicinin kaydı: {"format": "oscar-private-setup/1", "case": {...}, "saved": ...}
EDIT_PATCHES = "edit_patches.json"      # düzenleyiciye verilen yama listesi
EDIT_CASE = "edit_case.json"            # düzenleyiciye verilen başlangıç vaka sözlüğü


class OscarPrivateSetupEngine(CellEngine):
    engine_id = "oscar_private_setup"
    cell_type = CellType.SETUP
    title = "OSCAR Private Kurulum"
    input_types = (CellType.MESH, CellType.EXTERNAL_DATA, CellType.SETUP)

    # ------------------------------------------------------------------ sözleşme
    def accepts(self, src) -> bool:
        return accepts_private(CellType.SETUP, src)

    # ------------------------------------------------------------------ ağ / yama / vaka (yazmadan)
    def _mesh_source(self, ctx):
        """(foam_case dizini, yama ipuçları {ad: tür}, taban vaka sözlüğü | None, üst Kurulum | None)."""
        c, foam = upstream_output(ctx, "foam_case")
        hints: dict = {}
        if foam and has_polymesh(foam):
            for p in (c.outputs or {}).get("patches", []) or []:
                hints[p["name"]] = p.get("type", "")
            return foam, hints, None
        sc, scase = upstream_output(ctx, "case_dir", types=(CellType.SETUP,))
        if sc is not None and scase and has_polymesh(scase):
            base = read_json_atomic(Path(scase) / CASE_FILE)
            return scase, {b["name"]: b.get("zone", "") for b in (sc.outputs or {}).get("boundaries", []) or []}, base
        return None, hints, None

    def _plan(self, ctx, foam, hints, base):
        patches = []
        for p in read_boundary(foam):
            patches.append({"name": p["name"], "type": hints.get(p["name"], ""), "foam_type": p["foam_type"],
                            "nFaces": p["nFaces"]})
        st = ctx.cell.settings or {}
        return build_case(st.get("case"), ctx.params, patches, base=base, log=ctx.log)

    def validate(self, ctx) -> list[str]:
        msgs = []
        exe = solver_exe(ctx.settings)
        if not os.path.isfile(exe):
            msgs.append(solver_missing_message(exe))
        foam, hints, base = self._mesh_source(ctx)
        if not foam:
            msgs.append("Üst hücrede ağ yok (foam_case / polyMesh).")
            return msgs
        try:
            _case, missing, _s = self._plan(ctx, foam, hints, base)
        except Exception as exc:  # noqa: BLE001
            return msgs + [f"Ağ okunamadı: {exc}"]
        msgs += ["Eksik sınır koşulu: " + m for m in missing]
        return msgs

    def available_parameters(self, ctx) -> list[dict]:
        foam, hints, base = self._mesh_source(ctx)
        if foam:
            try:
                case, _missing, summary = self._plan(ctx, foam, hints, base)
                return case_parameter_records(case, summary)
            except Exception:  # noqa: BLE001
                pass
        # ağ henüz yok: son yazılan vaka
        saved = read_json_atomic(Path(ctx.workdir) / "case" / CASE_FILE)
        if isinstance(saved, dict):
            summ = [{"name": n, "type": b.get("type", "wall")} for n, b in (saved.get("boundaries") or {}).items()
                    if n != "default"]
            return case_parameter_records(saved, summ)
        return []

    # ------------------------------------------------------------------ düzenle (ayrı süreçte Kurulum düzenleyicisi)
    #: collect_edit sonucunda değişiklik karşılaştırmasına girmeyen anahtarlar (collect_edit zaten yalnız "case" döndürür)
    edit_volatile_keys = ("saved",)

    def save_path(self, ctx) -> Path:
        return Path(ctx.workdir) / EDIT_SAVE

    def _editor_inputs(self, ctx):
        """(yama listesi, düzenleyiciye verilecek vaka sözlüğü). Vaka: çözücü varsayılanı < üst Kurulum < hücre ayarı
        (parametre değerleri EKLENMEZ: parametreler güncellemede ayarın üstüne yazılır)."""
        foam, hints, base = self._mesh_source(ctx)
        if not foam:
            raise EngineError("Üst hücrede ağ yok (foam_case / polyMesh): Kurulum düzenleyicisi yamaları ağdan okur.")
        patches = [{"name": p["name"], "type": hints.get(p["name"], ""), "foam_type": p["foam_type"], "nFaces": p["nFaces"]}
                   for p in read_boundary(foam)]
        case, _missing, _s = build_case((ctx.cell.settings or {}).get("case"), {}, patches, base=base, log=lambda s: None)
        return patches, case

    def edit(self, ctx):
        patches, case = self._editor_inputs(ctx)
        ctx.workdir.mkdir(parents=True, exist_ok=True)
        pf = write_json_atomic(Path(ctx.workdir) / EDIT_PATCHES, patches)
        cf = write_json_atomic(Path(ctx.workdir) / EDIT_CASE, case)
        self.save_path(ctx).unlink(missing_ok=True)             # eski kayıt yeni oturumda alınmasın
        if ctx.params:
            ctx.log("NOT: parametre kümesindeki değerler güncellemede Kurulum ayarının üstüne yazılır: "
                    + ", ".join(sorted(ctx.params)))
        root = Path(__file__).resolve().parents[2]
        env = dict(os.environ)
        env["PYTHONPATH"] = str(root) + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
        cmd = [gui_python_exe(sys.executable or "python"), "-m", "workbench.ui.oscar_private_setup", "--patches", str(pf),
               "--case", str(cf), "--save-to", str(self.save_path(ctx)), "--title",
               f"OSCAR Private Kurulum — {getattr(ctx.cell, 'uid', '') or ''}".strip(" —")]
        ctx.log("> " + " ".join(cmd))
        return launch_gui(cmd, env=env, cwd=root, log_path=Path(ctx.workdir) / "edit_gui.log")

    def collect_edit(self, ctx):
        """Düzenleyicide kaydedilen vaka sözlüğü -> {"case": {...}}; kayıt yoksa/bozuksa None."""
        data = read_json_atomic(self.save_path(ctx))
        if not isinstance(data, dict) or not isinstance(data.get("case"), dict):
            return None
        fmt = str(data.get("format", ""))
        if fmt and not fmt.startswith("oscar-private-setup/"):
            return None
        return {"case": data["case"]}

    def edit_settings_changed(self, ctx, new) -> bool:
        """Anlamsal karşılaştırma: kaydedilen vaka, düzenleyiciye verilen vakanın (modelden geçmiş) aynısı ise değişiklik yok."""
        from .oscar_private_setup_model import SetupModel
        try:
            patches, cur = self._editor_inputs(ctx)
            return SetupModel(patches, cur).to_case() != SetupModel(patches, (new or {}).get("case")).to_case()
        except Exception:  # noqa: BLE001
            return True

    # ------------------------------------------------------------------ güncelle
    @guarded
    def update(self, ctx) -> EngineResult:
        exe = solver_exe(ctx.settings)
        if not os.path.isfile(exe):
            raise EngineError(solver_missing_message(exe))
        foam, hints, base = self._mesh_source(ctx)
        if not foam:
            raise EngineError("Üst hücrede ağ yok (foam_case / polyMesh).")
        case_dir = ctx.workdir / "case"
        ctx.workdir.mkdir(parents=True, exist_ok=True)
        try:
            fsutil.rmtree(case_dir, what="Vaka dizini")
        except fsutil.FileLockedError as exc:
            raise EngineError(f"{exc}. Dizini kullanan programı kapatıp yeniden güncelleyin.") from exc
        dst = polymesh_dir(case_dir)
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(polymesh_dir(foam), dst)
        check_cancel(ctx)
        case, missing, summary = self._plan(ctx, case_dir, hints, base)
        if missing:
            raise EngineError("Eksik sınır koşulu: " + " | ".join(missing))
        case_file = write_json_atomic(case_dir / CASE_FILE, case)
        for s in summary:
            ctx.log(f"  sınır {s['name']:<20s} {s['type']}")
        chk_cells = self._check(ctx, exe, case_dir, case_file)
        cells = chk_cells                                  # 1) --check çıktısı ('N hücre'); 2) owner başlığı `note`; 3) owner/neighbour
        if cells is None:
            cells = read_counts(case_dir).get("nCells")
        if cells is None:
            cells = count_cells_from_mesh(case_dir)
        outputs = {"case_dir": str(case_dir), "case_file": str(case_file), "solver": SOLVER_NAME,
                   "boundaries": summary, "patches": [{"name": s["name"], "type": s["zone"]} for s in summary],
                   "cells": cells,
                   "metrics": {"iterations_set": float((case.get("control") or {}).get("iterations", 0))}}
        return EngineResult(True, outputs=outputs, message=f"vaka yazıldı ({len(summary)} yama, OSCAR Private)")

    def _check(self, ctx, exe: str, case_dir: Path, case_file: Path) -> int | None:
        """`oscar_private <vaka> --check` (varsa): vaka/ağ/sınır eşlemesi. Eski ikili bayrağı bilmiyorsa atlanır."""
        cap: list[str] = []
        rc = run_process([exe, str(case_file), "--check"], cwd=case_dir, log=lambda s: None, cancel=ctx.cancel,
                         capture=cap, timeout=120, echo=False)
        check_cancel(ctx)
        txt = "\n".join(cap)
        if rc == 2 and "bilinmeyen bayrak" in txt:
            ctx.log("NOT: çözücü --check bayrağını bilmiyor; ön denetim atlandı.")
            return None
        if rc != 0:
            raise EngineError("Vaka denetimi başarısız: " + (last_error_line(cap) or f"çıkış kodu {rc}"))
        for ln in cap:
            if ln.startswith(("UYARI:", "KONTROL TAMAM")):
                ctx.log(ln)
        return cells_from_check_output(cap)
