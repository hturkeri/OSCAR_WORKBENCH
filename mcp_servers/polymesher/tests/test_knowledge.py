"""WP3: belgeler, sürüm notları, vakalar, prepare_case (knowledge)."""
from __future__ import annotations

import dataclasses
import json
import sys
from pathlib import Path

import pytest

PKG = Path(__file__).resolve().parents[1]
if str(PKG) not in sys.path:
    sys.path.insert(0, str(PKG))

from polymesher_mcp import knowledge  # noqa: E402
from polymesher_mcp.config import load_config  # noqa: E402
from polymesher_mcp.errors import PmMcpError  # noqa: E402
from polymesher_mcp.sandbox import Sandbox  # noqa: E402

REPO = PKG.parents[1]
MESHER = REPO / "bilesenler" / "polymesher"

pytestmark = pytest.mark.skipif(not (MESHER / "polyMesher.cpp").is_file(), reason="polyMesher kaynağı yok")


@pytest.fixture()
def env(tmp_path):
    cfg = load_config([], {"PM_MCP_WORK_DIR": str(tmp_path / "calisma"), "PM_MCP_STATE_DIR": str(tmp_path / "durum")})
    cfg.ensure_dirs()
    return cfg, Sandbox(cfg)


# ------------------------------------------------------------------------------------------------ sürüm notları
def test_release_version_and_notes():
    assert knowledge.release_version(MESHER) == "v33.2"
    assert knowledge.release_notes(MESHER).startswith("polyMesher v33.2")
    assert knowledge.release_notes(MESHER, "latest") == knowledge.release_notes(MESHER, "v33.2")
    assert knowledge.release_notes(MESHER, "33.1").startswith("polyMesher v33.1")
    assert knowledge.release_notes(MESHER, "v33").startswith("polyMesher v33 ")
    with pytest.raises(PmMcpError) as ei:
        knowledge.release_notes(MESHER, "v99")
    assert "v33.2" in ei.value.message_tr


def test_release_version_ordering(tmp_path):
    for n in ("v9", "v10", "v10.1", "v2.30"):
        (tmp_path / f"SURUM_NOTLARI_{n}.txt").write_text(f"not {n}")
    assert knowledge.release_version(tmp_path) == "v10.1"      # sayısal sıra (v10.1 > v10 > v9)
    assert knowledge.release_version(tmp_path / "yok") == "bilinmiyor"


# ------------------------------------------------------------------------------------------------ belgeler
def test_list_docs():
    docs = knowledge.list_docs(MESHER)
    names = {d["name"]: d for d in docs}
    assert {"bl_once_mimari", "hacim_buyume", "DERLEME", "SURUM_NOTLARI_v33.2", "SURUM_NOTLARI_v33"} <= set(names)
    assert names["DERLEME"]["kind"] == "build_notes" and names["SURUM_NOTLARI_v33.2"]["kind"] == "release_notes"
    assert names["hacim_buyume"]["kind"] == "doc" and names["hacim_buyume"]["title"].startswith("Hacim")
    assert all(d["title"] and d["bytes"] > 0 and "\\" not in d["path"] for d in docs)
    assert len(docs) >= 25


def test_list_and_read_nested_docs(tmp_path):
    (tmp_path / "docs" / "v33.2").mkdir(parents=True)
    (tmp_path / "docs" / "v33.2" / "DEGISIKLIK_f1.md").write_text("# F1 değişikliği\n\n## Özet\nmetin\n", encoding="utf-8")
    (tmp_path / "docs" / "a.md").write_text("# A\n", encoding="utf-8")
    d = {x["name"]: x for x in knowledge.list_docs(tmp_path)}
    assert "v33.2/DEGISIKLIK_f1" in d and d["v33.2/DEGISIKLIK_f1"]["uri_name"] == "v33.2--DEGISIKLIK_f1"
    for alias in ("v33.2/DEGISIKLIK_f1", "v33.2--DEGISIKLIK_f1", "docs/v33.2/DEGISIKLIK_f1.md", "V33.2--degisiklik_F1"):
        assert knowledge.read_doc(tmp_path, alias)["title"] == "F1 değişikliği"


