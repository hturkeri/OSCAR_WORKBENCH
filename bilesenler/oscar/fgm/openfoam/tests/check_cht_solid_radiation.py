"""Independent two-region P1/conduction BVP, including solid volume emission."""
import json
import numpy as np
from scipy.integrate import solve_bvp
from check_cht_radiation import ROOT,SIGMA,A,GAMMA
from check_cht import latest,patch_value
from check_smoke import scalar_field


def fun(x,y):
    rows=[]
    for i,k in ((0,.1),(4,1.)):
        q=A*(y[i+2]-4*SIGMA*y[i]**4)
        rows.extend((y[i+1],-q/k,y[i+3],q/GAMMA))
    return np.vstack(rows)


def bc(l,r):
    return np.array([l[0]-400,r[4]-300,r[0]-l[4],
        -.1*r[1]-GAMMA*r[3]+l[5]+GAMMA*l[7],
        l[2]-2*GAMMA*l[3]-4*SIGMA*l[0]**4,
        r[2]+2*GAMMA*r[3]-4*SIGMA*r[0]**4,
        l[6]-2*GAMMA*l[7]-4*SIGMA*l[4]**4,
        r[6]+2*GAMMA*r[7]-4*SIGMA*r[4]**4])


x=np.linspace(0,.01,80)
y=[]
for start,slope in ((400,-8500),(315,-1500)):
    t=start+slope*x
    y.extend((t,np.full_like(x,slope),4*SIGMA*t**4,16*SIGMA*t**3*slope))
sol=solve_bvp(fun,bc,x,np.array(y),tol=1e-7,max_nodes=10000)
assert sol.success,sol.message
case=ROOT/'tutorials/chtRadiationSolid/steady_fgm'
assert '\nEnd' in (case/'log.solver').read_text()
time=latest(case);n=8;xc=(np.arange(n)+.5)*.01/n
error=0.;balance=[];q=[]
for region,index,k in (('gas',0,.1),('wall',4,1.)):
    t=scalar_field(time/region/'T',n);g=scalar_field(time/region/'G',n)
    error=max(error,float(max(abs(t-sol.sol(xc)[index]))))
    qr=patch_value(time/region/'qr','interface')
    qrout=patch_value(time/region/'qr','outside')
    balance.append(float(qr+qrout+sum(A*(g-4*SIGMA*t**4))*.01/n))
    tw=patch_value(time/region/'T','interface')
    q.append(k*((t[-1]-tw) if region=='gas' else (t[0]-tw))/(.005/n)+qr)
assert error<.3,error
assert max(abs(np.array(balance)))<.02,balance
assert abs(sum(q))<.01,q
report=dict(maximum_BVP_temperature_error_K=error,
            interface_total_flux_balance_W_m2=sum(q),
            volume_radiation_balance_errors_W_m2=balance,
            independent_interface_T_K=float(sol.sol(.01)[0]))
(ROOT/'tests/cht_solid_radiation_results.json').write_text(json.dumps(report,indent=2)+'\n')
print(json.dumps(report,indent=2))
