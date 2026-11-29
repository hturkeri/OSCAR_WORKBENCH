"""Solve one reactive Z node with each flame model using the frozen worker."""
from pathlib import Path
import json,subprocess,sys
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from fgm import Config
from dataclasses import asdict
root=ROOT/'output/frozen-reactive-check';root.mkdir(exist_ok=True)
exe=ROOT/'dist/FGMStudio/FGMWorker.exe'
for kind in ('free','counterflow-premixed'):
    cfg=Config(z_count=3,c_count=7,defect_number=3,max_cpu=2,flame_type=kind,flame_timeout=90,slope=.15,curve=.25)
    path=root/(kind+'.json');path.write_text(json.dumps(asdict(cfg)))
    cmd=[str(exe),'fgm.py','--config',str(path),'--output',str(root/kind),'--overwrite']
    with (root/(kind+'.log')).open('w',encoding='utf-8') as log:
        subprocess.run(cmd,stdout=log,stderr=subprocess.STDOUT,check=True,timeout=240)
    metadata=json.loads((root/kind/'metadata.json').read_text())
    assert metadata['flames'],metadata
    print('PASS',kind,'flames',len(metadata['flames']),flush=True)
cmd=[str(exe),'pdf_table.py',str(root/'free'),'--output',str(root/'pdf'),'--mean-count','5','--segregations','0,0.5,1','--max-cpu','2','--overwrite']
with (root/'pdf.log').open('w',encoding='utf-8') as log:subprocess.run(cmd,stdout=log,stderr=subprocess.STDOUT,check=True,timeout=90)
print('FROZEN_REACTIVE_TABLES_OK',flush=True)
