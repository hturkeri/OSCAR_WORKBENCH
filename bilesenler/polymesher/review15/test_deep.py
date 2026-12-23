"""Verify C++ layer mapping and the real gate on a 12-layer curved wall."""
import sys,json,tempfile,shutil,subprocess
from pathlib import Path
D=Path(__file__).resolve().parent
sys.path.insert(0,str(D))
from stage_repair import check_stage
from repair import pm_gate
with tempfile.TemporaryDirectory() as tmp:
    wd=Path(tmp)
    shutil.copyfile(D/'run/boru.step',wd/'boru.step')
    cfg=(D/'run/boru_first.cfg').read_bytes().decode('ascii','ignore')
    cfg=cfg.replace('n 3 growth 1.2 firstHeight 0.1','n 12 growth 1.09 firstHeight 0.045')
    cfg=cfg.replace('maxSize 1.2','maxSize '+(sys.argv[1] if len(sys.argv)>1 else '0.7'))
    if len(sys.argv)>2:cfg+='\nlayerNormalSmooth '+sys.argv[2]+'\n'
    (wd/'mesh.cfg').write_text(cfg+'\ntetThreads 1\n')
    subprocess.run([str(pm_gate.BACKEND),'mesh.cfg'],cwd=wd,check=True,stdout=subprocess.DEVNULL,timeout=120)
    case=wd/'boruCase'
    r=check_stage(case,wd/'checks')
    print('12 layers',r['status'],r['metrics'])
    assert r['status']=='PASS'
    if 'original' in r:
        stats=json.loads((Path(r['original']).parent/'candidate/repair.json').read_text(encoding='utf8'))
        assert not stats['layers']['inversions'] and len(stats['layers']['minProjection'])==12
        print('12 layer test passed',stats['cells'],stats['layers']['columns'])

