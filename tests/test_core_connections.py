"""SPEC §5 bağlantı yöntemleri #1–#12."""
import pytest
from core_support import *  # noqa: F401,F403

from workbench.core.registry import CellType
from workbench.core.states import CellState

S = CellState


def kinds(prj, kind):
    return sorted((l.src, l.dst) for l in prj.links.values() if l.kind == kind)


def test_1_add_system_and_uids(prj):
    events = []
    prj.listeners.append(lambda e, d: events.append(e))
    a = prj.add_system("fluid_flow", pos=(10, 20))
    assert a.id == "A" and a.cells == ["A1", "A2", "A3", "A4", "A5"]
    assert [prj.cells[u].type for u in a.cells][:2] == [CellType.GEOMETRY, CellType.MESH]
    assert prj.cells["A2"].engine_id == "polymesher"
    # Geometry dosyası yok -> tüm zincir UNFULFILLED
    assert all(prj.cells[u].state == S.UNFULFILLED for u in a.cells)
    b = prj.add_system("geometry")
    assert b.id == "B" and b.cells == ["B1"]
    assert "system_added" in events
    prj.set_cell_settings("A1", {"pcad": "/x/model.pcad"})
    assert prj.cells["A1"].state == S.UPDATE_REQUIRED
    assert all(prj.cells[u].state == S.UPDATE_REQUIRED for u in a.cells)


def test_2_share_from_mesh(prj):
    prj.add_system("fluid_flow")
    b = prj.add_system("fluid_flow", pos=(300, 0), share_from="A2")
    assert b.cells == ["A1", "A2", "B3", "B4", "B5"]
    assert prj.cells["A2"].shared_by == ["B"] and prj.cells["A1"].shared_by == ["B"]
    assert prj.is_owned_by("B3", "B") and not prj.is_owned_by("A2", "B")
    assert kinds(prj, "share") == [("A2", "B")]
    assert [c.uid for c in prj.inputs("B3")] == ["A2"]
    # aynı hücreye ikinci paylaşım (fan-out, #10)
    c = prj.add_system("oscar", share_from="A3")
    assert c.cells == ["A3", "C2", "C3"] and prj.cells["A3"].shared_by == ["C"]
    # paylaşılan geometri: yalnız Geometry
    d = prj.add_system("mesh", share_from="A1")
    assert d.cells == ["A1", "D2"]


def test_2_share_invalid(prj):
    prj.add_system("fluid_flow")
    with pytest.raises(ValueError):            # oscar şablonunda Mesh yok
        prj.add_system("oscar", share_from="A2")
    with pytest.raises(ValueError):            # kendi hücresi kalmaz
        prj.add_system("geometry", share_from="A1")


def test_3_transfer_from(prj):
    prj.add_system("fluid_flow")
    b = prj.add_system("oscar", pos=(300, 0), transfer_from="A2")      # Mesh -> B1 Setup
    assert b.cells == ["B1", "B2", "B3"] and prj.cells["B1"].type == CellType.SETUP
    assert kinds(prj, "transfer") == [("A2", "B1")]
    # Geometry -> fluid_flow transferi: Mesh alıcı, üstü oluşturulmaz
    c = prj.add_system("fluid_flow", transfer_from="A1")
    assert [prj.cells[u].type for u in c.cells][0] == CellType.MESH and len(c.cells) == 4
    # aynı tip alıcı yalnız başka seçenek yoksa (Results -> results)
    d = prj.add_system("results", transfer_from="A5")
    assert prj.cells[d.cells[0]].type == CellType.RESULTS
    with pytest.raises(ValueError):
        prj.add_system("geometry", transfer_from="A3")
    with pytest.raises(ValueError):
        prj.add_system("oscar", transfer_from="A2", share_from="A2")


def test_valid_drop_targets(prj):
    prj.add_system("fluid_flow")
    t = prj.valid_drop_targets("fluid_flow")
    assert t["share"] == ["A1", "A2", "A3", "A4"]           # Results paylaşımı kendi hücresi bırakmaz
    assert t["transfer"] == ["A1", "A2", "A3", "A4", "A5"]   # A5: Results karşılaştırma
    o = prj.valid_drop_targets("oscar")
    assert o["share"] == ["A3", "A4"] and o["transfer"] == ["A2", "A3", "A4", "A5"]
    assert prj.valid_drop_targets("doe") == {"share": [], "transfer": []}
    assert prj.valid_drop_targets("results")["transfer"] == ["A4", "A5"]


