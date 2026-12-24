"""Package checked swirler meshes and verify extracted copies."""
from pathlib import Path
import json,shutil,sys,tempfile,zipfile
D=Path(__file__).resolve().parent
sys.path.insert(0,str(D))
import pm_gate
for name in ['wide','wide3']:
    case=D/name
    data=json.loads((case/'repair.json').read_text())
    reference=data['report']
    assert reference['status']=='PASS'
    assert pm_gate.digest(case/'constant/polyMesh')==reference['sha256']
    stem='Swirler_R15_'+str(data['cells'])
    if not (case/'system').exists():shutil.copytree(D.parent/'review7'/name/'system',case/'system')
    (case/'swirler.foam').touch()
    with zipfile.ZipFile(D/(stem+'.zip'),'w',zipfile.ZIP_DEFLATED,compresslevel=2) as archive:
        for f in case.rglob('*'):
            if f.is_file() and f.name!='repair.json':
                archive.write(f,stem+'/'+f.relative_to(case).as_posix())
        for mode in ['basic','full']:
            archive.write(Path(reference['path']).parent/(mode+'.log'),stem+'/checks/'+mode+'.log')
        archive.writestr(stem+'/checks/summary.json',json.dumps({k:reference[k] for k in ['metrics','sets','checks','limits','sha256','status']},indent=2))
    with tempfile.TemporaryDirectory() as td,zipfile.ZipFile(D/(stem+'.zip')) as archive:
        archive.extractall(td)
        result=pm_gate.check(Path(td)/stem,D/'extracted'/name)
        assert result['sha256']==reference['sha256'] and result['status']=='PASS'
        print(stem,'archive PASS',result['metrics'],flush=True)
