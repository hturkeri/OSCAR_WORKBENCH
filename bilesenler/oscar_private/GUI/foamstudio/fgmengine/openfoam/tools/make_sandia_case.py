"""Prepare a coarse axisymmetric RANS Sandia D case on a PURE CH4/air Z basis.

Experimental source: TNF SandiaPilotDoc21.pdf, June 2007, pages 3-5.
Uniform bulk velocities and estimated turbulence replace measured inlet profiles.
Dry coflow approximation; this is a runnable tutorial, not a validated benchmark.
"""
from pathlib import Path
import argparse
import json
import math
import numpy as np
import cantera as ct
from table_query import Table

def header(name,cls='dictionary'):
    return f'FoamFile\n{{ version 2.0; format ascii; class {cls}; object {name}; }}\n'

def write(path,text):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(text,encoding='utf-8',newline='\n')

def inlet_states(config):
    gas=ct.Solution(config['mechanism']);p=config['pressure']
    fuel,oxid=config['fuel'],config['oxidizer']
    weights=dict(term.split(':') for term in config['progress'].split(','))
    pilot={'N2':.7342,'O2':.0540,'O':7.47e-4,'H2':1.29e-4,'H':2.48e-5,
           'H2O':.0942,'CO':.00407,'CO2':.1098,'OH':.0028,'NO':4.8e-6}
    result={}
    for name,T,composition,basis,U in [('jet',294.,'CH4:.25,O2:.1575,N2:.5925','X',49.6),
            ('pilot',1880.,pilot,'Y',11.4),('coflow',291.,oxid,'X',.9)]:
        if basis=='X':gas.TPX=T,p,composition
        else:gas.TPY=T,p,composition
        result[name]=dict(T=T,U=U,Z=float(gas.mixture_fraction(fuel,oxid)),
            C=float(sum(float(w)*gas[name].Y[0] for name,w in weights.items())),ha=float(gas.enthalpy_mass))
    return result

