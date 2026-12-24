"""Bölge önerisi (pmgui.bolge_oneri): CAD adı, giriş / çıkış yüzü, temas ve şekilden akışkan / katı."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pmgui import bolge_oneri as bo, cht  # noqa: E402


def box(lo, hi):
    """Points and triangles (normals not oriented) of the six faces of a box, one face after the other."""
    pts, tris = [], []
    for a in range(3):
        b, c = (a + 1) % 3, (a + 2) % 3
        for x in (lo[a], hi[a]):
            k = len(pts)
            for y, z in ((lo[b], lo[c]), (hi[b], lo[c]), (hi[b], hi[c]), (lo[b], hi[c])):
                p = [0.0] * 3
                p[a], p[b], p[c] = x, y, z
                pts.append(p)
            tris += [[k, k + 1, k + 2], [k, k + 2, k + 3]]
    return pts, tris


def scene(*boxes, names=None):
    """Boxes as solids 1.. with faces 6 per solid -> (volumes, names, facevol, contact)."""
    P, T, F, faces, facevol, vol = [], [], [], {}, {}, []
    for i, (lo, hi) in enumerate(boxes, 1):
        p, t = box(lo, hi)
        T += [[k + len(P) for k in x] for x in t]
        P += p
        for k in range(6):
            f = 6 * (i - 1) + k + 1
            F += [f, f]
            faces[f] = {"type": "Plane"}
            facevol[f] = [i]
        vol.append((i, (hi[0] - lo[0]) * (hi[1] - lo[1]) * (hi[2] - lo[2])))
    return vol, names or {}, facevol, bo.contacts(P, T, F, faces, facevol, [v for v, _ in vol])


GAS, PLATE = ((0, 0, 0), (20, 10, 6)), ((5, 0, 6), (15, 10, 7))


@pytest.mark.parametrize("name, kind", [
    ("Gaz", "fluid"), ("akış_hacmi", "fluid"), ("FluidDomain", "fluid"), ("swirler flow", "fluid"), ("GAS1", "fluid"),
    ("metal", "solid"), ("Hava Swirleri", "solid"), ("hava kanalı duvarı", "solid"), ("linerWall2", "solid"),
    ("SOLID", "weak"), ("Katı1", "weak"), ("airfoil", ""), ("Part7", ""), ("govde", "")])
def test_name_words(name, kind):
    assert bo.name_type(name)[0] == kind


def test_contact_shares_of_partly_overlapping_faces():
    c = scene(GAS, PLATE)[3]
    assert c[1]["touch"][2] == pytest.approx(100 / 760, abs=0.02) and c[2]["touch"][1] == pytest.approx(100 / 240, abs=0.02)
    assert bo.touching(c) == {1: {2}, 2: {1}} and bo.hint([(1, 1), (2, 1)], c)
    apart = scene(GAS, ((5, 0, 8), (15, 10, 9)))[3]
    assert bo.touching(apart) == {1: set(), 2: set()} and bo.hint([(1, 1), (2, 1)], apart) == ""


def test_names_are_sure_and_name_the_regions():
    vol, _n, fv, c = scene(GAS, PLATE)
    a, b = bo.suggest(vol, {1: "Shapes/Montaj/Gaz Hacmi", 2: "Shapes/Montaj/Solid1"}, fv, contact=c)
    assert (a["name"], a["type"], a["sure"]) == ("Gaz_Hacmi", "fluid", True) and "'gaz'" in a["why"]
    assert (b["type"], b["sure"]) == ("solid", True)


def test_default_body_names_and_translator_names_are_no_evidence():
    vol, _n, fv, c = scene(PLATE, GAS)
    got = bo.suggest(vol, {1: "Solid", 2: "Solid"}, fv, contact=c)
    assert [(x["type"], x["sure"]) for x in got] == [("solid", False), ("fluid", False)]
    got = bo.suggest(vol, {1: "Shapes/Open CASCADE STEP translator 8.0 2.1"}, fv, contact=c)
    assert [x["name"] for x in got] == ["kati_1", "akiskan_2"]


def test_inlet_face_beats_size_and_reports_a_contradicting_name():
    vol, _n, fv, c = scene(PLATE, GAS)
    zones = [{"type": "inlet", "faces": [1]}]  # face 1 belongs to the plate
    assert [(x["type"], x["sure"]) for x in bo.suggest(vol, {}, fv, zones, contact=c)] == [("fluid", True), ("solid", True)]
    x = bo.suggest(vol, {1: "metal"}, fv, zones, contact=c)[0]
    assert x["type"] == "fluid" and not x["sure"] and "metal" in x["why"]
    assert bo.suggest(vol, {}, fv, labels={1: "Inlet_1"}, contact=c)[0]["type"] == "fluid"


def test_gas_on_both_sides_and_touching_fluids():
    top = ((0, 0, 7), (20, 10, 12))
    vol, _n, fv, c = scene(GAS, ((0, 0, 6), (20, 10, 7)), top)
    assert [x["type"] for x in bo.suggest(vol, {}, fv, contact=c)] == ["fluid", "solid", "fluid"]
    vol, _n, fv, c = scene(GAS, ((20, 0, 0), (30, 10, 6)), PLATE)
    regions, notes = cht.suggest(vol, {1: "hava", 2: "yakit", 3: "metal"}, fv, [], None, c)
    assert [(r["name"], r["volumes"]) for r in regions] == [("hava", [1, 2]), ("metal", [3])] and len(notes) == 3


def test_repeated_names_stay_separate_regions():
    vol, _n, fv, c = scene(GAS, PLATE, ((0, 0, -1), (20, 10, 0)))
    assert [x["name"] for x in bo.suggest(vol, {1: "gaz", 2: "metal", 3: "metal"}, fv, contact=c)] == ["gaz", "metal", "metal_2"]


def test_shared_faces_are_enough_without_triangles():
    faces = {f: {"type": "Plane", "area": 10.0 + f, "com": [f, 0, 0]} for f in range(1, 5)}
    c = bo.contacts_from_faces(faces, {1: [1], 2: [1, 2], 3: [2], 4: [2]})
    assert bo.touching(c) == {1: {2}, 2: {1}}


def test_proposal_blocks_until_accepted():
    vol, _n, fv, c = scene(GAS, PLATE)
    reg = {"on": True, "tol": 0.0, "list": cht.suggest(vol, {}, fv, [], None, c)[0], "pending": True}
    assert cht.normalize(reg, {1, 2})["pending"] and "Onayla" in cht.check(reg, [1, 2])
    assert cht.check(reg, [1, 2], proposal_ok=True) == ""
    reg.pop("pending")
    assert cht.check(reg, [1, 2]) == "" and "pending" not in cht.normalize(reg, {1, 2})
