"""Tanı çıktısı (polymesher_tani.json) -> get_mesh_result `tani` bloğu ve check_mesh_quality hızlı yolu.

İki tür test:
* ikilisiz: ``tests/data/tani/polymesher_tani.json`` (gerçek bir keskin_kama koşusunun çıktısı; ``en_kotu`` küme başına
  4 kayda kısaltıldı) ve bozuk / eksik alanlı türevleri;
* gerçek koşu: ``PM_BACKEND`` ortam değişkeni bir polyMesher ikilisini gösteriyorsa ``run/accept/keskin_kama`` vakası
  ``mesher mimesh`` + ``PM_BL_CONST_DROP=0 PM_TANI=alan`` ile koşulur (sınır dışı hücresi olan ağ); yoksa atlanır.

  PM_BACKEND=/yol/polyMesher LD_LIBRARY_PATH=<gmsh>/lib python -m pytest -q tests/test_tani.py
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
import _wp2_shim as S  # noqa: E402

S.install()
from polymesher_mcp import results as R  # noqa: E402
from polymesher_mcp import tani as T  # noqa: E402

FIX = Path(__file__).parent / "data" / "tani" / T.FILE_NAME
BLOK = S.DATA / "openfoam1912_binary" / "blok_3x2x2"
KAMA = S.MESHER / "run" / "accept" / "keskin_kama"
IKILI = os.environ.get("PM_BACKEND") or ""


def _size(o) -> int:
    return len(json.dumps(o, ensure_ascii=False))


def _case(tmp_path: Path, text: str | None = None, owner_note: str | None = None) -> Path:
    """Yalnız tanı JSON'u (ve istenirse owner başlığı) olan vaka klasörü."""
    c = tmp_path / "vaka"
    (c / "constant" / "polyMesh").mkdir(parents=True)
    if text is None:
        shutil.copy(FIX, c / T.FILE_NAME)
    else:
        (c / T.FILE_NAME).write_text(text, encoding="utf-8")
    if owner_note is not None:
        (c / "constant" / "polyMesh" / "owner").write_text(
            'FoamFile\n{\n    format ascii;\n    class labelList;\n    note "' + owner_note + '";\n}\n0\n(\n)\n',
            encoding="utf-8")
    return c


# ------------------------------------------------------------------------------------------------ sabit örnek
def test_block_from_fixture(tmp_path):
    raw = json.loads(FIX.read_text(encoding="utf-8"))
    c = _case(tmp_path)
    d = T.read_tani(c)
    assert d is not None and d["_path"].endswith(T.FILE_NAME)
    b = T.tani_block(d)
    assert b["schema"] == "polymesher-tani/1"
    assert b["sayilar"] == raw["sayilar"]
    assert b["sinirlar"] == raw["sinirlar"]
    assert b["katman"]["sutun"] == raw["katman"]["sutun"] and b["katman"]["tutarli"] is True
    assert [k["ad"] for k in b["kumeler"]] == [k["ad"] for k in raw["kumeler"]]
    for k, rk in zip(b["kumeler"], raw["kumeler"]):
        assert k["sayi"] == rk["sayi"] == raw["sayilar"][k["ad"]]
        assert k["tur"] == rk["tur"] and k["tur_sayilari"] == rk["tur_sayilari"]
        assert len(k["en_kotu"]) == 3                                  # varsayılan: en kötü 3
        assert len(k["kutu"]["min"]) == 3 and len(k["kutu"]["max"]) == 3
        w, rw = k["en_kotu"][0], rk["en_kotu"][0]
        kimlik = "yuz" if k["tur"] == "faceSet" else "hucre"
        assert w[kimlik] == rw[kimlik] and w["tur"] == rw["tur"]
        assert w["deger"] == pytest.approx(rw["deger"], rel=1e-5)
        assert w["merkez"] == pytest.approx(rw["merkez"], rel=1e-5)
        if kimlik == "hucre":
            assert w["katman"] == rw["katman"] and w["sutun"] == rw["sutun"]
    assert _size(b) < 6000                                              # yanıt küçük kalır
    assert len(T.tani_block(d, worst_n=1)["kumeler"][0]["en_kotu"]) == 1
    json.dumps(b)


