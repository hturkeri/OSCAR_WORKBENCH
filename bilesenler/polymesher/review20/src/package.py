from pathlib import Path
import zipfile,sys
P=Path(__file__).resolve().parents[1]
release=P/'release'
def make(test):
    dest=P/'work/test.zip' if test else release/'PolyMesher_20.zip'
    code=[p for p in (P/'src').iterdir() if p.suffix in ('.py','.cpp','.hpp','.ps1') and p.name not in ('package.py','replay19.py','flowcheck.py')]
    items=code+list((P/'20').glob('*.*'))+[P/'work'/k for k in ('full.log','final.log','locked.log','polish.log','rollback.log','sub.log')]
    if not test:items.extend(P/'work'/k for k in ('geometry.log','topology_partial.log','tests.log','replay.log'))
    if not test:items.extend((P/'work/check/constant/polyMesh/sets').glob('*'))
    with zipfile.ZipFile(dest,'w',zipfile.ZIP_DEFLATED,compresslevel=6)as z:
        z.write(P/'src/OKU.md','OKU.md')
        if not test:z.write(release/'PolyMesher_20_Raporu.md','PolyMesher_20_Raporu.md')
        for f in items:z.write(f,f.relative_to(P))
    with zipfile.ZipFile(dest)as z:
        assert z.testzip() is None
        assert 'geçiş' in z.read('OKU.md').decode('utf-8')
        if test:z.extractall(P/'work/kit')
        else:
            for k in ('src/replay20.py','src/patch.py','src/flow.py','src/foam_binary.py','src/pm_gate.py','20/repair.npz','20/after.json'):
                assert z.read(k)==(P/'work/kit'/k).read_bytes()
        print(dest.stat().st_size,len(z.namelist()))
if __name__=='__main__':make('test' in sys.argv)