def test_read_doc_sections_and_truncation():
    r = knowledge.read_doc(MESHER, "hacim_buyume", section="Hedef boyut")
    assert r["section"].startswith("2. Hedef boyut") and r["text"].startswith("## 2.")
    assert "## 3." not in r["text"] and "### 2.1" in r["text"]            # alt başlıklar dahil, kardeş başlık hariç
    r2 = knowledge.read_doc(MESHER, "hacim_buyume", section="2.3")          # alt bölüm: kendi düzeyine kadar
    assert r2["text"].startswith("### 2.3") and r2["total_chars"] < r["total_chars"]
    big = knowledge.read_doc(MESHER, "hacim_buyume", max_chars=1500)
    assert big["truncated"] and big["returned_chars"] <= 1500 and big["total_chars"] > 1500 and big["headings"]
    full = knowledge.read_doc(MESHER, "DERLEME", max_chars=10 ** 7)
    assert not full["truncated"] and "cfg anahtarlari" in full["text"]
    # Türkçe harf / büyük-küçük harf duyarsız bölüm araması
    assert knowledge.read_doc(MESHER, "hacim_buyume", section="HEDEF BOYUT ALANI")["section"]
    # numaralı başlıklı düz metin sürüm notu
    rn = knowledge.read_doc(MESHER, "SURUM_NOTLARI_v33.2", section="1. Tolerans")
    assert rn["text"].startswith("1. Tolerans")


def test_read_doc_errors():
    with pytest.raises(PmMcpError) as ei:
        knowledge.read_doc(MESHER, "hacim_buyume", section="olmayan bölüm")
    assert "Mevcut bölümler" in ei.value.message_tr
    with pytest.raises(PmMcpError):
        knowledge.read_doc(MESHER, "yok_boyle_belge")
    for bad in ("../polyMesher.cpp", "../../PLAN_MCP", "..\\..\\README", "/etc/passwd", "pmgui/run_settings"):
        with pytest.raises(PmMcpError):
            knowledge.read_doc(MESHER, bad)


# ------------------------------------------------------------------------------------------------ vakalar
def test_list_cases_sources(env):
    cfg, sb = env
    ex = knowledge.list_cases(cfg, sb, "examples")["cases"]
    acc = knowledge.list_cases(cfg, sb, "acceptance")["cases"]
    alle = knowledge.list_cases(cfg, sb, "all")
    assert alle["count"] == len(alle["cases"]) == len(ex) + len(acc)       # work_dir boş
    names = {c["name"]: c for c in ex}
    for n in ("sektor_polyMesher", "swirler_polyMesher", "swirler", "SSAM_Gen5/bl_3katman", "CRM_v31"):
        assert n in names, n
    sek = names["sektor_polyMesher"]
    assert sek["cfgs"] == ["mesh.cfg", "surface.cfg"] and sek["source"] == "examples" and sek["read_only"] is True
    assert sek["geometry"] == "geometry.step"
    assert sek["geometry_present"] is (Path(sek["dir"]) / "geometry.step").is_file()
    assert sek["has_outputs"] is True and sek["description_tr"]
    assert names["SSAM_Gen5/bl_3katman_v31"]["last_result"]["sonuc"] == "tamam"
    assert names["SSAM_Gen5/bl_3katman"]["last_result"]["sonuc"] == "basarisiz:CHECK"
    assert names["SSAM_Gen5/blsiz_gecerli"]["last_result"]["source"] in ("run_record", "log")
    assert all(Path(c["dir"]).is_dir() for c in ex)
    json.dumps(alle)                                                       # JSON'a çevrilebilir


def test_list_cases_acceptance(env):
    cfg, sb = env
    acc = {c["name"]: c for c in knowledge.list_cases(cfg, sb, "acceptance")["cases"]}
    assert len(acc) == 18
    k = acc["kutu_tek_duvar"]
    assert k["kind"] == "duz_plaka" and "Düz plaka" in k["description_tr"]
    assert k["cfgs"] == ["kutu_tek_duvar.cfg", "kutu_tek_duvar_first.cfg", "kutu_tek_duvar_ar.cfg"]
    assert k["cfg_variants"]["first"] == "kutu_tek_duvar_first.cfg"
    assert k["bl"]["n"] == 3 and k["bl"]["h1"] == 0.2 and k["geometry"] == "kutu.step"
    assert k["geometry_present"] is (MESHER / "run" / "accept" / "kutu.step").is_file() and k["has_outputs"] is False
    for c in acc.values():
        for f in c["cfgs"]:
            assert (MESHER / "run" / "accept" / f).is_file(), f
    with pytest.raises(PmMcpError):
        knowledge.list_cases(cfg, sb, "bilinmeyen")


