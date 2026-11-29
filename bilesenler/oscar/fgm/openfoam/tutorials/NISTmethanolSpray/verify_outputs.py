"""Check actual generated artifacts and persist factual verification status."""
import argparse,json,re
from pathlib import Path
import numpy as np
HERE=Path(__file__).resolve().parent

def verify(root):
    result={'experimental_validation':'NOT_COMPLETED','meshes':{},'smoke_runs':{}}
    for level,name in [('coarse','smoke-cold'),('medium','mesh-medium'),('fine','mesh-fine')]:
        p=root/name;m=json.loads((p/'mesh_report.json').read_text())
        assert 'Mesh OK' in (p/'log.checkMesh').read_text()
        result['meshes'][level]={'cells':m['cells'],'checkMesh':'passed'}
    for name in ['smoke-cold','smoke-reacting','smoke-radiation']:
        p=root/name;log=(p/'log.simpleSprayFGMFOAM').read_text()
        assert 'FOAM FATAL' not in log and re.search(r'\bEnd\s*$',log)
        result['smoke_runs'][name]={'solver_exit':'normal End','iterations':len(re.findall(r'^Time = ',log,re.M))}
    p=root/'smoke-reacting'
    def wall(f):
        s=f.read_text();s=s[re.search(r'\bwalls\s*\{',s).start():]
        m=re.search(r'value\s+nonuniform List<scalar>\s+(\d+)\s*\((.*?)\)',s,re.S)
        return np.fromstring(m[2],sep=' ')
    a,b=wall(p/'0/T'),wall(p/'3/T');np.testing.assert_allclose(a,b,atol=1e-7,rtol=0)
    result['fixed_wall_temperature']={'faces':len(a),'max_error_K':float(abs(a-b).max())}
    s=(p/'constant/sprayCloudProperties').read_text()
    mass=sum(map(float,re.findall(r'massFlowRate constant ([\deE.+-]+)',s)))
    assert abs(mass-3/3600)<1e-14
    flow=json.loads((p/'benchmark.json').read_text())['inlet_flow_after_scaling_m3_s']
    assert abs(flow-56.7/3600)<1e-12
    result['inlet_integrals']={'air_m3_s':flow,'liquid_kg_s':mass}
    if (root/'manifold/metadata.json').exists():
        meta=json.loads((root/'manifold/metadata.json').read_text())
        statuses={}
        for item in meta['flame_attempts']:statuses[item['status']]=statuses.get(item['status'],0)+1
        result['research_manifold']={'shape':meta['shape'],'attempt_statuses':statuses}
    if (root/'reacting-coarse/benchmark.json').exists():
        result['research_case']=str((root/'reacting-coarse').resolve())
    result['limitations']=['Short smoke runs only; no convergence claim','Ring inlet approximates measured moments, not full joint PDF','Stair-step geometry','Radiation sensitivity uses assumed grey properties']
    (HERE/'verification.json').write_text(json.dumps(result,indent=2))
    print(json.dumps(result,indent=2));return result

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('root',type=Path,nargs='?',default=HERE.parents[2]/'output/NISTmethanolSpray');verify(p.parse_args().root)
