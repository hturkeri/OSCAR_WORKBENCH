"""
İsterler (params.G_REQ) ve design.evaluate_requirements testleri (GUI ve OCC gerektirmez).
Çalıştırma:  python -m pytest -q tests/test_requirements.py
"""
from __future__ import annotations

import json
import math
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

from swirler.design import REQUIREMENT_OUTPUTS, compute, stage  # noqa: E402
from swirler.params import (G_REQ, GROUPS, REQ_FLAGS, REQ_KEYS, SPEC_BY_KEY, coerce, default_params,  # noqa: E402
                            load_json, save_json)
from swirler.presets import get_preset, preset_names  # noqa: E402

REQ_IDS = ["req_max_od", "req_max_len", "req_min_dt", "req_min_wall", "req_min_gap", "req_mdot", "req_dp",
           "req_swirl", "req_split"]


def test_requirement_group_defined():
    assert GROUPS[-1] == G_REQ == "İsterler"
    for flag, keys in REQ_FLAGS.items():
        assert SPEC_BY_KEY[flag].kind == "bool" and SPEC_BY_KEY[flag].group == G_REQ
        for k in keys:
            s = SPEC_BY_KEY[k]
            assert s.group == G_REQ and s.kind == "float" and s.tip, k
    assert set(REQ_KEYS) == set(REQ_FLAGS) | {k for ks in REQ_FLAGS.values() for k in ks}
    for k in ("req_max_od", "req_max_len", "req_mdot", "req_mdot_tol", "req_dp_max", "req_swirl_min",
              "req_swirl_max"):
        assert k in SPEC_BY_KEY  # sözleşme §3 adları


def test_defaults_and_presets_satisfy_requirements():
    for name in preset_names():
        rep = compute(get_preset(name))
        assert not rep.has_errors, (name, rep.issues)
        assert [q.key for q in rep.requirements] == REQ_IDS
        assert all(q.enabled for q in rep.requirements), name
        bad = [(q.key, q.value, q.limit) for q in rep.requirements if not q.ok]
        assert not bad, (name, bad)
        assert rep.values["req_all_ok"] == 1 and rep.values["req_n_viol"] == 0
        assert not any("İster sağlanmıyor" in m for _, m in rep.issues)
    rep = compute(default_params())
    assert rep.requirements_ok


def test_measured_values_and_margins():
    p = default_params()
    rep = compute(p)
    v = rep.values
    od = rep.requirement("req_max_od")
    assert od.kind == "max" and abs(od.value - v["D_max"]) < 1e-12
    assert abs(od.margin - (p.req_max_od - v["D_max"])) < 1e-12
    assert abs(v["req_max_od_margin"] - od.margin) < 1e-12
    ln = rep.requirement("req_max_len")
    assert abs(ln.value - v["L_tot"]) < 1e-12
    dt = rep.requirement("req_min_dt")
    assert dt.kind == "min" and abs(dt.value - 2 * p.ven_r_throat) < 1e-12
    gap = rep.requirement("req_min_gap")
    assert abs(gap.value - min(v["sw_p"], v["sw_s"])) < 1e-12
    md = rep.requirement("req_mdot")
    tol = p.req_mdot * p.req_mdot_tol / 100
    assert md.kind == "range" and md.limit == (p.req_mdot - tol, p.req_mdot + tol)
    assert abs(md.margin - min(v["m_t"] - md.limit[0], md.limit[1] - v["m_t"])) < 1e-12
    dp = rep.requirement("req_dp")  # tasarım debisi için gereken ΔP: ṁ ∝ √ΔP
    assert abs(dp.value - p.op_dp * (p.req_mdot / v["m_t"]) ** 2) < 1e-12
    sw = rep.requirement("req_swirl")
    assert abs(sw.value - v["S_mw"]) < 1e-12
    for q in rep.requirements:
        assert q.value_key == REQUIREMENT_OUTPUTS[q.key][0] and q.value_key in v
        assert q.margin_key == f"{q.key}_margin" and q.margin_key in v


