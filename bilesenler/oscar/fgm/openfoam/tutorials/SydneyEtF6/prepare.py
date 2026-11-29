"""Measured EtF6 B inputs and an axisymmetric OpenCFD v2412 wedge case.

Run from repository root. This creates a new case, never edits existing cases.
The optional coarse PDF is for integration checks, not validated ethanol chemistry.
"""
from pathlib import Path
import argparse, csv, json, math, re, shutil, subprocess, sys, tempfile
import numpy as np
import cantera as ct
HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[2]
sys.path.insert(0,str(ROOT))
from windows_runtime import NativeRuntime, native_text
from openfoam_case import CaseOptions, export_case
D=.0105
THETA=math.radians(5)
FRACTION=THETA/(2*math.pi)
SOURCE=ROOT/'benchmarks/sydney_dilute_spray'
RAW=SOURCE/'data/Ethanol reacting/Ethanol reacting/Ethanol reacting/Experiment B/Ethanol_flames'
MECH=ROOT/'openfoam/tutorials/NISTmethanolSpray/mechanism/methanol.yaml'

def header(name,kind='dictionary'):
    return f'FoamFile {{ version 2.0; format ascii; class {kind}; object {name}; }}\n'

def write(path,text):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(text,encoding='utf-8',newline='\n')

def table(path,cols,rows):
    path.parent.mkdir(parents=True,exist_ok=True)
    with path.open('w',newline='',encoding='utf-8') as f:
        w=csv.writer(f);w.writerow(cols);w.writerows(rows)

def numeric(path):
    a=np.genfromtxt(path,delimiter=',',skip_header=1)
    if a.ndim==1:a=a[np.isfinite(a)]
    else:a=a[np.isfinite(a).all(axis=1)]
    return a

def symmetric(pos,a,radial_cols=()):
    # Retain measured radial parity. RMS is combined in variance space below.
    rr=np.unique(np.round(abs(pos),7));out=[]
    for r in rr:
        mask=np.isclose(abs(pos),r,atol=1e-6)
        b=a[mask].copy()
        for col in radial_cols:b[:,col]*=np.sign(pos[mask])
        out.append(b.mean(axis=0))
    return rr*D,np.array(out)

