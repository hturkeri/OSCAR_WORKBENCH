"""Create a clean source snapshot; never edit the live development directory."""
from pathlib import Path
import csv
import hashlib
import json
import os
import re
import shutil
import zipfile

ROOT=Path(__file__).resolve().parents[1]
DEST=ROOT/'github/fgm-studio'
if DEST.exists():
    raise FileExistsError(DEST)
DEST.mkdir(parents=True)
# Reuse the verified, curated Linux source bundle including runnable EWT tests.
archive=sorted((ROOT/'exports').glob('FGM_OpenFOAM_Linux_*/FGM_OpenFOAM_Linux.zip'))[-1]
with zipfile.ZipFile(archive) as z:
    for name in z.namelist():
        rel=Path(name).relative_to('FGM_OpenFOAM_Linux')
        if rel.parts[0] not in {'openfoam','case_templates'}:
            continue
        dst=DEST/rel
        assert dst.resolve().is_relative_to(DEST.resolve())
        dst.parent.mkdir(parents=True,exist_ok=True)
        dst.write_bytes(z.read(name))
for p in ROOT.iterdir():
    if p.is_file() and p.suffix in {'.py','.json','.txt','.md','.bat'}:
        shutil.copy2(p,DEST/p.name)
for dirname in ['examples','gui_assets','packaging','benchmarks']:
    for base,dirs,names in os.walk(ROOT/dirname):
        dirs[:]=[d for d in dirs if d not in {'__pycache__','inno','.git'}]
        for name in names:
            p=Path(base)/name
            if p.is_symlink() or name.startswith('log') or p.suffix.lower() in {'.log','.exe','.dll','.zip','.rar','.pyc'}:
                continue
            if dirname=='packaging' and p.suffix.lower() not in {'.py','.ps1','.sh','.txt','.md','.spec','.iss','.ico'}:
                continue
            if dirname=='benchmarks' and p.suffix.lower() in {'.png','.jpg','.jpeg','.gif','.html'}:
                continue
            dst=DEST/p.relative_to(ROOT);dst.parent.mkdir(parents=True,exist_ok=True)
            shutil.copy2(p,dst)
(DEST/'docs').mkdir()
shutil.move(DEST/'README.md',DEST/'docs/DEVELOPMENT_HISTORY.md')
(DEST/'.gitignore').write_text('''# Local environments, credentials and generated data
.venv/
venv/
__pycache__/
*.py[cod]
.env
.env.*
!.env.example
*.pem
*.key
.test_tmp/
.pytest_cache/
output/
projects/
github/
exports/
tmp/
build/
dist/
release/
runtime/
platforms/
**/Make/linux*/
**/lnInclude/
*.log
log.*
*.zip
*.rar
*.exe
*.dll
*.so
*.so.*
*.o
*.a
*.npz
*.npy
core
core.*
packaging/inno/
''',encoding='utf-8')
# Keep the new small synthetic EWT table fixtures despite the inherited ignore.
with (DEST/'openfoam/.gitignore').open('a',encoding='utf-8') as f:
    f.write('\n!tutorials/realizableEnhancedWallTreatment/**/constant/fgmTable\n')
(DEST/'.gitattributes').write_text('''* text=auto
*.py text eol=lf
*.sh text eol=lf
Allrun text eol=lf
Allwmake text eol=lf
*.C text eol=lf
*.H text eol=lf
*.md text eol=lf
*.bat text eol=crlf
*.ico binary
*.png binary
''',encoding='utf-8')
files=[p for p in DEST.rglob('*') if p.is_file()]
patterns=[r'github_pat_[A-Za-z0-9_]{20,}',r'gh[pousr]_[A-Za-z0-9]{30,}',
          r'AKIA[0-9A-Z]{16}',r'-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----',
          r'sk-(?:proj-)?[A-Za-z0-9_-]{40,}']
findings=[]
for p in files:
    if p.stat().st_size>50*1024**2:findings.append(str(p.relative_to(DEST))+': exceeds 50 MiB')
    try:text=p.read_text(encoding='utf-8')
    except UnicodeError:continue
    if any(re.search(pattern,text) for pattern in patterns):
        findings.append(str(p.relative_to(DEST))+': possible credential pattern')
report={'source_archive':archive.name,'files':len(files),'size_MiB':sum(p.stat().st_size for p in files)/1024**2,
        'largest_file':str(max(files,key=lambda p:p.stat().st_size).relative_to(DEST)),
        'findings':findings,'excluded':['runtime','results','personal projects','installers','archives','virtual environments']}
(ROOT/'github/preparation_report.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
print(json.dumps(report,indent=2))
if findings:raise RuntimeError('Review candidate files before uploading')