def test_list_cases_workdir_and_geometry_present(env):
    cfg, sb = env
    wd = Path(cfg.work_dir)
    (wd / "vaka1").mkdir()
    (wd / "vaka1" / "mesh.cfg").write_text("geometry geometry.step\noutput openfoam fc\n")
    (wd / "vaka1" / "geometry.step").write_text("x")
    (wd / "vaka1" / "fc").mkdir()
    (wd / "vaka1" / "fc" / "polyMesher_kayit.json").write_text(json.dumps({"sonuc": "tamam"}))
    (wd / "vaka2" / "alt").mkdir(parents=True)
    (wd / "vaka2" / "alt" / "a.cfg").write_text("geometry x.step\n")
    (wd / "vaka2" / "alt" / "log.txt").write_bytes(b"[STAGE] SURFACE begin\nRESULT: mesh valid, all quality limits met  (1.0s)\n")
    cases = {c["name"]: c for c in knowledge.list_cases(cfg, sb, "workdir")["cases"]}
    assert set(cases) == {"vaka1", "vaka2/alt"}
    assert cases["vaka1"]["geometry_present"] and cases["vaka1"]["has_outputs"] and cases["vaka1"]["read_only"] is False
    assert cases["vaka1"]["last_result"]["sonuc"] == "tamam"
    assert cases["vaka2/alt"]["last_result"]["result_line"].startswith("RESULT: mesh valid")
    assert cases["vaka2/alt"]["geometry_present"] is False and cases["vaka2/alt"]["has_outputs"] is False


# ------------------------------------------------------------------------------------------------ prepare_case
def test_prepare_case_sektor(env):
    cfg, sb = env
    src = MESHER / "ornek" / "sektor_polyMesher" / "mesh.cfg"
    r = knowledge.prepare_case(cfg, sb, str(src), "sektor_kopya")
    dest = Path(r["dir"])
    assert dest == Path(cfg.work_dir) / "sektor_kopya" and Path(r["cfg_path"]) == dest / "mesh.cfg"
    assert (dest / "mesh.cfg").read_text() == src.read_text()
    assert "mesh.cfg" in r["copied"] and "kaynak_geometri.txt" in r["copied"]
    miss = {m["raw"]: m for m in r["missing"]}
    # ayıklanmış kopyada geometry.step / surface.pmsurf yok; gerçek depoda varsa kopyalanmış olmalı
    beklenen = {n for n in ("geometry.step", "surface.pmsurf") if not (src.parent / n).is_file()}
    assert set(miss) == beklenen
    for n in {"geometry.step", "surface.pmsurf"} - beklenen:
        assert n in r["copied"] and (dest / n).is_file()
    if "geometry.step" in beklenen:
        assert miss["geometry.step"]["role"] == "geometry" and not miss["geometry.step"].get("optional")
        assert "geometry.step" in r["hint_tr"]
    if "surface.pmsurf" in beklenen:
        assert miss["surface.pmsurf"]["optional"] is True and "surface.pmsurf" not in r["hint_tr"]
    assert not (dest / "foamCase").exists()                 # çıktılar varsayılan olarak kopyalanmaz
    # yazılabilir kopya: cfg doğrulanabilir (yol denetimi geçer)
    from polymesher_mcp import cfgtools, keyref
    res = cfgtools.validate((dest / "mesh.cfg").read_text(), cfg_dir=dest, sandbox=sb, catalog=keyref.build_catalog(MESHER),
                            max_threads=2)
    if "geometry.step" in beklenen:
        assert [e["key"] for e in res["errors"]] == ["geometry"] and res["errors"][0]["code"] == "input_missing"
    else:
        assert not [e for e in res["errors"] if e.get("code") == "input_missing"]


def test_prepare_case_by_name_outputs_and_existing(env):
    cfg, sb = env
    r = knowledge.prepare_case(cfg, sb, "sektor_polyMesher", "s2", include_outputs=True)
    dest = Path(r["dir"])
    assert (dest / "foamCase" / "polyMesher_kayit.json").is_file() and "foamCase/" in r["copied"]
    r = knowledge.prepare_case(cfg, sb, "swirler_polyMesher:surface.cfg", "s3")
    assert Path(r["cfg_path"]).name == "surface.cfg" and "face_identities.txt" in r["copied"]
    with pytest.raises(PmMcpError) as ei:
        knowledge.prepare_case(cfg, sb, "sektor_polyMesher", "s2")
    assert "zaten var" in ei.value.message_tr
    assert (dest / "foamCase").is_dir()                      # reddedilen çağrı hedefi bozmadı


