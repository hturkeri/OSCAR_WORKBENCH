"""
Workbench köprüsü (tools/wb_bridge.py) testleri — sözleşme docs/SWIRLER_ENTEGRASYON.md §2.
Köprü ayrı süreçte çalıştırılır (Workbench'in kullandığı gibi). CAD testleri OCP gerektirir.
Çalıştırma:  python -m pytest -q tests/test_wb_bridge.py
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
BRIDGE = os.path.join(HERE, "tools", "wb_bridge.py")

from swirler.design import REQUIREMENT_OUTPUTS  # noqa: E402
from swirler.params import G_REQ, REQ_FLAGS, SPECS, load_json  # noqa: E402
from swirler.presets import get_preset, preset_names  # noqa: E402

PATCH_NAMES = {"inlet", "inlet_primary", "inlet_secondary", "outlet", "wall_swirler", "wall_plenum", "wall_chamber",
               "wall_nozzle", "inlet_jet1", "inlet_jet2", "wall_jet", "wall_liner"}


def run(*args, cwd=None):
    r = subprocess.run([sys.executable, BRIDGE, *args], capture_output=True, text=True, cwd=cwd, timeout=600)
    return r.returncode, r.stdout, r.stderr


def strict_json(path):
    """NaN/Infinity içermeyen (JSON-güvenli) dosya."""
    def bad(c):
        raise AssertionError(f"JSON-güvenli olmayan sayı: {c} ({path})")
    with open(path, encoding="utf-8") as f:
        return json.load(f, parse_constant=bad)


def step_entities(path):
    ents = {}
    with open(path, encoding="utf-8", errors="replace") as f:
        txt = f.read().split("DATA;", 1)[1]
    for stmt in txt.split(";"):
        m = re.match(r"\s*#(\d+)\s*=\s*([A-Z0-9_]+)\s*\((.*)\)\s*$", stmt.replace("\n", " "), re.S)
        if m:
            ents[int(m.group(1))] = (m.group(2), m.group(3))
    return ents


def named_faces(path):
    """{ad: [(yüzey tipi, yüzey konumu (x,y,z)), ...]} — ADVANCED_FACE('<ad>', sınırlar, yüzey, ...)."""
    ents = step_entities(path)
    out = {}
    for i, (t, a) in ents.items():
        if t != "ADVANCED_FACE":
            continue
        name = re.match(r"\s*'([^']*)'", a).group(1)
        refs = [int(x) for x in re.findall(r"#(\d+)", a)]
        surf = refs[-1]  # ADVANCED_FACE('ad',(sınırlar),yüzey,.T.)
        st, sa = ents[surf]
        loc = None
        if st in ("PLANE", "CYLINDRICAL_SURFACE", "CONICAL_SURFACE", "TOROIDAL_SURFACE"):
            ax = int(re.findall(r"#(\d+)", sa)[0])
            pt = int(re.findall(r"#(\d+)", ents[ax][1])[0])
            loc = tuple(float(x) for x in re.findall(r"[-+]?\d*\.?\d+(?:[Ee][-+]?\d+)?", ents[pt][1].split("(", 1)[1]))
        out.setdefault(name, []).append((st, loc))
    return out


# ----------------------------------------------------------------------------------------------- describe
def test_describe_schema():
    d = tempfile.mkdtemp()
    out = os.path.join(d, "spec.json")
    rc, _, err = run("describe", "--out", out)
    assert rc == 0, err
    spec = strict_json(out)
    assert spec["schema"] == "swirler-wb/1"
    assert G_REQ in spec["groups"]
    keys = [p["key"] for p in spec["params"]]
    assert keys == [s.key for s in SPECS]
    for p in spec["params"]:
        assert set(p) >= {"key", "label", "group", "unit", "default", "min", "max", "kind", "choices", "publish",
                          "requirement"}
        assert p["kind"] in ("float", "int", "bool", "choice")
        assert (p["choices"] is None) == (p["kind"] != "choice")
        if p["kind"] == "choice":
            assert all(len(c) == 2 for c in p["choices"]) and p["default"] in [c[0] for c in p["choices"]]
        assert p["requirement"] == (p["group"] == G_REQ)
    byk = {p["key"]: p for p in spec["params"]}
    for flag, lims in REQ_FLAGS.items():
        assert byk[flag]["requirement"] and not byk[flag]["publish"]
        for k in lims:
            assert byk[k]["requirement"] and byk[k]["publish"], k
    for k in ("prim_angle", "sec_angle", "prim_n", "sec_n", "prim_r_in", "sec_r_out", "prim_b", "ven_r_throat"):
        assert byk[k]["publish"] and not byk[k]["requirement"]
    outs = {o["key"]: o for o in spec["outputs"]}
    for o in spec["outputs"]:
        assert set(o) >= {"key", "label", "unit", "publish"}
    labels = [o["label"] for o in spec["outputs"]]
    assert len(labels) == len(set(labels)), "Workbench'te parametre adı = etiket: etiketler tekil olmalı"
    for rk, (vk, _) in REQUIREMENT_OUTPUTS.items():
        assert outs[vk]["publish"] and outs[f"{rk}_margin"]["publish"], rk
    for k in ("m_t", "ACd", "dP", "S_mw", "Sp_e", "Ss", "D_max", "L_tot", "req_all_ok"):
        assert outs[k]["publish"], k
    assert outs["m_t"]["unit"] == "g/s" and outs["req_max_od_margin"]["unit"] == "mm"
    assert "psi_p" in outs and not outs["psi_p"]["publish"]  # yayınlanmayan çıktılar da listelenir


# ----------------------------------------------------------------------------------------------- init
def test_init_presets():
    d = tempfile.mkdtemp()
    for i, name in enumerate(preset_names()):
        out = os.path.join(d, f"p{i}", "params.json")
        rc, _, err = run("init", "--preset", str(i), "--out", out)
        assert rc == 0, err
        assert load_json(out) == get_preset(name)
        data = strict_json(out)
        assert data["format"] == "radial-radial-swirler/1" and "req_max_od" in data["params"]
    rc, _, _ = run("init", "--preset", "99", "--out", os.path.join(d, "x.json"))
    assert rc == 1


# ----------------------------------------------------------------------------------------------- build
def _init(d, preset=0):
    path = os.path.join(d, "in.json")
    assert run("init", "--preset", str(preset), "--out", path)[0] == 0
    return path


def test_build_no_cad_and_set():
    d = tempfile.mkdtemp()
    src = _init(d)
    out = os.path.join(d, "o")
    rc, _, err = run("build", "--params", src, "--out-dir", out, "--no-cad", "--set", "sec_angle=62",
                     "--set", "jet_enable=false", "--set", "prim_type=curved", "--set", "req_max_od=45")
    assert rc == 0, err
    assert sorted(os.listdir(out)) == ["params.json", "results.json"]
    res = strict_json(os.path.join(out, "results.json"))
    assert res["schema"] == "swirler-wb/1" and res["ok"] is True and res["cad"] is False
    assert res["files"] == {"params": "params.json", "results": "results.json"}
    p = load_json(os.path.join(out, "params.json"))
    assert p.sec_angle == 62.0 and p.jet_enable is False and p.prim_type == "curved" and p.req_max_od == 45.0
    assert res["requirements"]["req_max_od"]["limit"] == 45.0
    for k, o in res["outputs"].items():
        assert set(o) == {"value", "unit", "label"}
        assert o["value"] is None or isinstance(o["value"], (int, float)), k
    for k, q in res["requirements"].items():
        assert set(q) >= {"label", "value", "limit", "kind", "ok", "margin", "enabled", "unit"}
        assert q["kind"] in ("max", "min", "range")
        assert res["outputs"][q["margin_key"]]["value"] == q["margin"]
        assert res["outputs"][q["value_key"]]["value"] == q["value"]
    assert res["requirements"]["req_mdot"]["kind"] == "range" and len(res["requirements"]["req_mdot"]["limit"]) == 2
    assert res["outputs"]["req_all_ok"]["value"] == 1 and res["requirements_ok"] is True
    # psi (blokaj) yalnız kanatlı tiplerde; kanal tipinde NaN → JSON'da null (ör. As_Ap kanal tipinde sayısal)
    assert isinstance(res["elapsed_s"], float)


def test_build_requirement_violation_is_warning():
    d = tempfile.mkdtemp()
    src = _init(d)
    out = os.path.join(d, "o")
    rc, _, err = run("build", "--params", src, "--out-dir", out, "--no-cad", "--set", "req_max_od=30")
    assert rc == 0, err
    res = strict_json(os.path.join(out, "results.json"))
    assert res["ok"] is True and res["requirements_ok"] is False
    q = res["requirements"]["req_max_od"]
    assert q["ok"] is False and q["margin"] < 0
    assert any(w.startswith("İster sağlanmıyor") for w in res["warnings"]) and not res["errors"]


def test_build_design_error_exit_2():
    d = tempfile.mkdtemp()
    src = _init(d)
    out = os.path.join(d, "o")
    os.makedirs(out)
    open(os.path.join(out, "swirler_cfd.step"), "w").close()  # eski çıktı kalmamalı
    rc, _, _ = run("build", "--params", src, "--out-dir", out, "--set", "ven_r_throat=20")
    assert rc == 2
    res = strict_json(os.path.join(out, "results.json"))
    assert res["ok"] is False and res["errors"] and res["cad"] is False
    assert not os.path.exists(os.path.join(out, "swirler_cfd.step"))
    assert "cfd_step" not in res["files"]


def test_build_unexpected_errors_exit_1():
    d = tempfile.mkdtemp()
    src = _init(d)
    rc, _, _ = run("build", "--params", src, "--out-dir", os.path.join(d, "a"), "--set", "yok_boyle=1")
    assert rc == 1
    res = strict_json(os.path.join(d, "a", "results.json"))
    assert res["ok"] is False and "exception" in res
    assert run("build", "--params", src, "--out-dir", os.path.join(d, "b"), "--set", "jet_enable=belki")[0] == 1
    assert run("build", "--params", os.path.join(d, "yok.json"), "--out-dir", os.path.join(d, "c"))[0] == 1
    assert run("build", "--out-dir", os.path.join(d, "c"))[0] == 1  # eksik argüman: 2 değil 1
    assert run("bilinmeyen")[0] == 1


def test_build_cad_step_face_names():
    d = tempfile.mkdtemp()
    src = _init(d, 0)
    out = os.path.join(d, "o")
    rc, _, err = run("build", "--params", src, "--out-dir", out)
    assert rc == 0, err
    res = strict_json(os.path.join(out, "results.json"))
    assert res["ok"] and res["cad"]
    assert res["files"]["cfd_step"] == "swirler_cfd.step" and res["files"]["hardware_step"] == "swirler_hardware.step"
    cfd = os.path.join(out, res["files"]["cfd_step"])
    faces = named_faces(cfd)
    assert "" not in faces, "tüm yüzler adlı olmalı"
    assert set(faces) <= PATCH_NAMES
    assert {k: len(v) for k, v in faces.items()} == res["patches"]
    assert {"inlet", "outlet", "wall_swirler", "wall_plenum", "wall_chamber", "wall_nozzle"} == set(faces)
    p = load_json(os.path.join(out, "params.json"))
    from swirler.design import stations

    st = stations(p)
    (typ, loc), = faces["inlet"]  # plenum girişi x = x_in düzlemi
    assert typ == "PLANE" and abs(loc[0] - st.x_in) < 1e-6
    (typ, loc), = faces["outlet"]  # oda çıkışı x = x_out düzlemi
    assert typ == "PLANE" and abs(loc[0] - st.x_out) < 1e-6
    txt = open(cfd, encoding="utf-8", errors="replace").read()
    assert re.findall(r"PRODUCT\('([^']*)'", txt) == ["fluid_cfd"]
    hw = open(os.path.join(out, "swirler_hardware.step"), encoding="utf-8", errors="replace").read()
    assert re.findall(r"PRODUCT\('([^']*)'", hw) == ["swirler_hardware", "fuel_nozzle_tip"]
    # geri okuma: tek katı, hacim results.json ile aynı
    from OCP.STEPControl import STEPControl_Reader
    from swirler.geometry import count_solids, faces as all_faces, volume

    r = STEPControl_Reader()
    r.ReadFile(cfd)
    r.TransferRoots()
    shp = r.OneShape()
    assert count_solids(shp) == 1
    assert len(all_faces(shp)) == sum(res["patches"].values())
    assert abs(volume(shp) - res["volumes"]["V_cfd"]) < 1e-6 * res["volumes"]["V_cfd"]
    assert res["volumes"]["valid_cfd"] == 1.0


def test_build_cad_jets_and_internal_only():
    """Jetli ön ayar (borucuk girişleri) ve plenum/oda kapalı tasarım (iç akış, inlet_primary/secondary)."""
    d = tempfile.mkdtemp()
    src = _init(d, 4)
    out = os.path.join(d, "j")
    rc, _, err = run("build", "--params", src, "--out-dir", out)
    assert rc == 0, err
    res = strict_json(os.path.join(out, "results.json"))
    faces = named_faces(os.path.join(out, "swirler_cfd.step"))
    assert set(faces) <= PATCH_NAMES and "inlet_jet1" in faces and "wall_jet" in faces
    assert {k: len(v) for k, v in faces.items()} == res["patches"]
    hw = open(os.path.join(out, "swirler_hardware.step"), encoding="utf-8", errors="replace").read()
    assert "combustor_liner" in re.findall(r"PRODUCT\('([^']*)'", hw)
    out2 = os.path.join(d, "i")
    rc, _, err = run("build", "--params", src, "--out-dir", out2, "--set", "cfd_plenum=0", "--set", "cfd_chamber=0",
                     "--set", "jet_enable=0")
    assert rc == 0, err
    res2 = strict_json(os.path.join(out2, "results.json"))
    faces2 = named_faces(os.path.join(out2, "swirler_cfd.step"))
    assert {"inlet_primary", "inlet_secondary", "outlet"} <= set(faces2) and set(faces2) <= PATCH_NAMES
    assert any("iç akış" in m for m in res2["infos"])


if __name__ == "__main__":
    import time

    n = 0
    for name, fn in [(k, v) for k, v in list(globals().items()) if k.startswith("test_") and callable(v)]:
        t = time.perf_counter()
        fn()
        n += 1
        print(f"OK  {name:<44s} {time.perf_counter() - t:.2f} s")
    print(f"{n} test geçti")
