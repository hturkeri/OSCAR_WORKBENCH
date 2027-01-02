"""OSCAR MCP süreç içi protokol testleri: Client(build_server(cfg)) + sahte OpenFOAM ile uçtan uca akış."""
from __future__ import annotations

import json
from pathlib import Path

import anyio
import pytest

pytest.importorskip("mcp")

from mcp import Client  # noqa: E402

from conftest import write_box_mesh  # noqa: E402
from oscar_mcp.prompts_tr import TOOL_DESC  # noqa: E402
from oscar_mcp.server import build_server  # noqa: E402


def run(cfg, body):
    async def main():
        async with Client(build_server(cfg)) as c:
            return await body(c)
    return anyio.run(main)


def data(r):
    sc = r.structured_content
    if isinstance(sc, dict) and set(sc) == {"result"}:
        return sc["result"]
    if sc is not None:
        return sc
    return json.loads(r.content[0].text)


async def call(c, name, args=None, ok=True):
    r = await c.call_tool(name, args or {})
    txt = " ".join(getattr(x, "text", "") for x in r.content)
    if ok:
        assert not r.is_error, f"{name}: {txt}"
        return data(r)
    assert r.is_error, f"{name} hata vermeliydi"
    return txt


async def wait_done(c, job_id, rounds=60, **kw):
    for _ in range(rounds):
        st = await call(c, "wait_job", {"job": job_id, "timeout_sec": 5, **kw})
        if st["finished"]:
            return st
    raise AssertionError("iş bitmedi")


def make_case(cfg, name="kanal", mode=None) -> Path:
    src = cfg.work_dir / f"_{name}_mesh"
    write_box_mesh(src)
    return src


def test_tools_listed(cfg):
    async def body(c):
        tools = {t.name: t for t in (await c.list_tools()).tools}
        assert set(TOOL_DESC) == set(tools)
        assert tools["read_setup"].annotations.read_only_hint
        assert not tools["start_solver_job"].annotations.read_only_hint
        prompts = {p.name for p in (await c.list_prompts()).prompts}
        assert {"diagnose_solver", "new_fgm_case"} <= prompts
        info = await call(c, "server_info")
        assert info["runtime"]["version"] == "v2106"
        assert info["runtime"]["has"]["simpleFoam"]
        ref = await call(c, "list_models", {"section": "models.viscous"})
        assert "k-omega" in ref["bolumler"]["models.viscous"]["alanlar"]["model"]["secenekler"]
        await call(c, "list_models", {"section": "yok"}, ok=False)
    run(cfg, body)