def test_4_connect_rules(prj):
    prj.add_system("fluid_flow")
    prj.add_system("oscar", pos=(300, 0))
    prj.add_system("mesh", pos=(0, 300))
    ok, _ = prj.can_connect("A2", "B1")
    assert ok
    assert not prj.can_connect("A1", "A2")[0]           # aynı sistem
    assert not prj.can_connect("B1", "A2")[0]           # kural (Setup->Mesh yok)
    assert not prj.can_connect("C2", "A2")[0]           # tek kaynaklı Mesh zaten bağlı (A1)
    l = prj.connect("A2", "B1")
    assert l.kind == "transfer" and (l.src, l.dst) == ("A2", "B1")
    assert not prj.can_connect("A2", "B1")[0]           # zaten bağlı
    assert prj.can_connect("C2", "B1")[0]               # Setup çoklu kaynak
    prj.connect("C2", "B1")
    assert sorted(c.uid for c in prj.inputs("B1")) == ["A2", "C2"]
    with pytest.raises(ValueError):
        prj.connect("A3", "C1")
    assert "A5" not in prj.connection_targets("A2")
    assert prj.connection_targets("A4") == ["B3"]


def test_4_cycle_forbidden_results(prj):
    prj.add_system("results")
    prj.add_system("results")
    prj.connect("A1", "B1")
    ok, why = prj.can_connect("B1", "A1")
    assert not ok and "Döngü" in why


def test_4_engine_accepts(prj, reg):
    prj.engines = reg
    reg.engines["oscar_setup"].reject = {CellType.MESH}
    prj.add_system("mesh")
    prj.add_system("oscar")
    ok, why = prj.can_connect("A2", "B1")
    assert not ok and "motor" in why
    assert "A2" not in prj.valid_drop_targets("oscar")["transfer"]


def test_4_share_connect(prj):
    prj.add_system("fluid_flow")
    prj.add_system("fluid_flow", pos=(300, 0))
    prj.set_cell_settings("A1", {"pcad": "a.pcad"})
    l = prj.connect("A2", "B2", kind="share")
    assert l.kind == "share"
    assert prj.systems["B"].cells == ["A1", "A2", "B3", "B4", "B5"]
    assert prj.cells["B3"].state == S.UPDATE_REQUIRED


def test_5_transfer_to_and_from_new(prj):
    prj.add_system("fluid_flow")
    b = prj.transfer_to_new("A2", "oscar")
    assert prj.cells[b.cells[0]].type == CellType.SETUP and kinds(prj, "transfer") == [("A2", "B1")]
    # araç kutusundaki çözücü MiHAD; eski MiHAD CFD Çözücü yalnız eski projelerde (doğrudan add/transfer çalışır)
    assert "mihad_corrected" in prj.transfer_to_new_templates("A2") and "oscar" not in prj.transfer_to_new_templates("A2")
    c = prj.transfer_from_new("B1", "mesh")          # B1 Setup çoklu kaynak -> yeni Mesh sistemi
    assert ("C2", "B1") in kinds(prj, "transfer")
    assert "mesh" in prj.transfer_from_new_templates("B1")
    with pytest.raises(ValueError):                  # A2 Mesh tek kaynaklı, A1 bağlı
        prj.transfer_from_new("A2", "external_data")
    d = prj.transfer_from_new("A1", "external_data")
    assert d.id == "D" and ("D1", "A1") in kinds(prj, "transfer")
    assert c.id == "C"