def test_mesh_result_gets_tani_block(tmp_path):
    c = _case(tmp_path)
    r = R.mesh_result(log_path=None, foam_case=c, fluent_msh=None)
    assert r["tani"]["sayilar"]["kotuHucreler"] == 49
    assert r["files"][T.FILE_NAME]["exists"]
    assert _size(r) < R.MAX_RESULT_CHARS and not r.get("truncated")
    # kalite bölümü istenmediyse blok da gelmez
    assert "tani" not in R.mesh_result(log_path=None, foam_case=c, fluent_msh=None, include={"stages"})


def test_no_json_means_no_key_and_same_result(tmp_path):
    """Eski ikili (tanı JSON'u yazmayan): sonuç anahtar kümesi bugünkü gibidir."""
    r = R.mesh_result(log_path=None, foam_case=BLOK, fluent_msh=None)
    assert "tani" not in r and T.FILE_NAME not in r["files"]
    assert T.read_tani(BLOK) is None and T.read_tani(None) is None and T.read_tani(tmp_path / "yok") is None


@pytest.mark.parametrize("text", [
    "", "{", "[]", "null", '"metin"', "{}", '{"schema": "baska/1", "sayilar": {}, "kumeler": []}',
    '{"schema": "polymesher-tani/1"}', '{"schema": "polymesher-tani/1", "sayilar": [], "kumeler": []}',
    '{"schema": "polymesher-tani/1", "sayilar": {}, "kumeler": {}}', "\x00\x01 ikili çöp",
])
def test_broken_json_falls_back(tmp_path, text):
    c = _case(tmp_path, text)
    assert T.read_tani(c) is None
    r = R.mesh_result(log_path=None, foam_case=c, fluent_msh=None)     # hata fırlatmaz
    assert "tani" not in r


def test_missing_and_wrong_fields_are_skipped(tmp_path):
    raw = json.loads(FIX.read_text(encoding="utf-8"))
    raw["kumeler"][0].pop("kutu")
    raw["kumeler"][0]["en_kotu"] = [None, 5, {"merkez": [1, 2]}, {"hucre": "x"}, raw["kumeler"][0]["en_kotu"][0]]
    raw["kumeler"][1] = "bozuk"
    raw["kumeler"][2]["tur_sayilari"] = ["a"]
    raw["kumeler"][2]["kutu"] = {"min": [0, 0], "max": "x"}
    raw["kumeler"].append({"sayi": 3})                                  # adsız küme
    raw["sayilar"]["kotuHucreler"] = "çok"
    raw["sinirlar"] = None
    raw["katman"] = 7
    raw["notlar"] = ["bir not"]
    c = _case(tmp_path, json.dumps(raw))
    b = T.tani_block(T.read_tani(c))
    assert b is not None and "kotuHucreler" not in b["sayilar"] and b["sinirlar"] == {} and "katman" not in b
    assert b["notlar"] == ["bir not"]
    names = [k["ad"] for k in b["kumeler"]]
    assert names == ["kotuHucreler", "dusukOQHucreler", "nonOrthoYuzler"]
    assert "kutu" not in b["kumeler"][0] and len(b["kumeler"][0]["en_kotu"]) == 1
    assert "kutu" not in b["kumeler"][1] and "tur_sayilari" not in b["kumeler"][1]
    assert T.tani_block(None) is None and T.tani_block([]) is None
    r = R.mesh_result(log_path=None, foam_case=c, fluent_msh=None)
    assert r["tani"]["kumeler"][0]["ad"] == "kotuHucreler"


def test_stale_json_of_another_mesh_is_ignored(tmp_path):
    """Klasördeki ağ başka (ör. eski ikili aynı klasöre yeni ağ yazdı): hücre sayısı tutmayan dosya kullanılmaz."""
    c = _case(tmp_path, owner_note="nPoints:10 nCells:7 nFaces:30 nInternalFaces:12")
    assert T.owner_counts(c) == {"points": 10, "cells": 7, "faces": 30, "internal_faces": 12}
    assert T.read_tani(c) is None
    assert "tani" not in R.mesh_result(log_path=None, foam_case=c, fluent_msh=None)
    assert T.read_tani(c, cells=2588, faces=13060) is not None           # açıkça verilen sayılar tutuyorsa kabul
    c2 = _case(tmp_path / "b", owner_note="nPoints:8409 nCells:2588 nFaces:13060 nInternalFaces:11505")
    assert T.read_tani(c2) is not None
    assert T.read_tani(c2 / "constant" / "polyMesh") is not None         # polyMesh klasörü de verilebilir
    assert T.read_tani(c2 / "constant") is not None