def extract(case):
    ref=case/'reference';ref.mkdir(parents=True,exist_ok=True)
    shutil.copy2(SOURCE/'burner_geometry.jpg',ref/'original_geometry.jpg')
    shutil.copy2(SOURCE/'Reacting Ethanol Table New.png',ref/'ethanol_operating_conditions.png')
    shutil.copy2(SOURCE/'source_page.html',ref/'source_page.html')
    for folder in ('velocities','fluxes'):
        shutil.copytree(RAW/folder/'EtF6',ref/'raw_Experiment_B'/folder,dirs_exist_ok=True)
    gasrows=[];sprayrows=[]
    for plane in sorted((RAW/'velocities/EtF6').iterdir()):
        label=int(plane.name.split('=')[1]);xd=.3 if label==0 else label
        pos=numeric(plane/'positions.csv')
        gas=numeric(plane/'velocities'/f'EtF6xd{label}_0-10.csv')
        allv=numeric(plane/'velocities'/f'EtF6xd{label}_all.csv')
        fl=numeric(RAW/'fluxes/EtF6'/plane.name/f'EtF6xd{label}_All.csv')
        assert len(pos)==len(gas)==len(fl)==len(allv)
        for r,g,v,f in zip(pos,gas,allv,fl):
            gasrows.append([xd,xd*D,r,r*D,*g])
            sprayrows.append([xd,xd*D,r,r*D,*v,*f])
    table(ref/'gas_profiles_B.csv',['x_D','x_m','r_D_signed','r_m_signed','Ux_m_s','Ur_m_s','ux_rms_m_s','ur_rms_m_s','uxur_m2_s2'],gasrows)
    table(ref/'spray_profiles_B.csv',['x_D','x_m','r_D_signed','r_m_signed','Ux_m_s','Ur_m_s','ux_rms_m_s','ur_rms_m_s','uxur_m2_s2','flux_cm3_cm2_s','D10_um','D20_um','D30_um','D32_um','N_cm3'],sprayrows)
    pos=numeric(RAW/'velocities/EtF6/xd=0/positions.csv')
    gas=numeric(RAW/'velocities/EtF6/xd=0/velocities/EtF6xd0_0-10.csv')
    gas[:,2:4]**=2
    r,g=symmetric(pos,gas,(1,4));g[:,2:4]=np.sqrt(g[:,2:4])
    table(ref/'inlet_gas_symmetrized.csv',['r_m','Ux_m_s','Ur_m_s','ux_rms_m_s','ur_rms_m_s','uxur_m2_s2'],np.column_stack([r,g]))
    bins=['0-10','10-20','20-30','30-40','40-50']
    fa=numeric(RAW/'fluxes/EtF6/xd=0/EtF6xd0_All.csv')
    va=numeric(RAW/'velocities/EtF6/xd=0/velocities/EtF6xd0_all.csv')
    fs=[numeric(RAW/'fluxes/EtF6/xd=0'/f'EtF6xd0_{b}.csv') for b in bins]
    vs=[numeric(RAW/'velocities/EtF6/xd=0/velocities'/f'EtF6xd0_{b}.csv') for b in bins]
    # Recover >50 um residual volume flux and diameter moments from all-size data.
    m3=fa[:,5]*fa[:,3]**3-sum(f[:,5]*f[:,3]**3 for f in fs)
    m2=fa[:,5]*fa[:,2]**2-sum(f[:,5]*f[:,2]**2 for f in fs)
    residual=fa.copy();residual[:,0]=np.maximum(0,fa[:,0]-sum(f[:,0] for f in fs))
    residual[:,4]=np.divide(m3,m2,out=fa[:,4].copy(),where=(m2>0)&(m3>0))
    fs.append(residual);vs.append(va);bins.append('gt50_residual')
    edges=np.r_[0,(r[:-1]+r[1:])/2,r[-1]+(r[-1]-r[-2])/2]
    areas=np.pi*np.diff(edges**2);rows=[]
    for b,f,v in zip(bins,fs,vs):
        _,f=symmetric(pos,f);_,v=symmetric(pos,v,(1,4))
        for i in range(len(r)):
            volume=f[i,0]*.01*areas[i]
            if volume<=0:continue
            # Central sample represents a finite disk: inject at its area centroid.
            radius=2/3*(edges[i+1]**3-edges[i]**3)/(edges[i+1]**2-edges[i]**2)
            rows.append([i,b,radius,edges[i],edges[i+1],volume,f[i,4]*1e-6,v[i,0],0 if i==0 else v[i,1]])
    total=sum(row[5] for row in rows)
    for row in rows:row.extend([row[5]/total,41.1/60000*row[5]/total*FRACTION])
    table(ref/'injection_rings.csv',['ring','diameter_bin','r_m','r_inner_m','r_outer_m','raw_volume_m3_s','diameter_m','Ux_m_s','Ur_m_s','mass_fraction','wedge_mass_kg_s'],rows)
    return r,g,rows

