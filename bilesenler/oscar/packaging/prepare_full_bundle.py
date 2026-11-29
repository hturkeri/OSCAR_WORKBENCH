"""Prepare portable Python and a source archive from this repository alone."""
from pathlib import Path
import shutil, subprocess, sys, zipfile
root=Path(__file__).resolve().parents[1]
target=root/'runtime/python'
target.mkdir(parents=True,exist_ok=True)
shutil.copytree(Path(sys.base_prefix),target,dirs_exist_ok=True,
    ignore=shutil.ignore_patterns('site-packages','__pycache__','Scripts','Tools','Doc','tcl'))
shutil.copytree(Path(sys.prefix)/'Lib/site-packages',target/'Lib/site-packages',dirs_exist_ok=True,
    ignore=shutil.ignore_patterns('__pycache__','PySide6*','shiboken6*','vtk*','pyvista*','pyqtgraph*','qtpy*','QtPy*'))
(target/f'python{sys.version_info.major}{sys.version_info.minor}._pth').write_text(
    '.\nDLLs\nLib\nLib/site-packages\n../../_internal/foamstudio/fgmengine\n../../GUI/foamstudio/fgmengine\nimport site\n')
subprocess.run([str(target/'python.exe'),'-c','import cantera, scipy, numpy; print(cantera.__version__)'],check=True)
archive=root/'build/OSCAR-CFD-sources.zip'
files=subprocess.check_output(['git','ls-files','--cached','--others','--exclude-standard'],cwd=root,text=True).splitlines()
with zipfile.ZipFile(archive,'w',compression=zipfile.ZIP_DEFLATED,compresslevel=3) as z:
    for name in files:
        source=root/name
        if source.is_file() and not name.startswith(('openfoam/bin/','openfoam/mpi/')):
            z.write(source,'OSCARCFD/'+name)
print('Portable Python and sources ready:',archive)
