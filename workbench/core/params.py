"""Parametreler, güvenli ifade değerlendirme ve tasarım noktası yardımcıları."""
from __future__ import annotations

import ast
import math
import operator
import re
from dataclasses import dataclass, field
from typing import Any, Iterable

Value = float | str | None

PID_RE = re.compile(r"^P\d+$")


@dataclass
class Parameter:
    """Proje parametresi (SPEC §6)."""

    id: str
    name: str
    value: Value
    unit: str = ""
    direction: str = "input"   # "input" | "output" | "derived"
    expression: str = ""
    owner: str = ""            # hücre uid (görüntü); kalıcı kimlik owner_cid
    key: str = ""
    owner_cid: str = ""
    description: str = ""
    role: str = ""             # "" | "requirement" (İsterler hücresinin ister sınırı; DX değişken listelerinde gizli)

    def to_dict(self) -> dict:
        d = {k: getattr(self, k) for k in (
            "id", "name", "value", "unit", "direction", "expression", "owner", "key", "owner_cid", "description")}
        if self.role:
            d["role"] = self.role
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "Parameter":
        known = {k: d[k] for k in cls.__dataclass_fields__ if k in d}
        return cls(**known)


@dataclass
class DesignPoint:
    """Tasarım noktası. values: parametre id -> değer."""

    name: str
    values: dict[str, Value] = field(default_factory=dict)
    state: str = "update"       # "uptodate" | "update" | "failed"
    retain: bool = False
    source: str = ""            # üreten DX hücresinin cid'i ("" = kullanıcı)
    message: str = ""

    def to_dict(self) -> dict:
        return {"name": self.name, "values": dict(self.values), "state": self.state,
                "retain": self.retain, "source": self.source, "message": self.message}

    @classmethod
    def from_dict(cls, d: dict) -> "DesignPoint":
        return cls(name=d["name"], values=dict(d.get("values", {})), state=d.get("state", "update"),
                   retain=bool(d.get("retain", False)), source=d.get("source", ""), message=d.get("message", ""))


# --------------------------------------------------------------------------- ifade

class ExpressionError(ValueError):
    """Geçersiz/güvensiz ifade."""


_BINOPS = {
    ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
    ast.Div: operator.truediv, ast.Pow: operator.pow, ast.Mod: operator.mod,
}
_UNOPS = {ast.UAdd: operator.pos, ast.USub: operator.neg}
_FUNCS: dict[str, Any] = {
    name: getattr(math, name) for name in (
        "sin", "cos", "tan", "asin", "acos", "atan", "atan2", "sinh", "cosh", "tanh",
        "exp", "log", "log10", "log2", "sqrt", "floor", "ceil", "fabs", "hypot",
        "radians", "degrees", "pow")
}
_FUNCS.update({"abs": abs, "min": min, "max": max, "round": round})
_CONSTS = {"pi": math.pi, "e": math.e}


def _parse(expr: str) -> ast.Expression:
    try:
        tree = ast.parse(expr.strip(), mode="eval")
    except SyntaxError as exc:
        raise ExpressionError(f"Söz dizimi hatası: {expr!r}") from exc
    for node in ast.walk(tree):
        ok = isinstance(node, (ast.Expression, ast.BinOp, ast.UnaryOp, ast.Call, ast.Name, ast.Constant,
                               ast.Load, *_BINOPS.keys(), *_UNOPS.keys()))
        if not ok:
            raise ExpressionError(f"İfadede izin verilmeyen öğe: {type(node).__name__}")
        if isinstance(node, ast.Constant) and not isinstance(node.value, (int, float)):
            raise ExpressionError("Yalnız sayısal sabitler kullanılabilir")
        if isinstance(node, ast.Call):
            if not isinstance(node.func, ast.Name) or node.func.id not in _FUNCS or node.keywords:
                raise ExpressionError("Yalnız math fonksiyonları çağrılabilir")
        if isinstance(node, ast.Name) and not (PID_RE.match(node.id) or node.id in _FUNCS or node.id in _CONSTS):
            raise ExpressionError(f"Bilinmeyen ad: {node.id!r} (yalnız P-id'ler, sayılar, math)")
    return tree


def expression_refs(expr: str) -> set[str]:
    """İfadede geçen P-id'ler."""
    tree = _parse(expr)
    return {n.id for n in ast.walk(tree) if isinstance(n, ast.Name) and PID_RE.match(n.id)}


