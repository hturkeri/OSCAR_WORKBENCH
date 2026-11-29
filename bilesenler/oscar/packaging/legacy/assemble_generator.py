"""Bundle generator dependency licenses and provenance; no solver runtime."""
from pathlib import Path
import hashlib,json,platform,subprocess,sys
from importlib.metadata import version
root=Path(__file__).resolve().parents[1]
dest=root/'dist/FGMPDFGenerator'
subprocess.run([sys.executable,str(root/'packaging/collect_licenses.py'),str(dest/'licenses')],check=True)
# A clean PyInstaller COLLECT must contain no native solver runtime or sources.
assert not (dest/'sources').exists()
assert not (dest/'_internal/runtime').exists()
old=json.loads((root/'packaging/generator-4.2.0-files.json').read_text())
new={p.relative_to(dest).as_posix() for p in dest.rglob('*') if p.is_file()}
assert not any(Path(p).name.lower() in ('libopenfoam.dll','libfgmtable.dll','reactingfgmfoam.exe','mpiexec.exe') for p in new)
obsolete=[p for p in old if p not in new and (p.startswith('_internal/') or p.startswith('sources/'))]
lines=['[InstallDelete]']
for name in obsolete:
    assert '..' not in Path(name).parts and not Path(name).is_absolute()
    lines.append('Type: files; Name: "{app}\\'+name.replace('/', '\\')+'"')
(root/'packaging/generator-obsolete.iss').write_text('\n'.join(lines)+'\n',encoding='utf-8')
info={'version':'4.3.0','admin_required':False,'WSL_required':False,'solver_runtime_included':False,'source_archives_included':False,'Python':platform.python_version(),
      'packages':{n:version(n) for n in ('cantera','numpy','scipy','matplotlib','PySide6','pyinstaller')},
      'example':{p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in (root/'examples/SK54').iterdir() if p.is_file()}}
info['defaults']={'flamelet_shape':[32,101,11],'pdf_shape':[32,10,101,11],'progress':'CO:1,CO2:1','pdf_mean_grid_mode':'exact'}
info['source_policy']={'endpoints':'zero-at-c0-c1','enthalpy':'adiabatic-volumetric-frozen'}
info['case_editor']={'case_folder_import':True,'editable_fields':['T','U','p','k','epsilon'],'nonuniform_profiles':'literal dictionary','backup_on_save':True}
info['source_sha256']={name:hashlib.sha256((root/name).read_bytes()).hexdigest() for name in ('fgm.py','pdf_table.py','generator_gui.py','fgm_workflow.py','generator_policy_check.py','case_import.py','field_boundary.py','generator_boundary_ui.py','generator_turbulence_ui.py','case_boundary.py')}
(dest/'build-info.json').write_text(json.dumps(info,indent=2),encoding='utf-8')
print('Generator release assembled.')
