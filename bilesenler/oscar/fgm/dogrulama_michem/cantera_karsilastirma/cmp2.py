"""Matched comparison: own solver vs Cantera FreeFlame (unity Lewis) at one Z."""
import sys, glob, time, json
F=__import__('os').path.dirname(__import__('os').path.dirname(__import__('os').path.dirname(__import__('os').path.abspath(__file__))))
sys.path.insert(0,F)
import cantera as ct, numpy as np
from laminar_flame import StrainedPremixedFlame
from fgm import Config, stream_enthalpies, set_inlet, clustered_z_grid
iz=int(sys.argv[1])
mech=glob.glob(F+'/mechanisms/Yao2017_SK54/*.yaml')[0]
cfg=Config(mechanism=mech,fuel='NC12H26:1',fuel_temperature=300.,oxidizer_temperature=713.,pressure=16.4e5)
gas=ct.Solution(mech); gas.transport_model='unity-Lewis-number'
hf,ho=stream_enthalpies(gas,cfg)
gas.TP=713,16.4e5; gas.set_equivalence_ratio(1.,cfg.fuel,cfg.oxidizer); zst=gas.mixture_fraction(cfg.fuel,cfg.oxidizer)
z=float(clustered_z_grid(50,zst,3.)[iz])
h0=set_inlet(gas,cfg,z,0.,hf,ho); Tu=gas.T; Yu=gas.Y.copy(); phi=gas.equivalence_ratio(cfg.fuel,cfg.oxidizer)
out={'iz':iz,'Z':z,'phi':phi,'Tu':Tu,'h0':h0}
res={}
def mine(tag,K,pe):
    gas.TPY=Tu,cfg.pressure,Yu
    r=StrainedPremixedFlame(gas,K,inlet_peclet=pe,timeout=900).solve()
    res[tag]=dict(x=r.grid,T=r.T,Y=r.Y,rho=r.density,w=r.net_production_rates,h=r.enthalpy_mass,m=r.mass_flux)
    out[tag]=dict(seconds=r.stats['seconds'],points=len(r.grid),Sc=r.stats['consumption_speed_m_s'],upstream_m=-r.grid[0],
                  dh=r.stats['max_enthalpy_error_J_kg'],Tend=float(r.T[-1]),Teq=r.equilibrium_T)
    print(tag,out[tag],flush=True); return r
def cantera_free(tag,r,upstream):
    """FreeFlame started from our profile; `upstream` = fresh-side length before the pinned point [m]."""
    x=r.grid; s=(r.Y-Yu)@((r.equilibrium_Y-Yu)/((r.equilibrium_Y-Yu)@(r.equilibrium_Y-Yu)))
    istag=int(np.argmax(r.mass_flux<=0)); 
    xcut=0.6*x[istag]
    keep=x<=xcut
    g=x[keep]; T=r.T[keep]; Y=r.Y[keep]; u=(r.mass_flux/r.density)[keep]
    if upstream>-g[0]:
        extra=np.linspace(-upstream,g[0],40)[:-1]
        g=np.r_[extra,g]; T=np.r_[np.full(len(extra),T[0]),T]; Y=np.vstack([np.tile(Y[0],(len(extra),1)),Y]); u=np.r_[np.full(len(extra),u[0]),u]
    g=g-g[0]
    gas.TPY=Tu,cfg.pressure,Yu
    f=ct.FreeFlame(gas,grid=g); f.transport_model='unity-Lewis-number'
    f.set_initial_guess()
    pos=g/g[-1]
    mdot=float(np.interp(0.,x,r.mass_flux))
    f.set_profile('T',pos,T); f.set_profile('velocity',pos,mdot/np.interp(g+ (x[keep][0] if upstream<=-x[0] else -upstream),x,r.density))
    for k,name in enumerate(gas.species_names): f.set_profile(name,pos,Y[:,k])
    f.fixed_temperature=float(np.interp(0.,x,r.T))
    f.set_refine_criteria(ratio=3,slope=cfg.slope,curve=cfg.curve)
    st=time.monotonic()
    def intr(_):
        if time.monotonic()-st>900: raise TimeoutError
        return 0.
    f.set_interrupt(intr)
    t=time.time(); f.solve(loglevel=0,auto=False); dt=time.time()-t
    hh=f.enthalpy_mass; i=int(np.argmax(abs(hh-h0)))
    xf=f.fixed_temperature_location
    res[tag]=dict(x=f.grid-xf,T=f.T,Y=f.Y.T,rho=f.density,w=f.net_production_rates.T,h=hh,m=f.density*f.velocity)
    out[tag]=dict(seconds=dt,points=len(f.grid),SL=float(f.velocity[0]),upstream_m=float(xf),domain_m=float(f.grid[-1]),
        dh=float(abs(hh-h0).max()),dh_as_K=float(abs(hh[i]-h0)/f.cp_mass[i]),dh_at_T=float(f.T[i]),Tend=float(f.T[-1]))
    print(tag,out[tag],flush=True)
r50=mine('own_K50',50.,30.)
mine('own_K500',500.,30.)
try: cantera_free('ct_free_short',r50,0.)
except Exception as e: print('ct short failed',repr(e)[:300]); out['ct_free_short_error']=repr(e)[:300]
if len(sys.argv)>2:
    pe=float(sys.argv[2]); rl=mine('own_K50_long',50.,pe)
    try: cantera_free('ct_free_long',r50,-rl.grid[0])
    except Exception as e: print('ct long failed',repr(e)[:300]); out['ct_free_long_error']=repr(e)[:300]
np.savez(f'/tmp/lf/cmp/z{iz:03d}.npz',**{f'{t}__{k}':v for t,d in res.items() for k,v in d.items()},species=np.array(gas.species_names))
json.dump(out,open(f'/tmp/lf/cmp/z{iz:03d}.json','w'),indent=1)
