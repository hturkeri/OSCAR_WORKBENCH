"""Zip review15 runtime, source, tests and selected evidence, never the user's installation."""
from pathlib import Path
import zipfile,hashlib
D=Path(__file__).resolve().parent
skip={'makefast.py','tune.py','combine.py','tighten.py','pack.py','test_stage7.py','test_junction.py','publish_cases.py','release_summary.py','report.py'}
def selected():
    for p in D.iterdir():
        if p.is_file() and p.name not in skip and (p.suffix in ('.py','.dll','.cmd','.ps1','.exe') or p.name in ('NOTLAR.md','Dogrulama.csv','PolyMesher_8_15_Raporu.md')):yield p
    for name in ('src','workbench','test','run','finalcheck','paired','extracted','curved12','wide/system'):
        for p in (D/name).rglob('*'):
            if p.is_file() and '__pycache__' not in p.parts:yield p
    for name in ('wide','wide3','polyfixed','pipe5final'):
        p=D/name/'repair.json'
        if p.exists():yield p
    for name in ('poly1','pipe5','pipe10','control1M','control5M','control10M'):
        for p in (D/name).rglob('*'):
            if not p.is_file():continue
            if p.name in ('mesh.log','mesh.cfg','mesh.log.json','create.log.json','geometry.log','geometry.log.json','basic.txt','full.txt','basic.txt.json','full.txt.json','summary.json'):yield p
    for name in ('polyfixed_checks','pipe5final_checks'):
        for p in (D/name).rglob('*'):
            if p.name in ('basic.log','full.log','report.json'):yield p
    for name in ('boundaries.log','archives.log','trace2.log','selftest.log','gate.log','wb.log','gui.log','pm_native.log','wb_native.log','detached.log','release.log','core.log','finalcheck.log','compare.log','polyfixed.log.json','pipe5final.log.json','original_audit.txt','deep.log','deep07.log','deep0740.log','deep0.log','deep40.log'):
        p=D/name
        if p.exists():yield p
def bundle():
    path=D/'PolyMesher_Kalite_15.zip'
    with zipfile.ZipFile(path,'w',zipfile.ZIP_DEFLATED,compresslevel=5) as z:
        hashes=[]
        for f in sorted(set(selected())):
            b=f.read_bytes()
            rel=f.relative_to(D).as_posix()
            z.writestr('review15/'+rel,b)
            hashes.append(hashlib.sha256(b).hexdigest()+'  '+rel)
        z.writestr('review15/SHA256SUMS.txt','\n'.join(hashes)+'\n')
    with zipfile.ZipFile(path) as z:
        assert z.testzip() is None
        assert 'review15/trace.dll' in z.namelist()
        print(len(hashes),path,path.stat().st_size)
if __name__=='__main__':bundle()
