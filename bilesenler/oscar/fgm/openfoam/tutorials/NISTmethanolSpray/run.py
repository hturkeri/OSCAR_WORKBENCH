"""Native Windows or configured Linux run, with persistent logs and return codes."""
import argparse,json,os,subprocess,sys,time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3]
sys.path.insert(0,str(ROOT))
from windows_runtime import NativeRuntime

def run(case,check_only=False):
    case=Path(case).resolve();results={};runtime=NativeRuntime()
    for name in (['checkMesh'] if check_only else ['checkMesh','simpleSprayFGMFOAM']):
        command=runtime.command(name,case) if os.name=='nt' else [name,'-case',str(case)]
        env=runtime.environment() if os.name=='nt' else os.environ.copy()
        print('Starting',name,flush=True);start=time.monotonic()
        with (case/('log.'+name)).open('w') as stream:
            result=subprocess.run(command,env=env,stdout=stream,stderr=subprocess.STDOUT,
                                  creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        results[name]={'returncode':result.returncode,'elapsed_s':time.monotonic()-start}
        (case/'execution.json').write_text(json.dumps(results,indent=2))
        if result.returncode:raise RuntimeError('See '+str(case/('log.'+name)))
    return results

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('case',type=Path);p.add_argument('--check-only',action='store_true')
    a=p.parse_args();print(run(a.case,a.check_only))
