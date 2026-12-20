"""Adapt a copied OpenCFD v2412 Aachen bomb tutorial to transient FGM.

Keeps original geometry, injector time profile, droplet models and conditions.
Rewrites FGM fields and numerical dictionaries. Run from project root.
"""
from pathlib import Path
import argparse
import json
import re
import shutil
import cantera as ct
from prepare_spray_thermo import prepare


def make(case):
    case=Path(case);reference=case/'reference';reference.mkdir(exist_ok=True)
    for file in ('constant/sprayCloudProperties','constant/thermophysicalProperties','system/controlDict','system/fvSchemes','system/fvSolution'):
        saved=reference/Path(file).name
        if not saved.exists():shutil.copy2(case/file,saved)
    cfg=json.loads((case/'constant/tableMetadata.json').read_text())['source_metadata']['config']
    gas=ct.Solution(cfg['mechanism']);gas.TPY=800,5e6,{'O2':.234,'N2':.766};ha=gas.enthalpy_mass
    if cfg['fuel']!='C7H16:1' or cfg['pressure']!=5e6:
        raise ValueError('Aachen requires C7H16 and 5 MPa table')
    def write(relative,text,kind='dictionary'):
        p=case/relative;p.parent.mkdir(parents=True,exist_ok=True)
        p.write_text(f'FoamFile {{ version 2.0; format ascii; class {kind}; object {p.name}; }}\n'+text+'\n',encoding='utf-8',newline='\n')
    def scalar(name,dims,value,typ='zeroGradient'):
        write('0/'+name,f'dimensions [{dims}];\ninternalField uniform {value};\nboundaryField {{ walls {{ type {typ}; value uniform {value}; }} }}','volScalarField')
    (case/'0').mkdir(exist_ok=True)
    for name in ('U','p','k','epsilon','nut','alphat'):
        shutil.copy2(case/'0.orig'/name,case/'0'/name)
    for name in ('Zmean','Zvar','C'):scalar(name,'0 0 0 0 0 0 0',0)
    scalar('ha','0 2 -2 0 0 0 0',f'{ha:.17g}')
    scalar('T','0 0 0 1 0 0 0',800,'calculated')
    scalar('Ydefault.carrier','0 0 0 0 0 0 0',f'{1/gas.n_species:.17g}','calculated')
    write('constant/thermophysicalProperties','referencePressure 5e6; relativePressureTolerance .05; dpdt yes;\nliquids { C7H16; } solids {}')
    write('constant/fgmProperties','table "constant/fgmTable"; Sct .7; varianceDissipation 2;')
    s=(reference/'sprayCloudProperties').read_text().replace('cellValueSourceCorrection on','cellValueSourceCorrection off')
    s=re.sub(r'(\bRosinRammlerDistribution\s*\{[^{}]*?)\blambda(?=\s)', r'\1d', s)
    s=s.replace('Cp              cell;','Cp              cell;\n        fgm_cp_J_kg_K cell;').replace('kappa           cell;','kappa           cell;\n        fgm_lambda_W_m_K cell;')
    (case/'constant/sprayCloudProperties').write_text(s,encoding='utf-8',newline='\n')
    s=(reference/'controlDict').read_text().replace('application     sprayFoam;','application     sprayFGMFoam;').replace('writeFormat     binary;','writeFormat     ascii;').replace('writePrecision  6;','writePrecision  12;')
    s=s.replace('maxCo           0.1;','maxCo           0.1;\nmaxDeltaT       2.5e-6;')
    (case/'system/controlDict').write_text(s,encoding='utf-8',newline='\n')
    # Conservative unbounded upwind is used: bounded divergence introduces a
    # mass-source correction that would need matching scalar-source treatment.
    scheme=Path('openfoam/tutorials/SandiaD/system/fvSchemes').read_text()
    (case/'system/fvSchemes').write_text(scheme,encoding='utf-8',newline='\n')
    sol=Path('openfoam/tutorials/SandiaD/system/fvSolution').read_text()
    (case/'system/fvSolution').write_text(sol,encoding='utf-8',newline='\n')
    (case/'Allrun').write_text('''#!/bin/bash
set -eo pipefail
cd "$(dirname "$0")"
source ../../env.sh || exit 1
oscar_require_tools blockMesh checkMesh sprayFGMFoam || exit 1
blockMesh > log.blockMesh 2>&1
checkMesh > log.checkMesh 2>&1
sprayFGMFoam > log.sprayFGMFoam 2>&1
''',encoding='utf-8',newline='\n')
    prepare(case/'constant')
    (case/'fgm_case_report.json').write_text(json.dumps(dict(
        source='OpenCFD v2412 sprayFoam/aachenBomb',fuel='C7H16',pressure_Pa=5e6,
        gas_temperature_K=800,liquid_temperature_K=320,initial_ha_J_kg=ha,
        oxidizer_mass_fractions={'O2':.234,'N2':.766},injected_mass_kg=6e-6,
        injection_duration_s=.00125,original_cells=41*41*100,
        chemistry='Original 5 species / 1 irreversible global reaction, NASA thermo retained',
        changes=['PDF beta-Z/delta-c/delta-eta closure','Le=1 laminar generation',
                 'Cantera collision transport replaces stock common Sutherland law',
                 'cellValueSourceCorrection disabled; table closure handles carrier state',
                 'absolute p formulation on static mesh, two outer PIMPLE correctors',
                 'absolute enthalpy instead of sensible enthalpy'],
        limitations='Fixed 5 MPa chemistry table; solver aborts beyond 5% pressure deviation. No autoignition validation.'),indent=2)+'\n',encoding='utf-8')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('case',type=Path)
    make(parser.parse_args().case)
