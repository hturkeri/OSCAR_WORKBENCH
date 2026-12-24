import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import bench,pm_gate,json
def check(case,dst):
    def profile(args,cwd,env,timeout,**kwargs):
        mode='full' if '-allGeometry' in args else 'basic'
        log=dst/(mode+'.txt')
        r=bench.run(args,log,cwd,env,timeout)
        return bench.sp.CompletedProcess(args,r['exit'],stdout=log.read_bytes())
    from unittest.mock import patch
    with patch.object(pm_gate.subprocess,'run',profile):
        r=pm_gate.check(case,dst)
    (dst/'summary.json').write_text(json.dumps(r,indent=2))
    print(pm_gate.summary(r),r['metrics'],flush=True)
    return r
if __name__=='__main__':check(Path(sys.argv[1]),Path(sys.argv[2]).resolve())

