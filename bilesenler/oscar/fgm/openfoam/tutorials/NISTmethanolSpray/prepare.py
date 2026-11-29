"""Build an explicitly documented NIST-derived 3D benchmark case."""
import argparse,json,sys
from pathlib import Path
import numpy as np
HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[2]
sys.path.insert(0,str(ROOT))
from openfoam_case import CaseOptions,export_case
from windows_runtime import native_text
from mesh import generate,header

def data(name):return np.genfromtxt(HERE/'reference'/name,delimiter=',',names=True)
def values(a,vector=False):
    a=np.asarray(a)
    if a.ndim==0:return 'uniform '+str(float(a))
    text=['('+' '.join(f'{v:.12g}' for v in row)+')' for row in a] if vector else [f'{v:.12g}' for v in a]
    return f'nonuniform List<{"vector" if vector else "scalar"}>\n{len(a)}\n(\n'+'\n'.join(text)+'\n)'

def prepare(pdf,case,level='coarse',cold=False,parcels=12,iterations=2000,platform='windows',radiation=False):
    case=Path(case).resolve()
    if case.exists() and any(case.iterdir()):raise FileExistsError('Choose an empty case folder: '+str(case))
    cfg=json.loads((Path(pdf)/'metadata.json').read_text(encoding='utf-8'))['source_metadata']['config']
    if cfg['fuel']!='CH3OH:1' or abs(cfg['oxidizer_temperature']-298)>1:raise ValueError('Needs 298 K CH3OH/air table')
    options=CaseOptions(solver='simpleSprayFGMFOAM',platform=platform,liquid='CH3OH',cloud_active=not cold,radiation=radiation,absorption=1.,emission=1.,turbulence='kEpsilon')
    export_case(pdf,case,options,write_case_files=True)
    centers,patches=generate(case,level)
    def write(rel,text,kind='dictionary'):
        p=case/rel;p.parent.mkdir(parents=True,exist_ok=True)
        if platform=='windows':text=native_text(text)
        p.write_text(header(kind,p.name)+text+'\n',encoding='utf-8')
    def field(name,dims,initial,inlet,outlet,wall,vector=False):
        text=f'dimensions [{dims}];\ninternalField {values(initial,vector)};\nboundaryField {{\n'
        for patch,bc in zip(patches,(inlet,outlet,wall)):text+=patch+' { '+bc+' }\n'
        write('0/'+name,text+'}', 'volVectorField' if vector else 'volScalarField')
    def fixed(a,vector=False):return 'type fixedValue; value '+values(a,vector)+';'
    def calc(v=0):return 'type calculated; value uniform '+str(v)+';'
    profile='A3' if cold else 'A4';m=data(profile+'_mean.csv');rms=data(profile+'_rms.csv')
    fc,areas=patches['airInlet'];r=np.hypot(fc[:,0],fc[:,1]);angle=np.arctan2(fc[:,1],fc[:,0])
    ur,uz,ut=[np.interp(r,m['r_mm']*.001,m[n],left=0,right=0) for n in ('ur','uz','ut')]
    raw_flow=float(areas@uz);scale=(56.7/3600)/raw_flow
    ur*=scale;uz*=scale;ut*=scale
    U=np.column_stack((ur*np.cos(angle)-ut*np.sin(angle),ur*np.sin(angle)+ut*np.cos(angle),uz))
    kin=.5*sum(np.interp(r,rms['r_mm']*.001,rms[n])**2 for n in ('ur','uz','ut'))*scale**2
    eps=.09**.75*kin**1.5/.007  # unresolved inlet integral scale, sensitivity parameter
    import cantera as ct
    gas=ct.Solution(cfg['mechanism']);gas.TPX=298,101325,cfg['oxidizer'];h_air=gas.enthalpy_mass
    gas.TPX=298,101325,cfg['fuel'];h_fuel=gas.enthalpy_mass
    with np.load(Path(pdf)/'table.npz') as tab:
        ei=int(np.argmin(abs(tab['eta'])));names=list(tab['columns'])
        rows=tab['values'][:,0,-1,ei];idx=int(np.argmax(rows[:,names.index('T_K')]))
        zhot=float(tab['Zmean'][idx]);chot=float(rows[idx,names.index('C')])
    seed=(np.hypot(centers[:,0],centers[:,1])<.035)&(centers[:,2]>.005)&(centers[:,2]<.10)&(not cold)
    Z=np.where(seed,zhot,0.);C=np.where(seed,chot,0.);ha=h_air+Z*(h_fuel-h_air)
    field('Zmean','0 0 0 0 0 0 0',Z,fixed(0),'type inletOutlet; inletValue uniform 0; value uniform 0;','type zeroGradient;')
    field('C','0 0 0 0 0 0 0',C,fixed(0),'type inletOutlet; inletValue uniform 0; value uniform 0;','type zeroGradient;')
    field('Zvar','0 0 0 0 0 0 0',0.,fixed(0),'type zeroGradient;','type zeroGradient;')
    wallz=patches['walls'][0][:,2]+.114
    Tw=np.full(len(wallz),298.) if cold else np.interp(wallz,[.099,.165,.231,.297,.429,.561,.693,.826,.958,1.090],np.array([93,93,95,99,103,112,114,121,133,136])+273.15)
    field('T','0 0 0 1 0 0 0',298.,calc(298),calc(298),fixed(Tw))
    field('ha','0 2 -2 0 0 0 0',ha,fixed(h_air),f'type inletOutlet; inletValue uniform {h_air}; value uniform {h_air};',fixed(h_air))
    field('U','0 1 -1 0 0 0 0',np.zeros((len(centers),3)),fixed(U,True),'type pressureInletOutletVelocity; value uniform (0 0 0);','type noSlip;',True)
    field('p','1 -1 -2 0 0 0 0',101325.,'type zeroGradient;',fixed(101325),'type zeroGradient;')
    field('k','0 2 -2 0 0 0 0',.01,fixed(kin),'type inletOutlet; inletValue uniform .01; value uniform .01;','type kqRWallFunction; value uniform .01;')
    field('epsilon','0 2 -3 0 0 0 0',.01,fixed(eps),'type inletOutlet; inletValue uniform .01; value uniform .01;','type epsilonWallFunction; value uniform .01;')
    field('nut','0 2 -1 0 0 0 0',0.,calc(),calc(),'type nutkWallFunction; value uniform 0;')
    field('alphat','1 -1 -1 0 0 0 0',0.,calc(),calc(),'type compressible::alphatWallFunction; Prt .85; value uniform 0;')
    field('Ydefault.carrier','0 0 0 0 0 0 0',1/gas.n_species,calc(1/gas.n_species),calc(1/gas.n_species),calc(1/gas.n_species))
    if radiation:
        write('constant/boundaryRadiationProperties', '\n'.join(
            name+' { type lookup; emissivity '+str(emissivity)+'; absorptivity '+str(emissivity)+'; transmissivity 0; }'
            for name,emissivity in [('airInlet',1),('outlet',1),('walls',.8)]))
        field('G','1 0 -3 0 0 0 0',4*5.670374419e-8*298**4,'type MarshakRadiation; emissivityMode lookup; emissivity uniform 1; value uniform 0;', 'type MarshakRadiation; emissivityMode lookup; emissivity uniform 1; value uniform 0;', 'type MarshakRadiation; emissivityMode lookup; emissivity uniform .8; value uniform 0;')
    write('constant/g','dimensions [0 1 -2 0 0 0 0]; value (0 0 -9.81);','uniformDimensionedVectorField')
    # Near-nozzle ring source based only on z=5 mm measurements. Downstream data are held out.
    d=data('A7.csv');d=d[(d['z_mm']==5)&(d['r_mm']>=0)]
    vel=data('A8.csv');vel=vel[vel['z_mm']==5]
    radii=d['r_mm']*.001;edges=np.r_[0,(radii[:-1]+radii[1:])/2,radii[-1]+(radii[-1]-radii[-2])/2]
    flux=d['flux_cm_s']*.01*np.pi*np.diff(edges**2);weights=flux/flux.sum()
    injections=[]
    for i,(rr,weight,diameter) in enumerate(zip(radii,weights,d['D32_um']*1e-6)):
        uzd=float(np.interp(rr,vel['r_mm']*.001,vel['uz']));urd=float(np.interp(rr,vel['r_mm']*.001,vel['ur']))
        speed=np.hypot(uzd,urd);positions=[]
        for t in np.linspace(0,2*np.pi,12,endpoint=False):
            positions.append(f'(({rr*np.cos(t):.12g} {rr*np.sin(t):.12g} .00500001) ({urd*np.cos(t)/speed:.12g} {urd*np.sin(t)/speed:.12g} {uzd/speed:.12g}))')
        injections.append(f'ring{i} {{ type coneInjection; SOI 0; massFlowRate constant {3/3600*weight:.15g}; parcelBasisType mass; positionAxis ('+' '.join(positions)+f'); duration 1; parcelsPerInjector {parcels}; flowRateProfile constant 1; Umag constant {speed}; thetaInner constant 0; thetaOuter constant 0; sizeDistribution {{ type fixedValue; fixedValueDistribution {{ value {diameter}; }} }} }}')
    template=(ROOT/'openfoam/tutorials/methanolSpray/constant/sprayCloudProperties').read_text()
    import re
    a=template.index(' injectionModels');b=template.index(' dispersionModel',a)
    template=template[:a]+' injectionModels {\n'+'\n'.join(injections)+'\n }\n'+template[b:]
    template=template[template.index('solution'):].replace('active true;','active '+('false' if cold else 'true')+';',1).replace('T0 300','T0 298').replace('maxTrackTime .02','maxTrackTime 3').replace('sphereDrag;','sphereDrag; gravity;')
    template=template.replace('cloudFunctions {}','cloudFunctions { tracks { type particleTracks; trackInterval 1; maxSamples 10000; resetOnWrite true; } }')
    write('constant/sprayCloudProperties',template)
    # Native Lagrangian steady parcel sampling is supplied separately by report.py.
    control=(case/'system/controlDict').read_text();control=re.sub(r'endTime\s+[^;]+;',f'endTime {iterations};',control);control=re.sub(r'writeInterval\s+[^;]+;','writeInterval 100;',control)
    gaspoints=data('A5.csv' if cold else 'A6.csv');gp=np.column_stack((gaspoints['r_mm']*.001,np.zeros(len(gaspoints)),gaspoints['z_mm']*.001))
    ex=data('A9.csv');ep=np.column_stack((.8382+ex['r_mm']*.001*np.cos(np.deg2rad(ex['angle_deg'])),ex['r_mm']*.001*np.sin(np.deg2rad(ex['angle_deg'])),np.full(len(ex),1.1306-1e-5)))
    points=np.vstack((gp,ep));np.savetxt(case/'probe_locations.csv',points,delimiter=',',header='x,y,z',comments='')
    fields='U T "fgm_Y_.*"'
    lib='libsampling.dll' if platform=='windows' else 'libsampling.so'
    ff='libfieldFunctionObjects.dll' if platform=='windows' else 'libfieldFunctionObjects.so'
    extra=''
    for name,patch in [('flowIn','airInlet'),('flowOut','outlet')]:
        extra+=f'{name} {{ type surfaceFieldValue; libs ("{ff}"); writeControl timeStep; writeInterval 1; regionType patch; name {patch}; operation sum; fields (phi); writeFields false; }}\n'
        extra+=f'{name}Energy {{ type surfaceFieldValue; libs ("{ff}"); writeControl timeStep; writeInterval 1; regionType patch; name {patch}; operation weightedSum; weightField phi; fields (ha); writeFields false; }}\n'
    extra+=f'evaporation {{ type volFieldValue; libs ("{ff}"); writeControl timeStep; writeInterval 1; regionType all; operation volIntegrate; fields (massSource); writeFields false; }}\n'
    extra+=f'wallHeat {{ type wallHeatFlux; libs ("{ff}"); writeControl timeStep; writeInterval 1; patches (walls); }}\n'
    extra+=f'wallPower {{ type surfaceFieldValue; libs ("{ff}"); writeControl timeStep; writeInterval 1; regionType patch; name walls; operation areaIntegrate; fields (wallHeatFlux); writeFields false; }}\n'
    control+='\nfunctions { benchmarkProbes { type probes; libs ("'+lib+'"); writeControl timeStep; writeInterval 1; fields ('+fields+'); probeLocations ('+' '.join('('+' '.join(map(str,p))+')' for p in points)+'); }\n'+extra+'}\n'
    (case/'system/controlDict').write_text(control)
    manifest={'reference':'Widmann & Presser 2002','mode':'cold-air' if cold else 'reacting','mesh_level':level,'pdf':str(Path(pdf).resolve()),'table_z_count':cfg['z_count'],
      'validation_status':'NOT VALIDATED; prepared benchmark with documented model assumptions',
      'inlet_profile':profile,'inlet_flow_before_scaling_m3_s':raw_flow,'inlet_velocity_scale':scale,'inlet_flow_after_scaling_m3_s':float(areas@U[:,2]),
      'liquid_flow_kg_s':0 if cold else 3/3600,'spray_inlet_z_m':.005,'parcels_per_injector':parcels,'injection_ring_count':len(d),'azimuth_positions_per_ring':12,
      'assumptions':['stair-step cylindrical boundaries; refine geometry with mesh', 'side outlet height equals chamber top; sharp intersecting-cylinder elbow',
       '298 K represents reported ambient inlet conditions','inlet velocity rescaled to measured total air flow; RMS scaled consistently',
       'inlet turbulence length .007 m is a model assumption','wall thermocouple heights interpreted from chamber floor; endpoint temperatures extended to end caps/duct',
       'z=5 mm rings: fixed D32 per ring, mean axial/radial velocities; zero droplet swirl, no measured joint diameter-velocity PDF',
       'z=5 mm surviving liquid flow assumed equal to 3 kg/h; evaporation upstream is not reconstructed','no atomization, breakup or collision; no stochastic dispersion in baseline',
       'initial hot gas seed is numerical ignition, not a measured pilot','exit polar-angle zero mapped to +x; check orientation before strict outlet comparison',
       'P1 constant absorption/emission 1/m with wall emissivity .8 is a sensitivity case, not a validated spectral radiation model' if radiation else 'radiation off diagnostic baseline; not full thermal validation'],
      'gas_probe_count':len(gp),'exhaust_probe_count':len(ep),'held_out_spray_planes_mm':[15,25,35,45,55,65]}
    (case/'benchmark.json').write_text(json.dumps(manifest,indent=2))
    return manifest

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--pdf',required=True,type=Path);p.add_argument('--case',required=True,type=Path)
    p.add_argument('--mesh',choices=['coarse','medium','fine'],default='coarse');p.add_argument('--cold',action='store_true');p.add_argument('--radiation',action='store_true')
    p.add_argument('--parcels',type=int,default=12);p.add_argument('--iterations',type=int,default=2000);p.add_argument('--platform',choices=['windows','linux'],default='windows')
    a=p.parse_args();print(json.dumps(prepare(a.pdf,a.case,a.mesh,a.cold,a.parcels,a.iterations,a.platform,a.radiation),indent=2))