def mesh(case):
    radii=[0,.00525,.00575,.0125,.0127,.052,.11025]
    nr=[16,1,16,1,24,20]
    xs=[0,.00315,.0525,.315,.7875];nx=[6,32,80,80]
    ids={};vertices=[];a=THETA/2
    for i,x in enumerate(xs):
        for j,r in enumerate(radii):
            for side in (-1,1):
                if r==0 and side==1:ids[i,j,side]=ids[i,j,-1];continue
                ids[i,j,side]=len(vertices);vertices.append((x,r*math.cos(a),side*r*math.sin(a)))
    patches={n:[] for n in ['jet','innerLip','pilot','outerLip','coflow','ambient','outlet','outer','front','back']}
    blocks=[]
    for i in range(len(nx)):
        for j in range(len(nr)):
            b=[ids[i,j,-1],ids[i+1,j,-1],ids[i+1,j+1,-1],ids[i,j+1,-1],ids[i,j,1],ids[i+1,j,1],ids[i+1,j+1,1],ids[i,j+1,1]]
            blocks.append('hex ('+' '.join(map(str,b))+f') ({nx[i]} {nr[j]} 1) simpleGrading (1 1 1)')
            def face(f):return '('+' '.join(str(b[k]) for k in f)+')'
            if i==0:patches[list(patches)[j]].append(face((0,4,7,3)))
            if i==len(nx)-1:patches['outlet'].append(face((1,2,6,5)))
            if j==len(nr)-1:patches['outer'].append(face((3,7,6,2)))
            patches['front'].append(face((0,3,2,1)));patches['back'].append(face((4,5,6,7)))
    s=header('blockMeshDict')+'scale 1;\nvertices\n(\n'+'\n'.join('(%.16g %.16g %.16g)'%v for v in vertices)+'\n);\nblocks\n(\n'+'\n'.join(blocks)+'\n);\nedges ();\nboundary\n(\n'
    for name,faces in patches.items():
        kind='wedge' if name in ('front','back') else 'wall' if 'Lip' in name else 'patch'
        s+=f'{name} {{ type {kind}; faces ('+' '.join(faces)+'); }\n'
    write(case/'system/blockMeshDict',s+');\nmergePatchPairs ();\n')
    return sum(nx)*sum(nr)

def run_tool(case,name):
    rt=NativeRuntime()
    with (case/f'log.{name}').open('w') as f:
        p=subprocess.run(rt.command(name,case),cwd=case,env=rt.environment(),stdout=f,stderr=subprocess.STDOUT,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0),timeout=180)
    if p.returncode:raise RuntimeError((case/f'log.{name}').read_text()[-3000:])

def patch_geometry(case):
    pm=case/'constant/polyMesh'
    def payload(file):
        t=(pm/file).read_text();t=re.sub(r'/\*.*?\*/|//[^\n]*','',t,flags=re.S)
        return t[t.index('}',t.index('FoamFile'))+1:]
    pts=np.array([[float(v) for v in s.split()] for s in re.findall(r'\(([^()]*)\)',payload('points')) if len(s.split())==3])
    faces=[[int(v) for v in s.split()] for s in re.findall(r'\d+\(([^()]*)\)',payload('faces'))]
    result={}
    for name,body in re.findall(r'(\w+)\s*\{([^{}]*)\}',payload('boundary')):
        n=int(re.search(r'nFaces\s+(\d+)',body)[1]);start=int(re.search(r'startFace\s+(\d+)',body)[1])
        centers=[];areas=[]
        for face in faces[start:start+n]:
            p=pts[face];centers.append(p.mean(axis=0));areas.append(np.linalg.norm(sum(np.cross(p[k]-p[0],p[k+1]-p[0]) for k in range(1,len(p)-1)))*.5)
        result[name]=(np.array(centers).reshape((-1,3)),np.array(areas))
    return result

def foam_value(v,vector=False):
    a=np.asarray(v)
    if (vector and a.ndim==1) or a.ndim==0:
        return 'uniform '+('('+' '.join(map(str,a))+')' if vector else str(float(a)))
    strings=['('+' '.join(f'{v:.12g}' for v in row)+')' for row in a] if vector else [f'{v:.12g}' for v in a]
    return f'nonuniform List<{"vector" if vector else "scalar"}>\n{len(a)}\n(\n'+'\n'.join(strings)+'\n)'

