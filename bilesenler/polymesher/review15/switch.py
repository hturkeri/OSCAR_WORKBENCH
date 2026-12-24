"""Install/undo the local .bat launcher only. Preserve original bytes and user edits."""
from pathlib import Path
import os,sys,hashlib,shutil,tempfile
D=Path(__file__).resolve().parent
def activate(root,mode):
    launcher=root/'run.bat'
    backup=root/'run_Orijinal.bat'
    script=b'@echo off\r\n"%~dp0review15\\PolyMesher_Kalite.cmd" %*\r\n'
    old=launcher.read_bytes()
    if mode=='on':
        if old==script:return
        if not (root/'review15/PolyMesher_Kalite.cmd').is_file():raise RuntimeError('Missing release')
        if backup.exists():
            if backup.read_bytes()!=old:raise RuntimeError('Backup conflict')
        else:
            with backup.open('xb') as f:f.write(old)
        new=script
    elif mode=='off':
        if old!=script:raise RuntimeError('No active review15 launcher, refusing to overwrite')
        new=backup.read_bytes()
    else:raise ValueError('on | off')
    with tempfile.NamedTemporaryFile(dir=root,delete=False) as out:out.write(new)
    if launcher.read_bytes()!=old:raise RuntimeError('Launcher changed')
    os.replace(out.name,launcher)
    print(mode,launcher,hashlib.sha256(old).hexdigest(),'->',hashlib.sha256(new).hexdigest())
if __name__=='__main__':activate(D.parent,sys.argv[1])
