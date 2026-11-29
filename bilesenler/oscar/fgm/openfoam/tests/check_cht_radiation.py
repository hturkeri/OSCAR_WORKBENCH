"""P1 regression, interface balance and independent nonlinear 1-D BVP."""
from pathlib import Path
import argparse
import json
import re
import numpy as np
from scipy.integrate import solve_bvp
from check_cht import latest, patch_value
from check_smoke import scalar_field

ROOT=Path(__file__).resolve().parents[1]
# OpenCFD v2412 etc/controlDict SI constants (rounded CODATA defaults).
SIGMA=2*np.pi**5*(1.38065e-23)**4/(15*(6.62607e-34)**3*(2.99792e8)**2)
A=100.
GAMMA=1/(3*A)


def independent_solution():
    # y = T, dT/dx, G, dG/dx. Black Marshak walls and opaque solid.
    def fun(x,y):
        source=A*(y[2]-4*SIGMA*y[0]**4)
        return np.vstack((y[1],-source/.1,y[3],source/GAMMA))
    def bc(l,r):
        return np.array([l[0]-400,
            l[2]-2*GAMMA*l[3]-4*SIGMA*400**4,
            r[2]+2*GAMMA*r[3]-4*SIGMA*r[0]**4,
            .1*r[1]+GAMMA*r[3]+100*(r[0]-300)])
    x=np.linspace(0,.01,80)
    t=400-9000*x
    y=np.vstack((t,np.full_like(x,-9000),4*SIGMA*t**4,
                 -16*SIGMA*t**3*9000))
    result=solve_bvp(fun,bc,x,y,tol=1e-7,max_nodes=10000)
    assert result.success, result.message
    return result


def check(base,output):
    report={}
    for mode in ('steady','transient'):
        data={};arrays={}
        for kind in ('fgm','reference'):
            case=base/(mode+'_'+kind);time=latest(case)
            log=(case/'log.solver').read_text()
            assert '\nEnd' in log and 'FOAM FATAL' not in log
            assert 'Selecting radiationModel P1' in log
            n=int(re.search(r'List<scalar>\s+(\d+)',(time/'gas/T').read_text())[1])
            t=scalar_field(time/'gas/T',n);s=scalar_field(time/'wall/T',n)
            g=scalar_field(time/'gas/G',n)
            tw=patch_value(time/'gas/T','interface')
            ts=patch_value(time/'wall/T','interface')
            qr=patch_value(time/'gas/qr','interface')
            qg=.1*(t[-1]-tw)/(.005/n);qs=(ts-s[0])/(.005/n)
            residual=qg+qr-qs
            assert abs(tw-ts)<1e-4,(mode,kind,tw,ts)
            assert abs(residual)<.01,(mode,kind,residual)
            assert abs(qr)>1, 'Radiation must be active'
            # Integrated P1 conservation: boundary radiation = -volume source.
            qr0=patch_value(time/'gas/qr','outside')
            balance=qr0+qr+np.sum(A*(g-4*SIGMA*t**4))*.01/n
            assert abs(balance)<.02,(mode,kind,balance)
            if kind=='fgm':
                assert max(abs(scalar_field(time/'gas/FGM_hResidual',n)))<.01
            arrays[kind]=(t,s,g)
            data[kind]=dict(interface_T_K=tw,radiative_flux_W_m2=qr,
                conductive_gas_flux_W_m2=qg,solid_flux_W_m2=qs,
                interface_balance_error_W_m2=residual,P1_balance_error_W_m2=balance)
        error=max(float(np.max(abs(a-b))) for a,b in zip(arrays['fgm'][:2],arrays['reference'][:2]))
        assert error<.01,(mode,error)
        data['maximum_temperature_difference_K']=error
        if mode=='steady':
            sol=independent_solution();x=(np.arange(n)+.5)*.01/n
            exactt=sol.sol(x)[0];tw=sol.sol(.01)[0]
            exacts=tw-(tw-300)*x/.01
            error=max(np.max(abs(arrays['fgm'][0]-exactt)),np.max(abs(arrays['fgm'][1]-exacts)))
            assert error<.3,(n,error)
            data['independent_BVP_temperature_error_K']=float(error)
            data['independent_BVP_interface_T_K']=float(tw)
        report[mode]=data
    output.write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps(report,indent=2))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--base',type=Path,default=ROOT/'tutorials/chtRadiation')
    p.add_argument('--output',type=Path,default=ROOT/'tests/cht_radiation_results.json')
    args=p.parse_args();check(args.base,args.output)
