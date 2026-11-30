"""Geometri hücresi: sağ tık > "STEP İçe Aktar (persistCAD)…".

* belge oluşturma: STEP hücre dizinine kopyalanır, geometri.pcad tek bir ImportStep özelliğiyle (göreli yol + mutlak yedek)
  yazılır; eski belge .bak olur; geçersiz / eksik dosya anlaşılır hata
* tasarım noktası kopyası (dp1...) göreli STEP'i belgeyle birlikte taşır
* menü öğesi: Geometri hücresinde etkin; Swirler Tasarımı bağlıyken devre dışı (ve denetleyici reddeder)
* çift tık persistCAD'i yeni belgeyle açar; güncelleme STEP + isimli yüzleri (adlandırılmış seçimler) aşağı akışa verir
* gerçek Linux persistCAD ikilileriyle (persistcad_runner + pc_mkapp; yoksa atlanır) uçtan uca: STEP'teki
  ADVANCED_FACE('inlet', …) adları güncelleme çıktısında adlandırılmış seçim, üretilen geometry.step'te yüz adı
* "Bileşenleri Derle ve Güncelle": dış eşitleme kapalıyken gömülü persistCAD kaynağı derlenir (sahte MSYS2 bash),
  kaynak özeti değişmedikçe yeniden derlenmez; scripts/windows/derle_ve_kur.sh mantığı (sahte cmake / ninja)
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace as NS

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(__file__))

import pytest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from test_engines_common import CellType, make_cell, make_ctx, settings, write_exe  # noqa: E402
from workbench.app import create_app  # noqa: E402
from workbench.core import components_sync as cs  # noqa: E402
from workbench.core.settings import WorkbenchSettings  # noqa: E402
from workbench.engines import base, default_registry  # noqa: E402
from workbench.engines import geometry_persistcad as gp  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
CYL = ROOT / "bilesenler" / "polymesher" / "ornek" / "boi_silindir.step"   # 3 adsız yüzlü geçerli katı (depoda)
PC_BUILD = Path(os.environ.get("MTAGWB_PC_LINUX_BUILD", "/home/claude/pc_repo_build"))
HAVE_PC = os.name != "nt" and (PC_BUILD / "bin" / "persistcad_runner").is_file() and (PC_BUILD / "bin" / "pc_mkapp").is_file()


def named_step(dst: Path, names=("wall", "inlet", "outlet")) -> Path:
    """Depodaki silindir STEP'inin yüzlerine sırayla ad ver: ADVANCED_FACE('' -> ADVANCED_FACE('<ad>'."""
    text = CYL.read_text(encoding="ascii")
    it = iter(names)
    text = re.sub(r"ADVANCED_FACE\(''", lambda m: f"ADVANCED_FACE('{next(it)}'", text)
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_text(text, encoding="ascii")
    return dst


# --------------------------------------------------------------------------------------------- belge oluşturma
@pytest.mark.skipif(not CYL.is_file(), reason="örnek STEP yok")
def test_import_step_document_writes_importstep_pcad(tmp_path):
    src = named_step(tmp_path / "Masaüstü" / "swirler cfd.step")
    before = src.read_bytes()
    cell = tmp_path / "proje" / "dp0" / "FFF" / "geo"
    pcad = gp.import_step_document(cell, src)
    assert pcad == cell / gp.DOC_NAME
    data = json.loads(pcad.read_text(encoding="utf-8"))
    assert data["schema"] == "persistcad/1" and data["parameters"] == []
    (f,) = data["features"]
    assert f["type"] == "ImportStep" and f["id"] == "ImportStep1"
    assert f["props"]["path"] == "swirler cfd.step" and f["props"]["relative"] == "1"     # belgeye göre göreli
    assert Path(f["props"]["absPath"]) == (cell / "swirler cfd.step").resolve()
    assert (cell / "swirler cfd.step").read_bytes() == before                           # kopya
    assert src.read_bytes() == before                                                   # özgün dokunulmadı
    assert gp.has_import_step(pcad) and gp.import_step_files(pcad) == [Path("swirler cfd.step")]
    # ikinci içe aktarma: eski belge yedeklenir; hücrenin kendi çıktısıyla aynı adlı STEP yeniden adlandırılır
    out_named = named_step(tmp_path / "geometry.step")
    gp.import_step_document(cell, out_named)
    assert list(cell.glob("geometri_*.pcad.bak"))
    f2 = json.loads(pcad.read_text(encoding="utf-8"))["features"][0]
    assert f2["props"]["path"] == "geometry_kaynak.step" and (cell / "geometry_kaynak.step").is_file()
    assert not (cell / "geometry.step").exists()


