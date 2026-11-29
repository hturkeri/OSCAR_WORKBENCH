"""Two-way radiation: parcel response, closed-box energy and independent ODE."""
from pathlib import Path
import json
import re
import numpy as np
from scipy.integrate import solve_ivp
from check_smoke import scalar_field
from check_cht_radiation import SIGMA,ROOT


def parcel_field(path):
    text=path.read_text()
    match=re.search(r'\n\s*(\d+)\s*\n?\s*\(([^()]*)\)',text,re.S)
    if match:
        values=np.fromstring(match[2],sep=' ')
    else:
        match=re.search(r'\n\s*(\d+)\s*\{([^{}]+)\}',text,re.S)
        assert match,path
        values=np.full(int(match[1]),float(match[2]))
    assert len(values)==int(match[1]) and np.isfinite(values).all(),path
    return values


def cp(t):return 3358.09250358904-11.8781599151114*t+.0305536483365583*t*t
def h(t):return 3358.09250358904*t-5.9390799575557*t*t+.01018454944551943*t**3
def rho_liquid(t):return 73.952936/.27192**(1+(1-t/512.58)**.2331)


def check(case):
    state=json.loads((case/'initial_state.json').read_text())
    log=(case/'log.solver').read_text()
    assert '\nEnd' in log and 'FOAM FATAL' not in log
    times=sorted((p for p in case.iterdir() if p.is_dir() and re.fullmatch(r'[0-9.eE+-]+',p.name) and float(p.name)>0),key=lambda p:float(p.name))
    tg0,tp0=state['Tgas'],state['Tparcel'];v=state['volume'];dt=state['dt'];eps=state['epsilon']
    R=8314.46261815324/28.0134
    # Same piecewise linear density as the deliberately synthetic FGM table.
    nodes=np.linspace(250,450,101)
    rhog0=np.interp(tg0,nodes,101325/(R*nodes))
    mg=rhog0*v;eg0=mg*1000*tg0-101325*v
    m=rho_liquid(tp0)*np.pi/6*state['diameter']**3
    count=state['nParticle']*state['parcels'];ml=m*count
    eg=[];el=[];tg=[];tp=[];q=[];lag=[];balance=[]
    for time in times:
        cloud=time/'lagrangian/sprayCloud'
        t=parcel_field(cloud/'T');d=parcel_field(cloud/'d');rho=parcel_field(cloud/'rho');n=parcel_field(cloud/'nParticle')
        assert len(t)==state['parcels']
        masses=n*rho*np.pi/6*d**3
        np.testing.assert_allclose(masses.sum(),ml,rtol=1e-9)
        gas={name:scalar_field(time/name,2) for name in ('T','rho','ha','p','G','parcelRadiationSource','parcelRadiationCorrection','massSource','FGM_hResidual')}
        assert max(abs(gas['massSource']))<1e-12
        assert max(abs(gas['FGM_hResidual']))<.01
        np.testing.assert_allclose(gas['rho'].mean()*v,mg,rtol=1e-7)
        eg.append(float(np.mean(gas['rho']*gas['ha']-gas['p'])*v-eg0))
        el.append(float(np.sum(masses*(h(t)-h(tp0)))))
        tg.append(float(np.mean(gas['T'])));tp.append(float(np.mean(t)))
        q.append(float(np.mean(gas['parcelRadiationSource'])*v))
        lag.append(float(np.mean(gas['parcelRadiationCorrection'])*v))
        sg=state['gasAbsorption']*(gas['G']-4*SIGMA*gas['T']**4)
        balance.append(float(np.mean(sg+gas['parcelRadiationCorrection']+gas['parcelRadiationSource'])*v))
    t=np.array([float(p.name) for p in times]);eg=np.array(eg);el=np.array(el);q=np.array(q)
    # Exact exchange bookkeeping (native parcel Cp is frozen per substep).
    history=np.array([float(x) for x in re.findall(r'FGM parcel radiative absorption \[W\]:\s*([\deE.+-]+)',log)])
    assert len(history)==round(float(t[-1])/dt)
    exchanged=(np.cumsum(history)*dt)[np.rint(t/dt).astype(int)-1]
    scale=max(abs(exchanged[-1]),1e-10)
    conservative_error=float(max(abs(eg+exchanged)))
    thermodynamic_error=float(max(abs(eg+el)))
    assert conservative_error<max(2e-8,scale*2e-4),(case.name,conservative_error,scale)
    assert thermodynamic_error<max(2e-8,scale*3e-3),(case.name,thermodynamic_error,scale)
    assert max(abs(np.array(balance)))<1e-7,(case.name,max(abs(np.array(balance))))
    def rhs(_,y,table_thermo=False):
        gas,drop=y
        diameter=(6*m/(np.pi*rho_liquid(drop)))**(1/3)
        ap=eps*count*np.pi/4*diameter**2/v
        a=state['gasAbsorption']
        power=v*4*SIGMA*a*ap/(a+ap)*(gas**4-drop**4)
        capacity=mg*(1000-R)
        if table_thermo:
            # At fixed volume p=pRef*mass/(V*rhoTable(T)). Differentiate
            # Egas=mass*Cp*T-p*V using the actual piecewise-linear table.
            rho_nodes=101325/(R*nodes)
            i=int(np.clip(np.searchsorted(nodes,gas)-1,0,len(nodes)-2))
            slope=(rho_nodes[i+1]-rho_nodes[i])/(nodes[i+1]-nodes[i])
            rhot=np.interp(gas,nodes,rho_nodes)
            capacity=mg*(1000+101325*slope/rhot**2)
        return [-power/capacity,power/(ml*cp(drop))]
    ideal=solve_ivp(rhs,(0,float(t[-1])),[tg0,tp0],t_eval=t,rtol=1e-11,atol=1e-11)
    assert ideal.success
    ideal_error=float(np.max(abs(np.array([tg,tp])-ideal.y)))
    exact=solve_ivp(lambda t,y:rhs(t,y,True),(0,float(t[-1])),[tg0,tp0],t_eval=t,rtol=1e-11,atol=1e-11)
    assert exact.success
    ode_error=float(np.max(abs(np.array([tg,tp])-exact.y)))
    assert ode_error<.002 and ideal_error<.002,(case.name,ode_error,ideal_error)
    if eps==0 or tg0==tp0:
        assert max(abs(np.array(tp)-tp0))<1e-7
        assert max(abs(np.array(tg)-tg0))<1e-6
        assert max(abs(q))<1e-10
    else:
        assert (tp[-1]-tp0)*(tg0-tp0)>0
        assert (tg[-1]-tg0)*(tg0-tp0)<0
    report=dict(gas_final_T_K=tg[-1],parcel_final_T_K=tp[-1],
        maximum_ODE_temperature_error_K=ode_error,parcel_absorbed_energy_J=float(exchanged[-1]),
        ideal_gas_ODE_temperature_error_K=ideal_error,
        maximum_discrete_energy_error_J=conservative_error,
        maximum_thermodynamic_energy_error_J=thermodynamic_error,
        relative_discrete_energy_error=float(conservative_error/scale) if abs(exchanged[-1])>1e-10 else None,
        maximum_radiation_balance_error_W=float(max(abs(np.array(balance)))),
        maximum_lag_correction_W=float(max(abs(np.array(lag)))))
    return report,dict(time=t,gas=np.array(tg),parcel=np.array(tp),exact=exact.y)


if __name__=='__main__':
    report={}
    for name in ('heating','cooling','equilibrium','transparent','heatingFine'):
        report[name],_=check(ROOT/'tutorials/parcelRadiationValidation'/name)
    assert report['heatingFine']['maximum_ODE_temperature_error_K']<report['heating']['maximum_ODE_temperature_error_K']*.75
    (ROOT/'tests/parcel_radiation_results.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps(report,indent=2))