def test_6_duplicate_system(prj):
    prj.add_system("fluid_flow")
    prj.add_system("fluid_flow", share_from="A2")
    prj.set_cell_settings("B3", {"solver": "simpleFoam"})
    prj.expose_parameter("B3", "inlet_U", "U", 12.0, "m/s")
    prj.add_design_point({"P1": 15})
    c = prj.duplicate_system("B")
    assert c.cells == ["A1", "A2", "C3", "C4", "C5"]
    assert prj.cells["A2"].shared_by == ["B", "C"]
    assert prj.cells["C3"].settings == {"solver": "simpleFoam"}
    assert prj.cells["C3"].settings is not prj.cells["B3"].settings
    newp = [p for p in prj.parameters.values() if p.owner == "C3"]
    assert len(newp) == 1 and newp[0].id == "P2" and newp[0].value == 12.0
    assert prj.get_design_point("DP1").values["P2"] == 15.0
    assert all(prj.cells[u].state in (S.UPDATE_REQUIRED, S.UNFULFILLED) for u in c.cells[2:])
    assert sorted(kinds(prj, "share")) == [("A2", "B"), ("A2", "C")]


def test_7_param_link(prj):
    prj.add_system("mesh")
    prj.expose_parameter("A2", "max_size", "h", 0.01, "m")
    prj.expose_parameter("A2", "cells", "Hücre sayısı", 0, direction="output")
    assert kinds(prj, "param") == [("A2", "PARAMS")]
    l = [l for l in prj.links.values() if l.kind == "param"][0]
    prj.delete_link(l.id)
    assert not prj.parameters and not kinds(prj, "param")


def test_9_external_data(prj):
    e = prj.add_system("external_data")
    assert prj.cells["A1"].state == S.UNFULFILLED
    prj.set_cell_settings("A1", {"path": "/data/model.step"})
    assert prj.cells["A1"].state == S.UPDATE_REQUIRED
    m = prj.add_system("mesh", transfer_from="A1")
    # EXTERNAL_DATA -> {GEOMETRY, MESH, SETUP}: farklı tip ilk aday Geometry
    assert prj.cells[m.cells[0]].type == CellType.GEOMETRY
    assert prj.cells["B1"].state == S.UPDATE_REQUIRED and e.id == "A"


def test_10_fanout_and_multi_source(prj):
    prj.add_system("fluid_flow")
    prj.add_system("fluid_flow", share_from="A4")
    prj.add_system("oscar", transfer_from="A2")
    prj.add_system("oscar", transfer_from="A2")
    assert kinds(prj, "transfer") == [("A2", "C1"), ("A2", "D1")]
    r = prj.add_system("results")
    prj.connect("A4", r.cells[0])
    prj.connect("C2", r.cells[0])
    assert sorted(c.uid for c in prj.inputs(r.cells[0])) == ["A4", "C2"]
    assert {c.uid for c in prj.downstream("A2")} >= {"A3", "A4", "A5", "B5", "C1", "C2", "D1", "E1"}


def test_11_dx_link(prj):
    d = prj.add_system("doe")
    o = prj.add_system("direct_opt")
    assert kinds(prj, "dx") == [("PARAMS", "A1"), ("PARAMS", "B1")]
    assert prj.cells["A1"].state == S.UPDATE_REQUIRED
    l = [l for l in prj.links.values() if l.kind == "dx" and l.dst == "A1"][0]
    prj.delete_link(l.id)
    assert prj.cells["A1"].state == S.UNFULFILLED
    prj.connect("PARAMS", "A1", kind="dx")
    assert prj.cells["A1"].state == S.UPDATE_REQUIRED and d.id == "A" and o.id == "B"


def test_12_delete_system_ownership_and_reletter(prj):
    prj.add_system("geometry")                         # A (silinecek, harfleme için)
    prj.add_system("fluid_flow")                       # B
    prj.add_system("fluid_flow", share_from="B2")      # C paylaşır B1,B2
    prj.add_system("oscar", transfer_from="C4")        # D: Solution -> D1 Results
    prj.set_cell_settings("B1", {"pcad": "g.pcad"})
    tl = [l for l in prj.links.values() if l.kind == "transfer"][0]
    src_cid = prj.cells[tl.src].cid
    renames = []
    prj.listeners.append(lambda e, d: renames.append(d) if e == "renamed" else None)
    prj.delete_system("A")                             # yeniden harfleme: B->A, C->B, D->C
    assert list(prj.systems) == ["A", "B", "C"]
    assert renames and renames[-1]["relettered"]
    assert prj.links[tl.id].src_ref == src_cid and prj.links[tl.id].src == prj._cells[src_cid].uid
    assert prj.systems["B"].cells == ["A1", "A2", "B3", "B4", "B5"]
    # paylaşılan hücrelerin sahibi silinirse sahiplik paylaşana geçer
    prj.delete_system("A")
    b = prj.systems["A"]
    assert b.cells == ["A1", "A2", "A3", "A4", "A5"]
    assert all(prj.is_owned_by(u, "A") for u in b.cells)
    assert prj.cells["A1"].settings == {"pcad": "g.pcad"} and not prj.cells["A1"].shared_by
    assert not kinds(prj, "share")
    assert kinds(prj, "transfer") == [("A4", "B1")]