def test_fit_cuts_tani_rows():
    blk = T.tani_block(json.loads(FIX.read_text(encoding="utf-8")))
    res = {"tani": blk, "run_record": None, "surface": None, "planar": None, "bl": None, "quality": None,
           "warnings_tr": ["x" * 200] * 40, "stages": []}
    out = R._fit(res, limit=_size(res) - 1500)
    assert out["truncated"] and "tani.en_kotu" in out["truncated_keys"]
    assert all(len(k["en_kotu"]) <= 1 for k in out["tani"]["kumeler"])


def test_quality_result_from_tani(tmp_path):
    c = _case(tmp_path)
    q = T.quality_result(T.read_tani(c), c, worst_n=10)
    assert q["source"] == "tani_json" and q["kind"] == "quality" and q["ok"] is True
    assert q["mesh"] == {"cells": 2588, "faces": 13060, "internal_faces": 11505}
    assert q["bad_cells"] == 49 and q["limits"]["maxNonOrtho"] == 70
    assert len(q["tani"]["kumeler"][0]["en_kotu"]) == 4                  # örnekte küme başına 4 kayıt var
    assert T.quality_result(T.read_tani(c), c, worst_n=0)["tani"]["kumeler"][0]["en_kotu"] == []
    assert T.quality_result(T.read_tani(c), c, worst_n=99)["worst_n"] == {"requested": 99, "max_available": 10}
    assert _size(q) < 12_000


# ------------------------------------------------------------------------------------------------ araç (protokol)
def _client():
    anyio = pytest.importorskip("anyio")
    pytest.importorskip("mcp")
    from mcp import Client
    from polymesher_mcp.server import build_server
    return anyio, Client, build_server


def test_tool_check_mesh_quality_source(make_cfg, tmp_path):
    anyio, Client, build_server = _client()
    cfg = make_cfg(PM_MCP_MAX_WAIT="6", PM_MCP_SYNC_BUDGET="30")
    with_json = cfg.work_dir / "tanili"
    shutil.copytree(_case(tmp_path), with_json)
    blok = cfg.work_dir / "blok"
    shutil.copytree(BLOK, blok)

    async def body():
        async with Client(build_server(cfg)) as c:
            async def call(name, args, ok=True):
                r = await c.call_tool(name, args)
                assert bool(r.is_error) is (not ok), [getattr(x, "text", x) for x in r.content]
                return r.structured_content
            tools = {t.name: t for t in (await c.list_tools()).tools}
            assert "polymesher_tani.json" in tools["check_mesh_quality"].description
            assert "tani" in tools["get_mesh_result"].description
            assert tools["check_mesh_quality"].input_schema["properties"]["source"]["default"] == "auto"
            # 1) JSON var, hesap istenmedi: dosyadan, iş başlatılmadan
            q = await call("check_mesh_quality", {"case_path": str(with_json)})
            assert q["source"] == "tani_json" and "job_id" not in q and "metrics" not in q
            assert q["tani"]["sayilar"]["nonOrthoYuzler"] == 32
            assert (await call("list_jobs", {}))["jobs"] == []
            q = await call("check_mesh_quality", {"case_path": str(with_json / "constant" / "polyMesh"), "worst_n": 2})
            assert q["source"] == "tani_json" and len(q["tani"]["kumeler"][0]["en_kotu"]) == 2
            mr = await call("get_mesh_result", {"case_dir": str(with_json)})
            assert mr["tani"]["kumeler"][0]["ad"] == "kotuHucreler" and len(mr["tani"]["kumeler"][0]["en_kotu"]) == 3
            # 2) JSON yok: bugünkü hesap yolu (worker işi), kaynak belirtilir
            q = await call("check_mesh_quality", {"case_path": str(blok), "metrics": ["of_non_orthogonality"],
                                                   "wait_sec": 25})
            if "pending_job_id" in q:
                for _ in range(40):
                    w = await call("wait_job", {"job_id": q["pending_job_id"], "timeout_sec": 5})
                    if w["finished"]:
                        break
                q = await call("get_job_result", {"job_id": q["pending_job_id"]})
            assert q["source"] == "computed" and q["mesh"]["cells"] == 12 and "tani" not in q
            assert q["metrics"][0]["id"] == "of_non_orthogonality"
            # 3) source='tani' ama dosya yok: anlaşılır hata
            r = await c.call_tool("check_mesh_quality", {"case_path": str(blok), "source": "tani"})
            assert r.is_error and "polymesher_tani.json" in " ".join(getattr(x, "text", "") for x in r.content)

    anyio.run(body)


