"""Verify actual EWT channel results, conservation and matched thermo reference."""
from pathlib import Path
import json
import re
import numpy as np
from check_smoke import scalar_field

ROOT=Path(__file__).resolve().parents[1]
BASE=ROOT/'tutorials/enhancedWallTreatment'

def patch(path,name,n):
    s=path.read_text().split('boundaryField',1)[1]
    s=re.search(r'\b'+name+r'\s*\{([^}]+)\}',s,re.S)[1]
    m=re.search(r'value\s+uniform\s+([^;]+);',s)
    if m:return np.full(n,float(m[1]))
    m=re.search(r'value\s+nonuniform\s+List<scalar>\s+(\d+)\s*\((.*?)\)',s,re.S)
    if not m:raise ValueError(f'No patch values: {path}:{name}')
    a=np.fromstring(m[2],sep=' ');assert len(a)==n
    return a

def velocity(path,n):
    s=path.read_text().split('boundaryField',1)[0]
    m=re.search(r'internalField\s+nonuniform\s+List<vector>\s+\d+\s*\((.*)\)\s*;',s,re.S)
    a=np.fromstring(m[1].replace('(',' ').replace(')',' '),sep=' ').reshape(n,3)
    assert np.isfinite(a).all();return a

def check():
    report={}; data={}
    for name,ny,grading in [('fine',80,100),('coarse',6,1),('coarseReference',6,1)]:
        case=BASE/name; step=2400 if ny>6 else 1200; end=case/str(step); n=80*ny
        log=(case/'log.solver').read_text()
        assert '\nEnd' in log and 'FOAM FATAL' not in log,name
        assert 'Selecting RAS turbulence model fgmEWTKEpsilon' in log
        t=scalar_field(end/'T',n);u=velocity(end/'U',n)
        k=scalar_field(end/'k',n);eps=scalar_field(end/'epsilon',n)
        nut=scalar_field(end/'nut',n);at=scalar_field(end/'alphat',n)
        assert np.all(k>0) and np.all(eps>0) and np.all(nut>=0) and np.all(at>=0)
        assert t.min()>295 and t.max()<351
        yp=patch(end/'yPlus','heatedWall',80)
        q=patch(end/'wallHeatFlux','heatedWall',80)
        wallPower=float(q.sum()*.001/80)
        ratio=grading**(1/(ny-1));dy=ratio**np.arange(ny);dy*=.01/dy.sum()
        phiIn=patch(end/'phi','inlet',ny);phiOut=patch(end/'phi','outlet',ny)
        massError=float(abs(phiIn.sum()+phiOut.sum())/abs(phiIn.sum()))
        assert massError<1e-5,(name,massError)
        h=1000*t
        inlet=np.arange(ny)*80;outlet=inlet+79
        energyFlow=float(np.sum(phiIn*(300000+200))+np.sum(phiOut*(h[outlet]+.5*np.sum(u[outlet]**2,axis=1))))
        alphatIn=patch(end/'alphat','inlet',ny)
        inletHeat=float(np.sum((.0001+alphatIn)*(300000-h[inlet])/(1/160)*dy*.001))
        energyError=abs(energyFlow-wallPower-inletHeat)/wallPower
        assert energyError<.01,(name,energyError)
        tail=log.split(f'Time = {step}')[-1]
        residuals={f:float(v) for f,v in re.findall(r'Solving for (Ux|Uy|ha|h|k), Initial residual = ([\deE+.-]+)',tail)}
        assert max(residuals.values())<1e-4,(name,residuals)
        report[name]=dict(cells=n,yPlus_min=float(yp.min()),yPlus_max=float(yp.max()),
            wall_heat_W=wallPower,relative_mass_imbalance=massError,
            relative_energy_imbalance=float(energyError),final_initial_residuals=residuals,
            min_T_K=float(t.min()),max_T_K=float(t.max()))
        data[name]=(t,u,yp,q)
    assert report['fine']['yPlus_max']<3
    assert report['coarse']['yPlus_min']>30
    errT=float(np.max(abs(data['coarse'][0]-data['coarseReference'][0])))
    errU=float(np.max(abs(data['coarse'][1]-data['coarseReference'][1])))
    assert errT<.02 and errU<.02,(errT,errU)
    report['matched_thermo_reference']=dict(max_T_difference_K=errT,max_U_difference_m_s=errU)
    report['coarse_vs_fine_wall_heat_relative_difference']=abs(
        report['coarse']['wall_heat_W']/report['fine']['wall_heat_W']-1)
    report['scope']='Numerical verification; not Fluent equivalence or experimental validation.'
    (ROOT/'tests/ewt_results.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps(report,indent=2))
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    fig,ax=plt.subplots(1,2,figsize=(10,4),layout='constrained')
    x=(np.arange(80)+.5)/80
    for name,(_,_,yp,q) in data.items():
        ax[0].semilogy(x,yp,label=name);ax[1].plot(x,q/1000,label=name)
    ax[0].set(xlabel='x [m]',ylabel='y+',title='First-cell wall distance')
    ax[1].set(xlabel='x [m]',ylabel='Heat flux [kW/m²]',title='Heat entering the gas')
    for a in ax:a.legend();a.grid(alpha=.25)
    fig.savefig(ROOT/'tests/ewt_channel.png',dpi=170)

if __name__=='__main__':check()
