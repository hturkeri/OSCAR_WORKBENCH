# PyInstaller spec - run build_exe.bat on Windows
from PyInstaller.utils.hooks import collect_all, collect_submodules

datas, binaries, hidden = [], [], []
for pkg in ("pyvista", "pyvistaqt", "vtkmodules", "pyqtgraph"):
    d, b, h = collect_all(pkg)
    datas += d
    binaries += b
    hidden += h
hidden += collect_submodules("foamstudio", filter=lambda n: ".fgmengine" not in n)
# FGM table generator scripts (run by an external Python with Cantera)
datas += [("foamstudio/fgmengine", "foamstudio/fgmengine")]

datas += [("foamstudio/assets", "foamstudio/assets")]

a = Analysis(["run_foamstudio.py"], pathex=["."], binaries=binaries, datas=datas,
             hiddenimports=hidden, excludes=["tkinter", "PyQt5", "PyQt6", "PySide2"])
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="FoamStudio", console=False, icon="foamstudio/assets/oscar.ico")
coll = COLLECT(exe, a.binaries, a.datas, name="FoamStudio")
