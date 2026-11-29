"""Stage only inputs; never distribute generated solution folders."""
from pathlib import Path
import shutil
import sys
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from windows_runtime import native_text
sources={'sandia':'SandiaD','spray':'methanolSpray','aachen':'aachenBombFGM',
         'chtSpray':'chtValidation/methanolSprayWall','chtReacting':'chtValidation/reactingGasWall',
         'radSteady':'chtRadiation/steady_fgm','radTransient':'chtRadiation/transient_fgm',
         'parcelHeating':'parcelRadiationValidation/heating','ewt':'enhancedWallTreatment/coarse'}
for name,source in sources.items():
    dest=ROOT/'case_templates/native'/name
    for part in ('0','constant','system'):
        src=ROOT/'openfoam/tutorials'/source/part
        for p in src.rglob('*'):
            if not p.is_file() or 'polyMesh' in p.parts or p.name.endswith(('.bak','.orig')):continue
            q=dest/part/p.relative_to(src);q.parent.mkdir(parents=True,exist_ok=True)
            try:q.write_text(native_text(p.read_text(encoding='utf-8')),encoding='utf-8',newline='\n')
            except UnicodeDecodeError:shutil.copy2(p,q)
    print(name)
