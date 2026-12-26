"""BOI adlandırma kuralı, Workbench'in GUI'siz ağ zinciri (v33.9): adı BOI... olan katı akış hacmi değil etki gövdesidir.

Arka uç `--tessellate` katı adlarını `VOLUME <id> <V> name <ad>` olarak yazar; `mesh_polymesher.update` bu katılar
için `boiBody volume <id> <boyut>` satırı ekler (boyut 0.5 x maxSize, en az minSize) ve yüzlerini yamalardan çıkarır.
Gerçek polyMesher varsa (PM_TEST_POLYMESHER ya da POLYMESHER ortam değişkeni) küçük adlı STEP üzerinde uçtan uca da denenir."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, os.path.dirname(__file__))
from test_engines_common import ROOT, CellType, make_cell, make_ctx, settings, write_exe  # noqa: E402
from test_engines_mesher import POLY, geometry_cell  # noqa: E402

from workbench.engines import mesher_cfg as mc  # noqa: E402
from workbench.engines.mesh_polymesher import PolyMesherEngine  # noqa: E402

MESHER = ROOT / "bilesenler" / "polymesher"   # gömülü kopya (pmgui/boi_auto.py ortak yardımcı)
pytestmark = pytest.mark.skipif(not (MESHER / "pmgui" / "boi_auto.py").is_file(), reason="mesher başvuru kopyası yok")

STEP = MESHER / "tests" / "data" / "boi_adli" / "akis_boi.step"

# akış katısı 1 'CC' (yüz 1, 2, 3, 6), BOI katısı 2 'BOI_FlameTube' (yüz 4, 5), paylaşılan yüz 7 (1 ve 2)
FACES = ["BBOX 0 0 0 50 50 100", "VOLUME 1 196350.0 name CC", "VOLUME 2 5000 name BOI_FlameTube",
         "FACE 1 plane 1963 0 0 0 Inlet", "FACE 2 plane 1963 0 0 100 Outlet", "FACE 3 cylinder 15700 0 0 50 Wall",
         "FACE 4 plane 10 0 0 0", "FACE 5 plane 10 0 0 0", "FACE 6 plane 10 0 0 0", "FACE 7 plane 10 0 0 0",
         "FACEVOL 1 1", "FACEVOL 2 1", "FACEVOL 3 1", "FACEVOL 4 2", "FACEVOL 5 2", "FACEVOL 6 1", "FACEVOL 7 1 2"]


def test_parse_face_lines_volume_names_and_facevol():
    info = mc.parse_face_lines(FACES + ["VOLUME 3 7 name BOI Swirler 2"])
    assert info["volumes"] == [(1, 196350.0), (2, 5000.0), (3, 7.0)]
    assert info["volume_names"] == {1: "CC", 2: "BOI_FlameTube", 3: "BOI Swirler 2"}
    assert info["facevol"][7] == [1, 2] and info["facevol"][4] == [2]
    # eski arka uç: ad yok, satırlar aynı okunur
    old = mc.parse_face_lines(["VOLUME 1 6000", "FACE 1 plane 200 5 10 0 Inlet"])
    assert old["volumes"] == [(1, 6000.0)] and old["volume_names"] == {} and old["facevol"] == {}


def test_apply_auto_boi_helper():
    info = mc.parse_face_lines(FACES)
    lines = ["scale 0.001", "maxSize 4", "minSize 0.5"]
    patches = [("Inlet", "inlet", []), ("per1", "patch", [6, 4]), ("boionly", "wall", [5])]
    out, p, un, logs = mc.apply_auto_boi(info, lines, patches, [5, 7], MESHER)
    assert out[-1] == "boiBody volume 2 2"                       # 0.5 x maxSize
    assert p == [("Inlet", "inlet", []), ("per1", "patch", [6])]  # etiket yaması korunur, BOI yüzleri çıkar
    assert un == [7]                                              # paylaşılan yüz akışın sınırı kalır
    assert any("BOI_FlameTube" in l and "otomatik" in l for l in logs)
    assert any("per1: 4" in l and "boionly: 5" in l for l in logs)
    # şablonda zaten boiBody volume 2 var: yeni satır yok, yüzler yine çıkar
    out2, p2, _u, _l = mc.apply_auto_boi(info, lines + ["boiBody volume 2 0.3"], patches, [], MESHER)
    assert [l for l in out2 if l.startswith("boiBody")] == ["boiBody volume 2 0.3"]
    assert ("per1", "patch", [6]) in p2
    # en küçük boyut tabanı; maxSize 0 = sınır kutusundan (en uzun kenar / 40)
    out3, *_ = mc.apply_auto_boi(info, ["maxSize 0.6", "minSize 0.5"], [], [], MESHER)
    assert out3[-1] == "boiBody volume 2 0.5"
    out4, *_ = mc.apply_auto_boi(info, ["maxSize 0"], [], [], MESHER)
    assert out4[-1] == "boiBody volume 2 1.25"
    # tüm katılar BOI adlı: hiçbiri işaretlenmez (son akış katısı)
    allboi = mc.parse_face_lines(["VOLUME 1 10 name BOI_a", "VOLUME 2 5 name boi-b"])
    out5, _p, _u, logs5 = mc.apply_auto_boi(allboi, ["maxSize 1"], [], [], MESHER)
    assert out5 == ["maxSize 1"] and logs5 and logs5[0].startswith("UYARI")
    # BOI adı yok / pmgui yok: hiçbir şey değişmez
    plain = mc.parse_face_lines(["VOLUME 1 10 name CC", "VOLUME 2 5 name BOIler"])
    assert mc.apply_auto_boi(plain, ["maxSize 1"], patches, [5], MESHER) == (["maxSize 1"], patches, [5], [])
    assert mc.apply_auto_boi(info, ["maxSize 1"], patches, [5], None) == (["maxSize 1"], patches, [5], [])


@pytest.fixture
def mesher(tmp_path):
    d = tmp_path / "Claude_Mesher_BL"
    d.mkdir()
    os.symlink(MESHER / "pmgui", d / "pmgui")
    body = POLY.replace('FACES = ["BBOX 0 0 0 50 50 100", "VOLUME 1 196350.0", "FACE 1 plane 1963 0 0 0 Inlet", '
                        '"FACE 2 plane 1963 0 0 100 Outlet",\n         "FACE 3 cylinder 15700 0 0 50 Wall", '
                        '"FACE 4 plane 10 0 0 0", "FACE 5 plane 10 0 0 0 Outlet.1"]', "FACES = " + json.dumps(FACES))
    assert "BOI_FlameTube" in body
    write_exe(d / "polyMesher", body)
    return d


def test_update_meshes_only_the_flow_volume(mesher, tmp_path, monkeypatch):
    monkeypatch.delenv("POLYMESHER", raising=False)       # sahte exe kullanılsın
    zones = [{"name": "per1", "type": "wall", "faces": [6, 4]}, {"name": "boionly", "type": "wall", "faces": [5]}]
    cell = make_cell("A3", CellType.MESH, settings={"cfg_text": "scale 0.001\nmaxSize 4\nminSize 0.2\n", "zones": zones})
    ctx = make_ctx(cell, tmp_path / "A3", inputs=[geometry_cell(tmp_path)], params={"maxSize": 2.5},
                   tool_settings=settings(mesher_dir=str(mesher)))
    r = PolyMesherEngine().update(ctx)
    assert r.ok, r.message
    cfg = (mesher / "last.cfg").read_text().splitlines()
    assert "boiBody volume 2 1.25" in cfg                         # 0.5 x maxSize (parametre uygulanmış)
    assert "patch per1 type wall faces 6" in cfg
    assert not any(l.startswith("patch boionly") for l in cfg)
    for l in cfg:
        if l.startswith("patch ") and " faces " in l:
            assert not {"4", "5"} & set(l.split(" faces ")[1].split())
    user = (tmp_path / "A3" / "mesh.cfg").read_text().splitlines()
    assert "boiBody volume 2 1.25" in user
    assert any("BOI_FlameTube" in l and "etki gövdesi" in l for l in ctx.lines)
    # izleme penceresinin durumu BOI girdisini gösterir
    watch = json.loads((tmp_path / "A3" / "mesher_project_izleme.json").read_text())
    assert any(l.get("kind") == "boi" and l.get("source") == "volume" and int(l["body"]) == 2 for l in watch["local"])


def _real_backend():
    p = os.environ.get("PM_TEST_POLYMESHER") or os.environ.get("POLYMESHER", "")
    return p if p and os.path.isfile(p) and os.access(p, os.X_OK) else None


@pytest.mark.skipif(_real_backend() is None, reason="gerçek polyMesher yok (PM_TEST_POLYMESHER=<exe>)")
def test_real_backend_prints_solid_names_and_warns(tmp_path):
    exe = _real_backend()
    out = subprocess.run([exe, "--tessellate", str(STEP), str(tmp_path / "cad.vtk")], capture_output=True, text=True,
                         timeout=120).stdout.splitlines()
    info = mc.parse_face_lines(out)
    assert info["volume_names"] == {1: "Akis", 2: "BOI_Kutu"}
    lst = subprocess.run([exe, "--list", str(STEP)], capture_output=True, text=True, timeout=120).stdout
    assert "name BOI_Kutu" in lst and "name Akis" in lst
    cfg = tmp_path / "a.cfg"
    cfg.write_text(f"geometry {STEP}\nscale 0.001\nminSize 0.4\nmaxSize 1\ntetThreads 1\nsurfaceOnly {tmp_path / 's.vtk'}\n")
    log = subprocess.run([exe, str(cfg)], capture_output=True, text=True, timeout=300, cwd=tmp_path).stdout
    assert "WARNING: volume 2 'BOI_Kutu' is named as a body of influence" in log
    cfg.write_text(cfg.read_text() + "boiBody volume 2 0.5\n")
    log = subprocess.run([exe, str(cfg)], capture_output=True, text=True, timeout=300, cwd=tmp_path).stdout
    assert "named as a body of influence" not in log and "BOI volume(s) removed" in log


def test_fallback_names_from_step_text(tmp_path):
    """v33.9 öncesi exe katı adı yazmaz: adlar STEP metninden, katı sayısı eşitse dosya sırasıyla."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("boi_auto_t", str(Path(MESHER) / "pmgui" / "boi_auto.py"))
    ba = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ba)
    step = tmp_path / "g.step"
    step.write_text("#1=MANIFOLD_SOLID_BREP('CC',#5);\n#2=MANIFOLD_SOLID_BREP('BOI_FlameTube',#6);\n"
                    "#3 = MANIFOLD_SOLID_BREP ( 'BOI_Swirler' , #7 ) ;\n")
    assert ba.fallback_volume_names(step, [1, 2, 3]) == {1: "CC", 2: "BOI_FlameTube", 3: "BOI_Swirler"}
    assert ba.fallback_volume_names(step, [1, 2]) == {}      # sayı tutmuyor: ad yok
    # --list (küçük harf) satırları da hacim verir; ad yoksa STEP yedeği devreye girer
    info = mc.parse_face_lines(["volume 1  V=228158", "volume 2  V=106086", "volume 3  V=6597.34",
                                "FACEVOL 5 1", "FACEVOL 230 2", "FACEVOL 231 3"])
    assert [v for v, _ in info["volumes"]] == [1, 2, 3]
    out, p, _u, logs = mc.apply_auto_boi(info, ["maxSize 1", "minSize 0.1"],
                                         [("periodic_1", "patch", [5, 230])], [], MESHER, step)
    assert "boiBody volume 2 0.5" in out and "boiBody volume 3 0.5" in out
    assert p == [("periodic_1", "patch", [5])]
    assert any("STEP dosyasından" in m for m in logs)


def test_layers_first_height_rel_kept():
    """polyMesher arayüzünün varsayılan kalınlık kipi (firstHeightRel) düzenleme ve arayüz durumunda korunur."""
    from workbench.engines import mesher_cfg
    lines = ["layers n 3 growth 1.2 firstHeightRel 0.05 patches a b"]
    assert mesher_cfg.set_param(lines, "layers_n", 8) == ["layers n 8 growth 1.2 firstHeightRel 0.05 patches a b"]
    lay = mesher_cfg.state_from_cfg(lines)["layers"]
    assert (lay["mode"], lay["firstHeightRel"]) == ("firstHeightRel", 0.05)