def test_prepare_case_copies_inputs(env, tmp_path):
    cfg, sb = env
    wd = Path(cfg.work_dir)
    src = wd / "kaynak"
    src.mkdir()
    (src / "geometry.step").write_text("STEP")
    (src / "alt").mkdir()
    (src / "alt" / "boi.step").write_text("BOI")
    (src / "surface.pmsurf").write_bytes(b"\x00\x01")
    (src / "face_identities.txt").write_text("1 a")
    (src / "mesh.cfg").write_text('geometry geometry.step\nboiBody file "alt/boi.step" 1\nboiBody volume 2 1\n'
                                  'surfaceLoad surface.pmsurf\noutput openfoam fc\n')
    (src / "fc").mkdir()
    (src / "fc" / "x.txt").write_text("out")
    r = knowledge.prepare_case(cfg, sb, str(src / "mesh.cfg"), "kopya")
    dest = Path(r["dir"])
    assert sorted(r["copied"]) == ["alt/boi.step", "face_identities.txt", "geometry.step", "mesh.cfg", "surface.pmsurf"]
    assert r["missing"] == [] and "hazır" in r["hint_tr"]
    assert (dest / "alt" / "boi.step").read_text() == "BOI" and not (dest / "fc").exists()
    r = knowledge.prepare_case(cfg, sb, str(src / "mesh.cfg"), "kopya2", include_outputs=True)
    assert (Path(r["dir"]) / "fc" / "x.txt").read_text() == "out"


def test_prepare_case_absolute_and_parent_refs(env, tmp_path):
    cfg, sb = env
    wd = Path(cfg.work_dir)
    (wd / "ortak").mkdir()
    (wd / "ortak" / "g.step").write_text("G")
    src = wd / "kaynak2"
    src.mkdir()
    (src / "mesh.cfg").write_text(f"geometry ../ortak/g.step\nboiBody file {wd / 'ortak' / 'g.step'} 1\n")
    r = knowledge.prepare_case(cfg, sb, str(src / "mesh.cfg"), "kopya3")
    dest = Path(r["dir"])
    assert (dest / "g.step").read_text() == "G"                       # '..' içeren ad temel ada indirildi
    assert "geometry g.step" in (dest / "mesh.cfg").read_text()
    assert r["notes_tr"] and r["missing"] == []
    # okuma kökü dışındaki mutlak yol: eksik sayılır, kopyalanmaz
    (src / "b.cfg").write_text("geometry /etc/passwd\n")
    r = knowledge.prepare_case(cfg, sb, str(src / "b.cfg"), "kopya4")
    assert r["missing"] and r["missing"][0]["raw"] == "/etc/passwd"


def test_prepare_case_geometry_fallback_from_kaynak_geometri(env):
    cfg, sb = env
    wd = Path(cfg.work_dir)
    src = wd / "kaynak3"
    src.mkdir()
    (wd / "orijinal.step").write_text("ORIG")
    (src / "kaynak_geometri.txt").write_text("C:\\Users\\x\\ornek\\orijinal.step\n")
    (src / "mesh.cfg").write_text("geometry geometry.step\n")
    r = knowledge.prepare_case(cfg, sb, str(src / "mesh.cfg"), "kopya5")
    assert (Path(r["dir"]) / "geometry.step").read_text() == "ORIG" and r["missing"] == []
    assert any("kaynak_geometri" in n for n in r["notes_tr"])


@pytest.mark.parametrize("bad", ["", "a/b", "..", ".", "a\\b", "a b", "../x", "/abs"])
def test_prepare_case_rejects_bad_names(env, bad):
    cfg, sb = env
    with pytest.raises(PmMcpError):
        knowledge.prepare_case(cfg, sb, "sektor_polyMesher", bad)


def test_prepare_case_bad_source_and_denied_dest(env, tmp_path):
    cfg, sb = env
    with pytest.raises(PmMcpError):
        knowledge.prepare_case(cfg, sb, "olmayan_vaka_adi", "z1")
    with pytest.raises(PmMcpError):
        knowledge.prepare_case(cfg, sb, "/etc/passwd", "z2")
    # work_dir salt okunur köke taşınırsa reddedilir
    ro = dataclasses.replace(cfg, work_dir=MESHER / "ornek")
    with pytest.raises(PmMcpError):
        knowledge.prepare_case(ro, sb, "sektor_polyMesher", "yazilamaz")
    assert not (MESHER / "ornek" / "yazilamaz").exists()