def test_min_wall_slot_web():
    """Kanal tipinde iç yarıçaptaki kanallar arası et p·cos α − w en ince et olabilir (ODTÜ sekonder)."""
    p = get_preset(preset_names()[1])
    rep = compute(p)
    sg = stage(p, "secondary")
    web = sg.pitch * math.cos(sg.alpha) - sg.w
    q = rep.requirement("req_min_wall")
    assert abs(q.value - web) < 1e-9 and "sekonder kanallar arası" in q.note
    p2 = default_params()  # düz kanat: en ince = min(plakalar, venturi duvarı, kap, flare, t)
    assert abs(compute(p2).requirement("req_min_wall").value - 1.0) < 1e-9


def test_violation_is_warning_not_error():
    p = default_params()
    p.req_max_od = 30.0
    p.req_mdot = 40.0
    rep = compute(p)
    assert not rep.has_errors
    od, md = rep.requirement("req_max_od"), rep.requirement("req_mdot")
    assert not od.ok and od.margin < 0 and not md.ok and md.margin < 0
    warns = [m for lv, m in rep.issues if lv == "warn" and m.startswith("İster sağlanmıyor")]
    # ΔP isteri de: 40 g/s için gereken ΔP/P3 = 4 % · (40/21.36)² ≈ 14 % > 5 %
    assert not rep.requirement("req_dp").ok
    assert len(warns) == 3
    assert rep.values["req_all_ok"] == 0 and rep.values["req_n_viol"] == 3 and not rep.requirements_ok
    assert "[İsterler]" in rep.as_text() and "✗" in rep.as_text()


def test_disabled_requirement():
    p = default_params()
    p.req_max_od = 1.0
    p.req_max_od_on = False
    p.req_mdot_on = False
    rep = compute(p)
    od = rep.requirement("req_max_od")
    assert not od.enabled and od.ok and od.margin < 0  # pay yine hesaplanır
    assert rep.requirement("req_dp").value == p.op_dp  # tasarım debisi kapalı: çalışma ΔP/P3
    assert not any(m.startswith("İster sağlanmıyor") for _, m in rep.issues)


def test_requirements_on_design_with_errors():
    p = default_params()
    p.ven_r_throat = 20.0
    rep = compute(p)
    assert rep.has_errors and len(rep.requirements) == len(REQ_IDS)


def test_legacy_json_opens_with_requirements_disabled():
    d = tempfile.mkdtemp()
    old = {k: v for k, v in default_params().items() if not k.startswith("req_")}
    old["sec_angle"] = 63.0
    path = os.path.join(d, "eski.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"format": "radial-radial-swirler/1", "params": old}, f)
    p = load_json(path)
    assert p.sec_angle == 63.0
    assert all(p[k] is False for k in REQ_FLAGS)
    assert p.req_max_od == SPEC_BY_KEY["req_max_od"].default
    rep = compute(p)
    assert not rep.has_errors and rep.requirements_ok
    # düz sözlük biçimli eski dosya da açılır
    with open(path, "w", encoding="utf-8") as f:
        json.dump(old, f)
    assert load_json(path).sec_angle == 63.0
    # yeni biçimde kaydedilen dosya isterleri korur
    q = default_params()
    q.req_max_od = 44.0
    q.req_swirl_on = False
    save_json(path, q)
    r = load_json(path)
    assert r.req_max_od == 44.0 and r.req_swirl_on is False and r.req_max_od_on is True
    assert coerce({"req_mdot": "12.5"}).req_mdot == 12.5


if __name__ == "__main__":
    import time

    n = 0
    for name, fn in sorted((k, v) for k, v in globals().items() if k.startswith("test_") and callable(v)):
        t = time.perf_counter()
        fn()
        n += 1
        print(f"OK  {name:<44s} {time.perf_counter() - t:.2f} s")
    print(f"{n} test geçti")