def make_case(case,nx=120):
    case=Path(case);meta=json.loads((case/'constant/tableMetadata.json').read_text())
    cfg=meta['source_metadata']['config']
    gas=ct.Solution(cfg['mechanism']);gas.TPX=300,cfg['pressure'],cfg['fuel']
    if gas['CH4'].X[0]<1-1e-10:raise ValueError('Sandia tutorial requires PURE CH4 fuel coordinate')
    states=inlet_states(cfg);tab=Table(case/'constant/table.npz')
    for name,state in states.items():
        if name in ('jet','pilot') and not np.any(abs(tab.axes[0]-state['Z'])<1e-12):
            raise ValueError(f'Add {name} Z={state["Z"]} to PDF extra_means before preparing case')
        q,v=tab.query(state['Z'],0,state['C'],state['ha'])
        state.update(c=q[2],eta=q[3],table_T=float(v[tab.names.index('T_K')]),
                     h_residual=state['ha']-float(v[tab.names.index('h_J_kg')]),
                     C_residual=state['C']-float(v[tab.names.index('C')]))
        if abs(state['h_residual'])>1 or abs(state['C_residual'])>1e-5:
            raise ValueError(f'{name} inlet outside table: {state}')
    write(case/'inlet_report.json',json.dumps(states,indent=2))
    p=cfg['pressure']
    write(case/'constant/thermophysicalProperties',header('thermophysicalProperties')+
          f'referencePressure {p};\nrelativePressureTolerance 0.05;\ndpdt yes;\n')
    write(case/'constant/fgmProperties',header('fgmProperties')+'table "constant/fgmTable";\nSct 0.7;\nvarianceDissipation 2.0;\n')
    write(case/'constant/turbulenceProperties',header('turbulenceProperties')+
          'simulationType RAS;\nRAS { RASModel kEpsilon; turbulence on; printCoeffs on; }\n')
    write(case/'constant/MRFProperties',header('MRFProperties'))
    write(case/'system/controlDict',header('controlDict')+'''application reactingFGMFoam;
startFrom startTime; startTime 0; stopAt endTime; endTime 0.2;
deltaT 1e-6; adjustTimeStep yes; maxCo 0.3; maxDeltaT 1e-4;
writeControl adjustableRunTime; writeInterval 0.01; purgeWrite 0;
writeFormat ascii; writePrecision 12; writeCompression off;
timeFormat general; timePrecision 10; runTimeModifiable true;
''')
    write(case/'system/fvSchemes',header('fvSchemes')+'''ddtSchemes { default Euler; }
gradSchemes { default Gauss linear; }
divSchemes
{
 default none;
 div(phi,U) Gauss upwind;
 div(phi,Zmean) Gauss upwind;
 div(phi,Zvar) Gauss upwind;
 div(phi,C) Gauss upwind;
 div(phi,ha) Gauss upwind;
 div(phi,K) Gauss upwind;
 div(phi,k) Gauss upwind;
 div(phi,epsilon) Gauss upwind;
 div(((rho*nuEff)*dev2(T(grad(U))))) Gauss linear;
}
laplacianSchemes { default Gauss linear corrected; }
interpolationSchemes { default linear; }
snGradSchemes { default corrected; }
wallDist { method meshWave; }
''')
    write(case/'system/fvSolution',header('fvSolution')+'''solvers
{
 p { solver GAMG; tolerance 1e-8; relTol 0.01; smoother GaussSeidel; }
 pFinal { $p; relTol 0; }
 "(U|Zmean|Zvar|C|ha|k|epsilon|rho)"
 { solver smoothSolver; smoother symGaussSeidel; tolerance 1e-9; relTol 0.05; }
 "(U|Zmean|Zvar|C|ha|k|epsilon|rho)Final"
 { solver smoothSolver; smoother symGaussSeidel; tolerance 1e-9; relTol 0; }
}
PIMPLE { momentumPredictor yes; nOuterCorrectors 2; nCorrectors 2; nNonOrthogonalCorrectors 0; transonic no; consistent no; }
relaxationFactors { equations { ".*" 1; } }
''')
    write(case/'system/decomposeParDict',header('decomposeParDict')+'numberOfSubdomains 2;\nmethod scotch;\n')
    # Five radial bands retain both burner lips; 5 degree axisymmetric wedge.
    radii=[0,.0036,.00385,.0091,.00945,.108];nr=[10,1,12,1,24]
    angle=math.radians(2.5);vertices=[];ids={}
    for x in (0.,.72):
        for j,r in enumerate(radii):
            for side in (-1,1):
                key=(x,j,side)
                if r==0 and side==1:ids[key]=ids[(x,j,-1)];continue
                ids[key]=len(vertices);vertices.append((x,r*math.cos(angle),side*r*math.sin(angle)))
    patches={name:[] for name in ('jet','innerLip','pilot','outerLip','coflow','outlet','outer','front','back')}
    blocks=[]
    for j in range(5):
        b=[ids[(0.,j,-1)],ids[(.72,j,-1)],ids[(.72,j+1,-1)],ids[(0.,j+1,-1)],
           ids[(0.,j,1)],ids[(.72,j,1)],ids[(.72,j+1,1)],ids[(0.,j+1,1)]]
        blocks.append('hex ('+' '.join(map(str,b))+f') ({nx} {nr[j]} 1) simpleGrading (12 {3 if j==4 else 1} 1)')
        def face(indices):return '('+' '.join(str(b[i]) for i in indices)+')'
        patches[list(patches)[j]].append(face((0,4,7,3)))
        patches['outlet'].append(face((1,2,6,5)))
        patches['front'].append(face((0,3,2,1)));patches['back'].append(face((4,5,6,7)))
        if j==4:patches['outer'].append(face((3,7,6,2)))
    text=header('blockMeshDict')+'scale 1;\nmergeType points;\nvertices\n(\n'+'\n'.join('(%.17g %.17g %.17g)'%v for v in vertices)+'\n);\nblocks\n(\n'+'\n'.join(blocks)+'\n);\nedges ();\nboundary\n(\n'
    for name,faces in patches.items():
        kind='wedge' if name in ('front','back') else 'wall' if 'Lip' in name else 'patch'
        text+=f'{name} {{ type {kind}; faces ( '+ ' '.join(faces)+' ); }\n'
    write(case/'system/blockMeshDict',text+');\nmergePatchPairs ();\n')
    dims={'U':'0 1 -1 0 0 0 0','p':'1 -1 -2 0 0 0 0','T':'0 0 0 1 0 0 0',
          'ha':'0 2 -2 0 0 0 0','k':'0 2 -2 0 0 0 0','epsilon':'0 2 -3 0 0 0 0',
          'nut':'0 2 -1 0 0 0 0','alphat':'1 -1 -1 0 0 0 0'}
    def value(name,state):
        if name=='U':return f'({state["U"]} 0 0)'
        if name=='p':return str(p)
        if name=='Zmean':return str(state['Z'])
        if name=='Zvar':return '0'
        if name in ('C','ha','T'):return str(state[name])
        k=1.5*(.05*state['U'])**2
        if name=='k':return str(k)
        if name=='epsilon':return str(.09**.75*k**1.5/.001)
        return '0'
    for name in ('U','p','T','Zmean','Zvar','C','ha','k','epsilon','nut','alphat'):
        text=header(name,'volVectorField' if name=='U' else 'volScalarField')
        text+=f'dimensions [{dims.get(name,"0 0 0 0 0 0 0")}];\ninternalField uniform {value(name,states["coflow"])};\nboundaryField\n{{\n'
        for patch in patches:
            state=states.get(patch,states['coflow']);val=value(name,state)
            if patch in ('front','back'):body='type wedge;'
            elif name=='T':body=f'type calculated; value uniform {val};'
            elif name in ('nut','alphat'):
                kind=('nutkWallFunction' if name=='nut' else 'compressible::alphatWallFunction') if 'Lip' in patch else 'calculated'
                body=f'type {kind}; value uniform 0;'
            elif 'Lip' in patch:
                if name=='U':body='type noSlip;'
                elif name in ('k','epsilon'):body=f'type {"kqRWallFunction" if name=="k" else "epsilonWallFunction"}; value uniform {val};'
                else:body='type zeroGradient;'
            elif name=='p':body=f'type fixedValue; value uniform {p};' if patch in ('outlet','outer') else 'type zeroGradient;'
            elif patch in ('outlet','outer'):
                body=f'type inletOutlet; inletValue uniform {val}; value uniform {val};'
                if name=='U':body=f'type pressureInletOutletVelocity; value uniform {val};'
            elif name=='U' and patch in ('jet','pilot'):
                body=f'type uniformFixedValue; uniformValue table ((0 (0.9 0 0)) (0.002 {val})); value uniform (0.9 0 0);'
            else:body=f'type fixedValue; value uniform {val};'
            text+=f' {patch} {{ {body} }}\n'
        write(case/'0'/name,text+'}\n')
    print(json.dumps(states,indent=2))

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('case');p.add_argument('--nx',type=int,default=120)
    a=p.parse_args();make_case(a.case,a.nx)
