from pathlib import Path
import ctypes, json, os, subprocess, time
root=Path(__file__).resolve().parents[1]; (root/'output').mkdir(exist_ok=True); target=root/'output/installed-full-test'
assert not ctypes.windll.shell32.IsUserAnAdmin(), 'Test must run without administrator rights'
installer=root/'release/OSCAR-CFD-v2106-Setup-x64.exe'
report={'administrator':False,'checks':[]}
def run(name,args,env=None,timeout=600):
    p=subprocess.run(list(map(str,args)),env=env,capture_output=True,text=True,errors='replace',timeout=timeout,creationflags=subprocess.CREATE_NO_WINDOW)
    (root/'output'/('full-setup-'+name+'.log')).write_text(p.stdout+p.stderr,encoding='utf-8')
    assert p.returncode==0,(name,p.returncode,p.stderr[-1000:])
    report['checks'].append(name)
run('install',[installer,'/VERYSILENT','/SUPPRESSMSGBOXES','/NORESTART','/NOICONS',f'/DIR={target}',f'/LOG={root / "output/full-setup-inno.log"}'])
env=os.environ.copy();env['PATH']=str(Path(env['SYSTEMROOT'])/'System32')+';'+env['SYSTEMROOT'];env.pop('PYTHONHOME',None);env.pop('PYTHONPATH',None)
py=target/'runtime/python/python.exe'; engine=target/'_internal/foamstudio/fgmengine'
run('fgm-dependencies',[py,engine/'foamstudio_fgm.py','--engine',engine,'check'],env)
run('fgm-command',[py,engine/'fgm.py','--help'],env)
run('pdf-command',[py,engine/'pdf_table.py','--help'],env)
gui_env=env.copy()
foam=target/'runtime/windows';env['PATH']=str(foam/'bin')+';'+str(foam/'mpi/bin')+';'+env['PATH']
env.update(WM_PROJECT_DIR=str(foam),WM_PROJECT_VERSION='v2106',FOAM_ETC=str(foam/'etc'),FOAM_LIBBIN=str(foam/'bin'),FOAM_USER_LIBBIN=str(foam/'bin'))
run('solver',[foam/'bin/simpleSprayFGMFOAM.exe','-help'],env)
run('mpi',[foam/'mpi/bin/mpiexec.exe','-n','2',str(foam/'bin/simpleSprayFGMFOAM.exe'),'-help'],env)
import zipfile
with zipfile.ZipFile(target/'sources/OSCAR-CFD-sources.zip') as archive:
    assert 'OSCARCFD/openfoam/sources/OpenFOAM-v2106-sources.tar.gz' in archive.namelist()
    assert 'OSCARCFD/fgm/openfoam/src/fgmLagrangian/ConeInjection.C' in archive.namelist()
report['checks'].append('OpenFOAM and FGM sources')
# Exercise the frozen HDF5 worker using a self-contained synthetic volume mesh.
import sys
from uuid import uuid4
sys.path.insert(0, str(root/'GUI'))
sys.path.insert(0, str(root/'GUI/tests'))
from test_fluent_h5_converter import fixture
hdf_case = root/'output'/('setup-hdf5-'+uuid4().hex[:8])
hdf_case.mkdir()
hdf_input = hdf_case/'input.msh.h5'
fixture(hdf_input)
run('hdf5-dependencies', [py, '-c', 'import h5py; print(h5py.__version__)'], gui_env)
run('fluent-h5', [target/'FoamStudio.exe', '--fluent-h5-worker', hdf_input,
                 '--case', hdf_case, '--log', hdf_case/'worker.log'], gui_env)
hdf_report = json.loads((hdf_case/'constant/polyMesh/conversion.json').read_text())
assert hdf_report['cells'] == 2 and hdf_report['points'] == 5
assert abs(hdf_report['total_volume_m3'] - 1e-9/3) < 1e-20
report['checks'].append('Frozen Fluent HDF5 conversion and metre scaling')
# Validate translation and rotation through the installed frozen converter/runtime.
from test_periodic import periodic_fixture
from foamstudio.core import cyclic, polymesh
from foamstudio.core.casewriter import CaseWriter
from foamstudio.core.model import CaseModel
for rotational in (False, True):
    label='rotation' if rotational else 'translation'
    case=root/'output'/('setup-cyclic-'+label+'-'+uuid4().hex[:8]);case.mkdir()
    source=case/'periodic.msh.h5';periodic_fixture(source,rotational,one_sided=True)
    run('cyclic-'+label,[target/'FoamStudio.exe','--fluent-h5-worker',source,'--case',case,'--log',case/'worker.log'],gui_env)
    writer=CaseWriter(CaseModel(),case);writer.write_all(write_fields=True)
    run('cyclic-check-'+label,[foam/'bin/checkMesh.exe','-case',case],env)
    assert 'Mesh OK.' in (root/'output'/('full-setup-cyclic-check-'+label+'.log')).read_text()
    patches=polymesh.read_boundary(case);first=next(p for p in patches if p.type=='cyclic')
    e=first.entries
    attrs=cyclic.settings(str(e['transform']),e.get('separationVector','(0 0 0)'),e.get('rotationAxis','(0 0 1)'),e.get('rotationCentre','(0 0 0)'),float(e['matchTolerance']))
    stage=case/'.cyclic-installed'
    cyclic.prepare_case(case,stage,first.name,e['neighbourPatch'],attrs)
    run('cyclic-create-'+label,[foam/'bin/createPatch.exe','-overwrite','-case',stage],env)
    run('cyclic-created-check-'+label,[foam/'bin/checkMesh.exe','-case',stage],env)
    assert 'Mesh OK.' in (root/'output'/('full-setup-cyclic-created-check-'+label+'.log')).read_text()
    cyclic.check_result(stage,first.name,e['neighbourPatch'])
report['checks'].append('Installed translational/rotational cyclic conversion and createPatch geometry')
p=subprocess.Popen([str(target/'FoamStudio.exe'),'--no-launcher'],env=gui_env)
time.sleep(15)
assert p.poll() is None,'GUI exited during startup'
# Stop only the newly spawned verification process.
p.terminate()
p.wait(timeout=30)
report['checks'].append('GUI startup')
report['passed']=True
(root/'output/full-setup-verification.json').write_text(json.dumps(report,indent=2))
print(json.dumps(report))

