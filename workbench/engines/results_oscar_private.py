"""Sonuçlar (Results) hücresi: OSCAR Private — FoamStudio vakası (İP-F4).

OSCAR Sonuçlar motorunun (`results_oscar.OscarResultsEngine`) alt sınıfı. Metrikler:
  `collect_metrics` (FoamStudio rapor tanımları -> postProcessing/<fo>/<t>/*.dat, OSCAR ile aynı kurallar)
  ∪ `summary.json` metrikleri (`metrics_from_summary`; eski anahtarlar pressure_drop, inlet_mass_flow, res_*, <yama>.* ...
  korunur ve çakışmada summary.json değeri geçerlidir) + hücre ayarı `derived`.
"Sonuçları aç": OSCAR Private FoamStudio kopyası (vaka <N>/ alanları ve kalıntı geçmişiyle) ya da `viewer="paraview"` ise
ParaView (<vaka>.foam; yoksa result.vtu). Hiçbiri açılamazsa result.vtu sistem uygulamasıyla.
Eski özel sonuç penceresi (workbench/ui/oscar_private_results.py + engines/oscar_private_results_data.py) bu motora bağlı değildir.
"""
from __future__ import annotations

import csv
from pathlib import Path

from workbench.core.registry import CellType

from .base import EngineError, EngineResult, guarded, launch_gui, open_with_system, read_json_atomic, upstream_output
from .oscar_private_common import (SOLVER_NAME, accepts_private, find_paraview, is_private_cell, metrics_from_summary,
                                   private_foamstudio_command, private_foamstudio_env, private_gui_dir)
from .results_oscar import OscarResultsEngine, apply_derived, collect_metrics

#: Çözüm hücresinden Sonuçlar çıktısına taşınan dosya anahtarları
_PASS_KEYS = ("case_dir", "case_file", "results_dir", "summary", "residuals_csv", "residuals_json", "result_vtu",
              "boundary_vtp", "log", "status", "foam_file", "model")


class OscarPrivateResultsEngine(OscarResultsEngine):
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
        out = super().available_parameters(ctx)
        seen = {r["key"] for r in out}
        sol = upstream_output(ctx, "case_dir", types=(CellType.SOLUTION,))[0]
        mine = (ctx.cell.outputs or {}).get("metrics") or {}
        for k, v in ((sol.outputs or {}).get("metrics") or {}).items() if sol is not None else ():
            if k not in seen:
                out.append({"key": k, "name": k, "value": mine.get(k, v), "unit": self._unit(k), "direction": "output"})
                seen.add(k)
        return out

    @staticmethod
    def _unit(key: str) -> str:
        f = key.rsplit(".", 1)[-1]
        u = {"mass_flow": "kg/s", "inlet_mass_flow": "kg/s", "p_avg": "Pa", "p_inlet": "Pa", "p_outlet": "Pa",
             "T_avg": "K", "heat_rate": "W", "elapsed_s": "s"}.get(f, "")
        return u or OscarResultsEngine._unit(key)

    # ------------------------------------------------------------------ güncelle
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
            case = Path(case)
            model = read_json_atomic(case / "foamstudio.json")
            pp: dict = {}
            if isinstance(model, dict):
                pp = collect_metrics(case, model, SOLVER_NAME, st.get("extract"), ctx.log)
            else:
                ctx.log("NOT: vakada foamstudio.json yok (eski sürüm); yalnız summary.json metrikleri kullanılıyor.")
            summary = read_json_atomic(so["summary"]) if so.get("summary") else None
            if isinstance(summary, dict):
                sm = metrics_from_summary(summary)
            else:
                sm = dict(so.get("metrics") or {})
                ctx.log("UYARI: summary.json okunamadı; çözüm hücresinin metrikleri kullanıldı.")
            metrics = {**pp, **sm}
            apply_derived(metrics, st.get("derived"))
            for k in _PASS_KEYS:
                if so.get(k):
                    outputs[k] = so[k]
            foam = Path(outputs.get("foam_file") or case / f"{case.name}.foam")
            if case.is_dir():
                try:
                    foam.touch()
                    outputs["foam_file"] = str(foam)
                except OSError:
                    pass
            outputs["solver"] = SOLVER_NAME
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

    # ------------------------------------------------------------------ görüntüleyici
    def find_paraview(self, ctx) -> str | None:
        return find_paraview(ctx.settings)

    def _case(self, ctx) -> str | None:
        outs = ctx.cell.outputs or {}
        case = outs.get("case_dir") or upstream_output(ctx, "case_dir", types=(CellType.SOLUTION,))[1]
        return case if case and Path(case).is_dir() else None

    def viewer_command(self, ctx) -> list | None:
        """FoamStudio kopyası (varsayılan) ya da `viewer="paraview"` ise ParaView (<vaka>.foam, yoksa result.vtu)."""
        case = self._case(ctx)
        if not case:
            return None
        outs = ctx.cell.outputs or {}
        if (ctx.cell.settings or {}).get("viewer") == "paraview":
            pv = self.find_paraview(ctx)
            if pv:
                foam = Path(outs.get("foam_file") or Path(case) / f"{Path(case).name}.foam")
                if foam.parent.is_dir():
                    foam.touch()
                    return [pv, str(foam)]
                vtu = outs.get("result_vtu") or upstream_output(ctx, "result_vtu")[1]
                return [pv, str(vtu)] if vtu and Path(vtu).is_file() else None
            ctx.log("ParaView bulunamadı; MiHAD CFD açılıyor.")
        return private_foamstudio_command(ctx.settings, case)

    def open_results(self, ctx) -> None:
        if not self._case(ctx):
            ctx.log("Sonuç dizini yok; önce hücreyi güncelleyin.")
            return None
        try:
            cmd = self.viewer_command(ctx)
        except EngineError as exc:                         # FoamStudio ortamı yok: VTU sistem uygulamasıyla
            ctx.log(f"{exc}")
            cmd = None
        if cmd:
            ctx.log("> " + " ".join(cmd))
            is_fs = any(str(c).endswith(("run_foamstudio.py", "FoamStudio.exe")) for c in cmd)
            launch_gui(cmd, env=private_foamstudio_env(ctx.settings),
                       cwd=private_gui_dir(ctx.settings) if is_fs else None)
            return None
        vtu = (ctx.cell.outputs or {}).get("result_vtu") or upstream_output(ctx, "result_vtu")[1]
        if vtu and Path(vtu).is_file():
            ctx.log("Görüntüleyici bulunamadı; result.vtu sistemin ilişkili uygulamasıyla açılıyor.")
            open_with_system(vtu)
        else:
            ctx.log("Sonuç dosyası yok; önce hücreyi güncelleyin.")
        return None
