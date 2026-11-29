"""Back up the main case and promote tested inputs, with a fresh 0..2000 run."""
from pathlib import Path
import datetime,hashlib,json,shutil,subprocess,sys
ROOT=Path(__file__).resolve().parents[3];sys.path.insert(0,str(ROOT))
from windows_runtime import NativeRuntime
base=(ROOT/'output/SydneyEtF6').resolve()
source=(base/'axisymmetric2D-co-co2-stabilized').resolve()
target=(base/'axisymmetric2D').resolve()
stamp=datetime.datetime.now().strftime('%Y%m%d-%H%M%S')
backup=(base/('axisymmetric2D-backup-'+stamp)).resolve()
stage=(base/('.axisymmetric2D-promotion-'+stamp)).resolve()
for path in (source,target,backup,stage):
    assert path.parent==base and path.is_relative_to(ROOT.resolve())
assert target.is_dir() and not backup.exists() and not stage.exists()
validation=json.loads((source/'strict_validation.json').read_text())
assert validation['passed_20_iterations']
stage.mkdir()
for name in ('0','constant','system','reference'):
    shutil.copytree(source/name,stage/name)
for name in ('case_summary.json','table_audit.json','STRICT_C_FIX.txt'):
    shutil.copy2(source/name,stage/name)
(stage/'SydneyEtF6.foam').touch()
evidence=stage/'validation_from_test';evidence.mkdir()
for name in ('strict_validation.json','rerun_report.json','execution.json','log.simpleSprayFGMFOAM'):
    shutil.copy2(source/name,evidence/name)
rt=NativeRuntime()
rt.dictionary(stage,'system/controlDict','endTime',2000)
rt.dictionary(stage,'system/controlDict','startFrom','startTime')
rt.dictionary(stage,'system/controlDict','startTime',0)
digest=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
for folder in ('0','constant'):
    for path in (source/folder).rglob('*'):
        if path.is_file():assert digest(path)==digest(stage/path.relative_to(source)),path
assert digest(source/'system/fvSolution')==digest(stage/'system/fvSolution')
assert digest(source/'system/fvSchemes')==digest(stage/'system/fvSchemes')
report={'main_case':str(target),'backup':str(backup),'tested_source':str(source),
        'endTime':2000,'startTime':0,'startFrom':'startTime','writeInterval':1,
        'copied_inputs_hash_verified':True,'old_solution_times_copied':False,'CFD_started':False}
summary=json.loads((stage/'case_summary.json').read_text())
summary['current_table_CFD_run']='Identical inputs passed 20 iterations in stabilized case; main case reset to time 0, endTime 2000, not started.'
(stage/'case_summary.json').write_text(json.dumps(summary,indent=2))
(stage/'README.txt').write_text('Sydney EtF6 / Experiment B — güncel ana case\n'
    'C = Y_CO + Y_CO2. PDF: 36 x 17 x 41 x 7.\n'
    'c=0 ve c=1 kaynakları sıfır; iç kaynaklar eta boyunca adyabatik değerde sabit.\n'
    'C ve Zvar denklem gevşetmesi 0.1; C kırpması veya tolerans artırımı yok.\n'
    '0 başlangıç alanları başarılı testten kopyalandı. startFrom=startTime, startTime=0, endTime=2000.\n'
    'Başarılı test ayarı writeInterval=1 korundu. Hesap başlatılmadı.\n'
    'Eski sayısal zaman klasörleri buraya taşınmadı; tam eski case yedekte.\n'
    '20 iterasyon kanıtları validation_from_test içinde; 2000 iterasyon doğrulanmış değildir.\n'
    'Kaynaklar/varsayımlar ve yeniden üretim: STRICT_C_FIX.txt.\n',encoding='utf-8')
# All absolute move targets above were resolved and checked within the workspace.
shutil.move(str(target),str(backup))
try:shutil.move(str(stage),str(target))
except BaseException:
    shutil.move(str(backup),str(target));raise
with (target/'log.checkMesh').open('w') as log:
    r=subprocess.run(rt.command('checkMesh',target),env=rt.environment(),stdout=log,stderr=subprocess.STDOUT)
report['checkMesh_returncode']=r.returncode
report['mesh_ok']='Mesh OK.' in (target/'log.checkMesh').read_text()
(target/'promotion_report.json').write_text(json.dumps(report,indent=2))
assert report['mesh_ok'] and r.returncode==0
print(json.dumps(report,indent=2))
