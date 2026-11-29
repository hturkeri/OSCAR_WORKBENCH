"""Executable integration checks. Does not invoke WSL, bash, or installed OpenFOAM."""
from pathlib import Path
import argparse,json,os,subprocess,time
from windows_runtime import NativeRuntime,ROOT,create_case,all_regions,pipeline

def run_case(name,root,cpus=1):
    rt=NativeRuntime();case=create_case(name,root/(name+f'-cpu{cpus}'))
    steady=name in ('spray','chtSpray');dt=1. if steady else (1e-7 if name=='chtReacting' else 1e-6)
    for entry,value in [('endTime',3*dt),('deltaT',dt),('adjustTimeStep','no'),('writeControl','timeStep'),('writeInterval',1),('purgeWrite',0)]:
        rt.dictionary(case,'system/controlDict',entry,value)
    commands=pipeline(rt,case,cpus=cpus,mesh=True)
    for i,cmd in enumerate(commands):
        log=case/f'log.native-{i}'
        with log.open('w',encoding='utf-8') as stream:
            p=subprocess.run(cmd,env=rt.environment(),cwd=case,stdout=stream,stderr=subprocess.STDOUT,
                creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0),timeout=300)
        if p.returncode:raise RuntimeError(f'{name} CPU={cpus}, exit={p.returncode}: {log}\n'+log.read_text(encoding='utf-8',errors='replace')[-4000:])
    times=sorted((p for p in case.iterdir() if p.is_dir() and p.name!='0' and _numeric(p.name)),key=lambda p:float(p.name))
    if not times:raise AssertionError('Solver sonuç yazmadı: '+str(case))
    for region in all_regions(case):
        if not (times[-1]/region/'T').is_file():raise AssertionError('T alanı yok: '+str(times[-1]/region))
    return dict(template=name,cpus=cpus,case=str(case),time=times[-1].name,passed=True)

def _numeric(s):
    try:float(s);return True
    except ValueError:return False

def main():
    p=argparse.ArgumentParser();p.add_argument('--output',required=True);p.add_argument('--mpi',action='store_true');p.add_argument('--templates',default='sandia,spray,aachen,chtSpray,chtReacting');args=p.parse_args()
    root=Path(args.output).resolve();root.mkdir(parents=True,exist_ok=True)
    result={'runtime':NativeRuntime().check(),'execution':'Native Windows EXE, no WSL','tests':[]}
    for name in args.templates.split(','):
        for cpu in ([1,2] if args.mpi else [1]):
            print(f'TEST {name} CPU={cpu}',flush=True)
            test=run_case(name,root,cpu);result['tests'].append(test)
            (root/'native-report.json').write_text(json.dumps(result,indent=2),encoding='utf-8');print('PASS',test,flush=True)
    print('NATIVE_TEST_COMPLETE',flush=True)
if __name__=='__main__':main()
