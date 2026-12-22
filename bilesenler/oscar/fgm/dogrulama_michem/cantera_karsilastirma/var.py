import sys, glob, json
F=__import__('os').path.dirname(__import__('os').path.dirname(__import__('os').path.dirname(__import__('os').path.abspath(__file__))))
sys.path.insert(0,F)
import cantera as ct, numpy as np
from laminar_flame import StrainedPremixedFlame
from fgm import Config, stream_enthalpies, set_inlet
i=int(sys.argv[1]); K=float(sys.argv[2]); pe=float(sys.argv[3])
A='/mnt/project-files/sk54_manifold_16p4bar/manifold/'
a=np.load(A+'manifold.npz'); cols=list(a['columns']); c=a['c']; z=float(a['Z'][i]); va=a['values'][i,:,5,:]
mech=glob.glob(F+'/mechanisms/Yao2017_SK54/*.yaml')[0]
cfg=Config(mechanism=mech,fuel='NC12H26:1',fuel_temperature=300.,oxidizer_temperature=713.,pressure=16.4e5)
gas=ct.Solution(mech); gas.transport_model='unity-Lewis-number'
hf,ho=stream_enthalpies(gas,cfg); set_inlet(gas,cfg,z,0.,hf,ho)
r=StrainedPremixedFlame(gas,K,inlet_peclet=pe,timeout=800).solve()
iC=[gas.species_index('CO'),gas.species_index('CO2')]; C=r.Y[:,iC].sum(1); cc=np.maximum.accumulate((C-C[0])/(C[-1]-C[0])); k=np.r_[True,np.diff(cc)>1e-12]
om=(r.net_production_rates[:,iC]*gas.molecular_weights[iC]).sum(1)
T=np.interp(c,cc[k],r.T[k]); O=np.interp(c,cc[k],om[k])
dT=abs(T-va[:,cols.index('T_K')]); 
print(json.dumps(dict(i=i,K=K,pe=pe,upstream_mm=-r.grid[0]*1e3,Sc=r.stats['consumption_speed_m_s'],dT_max=dT.max(),c_at=c[dT.argmax()],om_peak_own=O.max(),om_peak_ct=va[:,cols.index('omega_C_kg_m3_s')].max(),sec=r.stats['seconds'])))
