"""Same nozzle problem, but started from a crude tanh guess on a uniform grid (nothing taken from Cantera's solution except the boundary data)."""
import sys, json, time
exec(open(__import__('os').path.join(__import__('os').path.dirname(__import__('os').path.abspath(__file__)),'nozzle.py')).read().split("if __name__=='__main__':")[0])
i=int(sys.argv[1])
meta=json.load(open(A+'metadata.json')); a=np.load(A+'manifold.npz'); z=float(a['Z'][i])
fl=[f for f in meta['flames'] if abs(f['Z']-z)<1e-12][0]
gas=ct.Solution(A+'Yao2017_SK54.yaml'); gas.transport_model='unity-Lewis-number'
w=fl['domain_width_m']
f=ct.CounterflowPremixedFlame(gas,width=w); f.restore(A+f'flame_z{i:03d}_adiabatic.yaml',name='flame')
Tu=float(f.reactants.T); Yu=np.array(f.reactants.Y); mu_=float(f.reactants.mdot); mb=float(f.products.mdot)
gT=np.array(f.grid); T=np.array(f.T); Y=np.array(f.Y.T); wr=np.array(f.net_production_rates.T)
gas.TPY=Tu,16.4e5,Yu
nf=NozzleFlame(gas,500.,timeout=1500,convection='upwind')
g=np.linspace(0,w,81); s=0.5*(1+np.tanh((g-0.55*w)/(0.08*w)))
x=np.empty((len(g),gas.n_species+4)); x[:,4:]=Yu+s[:,None]*(nf.Yeq-Yu); x[:,2]=Tu+s*(nf.Teq-Tu)
x[:,0]=mu_+(-mb-mu_)*g/w; x[:,1]=(mu_+mb)/(2*w)*4*(g/w)*(1-g/w)/nf.rho_u*3; x[:,3]=-nf.rho_u*(2*mu_/nf.rho_u/w)**2
nf.setup(g,x,mu_,mb)
t=time.time(); r=nf.solve(); dt=time.time()-t
iC=[gas.species_index('CO'),gas.species_index('CO2')]; W=gas.molecular_weights
def prof(Yv,Tv,wv):
    C=Yv[:,iC].sum(1); c=np.maximum.accumulate((C-C[0])/(C[-1]-C[0])); k=np.r_[True,np.diff(c)>1e-12]
    cg=np.linspace(0,1,101); return np.interp(cg,c[k],Tv[k]),np.interp(cg,c[k],(wv[:,iC]*W[iC]).sum(1)[k])
Ta,oa=prof(Y,T,wr); Tb,ob=prof(r.Y,r.T,r.net_production_rates)
print(json.dumps(dict(i=i,phi=fl['phi'],seconds=dt,points_ct=len(gT),points_own=len(r.grid),newton=r.stats['newton_steps'],time_steps=r.stats['time_steps'],
  dT=float(abs(Ta-Tb).max()),dom_pct=float(100*abs(oa-ob).max()/oa.max()),om_peak_cantera=float(oa.max()),om_peak_nozzle=float(ob.max()),lambda_ct=float(np.array(f.L)[0]),lambda_own=nf.last_L)))
