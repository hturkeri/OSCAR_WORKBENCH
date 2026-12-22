"""n-dodecane/air 1 atm flame speed: experiment vs SK54 (Cantera mixture-averaged), and
own solver vs Cantera at unity Lewis.  usage: deney.py <set> <index>"""
import sys, glob, json, time
F=__import__('os').path.dirname(__import__('os').path.dirname(__import__('os').path.dirname(__import__('os').path.abspath(__file__))))
sys.path.insert(0,F)
import cantera as ct, numpy as np
from laminar_flame import StrainedPremixedFlame
D=json.load(open(__import__('os').path.join(__import__('os').path.dirname(__import__('os').path.abspath(__file__)),'deney.json')))
key=sys.argv[1]; i=int(sys.argv[2]); phi,sl_exp=D[key][i]
Tu={'Ji2010_400K_1atm':403.,'Kumar2007_400K_1atm':400.,'Kumar2007_470K_1atm':470.}[key]
mech=glob.glob(F+'/mechanisms/Yao2017_SK54/*.yaml')[0]
gas=ct.Solution(mech); p=ct.one_atm
out=dict(set=key,phi=phi,Tu=Tu,SL_exp_cm_s=sl_exp)
def free(model):
    gas.transport_model=model
    gas.TP=Tu,p; gas.set_equivalence_ratio(phi,'NC12H26:1','O2:1,N2:3.76')
    f=ct.FreeFlame(gas,width=0.03); f.set_refine_criteria(ratio=3,slope=0.06,curve=0.12)
    t=time.time(); f.solve(loglevel=0,auto=True)
    h=f.enthalpy_mass
    return dict(SL_cm_s=100*float(f.velocity[0]),seconds=time.time()-t,points=len(f.grid),dh_J_kg=float(abs(h-h[0]).max()),Tend=float(f.T[-1]))
for tag,model in (('ct_mixavg','mixture-averaged'),('ct_le1','unity-Lewis-number')):
    try: out[tag]=free(model)
    except Exception as e: out[tag]=dict(error=repr(e)[:200])
    print(tag,out[tag],flush=True)
gas.transport_model='unity-Lewis-number'
for K in (20.,5.):
    try:
        gas.TP=Tu,p; gas.set_equivalence_ratio(phi,'NC12H26:1','O2:1,N2:3.76')
        r=StrainedPremixedFlame(gas,K,timeout=900).solve()
        out[f'own_K{K:g}']=dict(Sc_cm_s=100*r.stats['consumption_speed_m_s'],seconds=r.stats['seconds'],points=len(r.grid),
            dh_J_kg=r.stats['max_enthalpy_error_J_kg'],Tend=float(r.T[-1]),Teq=r.equilibrium_T)
    except Exception as e: out[f'own_K{K:g}']=dict(error=repr(e)[:200])
    print(K,out[f'own_K{K:g}'],flush=True)
json.dump(out,open(f'/tmp/exp/out/{key}_{i:02d}.json','w'),indent=1)
