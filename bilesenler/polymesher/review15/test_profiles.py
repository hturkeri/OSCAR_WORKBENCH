"""Re-run swirler candidates without overwriting previous runs.
Example: python -B test_profiles.py wide wide3
The swirler STEP and profile cfg files are located in run/.
"""
from pathlib import Path
import sys,subprocess,tempfile,json,shutil
root=Path(__file__).resolve().parent
sys.path.insert(0,str(root))
from repair import np,repair,foam_binary,pm_gate,chains,measure

def check(name):
    ref=json.loads((root/name/'repair.json').read_text(encoding='utf8'))
    cfg=root/'run'/(name+'.cfg')
    with tempfile.TemporaryDirectory() as td:
        wd=Path(td)
        shutil.copyfile(root/'run/geometry.step',wd/'geometry.step')
        shutil.copyfile(cfg,wd/cfg.name)
        text=subprocess.check_output([str(pm_gate.BACKEND),cfg.name],cwd=wd,stderr=subprocess.STDOUT).decode('utf8','replace')
        assert 'RESULT: mesh valid' in text and 'cuts=200 moved=0' in text
        raw=wd/(name+'Case')
        dest=wd/'candidate'
        report=repair(raw,dest)
        assert report['sha256']==ref['report']['sha256'],'A different output requires a new quality review'
        assert report['checks']['basic']['status']=='PASS'
        assert report['checks']['full']['status']=='PASS' and report['status']=='PASS'
        assert 'lowQualityTetFaces' not in report['sets']
        assert 'concaveCells' not in report['sets']
        verify_mesh(raw,dest,ref)
        print(name,'reproduced',report['sha256'],flush=True)

def verify_mesh(raw,dest,stats):
    def read(path):return foam_binary.read_binary_polymesh(str(path))
    src=read(raw);out=read(dest)
    assert len(src['patches'])==len(out['patches'])==5
    for a,b in zip(src['patches'],out['patches']):
        assert (a['name'],a['type'])==(b['name'],b['type'])
        def ids(m,p):
            i=p['startFace'];j=i+p['nFaces']
            return np.unique(m['conn'][m['offsets'][i]:m['offsets'][j]])
        ii=ids(src,a)
        assert np.array_equal(ii,ids(out,b)) and np.array_equal(src['points'][ii],out['points'][ii])
    layers=json.loads((raw/'bl_kayit.json').read_text(encoding='utf-8-sig'))
    assert layers['istek']['n']==3
    stack=chains(src,3,layers['yamalar'])
    h=measure(stack,src['points'],out['points'])
    assert len(stack)==stats['layers']['columns'] and not h['inversions']
    assert np.all(np.array(h['maxLengthChange'])<=[.050000001,.120000001,.120000001])
    assert np.all(np.array(h['minProjection'])>=[.949999999,.879999999,.879999999])
    n=out['neighbour'];o=out['owner']
    assert np.all(o[:len(n)]<n) and max(o.max(),n.max())+1==stats['cells']
    print(dest.name,'validated',len(stack),'column paths, five boundary patches and owner/neighbour',flush=True)
if __name__=='__main__':
    for arg in sys.argv[1:] or ['wide','wide3']:
        if arg not in ('wide','wide3'):raise ValueError(arg)
        check(arg)