def test_import_step_document_errors(tmp_path):
    with pytest.raises(base.EngineError, match="bulunamadı"):
        gp.import_step_document(tmp_path / "c", tmp_path / "yok.step")
    bad = tmp_path / "x.step"
    bad.write_text("merhaba")
    with pytest.raises(base.EngineError, match="ISO-10303-21"):
        gp.import_step_document(tmp_path / "c", bad)
    txt = tmp_path / "x.txt"
    txt.write_text("ISO-10303-21;")
    with pytest.raises(base.EngineError, match="STEP dosyası değil"):
        gp.import_step_document(tmp_path / "c", txt)
    assert not (tmp_path / "c" / gp.DOC_NAME).exists()


@pytest.mark.skipif(not CYL.is_file(), reason="örnek STEP yok")
def test_design_point_copy_carries_relative_step(tmp_path):
    dp0 = tmp_path / "dp0" / "geo"
    pcad = gp.import_step_document(dp0, named_step(tmp_path / "s.step"))
    eng = gp.PersistCadEngine()
    cell = make_cell(settings=gp.owned_settings(pcad))
    ctx = make_ctx(cell, tmp_path / "dp1" / "geo", tool_settings=settings(persistcad_dir=str(tmp_path / "yok")))
    work = eng._prepare_work_copy(ctx)
    assert work.parent == tmp_path / "dp1" / "geo" and work != pcad   # DP: belgenin çalışma kopyası
    assert (work.parent / "s.step").read_bytes() == (dp0 / "s.step").read_bytes()


def test_engine_refuses_with_swirler_upstream(tmp_path):
    eng = gp.PersistCadEngine()
    sw = make_cell("A1", type=CellType.SWIRLER_DESIGN)
    ctx = make_ctx(make_cell("B1"), tmp_path / "geo", inputs=[sw])
    with pytest.raises(base.EngineError, match="Swirler"):
        eng.import_step(ctx, tmp_path / "x.step")


# --------------------------------------------------------------------------------------------- arayüz
MKAPP = '''
import json, sys
a = sys.argv[1:]
doc = json.load(open(a[0]))
json.dump({"schema": "persistcad-app/1", "appName": "geometry", "document": doc}, open(a[2] + ".pcapp", "w"))
'''
RUNNER = '''
import json, sys
a = sys.argv[1:]
if "--validate-only" in a:
    print(json.dumps({"volumeMm3": 10.0, "bbox": {}, "bodies": [{"name": "G", "volumeMm3": 10.0, "massG": 1.0}]}))
    sys.exit(0)
app = json.load(open(a[0]))
feats = app["document"]["features"]
assert feats and feats[0]["type"] == "ImportStep", feats
step = a[a.index("--export-step") + 1]
open(step, "w").write("ISO-10303-21;\\nEND-ISO-10303-21;\\n")
print(json.dumps({"ok": True, "selections": [{"name": n, "status": "ok", "faces": ["ImportStep1.%s.0" % n]}
                                             for n in ("wall", "inlet", "outlet")]}))
'''


@pytest.fixture(scope="module")
def app():
    return create_app([])


class FakeProc:
    def __init__(self):
        self.rc = None

    def poll(self):
        return self.rc


@pytest.fixture
def pcroot(tmp_path):
    root = tmp_path / "bilesenler" / "persistcad"
    write_exe(root / "bin" / "persistcad", "")
    write_exe(root / "bin" / "pc_mkapp", MKAPP)
    write_exe(root / "bin" / "persistcad_runner", RUNNER)
    return root


