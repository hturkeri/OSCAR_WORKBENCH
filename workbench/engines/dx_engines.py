"""Tasarım Keşfi hücreleri (DOE, Doğrudan Optimizasyon): çekirdekle çakışmayan yer tutucu motorlar (aşağıya bakın)."""
from __future__ import annotations

from workbench.core.registry import CellType

from .base import CellEngine, EngineError, EngineResult, guarded


class _DxEngine(CellEngine):
    """Yer tutucu. Çekirdek DOE/Opt hücrelerini kendisi yürütür (`dx.run_doe(project, updater, cell_uid)` /
    `dx.run_optimization(...)`, docs/SPEC_NOTES.md); bu motorlar çekirdek tarafından ÇAĞRILMAZ, yalnız kayıt defterinde
    kimlik çözümlemesi (`registry.get("doe")`) için vardır. `update` bir `ctx.project.run_doe/run_optimization(uid)` varsa
    ona yönlendirir, yoksa açıklayıcı hata verir; böylece çekirdekle çakışmaz."""
    method = ""
    input_types = ()

    def accepts(self, src) -> bool:
        return False

    @guarded
    def update(self, ctx) -> EngineResult:
        fn = getattr(ctx.project, self.method, None)
        if not callable(fn):
            raise EngineError(f"{self.title} hücresi çekirdek tarafından yürütülür (dx.{self.method}); "
                              "bu motor doğrudan çağrılamaz.")
        res = fn(ctx.cell.uid)
        return res if isinstance(res, EngineResult) else EngineResult(True, message="tamam")


class DoeEngine(_DxEngine):
    engine_id = "doe"
    cell_type = CellType.DOE
    title = "Deney Tasarımı (DOE)"
    method = "run_doe"


class DirectOptimizationEngine(_DxEngine):
    engine_id = "direct_opt"
    cell_type = CellType.OPTIMIZATION
    title = "Doğrudan Optimizasyon"
    method = "run_optimization"
