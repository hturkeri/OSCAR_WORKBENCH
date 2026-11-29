"""Run the shipped radiation/EWT examples with their original numerical controls."""
from pathlib import Path
import subprocess,json,sys
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from windows_runtime import NativeRuntime,create_case,pipeline
rt=NativeRuntime();root=ROOT/'output/native-features';root.mkdir(exist_ok=True);results=[]
for name in ('radSteady','radTransient','parcelHeating','ewt'):
    case=create_case(name,root/name);print('TEST',name,flush=True)
    for i,command in enumerate(pipeline(rt,case,mesh=True)):
        with (case/f'log.native-{i}').open('w',encoding='utf-8') as f:
            p=subprocess.run(command,env=rt.environment(),stdout=f,stderr=subprocess.STDOUT,timeout=300,creationflags=subprocess.CREATE_NO_WINDOW)
        if p.returncode:raise RuntimeError(str(case/f'log.native-{i}'))
    results.append({'case':name,'exit':0});(root/'feature-report.json').write_text(json.dumps(results,indent=2));print('PASS',name,flush=True)
print('NATIVE_FEATURES_OK',flush=True)
