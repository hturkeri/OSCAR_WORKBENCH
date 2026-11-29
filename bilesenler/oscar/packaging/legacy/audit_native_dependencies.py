"""Check the PE architecture and import closure without executing any binary."""
from pathlib import Path
import json,sys
import pefile
ROOT=Path(__file__).resolve().parents[1];runtime=ROOT/'runtime/windows'
files=list((runtime/'bin').glob('*'))+list((runtime/'mpi/bin').glob('*'))
available={p.name.lower() for p in files}|{p.name.lower() for p in Path('C:/Windows/System32').glob('*.dll')}
missing=[];report={}
for path in files:
    if path.suffix.lower() not in ('.exe','.dll'):continue
    pe=pefile.PE(str(path),fast_load=True)
    assert pe.FILE_HEADER.Machine==0x8664,path
    pe.parse_data_directories(directories=[1])
    imports=[e.dll.decode() for e in getattr(pe,'DIRECTORY_ENTRY_IMPORT',[])]
    report[path.relative_to(runtime).as_posix()]=imports
    for name in imports:
        if name.lower() not in available and not name.lower().startswith(('api-ms-','ext-ms-')):missing.append((path.name,name))
result={'native_x64_files':len(report),'missing_imports':missing,'imports':report}
(ROOT/'output/native-dependencies.json').write_text(json.dumps(result,indent=2));assert not missing,missing
print('NATIVE_DEPENDENCIES_OK',len(report))
