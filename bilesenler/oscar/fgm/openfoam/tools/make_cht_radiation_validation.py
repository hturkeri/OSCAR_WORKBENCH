"""Radiating real-table spray and reacting-gas integration cases."""
import shutil
from make_cht_radiation import add_radiation
from make_cht_benchmarks import ROOT

for name in ('methanolSprayWall','reactingGasWall'):
    source=ROOT/'tutorials/chtValidation'/name
    case=ROOT/'tutorials/chtRadiationValidation'/name
    if case.exists():
        raise FileExistsError(case)
    case.mkdir(parents=True)
    for folder in ('0','constant','system'):
        shutil.copytree(source/folder,case/folder,
                        ignore=shutil.ignore_patterns('polyMesh'))
    for file in ('Allrun','initial_state.json'):
        shutil.copy2(source/file,case/file)
    add_radiation(case)
    if name=='reactingGasWall':
        path=case/'system/controlDict'
        path.write_text(path.read_text().replace('nCouplingCorrectors 4;',
                                                'nCouplingCorrectors 20;'),newline='\n')
    print(case)