# ------------------------------------------------------------------------------------------------ gerçek koşu
def _run_kama(dest: Path, env_extra: dict) -> Path:
    dest.mkdir(parents=True)
    shutil.copy(str(KAMA) + ".step", dest / "keskin_kama.step")
    text = Path(str(KAMA) + ".cfg").read_text(encoding="utf-8")
    (dest / "c.cfg").write_text(text.rstrip("\n") + "\nmesher mimesh\n", encoding="utf-8")
    env = dict(os.environ)
    env.pop("PM_TANI", None)
    env.pop("PM_BL_CONST_DROP", None)
    env.update(env_extra)
    p = subprocess.run([IKILI, "c.cfg"], cwd=dest, env=env, capture_output=True, text=True, timeout=900)
    (dest / "log.txt").write_text(p.stdout + p.stderr, encoding="utf-8")
    assert p.returncode == 0, (p.stdout + p.stderr)[-2000:]
    return dest


needs_binary = pytest.mark.skipif(not (IKILI and os.path.isfile(IKILI) and os.path.isfile(str(KAMA) + ".cfg")),
                                  reason="PM_BACKEND (polyMesher ikilisi) verilmedi ya da keskin_kama vakası yok")


@pytest.fixture(scope="module")
def kama_kotu(tmp_path_factory):
    return _run_kama(tmp_path_factory.mktemp("tani") / "kotu", {"PM_BL_CONST_DROP": "0", "PM_TANI": "alan"})


@needs_binary
def test_real_run_block_matches_log_and_sets(kama_kotu):
    case = kama_kotu / "keskin_kamaCase"
    r = R.mesh_result(log_path=kama_kotu / "log.txt", foam_case=case, fluent_msh=None, cwd=kama_kotu, finished=True)
    t = r["tani"]
    viol = r["quality"]["violations"]
    assert t["sayilar"]["hucre"] == r["mesh"]["cells"] and t["sayilar"]["yuz"] == r["mesh"]["faces"]
    assert t["sayilar"]["kotuHucreler"] == viol["cells_below_limits"] > 0          # günlükteki satırla aynı sayı
    assert t["sayilar"]["nonOrthoYuzler"] == viol["faces_above_non_ortho"]
    by = {k["ad"]: k for k in t["kumeler"]}
    assert "kotuHucreler" in by and by["kotuHucreler"]["sayi"] == t["sayilar"]["kotuHucreler"]
    for k in t["kumeler"]:
        ids = [int(x) for x in (case / "constant" / "polyMesh" / "sets" / k["ad"]).read_text().split("(", 1)[1]
               .split(")", 1)[0].split()]
        assert len(ids) == k["sayi"]                                                # küme dosyasıyla aynı sayı
        assert sum(k["tur_sayilari"].values()) == k["sayi"]
        kimlik = "yuz" if k["tur"] == "faceSet" else "hucre"
        assert 1 <= len(k["en_kotu"]) <= 3 and all(w[kimlik] in ids for w in k["en_kotu"])
        lo, hi = k["kutu"]["min"], k["kutu"]["max"]
        for w in k["en_kotu"]:
            assert all(lo[i] - 1e-9 <= w["merkez"][i] <= hi[i] + 1e-9 for i in range(3))
    assert t["alanlar"] == ["0/katmanNo", "0/sutunNo", "0/taniKodu"]                # PM_TANI=alan
    assert _size(r) < R.MAX_RESULT_CHARS and _size(t) < 6000
    q = T.quality_result(T.read_tani(case), case, worst_n=10)
    assert q["bad_cells"] == viol["cells_below_limits"]
    assert len(q["tani"]["kumeler"][0]["en_kotu"]) == min(10, by["kotuHucreler"]["sayi"])


@needs_binary
def test_real_run_with_diag_off_is_as_before(tmp_path):
    """PM_TANI=off (eski ikili gibi: tanı dosyası yok): `tani` anahtarı gelmez, kalan sonuç aynı kalır."""
    d = _run_kama(tmp_path / "kapali", {"PM_BL_CONST_DROP": "0", "PM_TANI": "off"})
    case = d / "keskin_kamaCase"
    assert not (case / T.FILE_NAME).exists()
    r = R.mesh_result(log_path=d / "log.txt", foam_case=case, fluent_msh=None, cwd=d, finished=True)
    assert "tani" not in r and r["quality"]["violations"]["cells_below_limits"] > 0