@pytest.fixture
def win(app, tmp_path, monkeypatch, pcroot):
    from workbench.ui.mainwindow import MainWindow
    monkeypatch.setenv("MTAGWB_SETTINGS", str(tmp_path / "settings.json"))
    monkeypatch.setenv("PC_MSYS", str(tmp_path / "msys64"))
    monkeypatch.delenv("MTAGWB_FAKE_ENGINES", raising=False)
    st = WorkbenchSettings(persistcad_dir=str(pcroot), mesher_dir=str(tmp_path / "pm"), solver_dir=str(tmp_path / "oscar"))
    w = MainWindow(engines=default_registry(fake=False), settings=st)
    w.confirm = False
    launched = []

    def fake_launch(cmd, env=None, cwd=None):
        proc = FakeProc()
        launched.append(NS(cmd=[str(c) for c in cmd], env=env, cwd=cwd, proc=proc))
        return proc
    monkeypatch.setattr(gp, "launch_gui", fake_launch)
    w.launched = launched
    w.show()
    QApplication.processEvents()
    yield w
    w.controller.stop()
    w.controller.wait(10000)
    w.close()
    w.deleteLater()
    QApplication.processEvents()


def _action(menu, name):
    for a in menu.actions():
        if a.objectName() == name:
            return a
    raise LookupError(name)


@pytest.mark.skipif(not CYL.is_file(), reason="örnek STEP yok")
def test_menu_import_step_then_edit_and_update(win, tmp_path):
    c = win.controller
    p = c.project
    s = c.add_system("fluid_flow", (40, 40))
    geo = s.cells[0]
    src = named_step(tmp_path / "girdi" / "swirler_cfd.step")
    win.choose_file = lambda *a, **k: str(src)
    menu = win.scene.cell_menu(geo)
    act = _action(menu, "act_import_step")
    assert act.isEnabled() and act.text() == "STEP İçe Aktar (persistCAD)…"
    assert _action(menu, "act_import_geometry").isEnabled()          # mevcut .pcad içe aktarma duruyor
    act.trigger()
    QApplication.processEvents()
    st = p.cells[geo].settings
    pcad = Path(st["pcad"])
    assert st["pcad_owned"] is True and pcad.parent == p.cell_dir(geo) and pcad.name == gp.DOC_NAME
    assert (pcad.parent / "swirler_cfd.step").is_file()
    feat = json.loads(pcad.read_text(encoding="utf-8"))["features"][0]
    assert feat["type"] == "ImportStep" and feat["props"]["path"] == "swirler_cfd.step"
    # çift tık: persistCAD bu belgeyle açılır
    win.activate_cell(geo)
    assert win.launched[-1].cmd[1] == str(pcad)
    # güncelleme: STEP + isimli yüzler aşağı akışa
    assert c.update_cell(geo)
    assert c.wait(60000)
    QApplication.processEvents()
    out = p.cells[geo].outputs
    assert Path(out["step"]).is_file()
    assert [x["name"] for x in out["named_selections"]] == ["wall", "inlet", "outlet"]
    assert all(x["kind"] == "face" for x in out["named_selections"])


@pytest.mark.skipif(not CYL.is_file(), reason="örnek STEP yok")
def test_menu_disabled_when_swirler_connected(win, tmp_path):
    c = win.controller
    sw = c.add_system("swirler_designer", (40, 60))
    QApplication.processEvents()
    win.scene.rebuild()
    p = c.project
    ff = p.transfer_to_new(sw.cells[0], "fluid_flow")
    QApplication.processEvents()
    win.scene.rebuild()
    geo = ff.cells[0]
    menu = win.scene.cell_menu(geo)
    act = _action(menu, "act_import_step")
    assert not act.isEnabled()
    assert not c.can_import_step(geo)
    win.choose_file = lambda *a, **k: pytest.fail("dosya seçtirilmemeli")
    assert win.import_step_geometry(geo) is None
    assert c.import_step_geometry(geo, named_step(tmp_path / "s.step")) is None
    assert not (p.cells[geo].settings or {}).get("pcad")
    # bağlantı silinince etkin
    lk = next(l for l in p.links.values() if l.kind == "transfer")
    c.delete_link(lk.id)
    QApplication.processEvents()
    assert _action(win.scene.cell_menu(geo), "act_import_step").isEnabled()


