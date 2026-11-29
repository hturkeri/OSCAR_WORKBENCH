"""Install the real artifact under a standard user, test it, then uninstall it.

The isolated test AppId and /NOICONS keep an existing user installation intact.
"""
from pathlib import Path
from datetime import datetime
import ctypes,hashlib,json,os,subprocess,sys
ROOT=Path(__file__).resolve().parents[1]
stamp=datetime.now().strftime('%Y%m%d-%H%M%S')
out=ROOT/'output'/('install-verification-'+stamp);out.mkdir(parents=True)
target=out/'FGM Studio';installer=ROOT/'release/FGMStudio-2.1.0-Setup-x64.exe'
assert not ctypes.windll.shell32.IsUserAnAdmin(),'Run installation verification without elevation'
env=os.environ.copy();windows=env.get('SYSTEMROOT',r'C:\Windows');env['PATH']=os.pathsep.join([os.path.join(windows,'System32'),windows])
(out/'temp').mkdir();env['TEMP']=env['TMP']=str(out/'temp')
report={'installer':str(installer),'sha256':hashlib.sha256(installer.read_bytes()).hexdigest(),
        'elevated':False,'runtime_PATH':env['PATH'],'installation_path':str(target),'checks':[]}
# Some Inno configurations ignore /NOICONS with the group page disabled.
# Preserve shortcut bytes even if a previous application version is installed.
desktop=ctypes.create_unicode_buffer(32768)
ctypes.windll.shell32.SHGetFolderPathW(None,0x10,None,0,desktop)
links=[Path(desktop.value)/'FGM Studio.lnk',Path(env['APPDATA'])/'Microsoft/Windows/Start Menu/Programs/FGM Studio.lnk']
before={p:(p.read_bytes() if p.exists() else None) for p in links}
def run(label,command,timeout=180):
    print(label,flush=True)
    with (out/(label+'.log')).open('w',encoding='utf-8') as log:
        p=subprocess.run(list(map(str,command)),cwd=out,env=env,stdout=log,stderr=subprocess.STDOUT,
                         creationflags=subprocess.CREATE_NO_WINDOW,timeout=timeout)
    if p.returncode:raise RuntimeError(f'{label}: exit {p.returncode}; {out/(label+".log")}')
    report['checks'].append({'name':label,'exit_code':p.returncode})
try:
    run('install',[installer,'/VERYSILENT','/SUPPRESSMSGBOXES','/NORESTART','/NOICONS','/TestInstall=1',f'/DIR={target}',f'/LOG={out/"setup.log"}'],300)
    worker=target/'FGMWorker.exe';assert worker.is_file()
    run('frozen-dependencies',[worker,'--self-test'])
    run('native-solvers',[worker,'--native-test','--output',out/'cases','--mpi'],600)
    run('desktop-vtk',[target/'FGMStudio.exe','--ui-test',out/'ui','--case',out/'cases/sandia-cpu1'])
    assert json.loads((out/'ui/ui-result.json').read_text())['passed']
    from dataclasses import asdict
    sys.path.insert(0,str(ROOT))
    from fgm import Config
    cfg=out/'flame.json';cfg.write_text(json.dumps(asdict(Config(z_count=3,c_count=7,defect_number=3,max_cpu=2,flame_timeout=90,slope=.15,curve=.25))))
    run('reactive-flame',[worker,'fgm.py','--config',cfg,'--output',out/'manifold'],240)
    assert json.loads((out/'manifold/metadata.json').read_text())['flames']
    run('parallel-pdf',[worker,'pdf_table.py',out/'manifold','--output',out/'pdf','--mean-count','5','--segregations','0,0.5,1','--max-cpu','2'])
    assert target.resolve().is_relative_to((ROOT/'output').resolve())
    run('uninstall',[target/'unins000.exe','/VERYSILENT','/SUPPRESSMSGBOXES','/NORESTART'])
    report['passed']=True
except Exception as e:
    report['passed']=False;report['error']=str(e);raise
finally:
    for p,data in before.items():
        if data is not None:p.write_bytes(data)
        elif p.exists():p.unlink()
    (out/'installation-report.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    (ROOT/'release/FGMStudio-2.1.0-installation-report.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
print('INSTALLATION_VERIFIED',out,flush=True)
