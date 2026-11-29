from PyInstaller.utils.hooks import collect_all
from pathlib import Path

root = Path(SPECPATH).parent
datas, binaries, hidden = [], [], []
for package in ('cantera',):
    d, b, h = collect_all(package)
    datas += d; binaries += b; hidden += h
import PySide6
qt_root=Path(PySide6.__file__).parent
binaries += [(str(p),'.') for p in qt_root.glob('MSVCP140*.dll')]
datas += [(str(root/'packaging'/'fgm.ico'), '.'), (str(root/'README.md'), '.')]
datas += [(str(p), 'examples') for p in root.glob('config.*.json')]
datas += [(str(root/'case_templates'/'sprayCloudProperties'), 'case_templates')]
datas += [(str(root/'gui_assets'), 'gui_assets'), (str(root/'examples/SK54'), 'examples/SK54')]

a = Analysis([str(root/'generator_entry.py'), str(root/'generator_worker_entry.py')],
    pathex=[str(root)], binaries=binaries, datas=datas, hiddenimports=hidden,
    hookspath=[], hooksconfig={'matplotlib': {'backends': ['QtAgg', 'TkAgg', 'Agg']}},
    excludes=['IPython', 'pytest','PyQt5','PyQt6','PySide2','vtk','vtkmodules'], noarchive=False)
# Qt's Windows build imports the OS ICU ABI. A PATH-discovered Poppler/Conda
# ICU exports version-suffixed symbols and must never shadow Windows ICU.
a.binaries = [item for item in a.binaries if item[0].lower() not in
              ('icuuc.dll','icuin.dll','icudt78.dll')]
pyz = PYZ(a.pure)
gui_scripts = [s for s in a.scripts if s[0] != 'generator_worker_entry']
worker_scripts = [s for s in a.scripts if s[0] != 'generator_entry']
gui = EXE(pyz, gui_scripts, [], exclude_binaries=True, name='FGMPDFGenerator',
          console=False, icon=str(root/'packaging'/'fgm.ico'), upx=False)
worker = EXE(pyz, worker_scripts, [], exclude_binaries=True, name='FGMWorker',
             console=True, icon=str(root/'packaging'/'fgm.ico'), upx=False)
coll = COLLECT(gui, worker, a.binaries, a.datas, strip=False, upx=False, name='FGMPDFGenerator')