# --------------------------------------------------------------------------------------------- gerçek persistCAD (Linux)
@pytest.mark.persistcad_linux
@pytest.mark.skipif(not HAVE_PC or not CYL.is_file(), reason="Linux persistCAD derlemesi yok (MTAGWB_PC_LINUX_BUILD)")
def test_update_with_real_persistcad(tmp_path):
    cell_dir = tmp_path / "dp0" / "geo"
    pcad = gp.import_step_document(cell_dir, named_step(tmp_path / "girdi" / "swirler_cfd.step"))
    eng = gp.PersistCadEngine()
    cell = make_cell(engine_id="persistcad", settings=gp.owned_settings(pcad))
    ctx = make_ctx(cell, cell_dir, tool_settings=settings(persistcad_dir=str(PC_BUILD)))
    assert eng.validate(ctx) == []
    res = eng.update(ctx)
    assert res.ok, (res.message, ctx.lines[-20:])
    out = res.outputs
    assert sorted(x["name"] for x in out["named_selections"]) == ["inlet", "outlet", "wall"]
    assert all(x["kind"] == "face" and x["status"] == "ok" for x in out["named_selections"])
    assert out["metrics"]["n_named_selections"] == 3.0
    assert out["metrics"]["volume_mm3"] > 0
    text = Path(out["step"]).read_text(encoding="ascii", errors="replace")
    faces = re.findall(r"ADVANCED_FACE\s*\(\s*'([^']*)'", text)
    assert sorted(n for n in faces if n) == ["inlet", "outlet", "wall"]
    # STEP'teki ad sırası polyMesher yaması ile aynı yüz: ikinci güncelleme aynı sonucu verir (gidiş-dönüş kararlı)
    res2 = eng.update(ctx)
    assert res2.ok and [x["name"] for x in res2.outputs["named_selections"]] == [x["name"] for x in out["named_selections"]]
    # STEP dosyası silinirse anlaşılır hata (pc_mkapp gömemez, runner bulamaz)
    (cell_dir / "swirler_cfd.step").unlink()
    pcad_data = json.loads(pcad.read_text(encoding="utf-8"))
    pcad_data["features"][0]["props"].pop("absPath")
    pcad.write_text(json.dumps(pcad_data), encoding="utf-8")
    res3 = eng.update(ctx)
    assert not res3.ok
    assert "STEP" in res3.message or any("STEP dosyası bulunamadı" in ln for ln in ctx.lines)


# --------------------------------------------------------------------------------------------- gömülü kaynaktan derleme
EXE = ".exe" if os.name == "nt" else ""


@pytest.fixture
def bundled_tree(tmp_path, monkeypatch):
    """Gömülü persistCAD ağacı (kaynak + eski bin) ve ninja yerine exe'leri 'yeni' yapan sahte MSYS2 bash."""
    root = tmp_path / "wb"
    pc = root / "bilesenler" / "persistcad"
    (pc / "src" / "model").mkdir(parents=True)
    (pc / "src" / "model" / "ImportStep.cpp").write_text("// v1")
    (pc / "CMakeLists.txt").write_text("project(x)")
    (pc / "scripts" / "windows").mkdir(parents=True)
    (pc / "scripts" / "windows" / "derle_ve_kur.sh").write_text("#!/bin/sh\n")
    (pc / "bin").mkdir()
    for t in cs.PC_TARGETS:
        (pc / "bin" / (t + EXE)).write_text("eski")
    monkeypatch.setenv("MTAGWB_APP_ROOT", str(root))
    monkeypatch.delenv("MTAGWB_SYNC_EXTERNAL", raising=False)
    msys = tmp_path / "msys64" / "usr" / "bin"
    msys.mkdir(parents=True)
    bash = msys / ("bash.exe" if os.name == "nt" else "bash")
    calls = tmp_path / "bash_calls.txt"
    bash.write_text("#!/bin/sh\n"
                    f"echo \"$PWD|$MSYSTEM|$*\" >> '{calls}'\n"
                    "mkdir -p build-clang64/bin\n"
                    "for t in " + " ".join(cs.PC_TARGETS) + f"; do echo yeni > build-clang64/bin/$t{EXE}; done\n"
                    "echo derlendi\n")
    bash.chmod(0o755)
    st = NS(extra={"msys_dir": str(tmp_path / "msys64")})
    return NS(root=root, pc=pc, settings=st, calls=calls)


