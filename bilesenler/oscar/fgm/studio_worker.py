"""Worker operations invoked by the desktop job queue."""
import json
import sys
from dataclasses import asdict
from openfoam_case import CaseOptions,export_case

def main():
    request=json.loads(open(sys.argv[1],encoding='utf-8').read())
    if request['operation']=='export':
        result=export_case(request['source'],request['case'],CaseOptions(**request['options']))
        if request['options'].get('platform')=='windows':
            from pathlib import Path
            import re
            from windows_runtime import NativeRuntime,write_atomic
            control=Path(request['case'])/'system/controlDict'
            old=control.read_text(encoding='utf-8');match=re.search(r'\blibs\s*\((.*?)\)\s*;',old,re.S)
            existing=re.findall(r'"([^"]+)"|([\w.]+)',match[1]) if match else []
            libs=[a or b for a,b in existing]
            libs=list(dict.fromkeys(libs+result['libraries']))
            backup=control.with_name('controlDict.before-fgm-'+__import__('uuid').uuid4().hex)
            write_atomic(backup,old)
            NativeRuntime().dictionary(request['case'],'system/controlDict','libs','('+' '.join('"'+x+'"' for x in libs)+')')
        print(json.dumps(result,ensure_ascii=False,indent=2,default=str))
    else:raise ValueError('Bilinmeyen işlem')
