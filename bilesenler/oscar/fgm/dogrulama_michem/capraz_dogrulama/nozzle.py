"""Cantera's counterflow-premixed problem (two plug-flow nozzles, pressure-gradient eigenvalue)
re-solved with the laminar_flame.py discretisation and h(T,Y)=h_in, started from Cantera's saved flame."""
import sys, glob, json, time
F=__import__('os').path.dirname(__import__('os').path.dirname(__import__('os').path.dirname(__import__('os').path.abspath(__file__))))
sys.path.insert(0,F)
import cantera as ct, numpy as np
from laminar_flame import StrainedPremixedFlame, _Banded
A='/mnt/project-files/sk54_manifold_16p4bar/manifold/'

class NozzleFlame(StrainedPremixedFlame):
    IM, IU, IT, IL, IY = 0, 1, 2, 3, 4
    def setup(self, grid, x, mdot_u, mdot_b):
        self.n=self.K+4; self.grid=grid; self.ipin=0; self.mdot_u=mdot_u; self.mdot_b=mdot_b; self.x0=x
    def _residual(self, x, P, x_old=None, rdt=0.):
        g=self.grid; m,U,L,Y=x[:,0],x[:,1],x[:,3],x[:,4:]
        rho,cp,lam,mu=P['rho'],P['cp'],P['lam'],P['mu']
        R=np.empty_like(x); dx=np.diff(g); dxc=0.5*(g[2:]-g[:-2])
        rhoD=lam/cp; rhoD_h=0.5*(rhoD[1:]+rhoD[:-1]); mu_h=0.5*(mu[1:]+mu[:-1]); up=m[1:-1]>0
        dY=(Y[1:]-Y[:-1])/dx[:,None]; flux=rhoD_h[:,None]*dY; conv=np.where(up[:,None],dY[:-1],dY[1:])
        R[1:-1,4:]=-m[1:-1,None]*conv+(flux[1:]-flux[:-1])/dxc[:,None]+P['w'][1:-1]
        dU=(U[1:]-U[:-1])/dx
        R[1:-1,1]=-m[1:-1]*np.where(up,dU[:-1],dU[1:])+(mu_h[1:]*dU[1:]-mu_h[:-1]*dU[:-1])/dxc-rho[1:-1]*U[1:-1]**2-L[1:-1]
        if rdt:
            R[1:-1,4:]-=rdt*rho[1:-1,None]*(Y[1:-1]-x_old[1:-1,4:]); R[1:-1,1]-=rdt*rho[1:-1]*(U[1:-1]-x_old[1:-1,1])
        R[:,2]=(P['h']-self.hu)/cp
        rhoU=rho*U; step=self.j*0.5*(rhoU[1:]+rhoU[:-1])*dx
        R[0,0]=m[0]-self.mdot_u; R[1:,0]=m[1:]-m[:-1]+step
        R[:-1,3]=L[:-1]-L[1:]; R[-1,3]=m[-1]+self.mdot_b
        R[0,4:]=max(m[0],0.)*(Y[0]-self.Yu)-flux[0]; R[0,1]=U[0]
        R[-1,4:]=min(m[-1],0.)*(Y[-1]-self.Yeq)-flux[-1]; R[-1,1]=U[-1]
        return R
    def _weights(self, x):
        w=self.rtol*np.mean(np.abs(x),axis=0)+self.atol
        w[0]+=self.rtol*self.rho_u*1e-3; w[2]=self.rtol*np.mean(x[:,2]); w[1]+=self.rtol*10.; w[3]+=self.rtol*abs(x[:,3]).mean()+1e-3
        return w
    def _extend(self, x, P): return None
    def _place_inlets(self, x, P): return None   # nozzles are fixed
    def _initial(self):
        x=self._project_temperature(self.x0); return x, self._props(x)
    def _consumption_speed(self, P): return 0.

def run(i):
    meta=json.load(open(A+'metadata.json')); a=np.load(A+'manifold.npz'); z=float(a['Z'][i])
    fl=[f for f in meta['flames'] if abs(f['Z']-z)<1e-12][0]
    mech=A+'Yao2017_SK54.yaml'
    gas=ct.Solution(mech); gas.transport_model='unity-Lewis-number'
    f=ct.CounterflowPremixedFlame(gas,width=fl['domain_width_m']); f.restore(A+f'flame_z{i:03d}_adiabatic.yaml',name='flame',loglevel=0)
    g=np.array(f.grid); T=np.array(f.T); Y=np.array(f.Y.T); rho=np.array(f.density)
    Tu=float(f.reactants.T); Yu=np.array(f.reactants.Y); mu_=float(f.reactants.mdot); mb=float(f.products.mdot)
    hct=np.array(f.enthalpy_mass)
    gas.TPY=Tu,16.4e5,Yu
    nf=NozzleFlame(gas,500.,timeout=900,slope=0.06,curve=0.12,convection='upwind')   # _residual above is upwind
    x=np.empty((len(g),gas.n_species+4)); x[:,0]=rho*np.array(f.velocity); x[:,1]=np.array(f.spread_rate); x[:,2]=T; x[:,3]=np.array(f.L); x[:,4:]=Y
    nf.setup(g,x,mu_,mb)
    t=time.time(); r=nf.solve(); dt=time.time()-t
    iC=[gas.species_index('CO'),gas.species_index('CO2')]; W=gas.molecular_weights
    def prof(Yv,Tv,wv):
        C=Yv[:,iC].sum(1); c=np.maximum.accumulate((C-C[0])/(C[-1]-C[0])); k=np.r_[True,np.diff(c)>1e-12]
        cg=np.linspace(0,1,101); return np.interp(cg,c[k],Tv[k]),np.interp(cg,c[k],(wv[:,iC]*W[iC]).sum(1)[k])
    Ta,oa=prof(Y,T,np.array(f.net_production_rates.T)); Tb,ob=prof(r.Y,r.T,r.net_production_rates)
    cols=list(a['columns']); own=np.load('/tmp/lf/manifold_sk54_52/manifold.npz')['values'][i,:,5,:]
    To=own[:,cols.index('T_K')]; oo=own[:,cols.index('omega_C_kg_m3_s')]
    out=dict(i=i,Z=z,phi=fl['phi'],seconds=dt,points_ct=len(g),points_own=len(r.grid),
        dT_nozzle_vs_cantera=float(abs(Ta-Tb).max()),dom_pct_nozzle_vs_cantera=float(100*abs(oa-ob).max()/oa.max()),
        om_peak_cantera=float(oa.max()),om_peak_nozzle=float(ob.max()),om_peak_strained=float(oo.max()),
        dT_strained_vs_cantera=float(abs(Ta-To).max()),
        lambda_cantera=float(np.array(f.L)[0]),lambda_nozzle=float(r.U[0]*0+nf_L(r,nf)),
        dh_cantera=float(abs(hct-nf.hu).max()),dh_nozzle=r.stats['max_enthalpy_error_J_kg'])
    print(json.dumps(out),flush=True)
def nf_L(r,nf): return float(nf.last_L)
_os=NozzleFlame._solve
def _s(self):
    orig=self._project_temperature
    def keep(x):
        y=orig(x); self.last_L=float(y[0,3]); return y
    self._project_temperature=keep
    return _os(self)
NozzleFlame._solve=_s
if __name__=='__main__':
    run(int(sys.argv[1]))