@pytest.mark.skipif(os.name == "nt", reason="sahte bash betiği POSIX")
def test_menu_builds_bundled_persistcad_when_external_sync_off(bundled_tree):
    t = bundled_tree
    assert cs.dev_dirs(t.settings)["persistcad"] is None             # dış eşitleme kapalı
    assert cs.bundled_persistcad_needs_build(t.pc)                    # damga yok: eski exe'ler
    # açılıştaki kendiliğinden eşitleme gömülü kaynağı derlemez
    rep0 = cs.sync_components(t.settings, lambda lv, m: None)
    assert not rep0.built and not t.calls.exists()
    logs = []
    rep = cs.sync_components(t.settings, lambda lv, m: logs.append(m), bundled_build=True)
    assert rep.ok and rep.built, logs
    cwd, msystem, args = t.calls.read_text().strip().split("|")
    assert Path(cwd) == t.pc and msystem == "CLANG64" and args == "-lc ./scripts/windows/derle_ve_kur.sh"
    assert (t.pc / "bin" / ("persistcad_runner" + EXE)).read_text().strip() == "yeni"
    stamp = json.loads((t.pc / "bin" / cs.BUILD_STAMP).read_text())
    assert stamp["source"] == cs.source_digest(t.pc)
    assert not cs.bundled_persistcad_needs_build(t.pc)
    # kaynak değişmeden ikinci kez: derleme yok
    rep2 = cs.sync_components(t.settings, lambda lv, m: logs.append(m), bundled_build=True)
    assert not rep2.built and len(t.calls.read_text().strip().splitlines()) == 1
    # kaynak değişti -> yeniden derlenir
    (t.pc / "src" / "model" / "ImportStep.cpp").write_text("// v2")
    assert cs.bundled_persistcad_needs_build(t.pc)
    assert cs.sync_components(t.settings, lambda lv, m: None, bundled_build=True).built


@pytest.mark.skipif(os.name == "nt", reason="sahte bash betiği POSIX")
def test_bundled_build_errors_and_dev_dir_precedence(bundled_tree, tmp_path):
    t = bundled_tree
    logs = []
    no_msys = NS(extra={"msys_dir": str(tmp_path / "yok")})
    rep = cs.sync_components(no_msys, lambda lv, m: logs.append((lv, m)), bundled_build=True)
    assert not rep.ok and any("MSYS2 bulunamadı" in m for lv, m in logs)
    # geliştirme klasörü tanımlıysa (dış kaynak) gömülü kaynak derlenmez
    dev = tmp_path / "dev"
    (dev / "src").mkdir(parents=True)
    st = NS(extra={"msys_dir": t.settings.extra["msys_dir"], "persistcad_dev_dir": str(dev)})
    cs.sync_components(st, lambda lv, m: None, bundled_build=True)
    assert not t.calls.exists()
    # başarısız derleme: damga yazılmaz
    bash = Path(t.settings.extra["msys_dir"]) / "usr" / "bin" / "bash"
    bash.write_text("#!/bin/sh\necho 'HATA: derleme'\nexit 1\n")
    rep = cs.sync_components(t.settings, lambda lv, m: None, bundled_build=True)
    assert not rep.ok and not (t.pc / "bin" / cs.BUILD_STAMP).exists()


def test_menu_action_requests_bundled_build(app, tmp_path, monkeypatch):
    from workbench.ui.mainwindow import MainWindow
    monkeypatch.setenv("MTAGWB_SETTINGS", str(tmp_path / "settings.json"))
    w = MainWindow(engines=default_registry(fake=True))
    calls = []
    monkeypatch.setattr(w.controller, "sync_components", lambda *a, **k: calls.append((a, k)) or True)
    w.act_sync.trigger()
    assert calls == [((True,), {"bundled_build": True})]
    w.close()
    w.deleteLater()


