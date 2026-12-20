"""Build four OSCAR CFD / OpenFOAM v2106 tutorials (run from this checkout).
Requires the FoamStudio Python dependencies plus gmsh. Run prepare_sandia.py
first as documented in examples/oscar/README_TR.md to create the methane table.
"""
from pathlib import Path
import argparse, json, math, os, re, shutil, subprocess, sys, tempfile
ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT.parent / 'GUI'), str(ROOT / 'openfoam/tools')]
from foamstudio.core.foamenv import FoamInstallation
from foamstudio.core.model import CaseModel, BoundaryCondition, Surface
from foamstudio.core.casewriter import CaseWriter
from foamstudio.core import polymesh
BASE = ROOT / 'examples/oscar'
RUNTIME = ROOT.parent / 'openfoam'

def runfoam(case, app, *args):
    installation = FoamInstallation.detect(RUNTIME)
    env = installation.environment()
    log = case / ('log.' + app)
    with log.open('w', encoding='utf-8') as f:
        p = subprocess.run([str(installation.exe(app)), *map(str,args)], cwd=case,
            env=env, stdout=f, stderr=subprocess.STDOUT, timeout=600,
            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    text = log.read_text(errors='replace')
    if p.returncode or 'FOAM FATAL' in text:
        raise RuntimeError(f'{app} failed in {case}:\n{text[-3500:]}')
    return text

def write_tetra_mesh(case, gmsh, groups):
    """Export linear tetrahedra directly as an oriented OpenFOAM polyMesh.

    Avoids the native converter's dollar-token incompatibility on this runtime.
    Internal faces precede patches; owner < neighbour, normals point out of owner.
    """
    import numpy as np
    nodes, xyz, _ = gmsh.model.mesh.getNodes()
    xyz=np.asarray(xyz).reshape(-1,3)
    index={int(n):i for i,n in enumerate(nodes)}
    types, _, connectivity=gmsh.model.mesh.getElements(3)
    if list(types)!=[4]: raise ValueError('Only linear tetrahedral elements supported')
    cells=[[index[int(n)] for n in row] for row in np.asarray(connectivity[0]).reshape(-1,4)]
    boundary={}
    for name,tags in groups.items():
        for tag in tags:
            et,_,en=gmsh.model.mesh.getElements(2,tag)
            if list(et)!=[2]:raise ValueError('Only linear triangular surfaces supported')
            for row in np.asarray(en[0]).reshape(-1,3):
                boundary[tuple(sorted(index[int(n)] for n in row))]=name
    faces={}
    for ci,cell in enumerate(cells):
        centre=xyz[cell].mean(axis=0)
        for inds in [(0,1,2),(0,3,1),(0,2,3),(1,3,2)]:
            f=[cell[i] for i in inds];key=tuple(sorted(f))
            if key in faces:
                if faces[key][2]!=-1:raise ValueError('Non-manifold face')
                faces[key][2]=ci
            else:
                a,b,c=xyz[f]
                if np.dot(np.cross(b-a,c-a), (a+b+c)/3-centre)<0:f.reverse()
                faces[key]=[f,ci,-1]
    internal=sorted((v for v in faces.values() if v[2]>=0), key=lambda v: (v[1],v[2]))
    patches={n:[] for n in groups}
    for key,v in faces.items():
        if v[2]<0:patches[boundary[key]].append(v)
    ordered=internal+[f for pf in patches.values() for f in pf]
    dest=case/'constant/polyMesh';dest.mkdir(parents=True,exist_ok=True)
    def write(name,cls,items):
        text=f'FoamFile {{ version 2.0; format ascii; class {cls}; object {name}; }}\n'
        (dest/name).write_text(text+str(len(items))+'\n(\n'+'\n'.join(items)+'\n)\n',encoding='ascii')
    write('points','vectorField',['(%0.16g %0.16g %0.16g)'%tuple(v) for v in xyz])
    write('faces','faceList',['3('+' '.join(map(str,v[0]))+')' for v in ordered])
    write('owner','labelList',[str(v[1]) for v in ordered])
    write('neighbour','labelList',[str(v[2]) for v in internal])
    start=len(internal);entries=[]
    for name,ff in patches.items():
        typ='wall' if name=='walls' else 'patch'
        entries.append(f'{name} {{ type {typ}; nFaces {len(ff)}; startFace {start}; }}');start+=len(ff)
    write('boundary','polyBoundaryMesh',entries)

def mesh(case, kind):
    import gmsh
    gmsh.initialize()
    gmsh.option.setNumber('General.Terminal', 0)
    gmsh.option.setNumber('General.NumThreads', 2)
    gmsh.model.add(kind)
    occ = gmsh.model.occ
    if kind == 'pipe':
        occ.addCylinder(0,0,0, .5,0,0, .01)
        h=.004
    elif kind == 'tee':
        a=occ.addCylinder(-.15,0,0, .45,0,0, .01)
        b=occ.addCylinder(0,0,0, 0,.15,0, .01)
        occ.fuse([(3,a)],[(3,b)])
        h=.004
    else:
        fuel=occ.addCylinder(0,0,0,.02,0,0,.003)
        air=occ.addCylinder(0,0,0,.02,0,0,.015)
        chamber=occ.addCylinder(.02,0,0,.23,0,0,.04)
        exitcone=occ.addCone(.25,0,0,.05,0,0,.04,.02)
        # Fragment retains a conformal fuel/air inlet split and shared internal faces.
        occ.fragment([(3,fuel)],[(3,air),(3,chamber),(3,exitcone)])
        h=.008
    occ.synchronize()
    volumes=gmsh.model.getEntities(3)
    external=gmsh.model.getBoundary(volumes,combined=True,oriented=False)
    groups={}
    for dim,tag in external:
        bb=occ.getBoundingBox(dim,tag)
        area=occ.getMass(dim,tag)
        def plane(axis, value):
            return abs(bb[axis]-value)<2e-6 and abs(bb[axis+3]-value)<2e-6
        name='walls'
        if kind=='pipe':
            if plane(0,0): name='inlet'
            elif plane(0,.5): name='outlet'
        elif kind=='tee':
            if plane(0,-.15): name='inlet'
            elif plane(0,.3): name='outletMain'
            elif plane(1,.15): name='outletBranch'
        else:
            if plane(0,0): name='fuelInlet' if area<math.pi*.004**2 else 'airInlet'
            elif plane(0,.3): name='outlet'
        groups.setdefault(name,[]).append(tag)
    for name,tags in groups.items():
        g=gmsh.model.addPhysicalGroup(2,tags);gmsh.model.setPhysicalName(2,g,name)
    g=gmsh.model.addPhysicalGroup(3,[t for _,t in volumes]);gmsh.model.setPhysicalName(3,g,'fluid')
    gmsh.option.setNumber('Mesh.MeshSizeMin',h/2)
    gmsh.option.setNumber('Mesh.MeshSizeMax',h)
    gmsh.option.setNumber('Mesh.MeshSizeFromCurvature',16)
    gmsh.option.setNumber('Mesh.MshFileVersion',2.2)
    gmsh.option.setNumber('Mesh.Binary',0)
    gmsh.model.mesh.generate(3)
    gmsh.model.mesh.optimize('Netgen')
    gmsh.write(str(case/'geometry.brep'))
    gmsh.write(str(case/'mesh.msh'))
    write_tetra_mesh(case,gmsh,groups)
    gmsh.finalize()

def bc(name,typ,velocity=None,T=300,Z=0,c=0):
    b=BoundaryCondition(name,typ,'wall' if typ=='wall' else 'patch')
    b.temperature=T;b.mixture_fraction=Z;b.progress=c
    if velocity is not None:
        b.vel_spec='components';b.vel_vec=list(velocity);b.vel_mag=math.sqrt(sum(v*v for v in velocity))
    b.turb_spec='intensity-hydraulic-diameter';b.turb_intensity=5;b.hydraulic_diameter=.02
    return b

def common(name,title):
    case=BASE/name;case.mkdir(parents=True,exist_ok=True)
    m=CaseModel(title=title)
    m.run.iterations=500;m.run.autosave_every=100
    m.residuals.check_convergence=False
    m.methods.gradient_limiter='cell-limited'
    m.methods.momentum='first-order-upwind'
    m.methods.energy='first-order-upwind'
    m.methods.n_non_orth_correctors=1
    m.surfaces=[Surface('Centre plane','plane',[0,0,0],[0,0,1])]
    return case,m

def ramp_inlets(case,m):
    for b in m.boundaries:
        if b.is_inlet:
            b.velocity_ramp_time=0.002
            b.velocity_ramp_start=[.9,0,0] if case.name=='03_sandiaD' else [0,0,0]
    CaseWriter(m,case).write_fields()


def save(case,m,solver=None):
    m.last_solver=solver or CaseWriter(m,case).solver
    if m.models.fgm_on:
        ramp_inlets(case,m)
    m.save(case)
    (case/(case.name+'.foam')).touch()
    (case/'.gitignore').write_text('constant/polyMesh/\nconstant/fgmTable\nconstant/table.npz\nmesh.msh\ngeometry.brep\n[1-9]*/\n0.*/\nprocessor*/\npostProcessing/\nlog.*\n',encoding='utf-8')
    (case/'Allrun.ps1').write_text('''$ErrorActionPreference = 'Stop'
$runtime = (Resolve-Path (Join-Path $PSScriptRoot '../../../../openfoam')).Path
$versions = @(Get-Content -LiteralPath (Join-Path $runtime 'etc/bashrc') |
    Where-Object { $_ -match '^ *(export +)?WM_PROJECT_VERSION *=' })
if ($versions.Count -ne 1 -or $versions[0] -notmatch '^ *(export +)?WM_PROJECT_VERSION *= *v?2106 *$') {
    throw 'OpenFOAM v2106 required'
}
$manifest = Get-Content -Raw -LiteralPath (Join-Path $runtime 'runtime-manifest.json') | ConvertFrom-Json
$origin = Get-Content -Raw -LiteralPath (Join-Path $runtime 'PROVENANCE.json') | ConvertFrom-Json
if ($manifest.openfoam -ne 'v2106' -or $origin.openfoam -notin @('OpenCFD v2106','OpenFOAM v2106','v2106')) {
    throw 'OpenFOAM v2106 runtime metadata required'
}
$env:FOAM_API='2106'
$env:FOAM_APPBIN=Join-Path $runtime 'bin'
$env:FOAM_USER_APPBIN=$env:FOAM_APPBIN
$env:FOAM_MPI_LIBBIN=$env:FOAM_APPBIN
$env:MSMPI_BIN=Join-Path $runtime 'mpi/bin'
$env:FOAM_MPI='msmpi'
$env:WM_MPLIB='MSMPI'
$env:WM_PROJECT='OpenFOAM'
$env:WM_PROJECT_VERSION='v2106'
$env:WM_PROJECT_DIR=$runtime
$env:WM_OPTIONS='win64MingwDPInt32Opt'
$env:WM_PRECISION_OPTION='DP'
$env:WM_LABEL_SIZE='32'
$env:FOAM_ETC=Join-Path $runtime 'etc'
$env:FOAM_LIBBIN=Join-Path $runtime 'bin'
$env:FOAM_USER_LIBBIN=$env:FOAM_LIBBIN
$env:PATH="$runtime/bin;$runtime/mpi/bin;$env:SystemRoot/System32;$env:SystemRoot"
Push-Location $PSScriptRoot
try {
    & "$runtime/bin/checkMesh.exe" | Tee-Object log.checkMesh
    if ($LASTEXITCODE) { throw 'checkMesh failed' }
    & "$runtime/bin/SOLVER.exe" | Tee-Object log.SOLVER
    if ($LASTEXITCODE) { throw 'Solver failed' }
} finally { Pop-Location }
'''.replace('SOLVER',m.last_solver),encoding='utf-8')
    solver_path = '"$FOAM_APPBIN/simpleFoam"' if m.last_solver == 'simpleFoam' else '"$FGM_PROJECT_DIR/platforms/$WM_OPTIONS/bin/'+m.last_solver+'"'
    (case/'Allrun').write_text('''#!/bin/bash
set -eo pipefail
cd "$(dirname "$0")"
source ../../../openfoam/env.sh
"$FOAM_APPBIN/checkMesh" > log.checkMesh 2>&1
SOLVERPATH > log.SOLVER 2>&1
'''.replace('SOLVERPATH',solver_path).replace('SOLVER',m.last_solver),encoding='utf-8',newline='\n')

def cold(kind):
    name,title=('01_pipeFlow','Dairesel boru akisi') if kind=='pipe' else ('02_teePipe','T baglantili dairesel boru')
    case,m=common(name,title)
    m.init.velocity=[10,0,0];m.init.k=.375;m.init.omega=800.0
    m.boundaries=[bc('inlet','velocity-inlet',[10,0,0]),bc('walls','wall')]
    m.boundaries += [bc(n,'pressure-outlet') for n in (['outlet'] if kind=='pipe' else ['outletMain','outletBranch'])]
    m.models.viscous.model='k-omega'
    CaseWriter(m,case).write_minimal_controldict()
    mesh(case,kind)
    CaseWriter(m,case).write_all()
    save(case,m)
    return case

def reacting_base(m):
    m.general.time='transient';m.general.fgm_solver='reactingFGMFoam'
    m.general.operating_pressure=100615.725
    m.models.species='fgm';m.models.energy=True
    m.models.viscous.model='k-epsilon';m.models.viscous.ke_variant='standard'
    m.models.fgm.oxidizer='O2:0.21,N2:0.79';m.models.fgm.progress='CO2:1,H2O:1,CO:1'
    m.models.fgm.z_count=7;m.models.fgm.c_count=21;m.models.fgm.defect_number=5
    m.models.fgm.minimum_temperature=291;m.models.fgm.mean_count=11
    m.run.time_step=1e-6;m.run.n_time_steps=10000;m.run.autosave_every=100
    m.run.adaptive=True;m.run.max_courant=.3;m.run.max_delta_t=1e-5;m.run.max_iter_per_step=2
    m.methods.p_v_coupling='PIMPLE'
    m.init.k=.01;m.init.epsilon=.1

def sandia():
    case,m=common('03_sandiaD','Sandia D - kaba ag FGM tutorial')
    if not (case/'constant/table.npz').exists():
        raise RuntimeError('Run prepare_sandia.py first; see README_TR.md')
    reacting_base(m)
    states=json.loads((case/'inlet_report.json').read_text())
    m.boundaries=[bc(n,'velocity-inlet',[s['U'],0,0],s['T'],s['Z'],s['c']) for n,s in states.items()]
    m.boundaries += [bc(n,'wall') for n in ['innerLip','outerLip']]
    m.boundaries += [bc(n,'pressure-outlet',T=291) for n in ['outlet','outer']]
    m.boundaries += [BoundaryCondition(n,'wedge','wedge') for n in ['front','back']]
    for b in m.boundaries:
        b.turb_spec='intensity-length-scale';b.turb_length_scale=.001
    m.init.velocity=[.9,0,0];m.init.temperature=291
    m.models.fgm.extra_means=','.join(str(states[n]['Z']) for n in ['jet','pilot'])
    meshfile=case/'system/blockMeshDict'
    meshtext=meshfile.read_text()
    meshtext=re.sub(r'\(60 (\d+) 1\)',r'(180 \1 1)',meshtext)
    meshtext=meshtext.replace('simpleGrading (12 ', 'simpleGrading (1 ')
    meshfile.write_text(meshtext,encoding='utf-8')
    runfoam(case,'blockMesh')
    # Use the same writer as the GUI, so GUI edits preserve the setup.
    CaseWriter(m,case).write_all()
    save(case,m)
    return case

def can():
    case,m=common('04_canCombustor','Can yanma odasi - metan hava FGM')
    reacting_base(m)
    (case/'constant').mkdir(exist_ok=True)
    for f in ['fgmTable','table.npz','tableMetadata.json']:
        shutil.copy2(BASE/'03_sandiaD/constant'/f,case/'constant'/f)
    m.boundaries=[bc('fuelInlet','velocity-inlet',[10,0,0],300,1),
        bc('airInlet','velocity-inlet',[8,0,0],300),bc('outlet','pressure-outlet',T=300),bc('walls','wall')]
    m.boundary('fuelInlet').hydraulic_diameter=.006
    m.boundary('airInlet').hydraulic_diameter=.024
    m.init.velocity=[0,0,0];m.init.mixture_fraction=.055166414
    m.init.progress=1;m.init.temperature=1800
    CaseWriter(m,case).write_minimal_controldict()
    mesh(case,'can')
    CaseWriter(m,case).write_all()
    save(case,m)
    return case

def check(case,smoke):
    result={'case':case.name}
    txt=runfoam(case,'checkMesh','-allTopology','-allGeometry')
    result['mesh_ok']='Mesh OK.' in txt
    result['cells']=int(re.search(r'cells:\s+(\d+)',txt)[1])
    if not result['mesh_ok']: raise RuntimeError(txt[-4000:])
    m=CaseModel.load(case)
    expected={b.name for b in m.boundaries}
    actual={p.name for p in polymesh.read_boundary(case) if p.n_faces}
    if expected != actual:raise RuntimeError(f'Patch mismatch: {expected} != {actual}')
    if smoke:
        parent=ROOT/'output/tutorial-checks';parent.mkdir(parents=True,exist_ok=True)
        test=Path(tempfile.mkdtemp(prefix=case.name+'-',dir=parent))
        shutil.copytree(case,test,dirs_exist_ok=True)
        text=(test/'system/controlDict').read_text()
        end='0.00002' if m.transient else '30'
        text=re.sub(r'\bendTime\s+[^;]+;',f'endTime {end};',text)
        text=re.sub(r'\bwriteInterval\s+[^;]+;','writeInterval 1;',text)
        if m.transient:
            text=text.replace('adjustTimeStep   yes','adjustTimeStep   no')
            text=re.sub(r'\badjustTimeStep\s+[^;]+;','adjustTimeStep no;',text)
        (test/'system/controlDict').write_text(text,encoding='utf-8')
        log=runfoam(test,m.last_solver)
        result.update(solver=m.last_solver,smoke_ok=bool(re.search(r'^End\s*$',log,re.M)),
            last_time=re.findall(r'^Time = (\S+)',log,re.M)[-1],log=str(test/('log.'+m.last_solver)))
        if not result['smoke_ok']:raise RuntimeError(log[-2000:])
    return result

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--case',choices=['all','pipe','tee','sandia','can'],default='all');p.add_argument('--smoke',action='store_true')
    a=p.parse_args()
    functions={'pipe':lambda:cold('pipe'),'tee':lambda:cold('tee'),'sandia':sandia,'can':can}
    resultfile=BASE/'validation.json'
    results=json.loads(resultfile.read_text()) if resultfile.exists() else []
    for name,fn in functions.items():
        if a.case not in ('all',name):continue
        print('Building',name,flush=True)
        case=fn();r=check(case,a.smoke);results=[x for x in results if x['case']!=r['case']]+[r];print(json.dumps(r),flush=True)
        (BASE/'validation.json').write_text(json.dumps(results,indent=2),encoding='utf-8')
