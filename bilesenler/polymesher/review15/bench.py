"""Sequential native process timing on Windows. Peak working set includes DLL pages."""
from pathlib import Path
import sys,os,time,ctypes as ct,subprocess as sp,json,re
D=Path(__file__).resolve().parent
sys.path.insert(0,str(D))
import pm_gate
def memory():
    a=(ct.c_ulonglong*8)(64)
    if not ct.windll.kernel32.GlobalMemoryStatusEx(a): raise OSError()
    return [int(a[i]/2**20) for i in (2,4)]
def peak(proc):
    a=(ct.c_size_t*12)()
    if not ct.windll.psapi.GetProcessMemoryInfo(ct.c_void_p(int(proc._handle)),ct.byref(a),ct.sizeof(a)):raise OSError()
    return round(a[1]/2**20,2)
def run(args,dest,cwd,env=None,timeout=1800):
    start=time.perf_counter()
    avail=memory()
    with open(dest,'wb') as log:
        p=sp.Popen(args,stdout=log,stderr=sp.STDOUT,cwd=cwd,env=env,creationflags=sp.CREATE_NO_WINDOW|sp.BELOW_NORMAL_PRIORITY_CLASS)
        reason=None
        try:
            while p.poll() is None:
                ram,commit=memory()
                if commit<1250 or (ram<700 and peak(p)>4096) or time.perf_counter()-start>timeout:
                    reason='memory guard or timeout'
                    p.kill()
                    break
                time.sleep(.15)
            p.wait()
        finally:
            if p.poll() is None:p.kill();p.wait()
    record=dict(exit=p.returncode,seconds=round(time.perf_counter()-start,3),peakMiB=peak(p),availableMiB=avail,stopped=reason)
    Path(str(dest)+'.json').write_text(json.dumps(record,indent=2))
    print(dest,record,flush=True)
    return record
def generate(name,size):
    import shutil
    wd=D/name
    wd.mkdir()
    shutil.copyfile(D/'run/kutu.step',wd/'kutu.step')
    cfg=(D/'run/box.cfg').read_text().replace('0.5',str(size*.8)).replace('maxSize 2','maxSize '+str(size)).replace('output','tetThreads 1\nthreads 6\noutput')
    (wd/'mesh.cfg').write_text(cfg)
    run([str(pm_gate.BACKEND),'mesh.cfg'],wd/'mesh.log',wd)
if __name__=='__main__':generate(sys.argv[1],float(sys.argv[2]))

