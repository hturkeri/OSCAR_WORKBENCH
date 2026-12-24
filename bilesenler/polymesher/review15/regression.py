"""Fresh STEP -> native PolyMesher -> stage repair -> real checkMesh x2, without touching existing cases."""
import sys,shutil,tempfile,json,subprocess,re,time
from pathlib import Path
D=Path(__file__).resolve().parent
sys.path.insert(0,str(D))
import pm_gate,stage_repair
from test_profiles import verify_mesh
def run(name,out):
    cfgname={'pipe':'boru_first','pipe5layers':'boru_first','fine':'box'}.get(name,name)
    cfg=(D/'run'/(cfgname+'.cfg')).read_bytes().decode('ascii','ignore')
    if name=='fine':cfg=cfg.replace('maxSize 2','maxSize 1.45')
    if name=='pipe5layers':cfg=cfg.replace('n 3 growth 1.2 firstHeight 0.1','n 5 growth 1.15 firstHeight 0.075')
    if 'tetThreads ' not in cfg:cfg+='\ntetThreads 1\n'
    geo=re.search(r'^geometry (\S+)',cfg,re.M)[1]
    case=re.search(r'^output openfoam (\S+)',cfg,re.M)[1]
    with tempfile.TemporaryDirectory() as td:
        wd=Path(td);shutil.copyfile(D/'run'/geo,wd/geo)
        (wd/'mesh.cfg').write_text(cfg)
        t=time.perf_counter()
        p=subprocess.run([str(pm_gate.BACKEND),'mesh.cfg'],cwd=wd,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=500)
        (out/(name+'.log')).write_bytes(p.stdout)
        sec=time.perf_counter()-t
        assert p.returncode==0 and b'RESULT: mesh valid' in p.stdout
        raw=wd/case
        digest=pm_gate.digest(raw/'constant/polyMesh')
        r=stage_repair.check_stage(raw,wd/'audit')
        before=json.loads(Path(r['original']).read_text(encoding='utf8')) if 'original' in r else r
        stats={}
        if 'original' in r:
            audit=Path(r['original']).parent
            assert pm_gate.digest(audit/'original_polyMesh')==digest
            stats=json.loads((audit/'candidate/repair.json').read_text(encoding='utf8'))
            stats.pop('report')
        data=dict(name=name,generated=round(sec,3),raw=digest,initial=before['status'],repair=stats,final=r)
        for mode in ('basic','full'):
            shutil.copyfile(Path(r['path']).parent/(mode+'.log'),out/(name+'_'+mode+'.log'))
        (out/(name+'.json')).write_text(json.dumps(data,indent=2),encoding='utf8')
        print(name,r['status'],r['metrics'],flush=True)
        assert r['status']=='PASS' and r['sha256']==pm_gate.digest(raw/'constant/polyMesh')
        if name.startswith('wide'):
            raw0=wd/'orig'
            shutil.copytree(audit/'original_polyMesh',raw0/'constant/polyMesh')
            shutil.copyfile(raw/'bl_kayit.json',raw0/'bl_kayit.json')
            verify_mesh(raw0,raw,stats)
            assert r['metrics']['maxNonOrtho']<=65 and r['metrics']['maxSkewness']<=3
            ref=D/name/'repair.json'
            if ref.is_file():assert json.loads(ref.read_text())['report']['sha256']==r['sha256']
if __name__=='__main__':
    out=D/sys.argv[1]
    out.mkdir()
    errors=[]
    for name in sys.argv[2:] or ('box','fine','pipe','pipe5layers','wide','wide3'):
        try:run(name,out)
        except Exception:
            import traceback
            traceback.print_exc();errors.append(name)
    print('FAILURES',errors)
    sys.exit(bool(errors))
