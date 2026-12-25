"""End-to-end checks using copies of real cases and both checkMesh modes."""
import sys, json, tempfile, shutil
from pathlib import Path
root=Path(__file__).resolve().parent
sys.path.insert(0,str(root))
from stage_repair import check_stage, pm_gate

def check_copy(src, name):
    with tempfile.TemporaryDirectory() as tmp:
        out=Path(tmp)/'foamCase'
        shutil.copytree(src,out)
        mesh=out/'constant/polyMesh'
        side=out/'duzlem_parcalar.json'
        if not side.exists():side.write_text('{}')
        original=side.read_bytes()
        digest=pm_gate.digest(mesh)
        r=check_stage(out,Path(tmp)/'mesh_checks')
        assert r['status']=='PASS',r['reasons']
        assert pm_gate.digest(mesh)==r['sha256']==pm_gate.digest(root/name/'constant/polyMesh')
        assert r['sha256']!=digest and not side.exists()
        folder=Path(r['original']).parent
        assert pm_gate.digest(folder/'original_polyMesh')==digest
        assert (folder/side.name).read_bytes()==original
        if name.startswith('wide'):
            from test_profiles import verify_mesh
            verify_mesh(src,out,json.loads((root/name/'repair.json').read_text()))
        print('stage verified',name,r['status'],r['sha256'],flush=True)

if __name__=='__main__':
    for name in sys.argv[1:] or ['boru','wide','wide3']:
        if name not in ('boru','wide','wide3','box'):raise ValueError(name)
        check_copy(root/'run'/(name+'Case'),name)
