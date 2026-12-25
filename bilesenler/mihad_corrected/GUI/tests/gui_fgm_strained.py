"""GUI scenario: the Species dialog generates the FGM only with MiChem, the own strained-flame solver.

No OpenFOAM is needed:  xvfb-run -a python tests/gui_fgm_strained.py
Screenshots go to $SHOTS (default /tmp/shots_fgm_strained).
"""
import json
import os
import shutil
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from PySide6.QtWidgets import QApplication, QMessageBox  # noqa: E402
app = QApplication(sys.argv)
app.setStyle("Fusion")
from foamstudio.ui.theme import QSS  # noqa: E402
app.setStyleSheet(QSS)
from foamstudio.config import Settings  # noqa: E402
from foamstudio.core.foamenv import FoamInstallation  # noqa: E402
from foamstudio.core.model import CaseModel  # noqa: E402
from foamstudio.ui.mainwindow import MainWindow  # noqa: E402

OUT = Path(os.environ.get("SHOTS", "/tmp/shots_fgm_strained"))
OUT.mkdir(exist_ok=True)
messages = []
for kind in ("warning", "critical", "information"):
    setattr(QMessageBox, kind, staticmethod(
        lambda *a, _k=kind, **k: messages.append((_k, a[2] if len(a) > 2 else a)) or print(_k.upper(), a[2:])))
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Yes)

# a project saved with a Cantera flamelet type opens with the own solver
old = json.loads(CaseModel().to_json())
old["models"]["fgm"].update(flame_type="counterflow-premixed", width=0.01)
assert CaseModel.from_dict(old).models.fgm.flame_type == "strained-premixed"

foam_root = os.environ.get("FOAM_ROOT")
if not foam_root:      # the table generator needs no OpenFOAM: an empty v2106 tree is enough
    foam_root = Path("/tmp/fs_gui/OpenFOAM-v2106-empty")
    (foam_root / "etc").mkdir(parents=True, exist_ok=True)
    (foam_root / "etc/bashrc").write_text("export WM_PROJECT_VERSION=v2106\n", encoding="utf-8")
    plat = foam_root / "platforms/linux64GccDPInt32Opt"
    (plat / "lib").mkdir(parents=True, exist_ok=True)
    (plat / "bin").mkdir(exist_ok=True)
    (plat / "lib/libOpenFOAM.so").write_bytes(b"")
inst = FoamInstallation.detect(foam_root)
s = Settings()
s.set("fgm_python", sys.executable)
s.set("fgm_engine", "")
w = MainWindow(s, inst)
w.resize(1600, 960)
w.show()


def pump(sec=0.5):
    t = time.time()
    while time.time() - t < sec:
        app.processEvents()
        time.sleep(0.01)


def shot(name, widget=None):
    pump(0.5)
    (widget or w).grab().save(str(OUT / f"{name}.png"))
    print("shot", name)


case = Path("/tmp/fs_gui/fgm_strained")
shutil.rmtree(case, ignore_errors=True)
case.mkdir(parents=True)
w.new_case(str(case))
pump()
w.edit_model("species")
pump(1)
d = w._species_dlg
d.r_pp.setChecked(True)
assert d.flame_type.currentData() == "strained-premixed" and callable(d.width)   # no domain-width field
assert d.strain.isEnabled() and not d.chi_min.isEnabled()
d.zc.setValue(7)
d.cc.setValue(21)
d.dn.setValue(5)
d.tout.setValue(300)
d.cpu.setValue(4)
d.strain.setValue(200)
d.mc.setValue(11)
d.segs.setText("0,0.01,0.1,0.5,1")
for i in range(d.tabs.count()):
    d.tabs.setCurrentIndex(i)
    shot(f"species_{i}_{d.tabs.tabText(i).lower().replace(' ', '_')}", d)
d.tabs.setCurrentIndex(1)
t0 = time.time()
d._calc("both")
pump(2)
shot("running")
while w.runner.busy and time.time() - t0 < 1500:
    pump(0.2)
pump(1)
shot("finished")
md, pd = w.fgm_paths()
meta = json.loads((md / "metadata.json").read_text())
flames = meta["flames"]
print(f"FGM + PDF: {time.time() - t0:.0f} s; flame_type {meta['config']['flame_type']}; "
      f"flames {len(flames)}; pdf {(pd / 'table.npz').is_file()}; "
      f"fgmTable {(case / 'constant/fgmTable').is_file()}; messages {messages}")
assert meta["config"]["flame_type"] == "strained-premixed"
assert meta["config"]["counterflow_k"] == 200
assert (pd / "table.npz").is_file()
d.tabs.setCurrentIndex(0)
shot("species_after", d)
print("note:", d.table_note.text())
assert "with MiChem" in d.table_note.text()
print("OK")
os._exit(0)