def test_full_solver_flow_with_debug(cfg):
    mesh = make_case(cfg)
    case = cfg.work_dir / "kanal"

    async def body(c):
        r = await call(c, "create_case", {"case_dir": str(case), "mesh_dir": str(mesh), "title": "kanal"})
        assert {b["ad"]: b["tur"] for b in r["boundaries"]} == {"inlet": "velocity-inlet",
                                                               "outlet": "pressure-outlet", "walls": "wall"}
        o = await call(c, "open_case", {"case_dir": str(case)})
        assert o["mesh"]["hucre"] == 3 and o["derived"]["solver"] == "simpleFoam"
        d = await call(c, "edit_setup", {"case_dir": str(case), "dry_run": True,
                                         "changes": {"boundaries[inlet].vel_mag": 5, "models.viscous.model": "laminar"}})
        assert not d["kaydedildi"]
        s = await call(c, "read_setup", {"case_dir": str(case), "section": "boundaries[inlet]"})
        assert s["kurulum"]["vel_mag"] == 1.0                       # dry_run kaydetmedi
        await call(c, "edit_setup", {"case_dir": str(case),
                                     "changes": {"boundaries[inlet].vel_mag": 5, "models.viscous.model": "laminar"}})
        bad = await call(c, "edit_setup", {"case_dir": str(case), "changes": {"models.viscous.model": "kepsilon"}},
                         ok=False)
        assert "Seçenekler" in bad
        ch = await call(c, "check_case", {"case_dir": str(case)})
        assert ch["hata_sayisi"] == 0, ch
        pv = await call(c, "preview_files", {"case_dir": str(case), "files": ["controlDict"]})
        assert "simpleFoam" in pv["dosyalar"]["system/controlDict"]
        dm = await call(c, "set_debug_mode", {"case_dir": str(case), "level": "on"})
        assert "oscarDebugMinMax" in dm["islev_nesneleri"] and dm["ortam"]["FOAM_ABORT"] == "true"
        job = await call(c, "start_solver_job", {"case_dir": str(case), "iterations": 20})
        assert job["cozucu"] == "simpleFoam" and job["debug_kipi"] == "on"
        st = await wait_done(c, job["job_id"], include_diagnosis=True)
        assert st["state"] == "done", st
        assert st["son_islem"]["iterasyon"] == 20
        assert Path(st["son_islem"]["debug_raporu"]["md"]).is_file()
        assert st["teshis"]["durum"] in ("bitti", "yakinsadi")
        cd = (case / "system" / "controlDict").read_text()
        assert "oscarDebugMinMax" in cd
        res = await call(c, "get_residuals", {"case_dir": str(case), "max_points": 10})
        assert res["iterasyon"] == 20 and len(res["artiklar"]["x-velocity"]) <= 11
        rep = await call(c, "read_debug_report", {"case_dir": str(case), "section": "fields"})
        assert rep["veri"]["alanlar"]["p"]["max_yer"].startswith("(2.5 0.5 0.5)")
        tl = await call(c, "tail_job_log", {"job": job["job_id"], "grep": "max\\(p\\)", "lines": 3})
        assert len(tl["satirlar"]) == 3
        ft = await call(c, "field_stats", {"case_dir": str(case)})
        assert ft["zaman"] == "20"
        jl = await call(c, "list_jobs", {"case_dir": str(case)})
        assert jl["isler"][0]["job_id"] == job["job_id"]
        b = await call(c, "debug_bundle", {"case_dir": str(case)})
        assert Path(b["zip"]).is_file() and "system/controlDict" in b["dosyalar"]
        # ikinci koşu kaldığı yerden sürer
        job2 = await call(c, "start_solver_job", {"case_dir": str(case), "iterations": 5})
        assert job2["hedef_iterasyon"] == 25
        st2 = await wait_done(c, job2["job_id"])
        assert st2["son_islem"]["iterasyon"] == 25
    run(cfg, body)
    tr = [json.loads(l) for l in cfg.trace_log.read_text(encoding="utf-8").splitlines()]
    assert any(t["tool"] == "edit_setup" and not t["ok"] for t in tr)
    assert any(t["tool"] == "start_solver_job" and t["ok"] for t in tr)


@pytest.mark.parametrize("mode,kod,durum", [("diverge", "OSCAR-SINYAL", "coktu"),
                                            ("fgmfatal", "OSCAR-FGM-BASINC", "coktu")])
def test_crash_diagnosis(cfg, mode, kod, durum):
    mesh = make_case(cfg)
    case = cfg.work_dir / f"kanal_{mode}"

    async def body(c):
        await call(c, "create_case", {"case_dir": str(case), "mesh_dir": str(mesh)})
        (case / "fake_mode").write_text(mode)
        job = await call(c, "start_solver_job", {"case_dir": str(case), "iterations": 30, "debug": "on"})
        st = await wait_done(c, job["job_id"])
        assert st["state"] == "error" and st["rc"] != 0
        assert "debug_raporu" in st["son_islem"]
        dg = await call(c, "diagnose_debug", {"job": job["job_id"]})
        assert dg["durum"] == durum
        kods = [f["kod"] for f in dg["bulgular"]]
        assert kod in kods, kods
        assert dg["plan"] and dg["plan"][0]["arac"]
        if mode == "diverge":
            assert "OSCAR-IRAKSAMA" in kods
            assert dg["alanlar"]["U"]["max"] > 100
    run(cfg, body)