def prepare(case,pdf=None,resume=False):
    if case.exists() and any(case.iterdir()) and not resume:raise FileExistsError(case)
    case.mkdir(parents=True,exist_ok=True)
    r,g,rings=extract(case)
    if pdf:
        cfg=json.loads((pdf/'metadata.json').read_text())['source_metadata']['config']
        if cfg['fuel']!='C2H5OH:1' or cfg['progress'] not in ('CO2:1,H2O:1,CO:1','CO:1,CO2:1') or abs(cfg['pressure']-101325)>1:
            raise ValueError('Expected pure ethanol/air, 1 atm, supported Sydney progress definition')
        # Keep the export staging files in the writable workspace on Windows.
        tmp=ROOT/'output/SydneyEtF6/tmp';tmp.mkdir(parents=True,exist_ok=True)
        previous_temp=tempfile.tempdir
        try:
            tempfile.tempdir=str(tmp)
            export_case(pdf,case,CaseOptions(solver='simpleSprayFGMFOAM',platform='windows',liquid='C2H5OH',cloud_active=True,turbulence='kEpsilon',overwrite=resume,backup=False),write_case_files=False)
        finally:
            tempfile.tempdir=previous_temp
    h=lambda n,s,kind='dictionary':write(case/n,header(Path(n).name,kind)+native_text(s)+'\n')
    h('system/controlDict','application simpleSprayFGMFOAM; startFrom startTime; startTime 0; stopAt endTime; endTime 2000; deltaT 1; writeControl timeStep; writeInterval 100; writeFormat ascii; writePrecision 12; writeCompression off; timeFormat general; timePrecision 10; runTimeModifiable true;')
    for name in ('fvSchemes','fvSolution','decomposeParDict'):
        shutil.copy2(ROOT/'openfoam/tutorials/methanolSpray/system'/name,case/'system'/name)
    cell_count=mesh(case);run_tool(case,'blockMesh');run_tool(case,'checkMesh');patches=patch_geometry(case)
    gas=ct.Solution(cfg['mechanism'] if pdf else MECH);gas.TPX=298,101325,'O2:1,N2:3.76';ha_air=gas.enthalpy_mass
    gas.TPY=298,101325,{'C2H5OH':3.9/228.9,'O2':225/228.9*gas['O2'].Y[0],'N2':225/228.9*gas['N2'].Y[0]}
    jet=dict(T=298.,ha=gas.enthalpy_mass,Z=3.9/228.9,C=0.,rho=gas.density)
    gas.TP=298,101325;gas.set_equivalence_ratio(1,'C2H5OH:1','O2:1,N2:3.76')
    pilot_h=gas.enthalpy_mass;rho_unburned=gas.density;zst=gas.mixture_fraction('C2H5OH:1','O2:1,N2:3.76')
    gas.equilibrate('HP');pilot=dict(T=gas.T,ha=pilot_h,Z=zst,C=sum(gas[n].Y[0] for n in ['CO2','H2O','CO']),rho=gas.density)
    if pdf:
        from openfoam.tools.table_query import Table
        tab=Table(case/'constant/table.npz');iz=int(np.argmin(abs(tab.axes[0]-zst)))
        with np.load(case/'constant/table.npz') as t:
            v=t['values'][iz,0,-1,np.argmin(abs(t['eta']))];names=list(t['columns'])
            for key,col in [('T','T_K'),('ha','h_J_kg'),('C','C'),('rho','rho_kg_m3')]:pilot[key]=float(v[names.index(col)])
    pilot['U']=1.5*rho_unburned/pilot['rho']
    air=dict(T=298.,ha=ha_air,Z=0.,C=0.,U=4.5)
    states={'jet':jet,'pilot':pilot,'coflow':air,'ambient':air}
    pcent,area=patches['jet'];rr=np.hypot(pcent[:,1],pcent[:,2])
    ux=np.interp(rr,r,g[:,0]);scale=(228.9/60000*FRACTION)/(jet['rho']*np.dot(area,ux));ux*=scale
    jet['U_bulk_applied']=float(np.dot(area,ux)/sum(area));jet['profile_scale']=scale
    jet['gas_mass_full_kg_s']=float(jet['rho']*np.dot(area,ux)/FRACTION)
    kin=.5*(np.interp(rr,r,g[:,2])**2+2*np.interp(rr,r,g[:,3])**2)*scale**2
    ell=.07*D;eps=.09**.75*kin**1.5/ell
    table(case/'reference/applied_jet_profile.csv',['r_m','Ux_m_s','k_m2_s2','epsilon_m2_s3'],zip(rr,ux,kin,eps))
    dims={'U':'0 1 -1 0 0 0 0','p':'1 -1 -2 0 0 0 0','T':'0 0 0 1 0 0 0','ha':'0 2 -2 0 0 0 0','k':'0 2 -2 0 0 0 0','epsilon':'0 2 -3 0 0 0 0','nut':'0 2 -1 0 0 0 0','alphat':'1 -1 -1 0 0 0 0'}
    def val(name,state):
        if name=='U':return [state.get('U',4.5),0.,0.]
        if name=='p':return 101325.
        if name=='Zmean':return state['Z']
        if name in ('C','ha','T'):return state[name]
        if name=='Ydefault.carrier':return 1/gas.n_species
        if name=='k':return 1.5*(.01*state.get('U',4.5))**2
        if name=='epsilon':return .09**.75*val('k',state)**1.5/.001
        return 0.
    for name in ['U','p','T','ha','Zmean','Zvar','C','k','epsilon','nut','alphat','Ydefault.carrier']:
        vector=name=='U';s=f'dimensions [{dims.get(name,"0 0 0 0 0 0 0")}];\ninternalField {foam_value(val(name,air),vector)};\nboundaryField {{\n'
        for patch in patches:
            state=states.get(patch,air);v=val(name,state);vstr=foam_value(v,vector)
            if patch in ('front','back'):bc='type wedge;'
            elif patch=='defaultFaces':bc='type empty;'
            elif name=='T' or name=='Ydefault.carrier':bc=f'type calculated; value {vstr};'
            elif name in ('nut','alphat'):
                typ=('nutkWallFunction' if name=='nut' else 'compressible::alphatWallFunction') if 'Lip' in patch else 'calculated'
                bc=f'type {typ}; value uniform 0;'
            elif 'Lip' in patch:
                if name=='U':bc='type noSlip;'
                elif name in ('k','epsilon'):bc=f'type {"kqRWallFunction" if name=="k" else "epsilonWallFunction"}; value {vstr};'
                else:bc='type zeroGradient;'
            elif name=='p':bc='type fixedValue; value uniform 101325;' if patch in ('outlet','outer') else 'type zeroGradient;'
            elif patch in ('outlet','outer'):
                bc=f'type inletOutlet; inletValue {vstr}; value {vstr};'
                if vector:bc=f'type pressureInletOutletVelocity; value {vstr};'
            elif patch=='jet' and name in ('U','k','epsilon'):
                vv=np.column_stack([ux,np.zeros_like(ux),np.zeros_like(ux)]) if vector else kin if name=='k' else eps
                bc=f'type fixedValue; value {foam_value(vv,vector)};'
            else:bc=f'type fixedValue; value {vstr};'
            s+=f'{patch} {{ {bc} }}\n'
        h('0/'+name,s+'}', 'volVectorField' if vector else 'volScalarField')
    h('constant/thermophysicalProperties','referencePressure 101325; relativePressureTolerance .05; dpdt no; liquids { C2H5OH; } solids {}')
    h('constant/fgmProperties','table "constant/fgmTable"; Sct .7; varianceDissipation 2;')
    h('constant/turbulenceProperties','simulationType RAS; RAS { RASModel kEpsilon; turbulence on; printCoeffs on; }')
    h('constant/g','dimensions [0 1 -2 0 0 0 0]; value (-9.81 0 0);','uniformDimensionedVectorField')
    # Existing solver's trusted steady numerics; no inherited methanol fields/table.
    for name in ('fvSchemes','fvSolution','decomposeParDict'):
        shutil.copy2(ROOT/'openfoam/tutorials/methanolSpray/system'/name,case/'system'/name)
    template=(ROOT/'openfoam/tutorials/methanolSpray/constant/sprayCloudProperties').read_text()
    # Stabilize segregated startup without modifying C, chemistry or its bounds.
    solution=case/'system/fvSolution'
    solution.write_text(re.sub(r'(equations\s*\{)',r'\1 C .1; Zvar .1;',solution.read_text()))
    a=template.index(' injectionModels');b=template.index(' dispersionModel',a)
    inj=[]
    for n,row in enumerate(rings):
        i,binname,rr,ri,ro,vol,diam,u,v,w,mass=row
        speed=math.hypot(u,v)
        inj.append(f'bin{n} {{ type coneInjection; SOI 0; massFlowRate constant {mass:.15g}; parcelBasisType mass; positionAxis (((.00315001 {rr:.15g} 0) ({u/speed:.15g} {v/speed:.15g} 0))); duration 1; parcelsPerInjector 16; flowRateProfile constant 1; Umag constant {speed:.15g}; thetaInner constant 0; thetaOuter constant 0; sizeDistribution {{ type fixedValue; fixedValueDistribution {{ value {diam:.15g}; }} }} }}')
    template=template[:a]+' injectionModels {\n'+'\n'.join(inj)+'\n }\n'+template[b:]
    template=template[template.index('solution'):].replace('CH3OH','C2H5OH').replace('T0 300','T0 298').replace('rho0 790','rho0 789').replace('maxTrackTime .02','maxTrackTime 1').replace('sphereDrag;','sphereDrag; gravity;')
    # Specular reflection at sector sides retains parcels; gas remains wedge.
    template=template.replace('patchInteractionModel standardWallInteraction','patchInteractionModel localInteraction')
    template=re.sub(r'standardWallInteractionCoeffs\s*\{[^}]*\}',
        'localInteractionCoeffs { patches ( "(front|back)" { type rebound; e 1; mu 0; } '
        '"(jet|innerLip|pilot|outerLip|coflow|ambient|outlet|outer)" { type escape; } ); }',template)
    # Match both upstream OpenFOAM and the Windows runtime field spelling.
    # A quoted dictionary pattern survives native_text's name conversion.
    template=template.replace('thermo:mu cell;', '"thermo[:_]mu" cell;').replace('thermo_mu cell;', '"thermo[:_]mu" cell;')
    h('constant/sprayCloudProperties',template)
    h('constant/radiationProperties','radiation off; radiationModel none;')
    funcs=[]
    for xd in (.3,5,10,15,20,25,30):
        funcs.append(f'plane{str(xd).replace(".","_")} {{ type uniform; axis distance; start ({xd*D:.12g} 0 0); end ({xd*D:.12g} .08 0); nPoints 161; }}')
    h('system/sampleDict','type sets; libs ("libsampling.dll"); interpolationScheme cellPoint; setFormat csv; fields (U T Zmean Zvar C k epsilon); sets ('+'\n'.join(funcs)+');')
    (case/'SydneyEtF6.foam').touch()
    report={'case':'Sydney EtF6, Experiment B','dimensionality':'2D axisymmetric 5-degree wedge, one azimuthal cell','cells':cell_count,'D_m':D,'length_m':.7875,'outer_radius_m':.11025,'wedge_fraction':FRACTION,'nominal_jet_velocity_m_s':36,'air_g_min':225,'upstream_total_ethanol_g_min':45,'exit_liquid_g_min':41.1,'exit_vapor_g_min':3.9,'liquid_wedge_kg_s':sum(row[-1] for row in rings),'injection_models':len(rings),'inlet_turbulence_length_m':ell,'states':states,'table_status':'Marinov ethanol 57 species / 383 reactions; coarse project-generated integration table' if pdf else 'FGM table must be supplied','experimental_validation':'NOT RUN; downstream profiles held out','sources':['https://web.aeromech.usyd.edu.au/thermofluids/sprays_gounder/spray_flames.php','https://doi.org/10.1016/j.combustflame.2012.07.014','https://doi.org/10.1007/s10494-020-00149-7']}
    report['progress_definition']=cfg['progress'] if pdf else 'CO2:1,H2O:1,CO:1'
    report['table_source']=str(pdf.resolve()) if pdf else None
    write(case/'case_summary.json',json.dumps(report,indent=2))
    return report

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--case',type=Path,default=ROOT/'output/SydneyEtF6/axisymmetric2D');p.add_argument('--pdf',type=Path);p.add_argument('--resume',action='store_true',help='Regenerate this case, overwriting generated inputs')
    a=p.parse_args();print(json.dumps(prepare(a.case.resolve(),a.pdf,a.resume),indent=2))
