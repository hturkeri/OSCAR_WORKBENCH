"""End-to-end Workbench job in an isolated interpreter, using the real engine registry."""
import json,sys,subprocess,os,tempfile
from pathlib import Path
D=Path(__file__).resolve().parent
sys.path.insert(0,str(D))
os.environ["MTAGWB_APP_ROOT"]=str(D.parents[2])
from workbench.core.celljobs import worker_cmd
from workbench.core.registry import CellType
import pm_gate
with tempfile.TemporaryDirectory() as td:
    job=Path(td);wd=job/'work';wd.mkdir()
    snap=dict(engine_id='polymesher',dp='dp0',workdir=str(wd),
          cell=dict(type=CellType.MESH.value,engine_id='polymesher',uid='testmesh',
                    settings={'cfg_text':'scale 0.001\nminSize 0.5\nmaxSize 2\ntetThreads 1','fluent':False}),
          inputs=[dict(type=CellType.GEOMETRY.value,outputs={'step':str(D/'test/kutu.step')})],
          settings=dict(kind='workbench',data={}),params={})
    (job/'ctx.json').write_text(json.dumps(snap))
    args=worker_cmd()
    args[-1]=td
    result=subprocess.run(args,cwd=td,timeout=120)
    if result.returncode:
        print((job/'log.txt').read_text(encoding='utf8',errors='replace')[-1200:])
    out=json.loads((job/'result.json').read_text(encoding='utf8'))
    assert result.returncode==0 and out['ok'],out['message']
    mesh=Path(out['outputs']['foam_case'])
    checked=pm_gate.check(mesh,job/'verify')
    assert checked['status']=='PASS'
    assert out['outputs']['metrics']['non_orthogonality_max']==checked['metrics']['maxNonOrtho']
    print('Detached Workbench PASS',out['outputs']['cells'],checked['metrics'])
