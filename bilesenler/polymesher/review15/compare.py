"""A/B comparison with byte-identical STEP outputs, same runtime and checkMesh."""
from pathlib import Path
import json,sys,tempfile
D=Path(__file__).resolve().parent
sys.path.insert(0,str(D))
import bench,pm_gate
def trial(name,version,directory):
    source=D.parent/'review7/run'/(name+'Case')
    prev=D.parent/version
    prefix=directory/(name+'_'+version)
    digest=pm_gate.digest(source/'constant/polyMesh')
    with tempfile.TemporaryDirectory() as temp:
        dest=Path(temp)/'case'
        run=bench.run([sys.executable,'-X','utf8','-B',str(prev/'repair.py'),str(source),str(dest)],prefix.with_suffix('.log'),D)
        stats=json.loads((dest/'repair.json').read_text(encoding='utf8'))
        stats.update(run=run,inputSha=digest)
        assert run['exit']==0 and stats['report']['status']=='PASS'
        ref=json.loads((prev/name/'repair.json').read_text(encoding='utf8'))
        assert stats['report']['sha256']==ref['report']['sha256']
        prefix.with_suffix('.json').write_text(json.dumps(stats,indent=2),encoding='utf8')
        print(name,version,stats['seconds'],flush=True)
if __name__=='__main__':
    directory=D/sys.argv[1];directory.mkdir()
    for name,seq in [('wide',['review7','review15']),('wide3',['review15','review7'])]:
        for version in seq:trial(name,version,directory)

