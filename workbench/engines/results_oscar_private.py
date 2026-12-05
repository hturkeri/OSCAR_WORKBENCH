"""Sonuçlar (Results) hücresi: OSCAR Private `summary.json` metrikleri + rapor CSV; "Sonuçları aç" ayrı süreçte
`workbench.ui.oscar_private_results` penceresini (kalıntı grafiği, özet/yama tablosu, 3B) açar; hücre ayarı
`viewer="paraview"` ise VTU'yu ParaView'de (yoksa sistem uygulamasında) açar (İP-7)."""
from __future__ import annotations

import csv
import os
import sys
from pathlib import Path

from workbench.core.registry import CellType

from .base import (CellEngine, EngineError, EngineResult, guarded, gui_python_exe, launch_gui, open_with_system,
                   read_json_atomic, upstream_output)
from .oscar_private_common import accepts_private, find_paraview, is_private_cell, metrics_from_summary
from .results_oscar import OscarResultsEngine, apply_derived


class OscarPrivateResultsEngine(CellEngine):
    engine_id = "oscar_private_results"
    cell_type = CellType.RESULTS
    title = "OSCAR Private Sonuçlar"
    input_types = (CellType.SOLUTION, CellType.RESULTS)

    def accepts(self, src) -> bool:
        return accepts_private(CellType.RESULTS, src)

    def validate(self, ctx) -> list[str]:
        return self._foreign_inputs(ctx)

    @staticmethod
    def _foreign_inputs(ctx) -> list[str]:
        """Paylaşım (share) bağı motor kuralını atlayabilir: OpenFOAM Çözüm/Sonuçlar hücresi Private Sonuçlar'a bağlanmışsa uyar."""
        return [f"{c.uid}: OpenFOAM {'Çözüm' if c.type == CellType.SOLUTION else 'Sonuçlar'} hücresi OSCAR Private "
                f"Sonuçlar hücresine bağlanamaz (OSCAR Private Çözüm/Sonuçlar gerekli)."
                for c in (ctx.inputs or []) if c.type in (CellType.SOLUTION, CellType.RESULTS) and not is_private_cell(c)]

    def available_parameters(self, ctx) -> list[dict]:
        m = (ctx.cell.outputs or {}).get("metrics", {}) or {}
        return [{"key": k, "name": k, "value": v, "unit": OscarResultsEngine._unit(k) or self._unit(k),
                 "direction": "output"} for k, v in m.items()]

    @staticmethod
    def _unit(key: str) -> str:
        f = key.rsplit(".", 1)[-1]
        return {"mass_flow": "kg/s", "inlet_mass_flow": "kg/s", "p_avg": "Pa", "p_inlet": "Pa", "p_outlet": "Pa",
                "T_avg": "K", "heat_rate": "W", "elapsed_s": "s"}.get(f, "")

    @guarded
    def update(self, ctx) -> EngineResult:
        foreign = self._foreign_inputs(ctx)
        if foreign:
            raise EngineError(" ".join(foreign))
        st = ctx.cell.settings or {}
        sol, case = upstream_output(ctx, "case_dir", types=(CellType.SOLUTION,))
        metrics: dict = {}
        outputs: dict = {}
        if sol is not None:
            so = sol.outputs or {}
            summary = read_json_atomic(so["summary"]) if so.get("summary") else None
            if isinstance(summary, dict):
                metrics = metrics_from_summary(summary)
            else:
                metrics = dict(so.get("metrics") or {})
                ctx.log("UYARI: summary.json okunamadı; çözüm hücresinin metrikleri kullanıldı.")
            apply_derived(metrics, st.get("derived"))
            for k in ("case_dir", "case_file", "results_dir", "summary", "residuals_csv", "result_vtu", "boundary_vtp",
                      "log", "status"):
                if so.get(k):
                    outputs[k] = so[k]
        others = [c for c in (ctx.inputs or []) if c.type == CellType.RESULTS and (c.outputs or {}).get("metrics")]
        if sol is None and not others:
            raise EngineError("Üst hücrede çözüm ya da karşılaştırılacak sonuç yok.")
        ctx.workdir.mkdir(parents=True, exist_ok=True)
        if metrics:
            rp = ctx.workdir / "report.csv"
            with open(rp, "w", newline="", encoding="utf-8") as fh:
                w = csv.writer(fh)
                w.writerow(["key", "value"])
                for k, v in metrics.items():
                    w.writerow([k, repr(v)])
            outputs["report_csv"] = str(rp)
        if others:
            rows = {ctx.cell.uid: metrics} if metrics else {}
            for c in others:
                rows[c.uid] = c.outputs["metrics"]
            cp = ctx.workdir / "comparison.csv"
            keys = sorted({k for r in rows.values() for k in r})
            with open(cp, "w", newline="", encoding="utf-8") as fh:
                w = csv.writer(fh)
                w.writerow(["cell", *keys])
                for uid, r in rows.items():
                    w.writerow([uid, *[repr(r[k]) if k in r else "" for k in keys]])
            outputs["comparison_csv"] = str(cp)
            ctx.log(f"Karşılaştırma tablosu: {cp} ({len(rows)} satır, {len(keys)} sütun)")
        outputs["metrics"] = dict(metrics)
        shown = ", ".join(f"{k}={v:.6g}" for k, v in list(metrics.items())[:4]) or "karşılaştırma"
        return EngineResult(True, outputs=outputs, out_params=dict(metrics), message=shown)

    # ------------------------------------------------------------------------------------------ sonuçları aç (İP-7)
    def results_dir(self, ctx) -> Path | None:
        """Görüntülenecek sonuç dizini: hücre çıktısı > üst Çözüm çıktısı (results_dir / summary / result_vtu)."""
        sol = upstream_output(ctx, "case_dir", types=(CellType.SOLUTION,))[0]
        for src in ((ctx.cell.outputs or {}), (sol.outputs if sol is not None else None) or {}):
            for key in ("results_dir", "summary", "residuals_csv", "result_vtu", "boundary_vtp"):
                v = src.get(key)
                if v:
                    d = Path(v) if key == "results_dir" else Path(v).parent
                    if d.is_dir():
                        return d
        return None

    def viewer_command(self, ctx) -> list | None:
        """Yerleşik pencereyi açan komut (ayrı süreç); `viewer="paraview"` ise ParaView komutu; yoksa None."""
        d = self.results_dir(ctx)
        if d is None:
            return None
        outs = ctx.cell.outputs or {}
        pv = find_paraview(ctx.settings)
        vtu = outs.get("result_vtu") or upstream_output(ctx, "result_vtu")[1]
        if (ctx.cell.settings or {}).get("viewer") == "paraview":
            if vtu and Path(vtu).is_file():
                return [pv, str(vtu)] if pv else None
            return None
        cmd = [gui_python_exe(sys.executable or "python"), "-m", "workbench.ui.oscar_private_results", "--results", str(d)]
        if pv:
            cmd += ["--paraview", pv]
        log = outs.get("log") or upstream_output(ctx, "log")[1]
        if log and Path(log).is_file():
            cmd += ["--log", str(log)]
        return cmd

    @staticmethod
    def _repo_root() -> str:
        import workbench
        return str(Path(workbench.__file__).resolve().parent.parent)

    @classmethod
    def _viewer_env(cls) -> dict:
        root = cls._repo_root()
        env = dict(os.environ)
        env["QT_API"] = "pyside6"
        env["PYTHONPATH"] = root + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
        return env

    def open_results(self, ctx) -> None:
        d = self.results_dir(ctx)
        if d is None:
            ctx.log("Sonuç dizini yok; önce hücreyi güncelleyin.")
            return None
        wants_pv = (ctx.cell.settings or {}).get("viewer") == "paraview"
        frozen = bool(getattr(sys, "frozen", False))        # donmuş uygulamada `python -m` yok -> ParaView/sistem
        cmd = None if frozen and not wants_pv else self.viewer_command(ctx)
        if cmd and "workbench.ui.oscar_private_results" in cmd:
            ctx.log("> " + " ".join(cmd))
            launch_gui(cmd, env=self._viewer_env(), cwd=self._repo_root())
            return None
        vtu = (ctx.cell.outputs or {}).get("result_vtu") or upstream_output(ctx, "result_vtu")[1]
        if not vtu or not Path(vtu).is_file():
            ctx.log("Sonuç dosyası (result.vtu) yok; önce hücreyi güncelleyin.")
            return None
        if cmd:                                   # ParaView
            ctx.log("> " + " ".join(cmd))
            launch_gui(cmd)
        else:
            ctx.log("ParaView bulunamadı; dosya sistemin ilişkili uygulamasıyla açılıyor." if wants_pv
                    else "Yerleşik görüntüleyici donmuş uygulamada yok; dosya sistemin ilişkili uygulamasıyla açılıyor.")
            open_with_system(vtu)
        return None
