"""Two participating regions, with separate opaque radiating interface sides."""
import shutil
from make_cht_benchmarks import ROOT

source=ROOT/'tutorials/chtRadiation/steady_fgm'
case=ROOT/'tutorials/chtRadiationSolid/steady_fgm'
if case.exists():
    raise FileExistsError(case)
case.mkdir(parents=True)
for folder in ('0','constant','system'):
    shutil.copytree(source/folder,case/folder,ignore=shutil.ignore_patterns('polyMesh'))
shutil.copy2(source/'Allrun',case/'Allrun')
for file in ('radiationProperties','boundaryRadiationProperties'):
    shutil.copy2(case/'constant/gas'/file,case/'constant/wall'/file)
shutil.copy2(case/'0/gas/G',case/'0/wall/G')
for region in ('gas','wall'):
    path=case/'0'/region/'T'
    path.write_text(path.read_text().replace('qr none;', 'qr qr;').replace('qrNbr none;', 'qrNbr qr;'),newline='\n')
path=case/'system/wall/fvSolution'
path.write_text(path.read_text().replace('(U|Zmean','(G|U|Zmean'),newline='\n')
print(case)