def test_12_delete_share_link(prj):
    prj.add_system("fluid_flow")
    prj.set_cell_settings("A1", {"pcad": "g.pcad"})
    prj.add_system("fluid_flow", share_from="A2")
    l = [l for l in prj.links.values() if l.kind == "share"][0]
    prj.delete_link(l.id)
    b = prj.systems["B"]
    assert b.cells == ["B1", "B2", "B3", "B4", "B5"]
    assert prj.cells["B1"].settings == {"pcad": "g.pcad"} and prj.cells["B1"].state == S.UPDATE_REQUIRED
    assert not prj.cells["A1"].shared_by and not kinds(prj, "share")


def test_12_delete_transfer_link(prj):
    prj.add_system("fluid_flow")
    prj.set_cell_settings("A1", {"pcad": "g.pcad"})
    prj.add_system("oscar", transfer_from="A2")
    assert prj.cells["B1"].state == S.UPDATE_REQUIRED
    l = [l for l in prj.links.values() if l.kind == "transfer"][0]
    prj.delete_link(l.id)
    assert prj.cells["B1"].state == S.UNFULFILLED and prj.cells["B3"].state == S.UNFULFILLED


def test_12_replace_rename_reset(prj, tmp_path):
    prj.add_system("fluid_flow")
    prj.add_system("mesh", share_from="A1")            # B paylaşır A1
    prj.set_cell_settings("A1", {"pcad": "g.pcad"})
    e = prj.replace_cell_source("A2")                  # A2 Mesh'in kaynağı -> Dış Veri
    # A1 sahipliği B'ye geçti; A artık Mesh'ten başlar
    assert prj.systems["A"].cells == ["A1", "A2", "A3", "A4"]
    assert prj.cells["A1"].type == CellType.MESH
    assert prj.systems["B"].cells == ["B1", "B2"] and prj.cells["B1"].settings == {"pcad": "g.pcad"}
    assert e.id == "C" and kinds(prj, "transfer") == [("C1", "A1")]
    assert prj.cells["A1"].state == S.UNFULFILLED           # dış veri dosyası seçilmedi
    prj.set_cell_settings("C1", {"path": "m.msh"})
    assert prj.cells["A1"].state == S.UPDATE_REQUIRED
    # Geometry kaynağını değiştir (üstünde hücre yok)
    prj.replace_cell_source("B1")
    assert ("D1", "B1") in kinds(prj, "transfer")
    prj.rename_system("A", "Akış - v2")
    assert prj.systems["A"].title == "Akış - v2"
    d = prj.cell_dir("C1")
    (d / "x.txt").write_text("1")
    prj.reset_cell("C1")
    assert prj.cells["C1"].settings == {} and prj.cells["C1"].state == S.UNFULFILLED
    assert not (d / "x.txt").exists()
    assert prj.cells["A1"].state == S.UNFULFILLED


def test_cell_dir_shared_uses_owner(prj):
    prj.add_system("fluid_flow")
    prj.add_system("fluid_flow", share_from="A2")
    d = prj.cell_dir("A2")
    assert d == prj.dir / "dp0" / "FFF" / "mesh"
    assert prj.cell_dir("B3") == prj.dir / "dp0" / "FFF-1" / "setup"
    assert prj.cell_dir("A2", "DP3") == prj.dir / "dp3" / "FFF" / "mesh"
