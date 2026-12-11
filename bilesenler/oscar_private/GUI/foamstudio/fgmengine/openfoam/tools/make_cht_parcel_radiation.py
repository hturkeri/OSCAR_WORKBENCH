"""Active evaporation + CHT + two-way parcel P1 radiation integration."""
import shutil
from make_cht_benchmarks import ROOT
from make_parcel_radiation_cases import radiation_dictionary

for name,enabled in [('methanolSprayWall',True),('methanolSprayWallNoParcelRadiation',False)]:
    source=ROOT/'tutorials/chtRadiationValidation/methanolSprayWall'
    case=ROOT/'tutorials/chtParcelRadiation'/name
    if case.exists():raise FileExistsError(case)
    case.mkdir(parents=True)
    for part in ('0','constant','system'):
        shutil.copytree(source/part,case/part,ignore=shutil.ignore_patterns('polyMesh'))
    for part in ('Allrun','initial_state.json'):
        shutil.copy2(source/part,case/part)
    (case/'constant/gas/radiationProperties').write_text(
        'FoamFile { version 2.0; format ascii; class dictionary; object radiationProperties; }\n'+radiation_dictionary(),newline='\n')
    path=case/'constant/gas/sprayCloudProperties'
    text=path.read_text().replace('radiation off;', 'radiation on;' if enabled else 'radiation off;')
    text=text.replace('h semiImplicit .5;', 'h semiImplicit 1;').replace('radiation explicit .5;', 'radiation explicit 1;')
    text=text.replace('p cell;', 'p cell; G cell;').replace('Cp0 2500;', 'Cp0 2500; epsilon0 .8; f0 1;')
    path.write_text(text,newline='\n')
    print(case)
