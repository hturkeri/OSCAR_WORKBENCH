"""Finalize runtime provenance, source archive and redistribution notices."""
from pathlib import Path
import hashlib,json,shutil,zipfile,sys,subprocess,platform
from importlib.metadata import version
ROOT=Path(__file__).resolve().parents[1]
dest=ROOT/'dist/FGMStudio';runtime=ROOT/'runtime/windows'
shutil.copytree(runtime,dest/'_internal/runtime/windows',dirs_exist_ok=True)
subprocess.run([sys.executable,str(ROOT/'packaging/collect_licenses.py')],check=True)
sources=dest/'sources';sources.mkdir(exist_ok=True)
with zipfile.ZipFile(sources/'FGMStudio-2.1-source.zip','w',zipfile.ZIP_DEFLATED) as z:
    files=list(ROOT.glob('*.py'))+list(ROOT.glob('config.*.json'))+[ROOT/'README.md',ROOT/'requirements.txt']
    for sub in ('src','applications','tools','tests'):
        files.extend(p for p in (ROOT/'openfoam'/sub).rglob('*') if not any(x.startswith(('linux64','win64')) or x in ('lnInclude','__pycache__') for x in p.parts) and (p.suffix in ('.py','.C','.H','.h') or p.name in ('files','options','Allwmake')) and p.is_file())
    files.extend(p for p in (ROOT/'packaging').glob('*') if p.suffix in ('.py','.sh','.ps1','.iss','.spec'))
    files.extend(p for p in (ROOT/'openfoam').glob('*') if p.is_file() and (p.suffix in ('.md','.sh') or p.name in ('Allwmake','COPYING','.gitignore')))
    for p in files:z.write(p,p.relative_to(ROOT))
legacy=ROOT.parent/'oscarOnWindows'
for name in ('patch-mingw.py','build-windows.sh','build-mpi.sh','prepare-mpi.py','source-archives.sha256.json'):
    shutil.copy2(legacy/name,sources/name)
release_sources=ROOT/'release/sources';release_sources.mkdir(parents=True,exist_ok=True)
for name in ('OpenFOAM-v2412.tgz','ThirdParty-v2412.tgz'):
    p=ROOT.parent/name
    if p.exists():shutil.copy2(p,release_sources/name)
shutil.copytree(sources,release_sources,dirs_exist_ok=True)
info={'version':'2.1.0','OpenFOAM':'v2412','target':'Windows x64 native PE','precision':'double','labels':32,
      'Python':platform.python_version(),'tested_os':platform.platform(),
      'packages':{n:version(n) for n in ('cantera','numpy','scipy','matplotlib','PySide6','vtk','shiboken6')},
      'compiler':'MinGW GCC 13.2 POSIX threads','mpi':'Microsoft MPI 10.1.12498.52 app-local',
      'runtime_WSL_required':False,'installer_admin_required':False,'build_only':'Cross compiler in WSL; not a runtime dependency',
      'binaries':{p.relative_to(runtime).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in runtime.rglob('*') if p.suffix.lower() in ('.exe','.dll')}}
(dest/'native-build-info.json').write_text(json.dumps(info,indent=2),encoding='utf-8')
verification=dest/'verification';verification.mkdir(exist_ok=True)
for p in [ROOT/'output/native-validation/native-report.json',ROOT/'packaging/native-export-test.log',ROOT/'packaging/frozen-reactive-check.log']:
    if p.exists():shutil.copy2(p,verification/p.name)
for p in (ROOT/'output/native-features').glob('*report.json'):shutil.copy2(p,verification/p.name)
print('RELEASE_ASSEMBLED',len(info['binaries']),'native binaries')
