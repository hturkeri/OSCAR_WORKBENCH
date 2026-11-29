"""İsterler hücresi motoru (Tasarım Araçları ▸ İsterler) — sözleşme: docs/ISTERLER.md.

Dış yazılım yok: güncelleme ister kayıtlarını geçerli DP'nin sınır parametreleriyle birleştirir ve bağlı tasarım
araçlarına verilecek araç anahtar değerlerini (``outputs["tool_values"][tüketici cid]``) hazırlar. Sağlanma durumu
araçlar güncellendikten sonra çekirdekte (``core.requirements.after_run``) toplanır. Gerçek ve sahte kayıtta aynı
motor kullanılır.
"""
from __future__ import annotations

from workbench.core import requirements as rq
from workbench.core.registry import CellType

from .base import CellEngine, EngineResult


class RequirementsEngine(CellEngine):
    engine_id = "requirements"
    cell_type = CellType.REQUIREMENTS
    title = "İsterler"
    input_types = ()
    auto_update_after_edit = False

    def accepts(self, src) -> bool:
        return False

    def init_cell(self, project, cell) -> None:
        cell.settings.setdefault("requirements", [])
        cell.settings.setdefault("catalog", {})
        rq.sync_parameters(project, cell)

    def _values(self, ctx) -> dict:
        """ctx.params (anahtar → değer) → P-id → değer (effective_records için)."""
        prj = ctx.project
        out = {}
        for p in prj.parameters.values():
            if p.owner_cid == ctx.cell.cid and p.direction == "input" and p.key in (ctx.params or {}):
                out[p.id] = ctx.params[p.key]
        return out

    def validate(self, ctx) -> list[str]:
        probs = []
        recs = rq.effective_records(ctx.project, ctx.cell, {**ctx.project.dp0().values, **self._values(ctx)})
        ids = [r["id"] for r in recs]
        for i in sorted({i for i in ids if ids.count(i) > 1}):
            probs.append(f"Yinelenen ister kimliği: {i}")
        for r in recs:
            if not r["etkin"]:
                continue
            if not r["nicelik"]:
                probs.append(f"{r['id']}: nicelik seçilmedi")
            if not rq.has_limits(r):
                probs.append(f"{r['id']}: sınır değeri eksik")
            elif r["tur"] == "aralik" and r["alt"] > r["ust"]:
                probs.append(f"{r['id']}: alt sınır ({r['alt']:g}) üst sınırdan ({r['ust']:g}) büyük")
        return probs

    def available_parameters(self, ctx) -> list[dict]:
        recs = []
        for p in ctx.project.parameters.values():
            if p.owner_cid == ctx.cell.cid:
                recs.append({"key": p.key, "name": p.name, "value": p.value, "unit": p.unit,
                             "direction": p.direction, "exposed": True, "description": p.description})
        return recs

    def update(self, ctx) -> EngineResult:
        prj, cell = ctx.project, ctx.cell
        vals = {**prj.dp0().values, **self._values(ctx)}
        recs = rq.effective_records(prj, cell, vals)
        tv = {c.cid: rq.tool_values(prj, cell, c, vals) for c in rq.consumers(prj, cell)}
        cat = rq.catalog(cell)
        unknown = [r["id"] for r in recs if r["etkin"] and r["nicelik"] and r["nicelik"] not in cat]
        for rid in unknown:
            ctx.log(f"{rid}: nicelik bağlı araçlarda ölçülmüyor (yalnız kayıt)")
        n_on = sum(1 for r in recs if r["etkin"])
        outputs = {**(cell.outputs or {}), "records": recs, "tool_values": tv}
        outputs.pop("status", None)
        return EngineResult(True, outputs=outputs, out_params={},
                            message=f"{n_on} etkin ister" + (f", {len(tv)} araca veriliyor" if tv else ""))

    def edit(self, ctx):          # çift tık arayüzde İsterler düzenleyici sekmesini açar
        return None

    def collect_edit(self, ctx):
        return None