def safe_eval(expr: str, values: dict[str, Value]) -> float:
    """İfadeyi eval kullanmadan değerlendir. values: P-id -> sayı."""
    tree = _parse(expr)

    def ev(node: ast.AST) -> float:
        if isinstance(node, ast.Expression):
            return ev(node.body)
        if isinstance(node, ast.Constant):
            return node.value
        if isinstance(node, ast.Name):
            if node.id in _CONSTS:
                return _CONSTS[node.id]
            if node.id not in values or values[node.id] is None or values[node.id] == "":
                raise ExpressionError(f"{node.id} değeri yok")
            v = values[node.id]
            try:
                return float(v)  # type: ignore[arg-type]
            except (TypeError, ValueError):
                raise ExpressionError(f"{node.id} sayısal değil: {v!r}") from None
        if isinstance(node, ast.BinOp):
            a, b = ev(node.left), ev(node.right)
            if isinstance(node.op, ast.Pow) and abs(b) > 1e4:
                raise ExpressionError("Üs çok büyük")
            return _BINOPS[type(node.op)](a, b)
        if isinstance(node, ast.UnaryOp):
            return _UNOPS[type(node.op)](ev(node.operand))
        if isinstance(node, ast.Call):
            return _FUNCS[node.func.id](*[ev(a) for a in node.args])  # type: ignore[union-attr]
        raise ExpressionError(f"Desteklenmeyen öğe: {type(node).__name__}")

    try:
        return float(ev(tree))
    except ExpressionError:
        raise
    except (ArithmeticError, ValueError, TypeError) as exc:
        raise ExpressionError(f"Değerlendirme hatası: {exc}") from exc


def to_value(v: Any) -> Value:
    """Sayıya çevrilebilen dizgeleri float yap."""
    if v is None or isinstance(v, bool):
        return v if v is None else float(v)
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).strip()
    try:
        return float(s)
    except ValueError:
        return s


# --------------------------------------------------------------------------- küme

class ParameterSet:
    """Proje parametre sözlüğü üzerinde salt-okunur görünüm + türetilmiş değerlendirme."""

    def __init__(self, parameters: dict[str, Parameter]):
        self.parameters = parameters

    def inputs(self) -> list[Parameter]:
        return [p for p in self.parameters.values() if p.direction == "input"]

    def outputs(self) -> list[Parameter]:
        return [p for p in self.parameters.values() if p.direction in ("output", "derived")]

    def derived(self) -> list[Parameter]:
        return [p for p in self.parameters.values() if p.direction == "derived"]

    def by_owner(self, owner_cid: str) -> list[Parameter]:
        return [p for p in self.parameters.values() if p.owner_cid == owner_cid]

    def derived_order(self) -> list[Parameter]:
        """Türetilmiş parametreleri bağımlılık sırasına diz (döngüde ExpressionError)."""
        der = {p.id: p for p in self.derived()}
        order: list[Parameter] = []
        state: dict[str, int] = {}

        def visit(pid: str, stack: tuple[str, ...]) -> None:
            if state.get(pid) == 2:
                return
            if state.get(pid) == 1:
                raise ExpressionError("Türetilmiş parametrelerde döngü: " + " -> ".join(stack + (pid,)))
            state[pid] = 1
            for r in expression_refs(der[pid].expression):
                if r in der:
                    visit(r, stack + (pid,))
            state[pid] = 2
            order.append(der[pid])

        for pid in der:
            visit(pid, ())
        return order

    def evaluate_derived(self, values: dict[str, Value]) -> dict[str, Value]:
        """values kopyasına türetilmiş değerleri ekleyip döndür (hesaplanamayan = None)."""
        out = dict(values)
        for p in self.derived_order():
            try:
                out[p.id] = safe_eval(p.expression, out)
            except ExpressionError:
                out[p.id] = None
        return out


def dp_dirname(name: str) -> str:
    """Tasarım noktası adı -> dizin adı ("DP0" -> "dp0", "dp3" -> "dp3")."""
    s = re.sub(r"[^0-9a-zA-Z_]", "", str(name)).lower()
    if not s:
        raise ValueError(f"Geçersiz tasarım noktası adı: {name!r}")
    if not s.startswith("dp"):
        s = "dp_" + s
    return s


def next_dp_name(existing: Iterable[str]) -> str:
    """Kullanılmayan ilk DPn adı."""
    used = {n.upper() for n in existing}
    i = 1
    while f"DP{i}" in used:
        i += 1
    return f"DP{i}"
