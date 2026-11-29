"""Çekirdek testleri için küçük sahte motorlar (CellEngine ile aynı duck-type arayüz)."""
from __future__ import annotations

import time
from dataclasses import dataclass, field

from workbench.core.registry import DEFAULT_ENGINE_IDS, CellType


@dataclass
class Result:
    ok: bool
    outputs: dict = field(default_factory=dict)
    out_params: dict = field(default_factory=dict)
    message: str = ""


class FakeEngine:
    """value = sayısal giriş parametreleri toplamı + üst hücrelerin value çıktıları toplamı.

    Ayarlar: invalid -> validate uyarısı; fail -> ok=False; sleep -> iptali kontrol ederek bekle;
    raise -> istisna. out_params: value, y=(x-2)^2+1 (x varsa), x2=x*2.
    """

    def __init__(self, engine_id: str, cell_type: CellType, reject: set | None = None):
        self.engine_id, self.cell_type, self.title = engine_id, cell_type, engine_id
        self.calls: list[tuple[str, str]] = []
        self.reject = reject or set()

    def accepts(self, src) -> bool:
        return src.type not in self.reject

    def validate(self, ctx) -> list[str]:
        return ["eksik ayar"] if ctx.cell.settings.get("invalid") else []

    def available_parameters(self, ctx) -> list[dict]:
        return [{"key": "x", "name": "x", "value": 1.0, "unit": "", "direction": "input"}]

    def update(self, ctx):
        self.calls.append((ctx.cell.uid, ctx.workdir.parent.parent.name))
        st = ctx.cell.settings
        if st.get("raise"):
            raise RuntimeError("patladı")
        t0 = time.time()
        while time.time() - t0 < float(st.get("sleep", 0)):
            if ctx.cancel.is_set():
                return Result(False, message="iptal")
            time.sleep(0.01)
        if st.get("fail"):
            return Result(False, message="sahte hata")
        num = sum(float(v) for v in ctx.params.values() if isinstance(v, (int, float)))
        up = sum(float(i.outputs.get("value", 0)) for i in ctx.inputs)
        value = num + up
        f = ctx.workdir / "out.txt"
        f.write_text(str(value))
        outp = {"value": value}
        if "x" in ctx.params:
            x = float(ctx.params["x"])
            outp["y"] = (x - 2.0) ** 2 + 1.0
            outp["x2"] = 2 * x
        if "a" in ctx.params and "b" in ctx.params:
            a, b = float(ctx.params["a"]), float(ctx.params["b"])
            outp["f"] = (a - 1.0) ** 2 + (b + 0.5) ** 2
        ctx.log(f"value={value}")
        return Result(True, outputs={"value": value, "file": str(f), "from": [i.uid for i in ctx.inputs]},
                      out_params=outp)

    def edit(self, ctx):
        return None

    def collect_edit(self, ctx):
        return None

    def open_results(self, ctx):
        return None


class FakeRegistry:
    def __init__(self):
        self.engines = {eid: FakeEngine(eid, ct) for ct, eid in DEFAULT_ENGINE_IDS.items()}

    def get(self, engine_id: str):
        return self.engines[engine_id]

    def total_calls(self) -> int:
        return sum(len(e.calls) for e in self.engines.values())


def make_registry() -> FakeRegistry:
    return FakeRegistry()