@pytest.mark.skipif(os.name == "nt" or shutil.which("bash") is None, reason="POSIX bash gerekir")
def test_derle_ve_kur_script_logic(tmp_path):
    """scripts/windows/derle_ve_kur.sh: yoksa yapılandır, yalnız var olan hedefleri derle, exe'leri bin/'e kur,
    farklı DLL'leri yenile (sahte cmake / ninja / ntldd / cygpath)."""
    src_script = ROOT / "bilesenler" / "persistcad" / "scripts" / "windows" / "derle_ve_kur.sh"
    pc = tmp_path / "persistcad"
    (pc / "scripts" / "windows").mkdir(parents=True)
    (pc / "src" / "designer").mkdir(parents=True)
    (pc / "CMakeLists.txt").write_text("")
    shutil.copy(src_script, pc / "scripts" / "windows" / "derle_ve_kur.sh")
    (pc / "bin").mkdir()
    (pc / "bin" / "libTKernel.dll").write_text("eski")
    fake = tmp_path / "fakebin"
    fake.mkdir()
    log = tmp_path / "calls.txt"
    clang = tmp_path / "clang64" / "bin"
    clang.mkdir(parents=True)
    (clang / "libTKernel.dll").write_text("yeni")
    (clang / "libQt6Core.dll").write_text("qt")

    def tool(name, body):
        p = fake / name
        p.write_text("#!/bin/sh\n" + body)
        p.chmod(0o755)
    tool("cmake", f"echo \"cmake $*\" >> '{log}'\nmkdir -p build-clang64 && touch build-clang64/build.ninja\n")
    # pc_drawing_cli derlemede yok (isteğe bağlı modül kapalı): query başarısız
    tool("ninja", f"echo \"ninja $*\" >> '{log}'\n"
                  "case \"$*\" in *'-t query pc_drawing_cli'*) exit 1;; *'-t query'*) exit 0;; esac\n"
                  "mkdir -p build-clang64/bin\nfor t in persistcad persistcad_runner pc_mkapp pc_kesit; do "
                  "echo yeni > build-clang64/bin/$t.exe; done\n")
    tool("ntldd", f"echo \"	libTKernel.dll => {clang}/libTKernel.dll (0x1)\"\n"
                  f"echo \"	libQt6Core.dll => {clang}/libQt6Core.dll (0x2)\"\n")
    tool("cygpath", "echo \"$2\"\n")
    env = dict(os.environ, PATH=f"{fake}:{os.environ['PATH']}", MSYSTEM="CLANG64", MINGW_PREFIX=str(tmp_path / "yok"))
    r = subprocess.run(["bash", str(pc / "scripts" / "windows" / "derle_ve_kur.sh")], cwd=pc, env=env,
                       capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stdout + r.stderr
    calls = log.read_text()
    assert "cmake -S . -B build-clang64 -G Ninja -DCMAKE_BUILD_TYPE=Release -DPC_BUILD_TESTS=OFF" in calls
    assert "ninja -C build-clang64 persistcad persistcad_runner pc_mkapp pc_kesit\n" in calls
    for t in ("persistcad", "persistcad_runner", "pc_mkapp", "pc_kesit"):
        assert (pc / "bin" / f"{t}.exe").read_text().strip() == "yeni"
    assert not (pc / "bin" / "pc_drawing_cli.exe").exists()
    assert (pc / "bin" / "libTKernel.dll").read_text() == "yeni" and (pc / "bin" / "libQt6Core.dll").is_file()
    assert "DLL yenilendi: 2" in r.stdout
    # ikinci çalıştırma: yapılandırma yok (build.ninja var), DLL'ler aynı
    log.write_text("")
    r = subprocess.run(["bash", str(pc / "scripts" / "windows" / "derle_ve_kur.sh")], cwd=pc, env=env,
                       capture_output=True, text=True, timeout=60)
    assert r.returncode == 0 and "cmake" not in log.read_text() and "DLL yenilendi: 0" in r.stdout


def test_windows_bat_wraps_the_script():
    bat = ROOT / "bilesenler" / "persistcad" / "scripts" / "windows" / "derle_ve_kur.bat"
    raw = bat.read_bytes()
    assert b"\r\n" in raw
    text = raw.decode("ascii")
    assert 'call "%~dp0ortak.bat"' in text and "derle_ve_kur.sh" in text and "exit /b 1" in text
    guncelle = (ROOT / "bilesenler" / "bilesenleri_guncelle.bat").read_text(encoding="utf-8")
    assert "derle_ve_kur.bat" in guncelle
