"""Non-FGM EWT integration matrix for the native Windows v2106 runtime."""
from pathlib import Path
import sys,json,re
import numpy as np
import pyvista as pv
ROOT=Path(__file__).resolve().parents[2]
sys.path[:0]=[str(ROOT/'FoamStudio'),str(ROOT/'openfoam/tools')]
from foamstudio.core.model import CaseModel,BoundaryCondition
from foamstudio.core.casewriter import CaseWriter
from build_oscar_tutorials import runfoam
BASE=ROOT/'output/ewt-nonfgm-validated'
BASE.mkdir(exist_ok=True)
results=[]
for variant in ['standard','realizable']:
    for thermal in [False,True]:
        for fine in [False,True]:
            name=f'{variant}-'+('heated' if thermal else 'cold')+'-'+('fine' if fine else 'coarse')
            case=BASE/name
            if case.exists():raise RuntimeError(f'Refusing to overwrite {case}')
            m=CaseModel(title=name);m.models.species='off';m.models.energy=thermal
            v=m.models.viscous;v.model='k-epsilon';v.ke_variant=variant;v.near_wall='enhanced'
            m.run.iterations=300;m.run.autosave_every=300;m.residuals.check_convergence=False
            m.methods.momentum='first-order-upwind';m.methods.energy='first-order-upwind'
            m.init.velocity=[10,0,0]
            m.boundaries=[BoundaryCondition('inlet','velocity-inlet',vel_spec='components',vel_vec=[10,0,0],temperature=300,turb_spec='intensity-hydraulic-diameter',hydraulic_diameter=.04),
                BoundaryCondition('outlet','pressure-outlet'),
                BoundaryCondition('heatedWall','wall','wall',thermal_condition='temperature',wall_temperature=350),
                BoundaryCondition('centre','symmetry','symmetryPlane'),BoundaryCondition('frontAndBack','empty','empty')]
            w=CaseWriter(m,case);w.initialize_properties_from_inlet();w.write_all()
            text=(ROOT/'openfoam/tutorials/enhancedWallTreatment/fine/system/blockMeshDict').read_text()
            text=text.replace('(1 0', '(.2 0').replace('(1 .01', '(.2 .01')
            text=text.replace('(80 80 1)','(40 40 1)' if fine else '(40 8 1)')
            if not fine:text=text.replace('(1 100 1)','(1 1 1)')
            (case/'system/blockMeshDict').write_text(text,encoding='utf-8')
            runfoam(case,'blockMesh');assert 'Mesh OK.' in runfoam(case,'checkMesh')
            w.write_all();m.save(case)
            log=runfoam(case,w.solver)
            assert re.search(r'^End\s*$',log,re.M),log[-3000:]
            modelname='fgmEWTKEpsilon' if variant=='standard' else 'fgmEWTRealizableKEpsilon'
            assert f'Selecting RAS turbulence model {modelname}' in log or f'Selecting turbulence model type RAS' in log
            reader=pv.OpenFOAMReader(str(case/(name+'.foam')));reader.set_active_time_value(300)
            data=reader.read();fluid=data['internalMesh']
            fields={}
            for f in ['U','p','k','epsilon','nut','T','alphat']:
                if f not in fluid.cell_data:continue
                a=np.asarray(fluid.cell_data[f]);assert np.isfinite(a).all(),(name,f)
                if f in ['k','epsilon']:assert a.min()>0,(name,f,a.min())
                if f in ['nut','alphat']:assert a.min()>=0,(name,f,a.min())
                fields[f]=[float(a.min()),float(a.max())]
            wall=data['boundary']['heatedWall']
            yp=np.asarray(wall.cell_data['yPlus'])
            result=dict(case=name,solver=w.solver,iterations=300,cells=fluid.n_cells,fields=fields,yPlus=[float(yp.min()),float(yp.max())],completed=True)
            results.append(result);print(json.dumps(result),flush=True)
            (BASE/'results.json').write_text(json.dumps(results,indent=2),encoding='utf-8')
