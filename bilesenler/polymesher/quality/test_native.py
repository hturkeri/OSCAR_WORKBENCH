"""Exercise the actual Windows executable. The only external post-step is read-only checkMesh."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time

HERE=Path(__file__).resolve().parent
ROOT=HERE.parent
PREV=ROOT/'review15'
sys.path.insert(0,str(PREV))
import pm_gate

CASES={'box':'box','mimesh':'box','pipe':'boru_first','pipe5':'boru_first',
       'pipe12':'boru12','swirler':'wide3','ascii':'box','fine':'box'}
STANDARD=['box','fine','ascii','mimesh','pipe','pipe5','pipe12','tee']

def check(name,exe,dest):
    cfg=HERE/'tee.cfg' if name=='tee' else PREV/'run'/(CASES[name]+'.cfg')
    text=cfg.read_text(encoding='ascii',errors='ignore')
    if name=='pipe5':
        text=text.replace('n 3 growth 1.2 firstHeight 0.1','n 5 growth 1.15 firstHeight 0.075')
    if name=='fine':
        text=text.replace('maxSize 2','maxSize 1.45')
    if name=='mimesh':text+='\nmesher mimesh\n'
    if name=='ascii':text+='\nmeshFormat ascii\n'
    if name in ('pipe','ascii'):text+='\noutput fluent verified.msh\n'
    if 'tetThreads ' not in text:text+='\ntetThreads 1\n'
    if 'threads ' not in text:text+='\nthreads 2\n'
    step=re.search(r'^geometry (\S+)',text,re.M)[1]
    out=re.search(r'^output openfoam (\S+)',text,re.M)[1]
    env=dict(os.environ,OMP_NUM_THREADS='2')
    env["PATH"] = str(ROOT) + os.pathsep + env["PATH"]
    with tempfile.TemporaryDirectory(dir=dest,prefix='native_') as td:
        wd=Path(td)
        if name=='tee':
            subprocess.run([str(HERE/'build/tee.exe')],cwd=wd,env=env,check=True,
                           stdout=subprocess.DEVNULL,timeout=30)
        else:
            shutil.copyfile(PREV/'run'/step,wd/step)
        (wd/'mesh.cfg').write_text(text,encoding='ascii')
        start=time.perf_counter()
        res=subprocess.run([str(exe),'mesh.cfg'],cwd=wd,env=env,stdout=subprocess.PIPE,
                           stderr=subprocess.STDOUT,timeout=1200)
        elapsed=round(time.perf_counter()-start,3)
        (dest/(name+'.log')).write_bytes(res.stdout)
        output=res.stdout.decode('utf-8','replace')
        if res.returncode or 'RESULT: mesh valid' not in output:
            raise RuntimeError(f'{res.returncode} {output[:300]} {output[-500:]}')
        result=json.loads(re.search(r'^\[QUALITY finish\] (\{.+\})',output,re.M)[1])
        case=wd/out
        mesh=case/'constant/polyMesh'
        sig=pm_gate.digest(mesh)
        record=json.loads((case/'polyMesher_kayit.json').read_text(encoding='utf-8-sig'))
        assert record['qualityFinish']==result and 'qualityCore' in record
        if name=='tee':
            assert result['splits']>0 and result['remaining']==0
        if name in ('pipe','pipe5','pipe12','tee'):
            assert result['columns']>0
        report=pm_gate.check(case,wd/'audit')
        assert pm_gate.digest(mesh)==sig==report['sha256']
        for mode in ('basic','full'):
            shutil.copyfile(Path(report['path']).parent/(mode+'.log'),dest/(name+'_'+mode+'.log'))
        stats=(dest/(name+'_basic.log')).read_text(errors='replace')
        counts={key:int(re.search(r'^\s*'+key+r':\s+(\d+)',stats,re.M)[1])
                for key in ('points','cells','faces')}
        if 'output fluent verified.msh' in text:
            with (wd/'verified.msh').open('rb') as stream:
                header=stream.read(1024)
            for section,key in zip((b'10',b'12',b'13'),counts):
                match=re.search(rb'\('+section+rb' \(0 1 ([0-9A-Fa-f]+)',header)
                assert match and int(match[1],16)==counts[key],(key,header[:200])
        summary=dict(case=name,native=result,seconds=elapsed,
                     counts=counts,fluent=(wd/'verified.msh').is_file(),
                     status=report['status'],checks=report['checks'],metrics=report['metrics'],
                     sets={k:v['count'] for k,v in report['sets'].items()},reasons=report['reasons'],
                     sha256=sig,binary=hashlib.sha256(exe.read_bytes()).hexdigest())
        (dest/(name+'.json')).write_text(json.dumps(summary,indent=2),encoding='utf8')
        print(name, counts['cells'], result['status'], report['status'], report['metrics']['maxNonOrtho'], report['metrics']['maxSkewness'], flush=True)
        return report['status']=='PASS' and result['status'] in ('clean','accepted')

if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('names',nargs='*',help='Defaults to the 8 standard cases. Use swirler explicitly for wide3.')
    ap.add_argument('--installed',action='store_true')
    args=ap.parse_args()
    exe=(ROOT if args.installed else HERE/'build')/'polyMesher.exe'
    dest=HERE/'results'
    dest.mkdir(exist_ok=True)
    failed=[]
    for name in args.names or STANDARD:
        try:
            if not check(name,exe,dest):failed.append(name)
        except Exception as exc:
            print(name,repr(exc),flush=True)
            failed.append(name)
    if failed:raise SystemExit('Failed: '+', '.join(failed))