def test_cancel_and_sandbox(cfg, tmp_path):
    mesh = make_case(cfg)
    case = cfg.work_dir / "kanal_yavas"

    async def body(c):
        await call(c, "create_case", {"case_dir": str(case), "mesh_dir": str(mesh)})
        (case / "fake_mode").write_text("slow")
        job = await call(c, "start_solver_job", {"case_dir": str(case), "iterations": 500})
        busy = await call(c, "start_solver_job", {"case_dir": str(case)}, ok=False)
        assert "etkin bir iş" in busy
        g = await call(c, "get_job", {"case_dir": str(case)})
        assert g["job_id"] == job["job_id"]
        await call(c, "cancel_job", {"job": job["job_id"]})
        st = await wait_done(c, job["job_id"])
        assert st["state"] in ("done", "cancelled")
        out = tmp_path / "disari"
        txt = await call(c, "create_case", {"case_dir": str(out)}, ok=False)
        assert "köklerin dışında" in txt
        ro = await call(c, "create_case", {"case_dir": str(cfg.repo_root / "bilesenler" / "x")}, ok=False)
        assert "yazılamaz" in ro or "salt okunur" in ro
        bad = await call(c, "run_utility", {"case_dir": str(case), "app": "rm"}, ok=False)
        assert "İzin verilmeyen" in bad
    run(cfg, body)


def test_mesh_import_job_and_docs(cfg):
    mesh = make_case(cfg)
    case = cfg.work_dir / "ithal"

    async def body(c):
        r = await call(c, "import_mesh", {"case_dir": str(case), "source": str(mesh), "kind": "openfoam"})
        assert {b["ad"] for b in r["sinirlar"]} == {"inlet", "outlet", "walls"}
        st = await wait_done(c, r["job_id"])                     # checkMesh adımı
        assert st["state"] == "done" and st["son_islem"]["kind"] == "mesh"
        u = await call(c, "run_utility", {"case_dir": str(case), "app": "checkMesh"})
        st = await wait_done(c, u["job_id"])
        assert st["state"] == "done"
        dg = await call(c, "diagnose_debug", {"case_dir": str(case), "log_paths": [str(case / "log.checkMesh")]})
        assert dg["ag"]["non_ortho_max"] == 12.5
        docs = await call(c, "list_docs")
        names = [d["ad"] for d in docs["belgeler"]]
        assert any(n.endswith("HYBRID_SPRAY.md") for n in names)
        rd = await call(c, "read_doc", {"name": "HYBRID_SPRAY.md", "max_chars": 2000})
        assert rd["metin"]
        lc = await call(c, "list_cases", {"include_examples": False})
        assert any(v["case_dir"] == str(case) for v in lc["vakalar"])
    run(cfg, body)


def test_field_stats_binary(tmp_path):
    import struct
    from oscar_mcp.cases import read_field_stats
    head = (b'FoamFile\n{\n version 2.0;\n format binary;\n arch "LSB;label=32;scalar=64";\n class %s;\n object f;\n}\n'
            b"internalField nonuniform List<%s> 2(")
    f = tmp_path / "f"
    f.write_bytes(head % (b"volScalarField", b"scalar") + struct.pack("<2d", 1.5, 4.5) + b");\n")
    s = read_field_stats(f)
    assert (s["n"], s["min"], s["max"], s["ortalama"]) == (2, 1.5, 4.5, 3.0)
    f.write_bytes(head % (b"volVectorField", b"vector") + struct.pack("<6d", 3, 4, 0, 0, 0, 1) + b");\n")
    assert read_field_stats(f)["max"] == 5.0
    f.write_bytes(head % (b"volScalarField", b"scalar") + struct.pack("<1d", 1.5))
    assert "hata" in read_field_stats(f)
