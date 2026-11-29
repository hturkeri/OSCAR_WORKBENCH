"""Compare native probe and particleTracks output with held-out NIST tables.

No successful program exit or three-iteration smoke test constitutes validation.
Numerical profiles are explicitly labelled unconverged unless assessed separately.
"""
import argparse,json,re,sys
from pathlib import Path
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parents[2]))
def ref(name):return np.genfromtxt(HERE/'reference'/name,delimiter=',',names=True)
def numeric_list(path,vector=False,position=False):
    text=Path(path).read_text();text=re.sub(r'/\*.*?\*/|//[^\n]*','',text,flags=re.S)
    text=text[text.index('}')+1:];match=re.search(r'(\d+)\s*\((.*)\)',text,re.S)
    if not match:
        m=re.search(r'(\d+)\s*\{([^}]+)\}',text);assert m,path
        return np.full(int(m[1]),float(m[2]))
    n=int(match[1]);body=match[2]
    if vector or position:
        a=np.array([list(map(float,s.split())) for s in re.findall(r'\(([^()]+)\)',body)])
    else:a=np.fromstring(body,sep=' ')
    assert len(a)==n,(path,len(a),n)
    return a
def probe(path):
    lines=[s for s in Path(path).read_text().splitlines() if s.strip() and not s.startswith('#')]
    if not lines:raise ValueError('No probes: '+str(path))
    return np.fromstring(lines[-1].replace('(',' ').replace(')',' '),sep=' ')[1:]
def crossings(folder):
    xyz=numeric_list(folder/'positions',position=True);ids=numeric_list(folder/'origId');proc=numeric_list(folder/'origProcId')
    age=numeric_list(folder/'age');d=numeric_list(folder/'d');n=numeric_list(folder/'nParticle');u=numeric_list(folder/'U',vector=True)
    order=np.lexsort((age,ids,proc));records=[]
    for i,j in zip(order[:-1],order[1:]):
        if ids[i]!=ids[j] or proc[i]!=proc[j]:continue
        for z in (.015,.025,.035,.045,.055,.065):
            za,zb=xyz[i,2],xyz[j,2]
            if not (min(za,zb)<z<=max(za,zb)) or za==zb:continue
            t=(z-za)/(zb-za);p=xyz[i]+t*(xyz[j]-xyz[i]);uv=u[i]+t*(u[j]-u[i]);r=np.hypot(*p[:2]);ur=(uv[:2]@p[:2])/max(r,1e-12)
            records.append([z,r,d[i]+t*(d[j]-d[i]),n[i]+t*(n[j]-n[i]),uv[2],ur])
    return np.array(records).reshape(-1,6)
def metric(pred,actual):
    valid=np.isfinite(pred)&np.isfinite(actual)
    return {'points':int(valid.sum()),'rmse':float(np.sqrt(np.mean((pred[valid]-actual[valid])**2))) if valid.any() else None}
def report(case):
    case=Path(case);meta=json.loads((case/'benchmark.json').read_text());out=case/'comparison';out.mkdir(exist_ok=True)
    summary={'status':'UNCONVERGED_COMPARISON_NOT_VALIDATION','source':meta['reference'],'metrics':{},'limitations':meta['assumptions']}
    folders=sorted((case/'postProcessing/benchmarkProbes').glob('*'),key=lambda p:float(p.name))
    p=folders[-1];gas=ref('A5.csv' if meta['mode']=='cold-air' else 'A6.csv');U=probe(p/'U').reshape(-1,3)
    fig,axes=plt.subplots(1,3,figsize=(13,4))
    for ax,(name,col) in zip(axes,[('uz',2),('ur',0),('ut',1)]):
        for z in np.unique(gas['z_mm']):
            idx=gas['z_mm']==z;ax.errorbar(gas['r_mm'][idx],gas[name][idx],yerr=gas[name+'_u'][idx],fmt='.',label=f'Exp z={z} mm')
            ax.plot(gas['r_mm'][idx],U[:len(gas),col][idx],label=f'CFD z={z} mm')
        summary['metrics'][name]=metric(U[:len(gas),col],gas[name]);ax.set(xlabel='Signed radius [mm]',ylabel=name+' [m/s]');ax.grid(alpha=.2)
    axes[-1].legend(fontsize=7);fig.suptitle('NIST gas profiles — numerical snapshot, not converged validation');fig.tight_layout();fig.savefig(out/'gas_velocity.png',dpi=160);plt.close(fig)
    if meta['mode']!='cold-air':
        ex=ref('A9.csv');species={}
        temperatures=probe(p/'T')[len(gas):];et=ref('exit_temperature.csv')
        fig,ax=plt.subplots(figsize=(8,4));ax.plot(et['T_K'],'o',label='Experiment (Table 3)');ax.plot(temperatures,'x-',label='CFD snapshot')
        ax.set(xlabel='Exit probe index (A9 order)',ylabel='Temperature [K]');ax.legend();fig.tight_layout();fig.savefig(out/'exit_temperature.png',dpi=160);plt.close(fig)
        summary['metrics']['exit_T_K']=metric(temperatures,et['T_K'])
        cfg=json.loads((case/'constant/tableMetadata.json').read_text())['source_metadata']['config']
        import cantera as ct
        g=ct.Solution(cfg['mechanism'])
        missing=[]
        for name,mw in zip(g.species_names,g.molecular_weights):
            f=p/('fgm_Y_'+name)
            if not f.exists():missing.append(name);continue
            species[name]=probe(f)[len(gas):]/mw
        if not missing:
            denom=sum(species.values());fig,axes=plt.subplots(1,3,figsize=(12,4))
            for ax,name in zip(axes,['CO','CO2','CH3OH']):
                x=species[name]/denom;summary['metrics']['X_'+name]=metric(x,ex['X_'+name])
                ax.errorbar(range(len(ex)),ex['X_'+name],yerr=ex['X_'+name+'_u'],fmt='o',label='Experiment');ax.plot(x,'x-',label='CFD');ax.set(xlabel='Exit probe index (A9 order)',ylabel='X_'+name);ax.legend()
            fig.tight_layout();fig.savefig(out/'exit_species.png',dpi=160);plt.close(fig)
        summary['missing_species_probes']=missing
    times=sorted([d for d in case.iterdir() if d.is_dir() and re.fullmatch(r'\d+(\.\d+)?',d.name)],key=lambda p:float(p.name))
    tracks=[d/'lagrangian/sprayCloudTracks' for d in times if (d/'lagrangian/sprayCloudTracks/positions').exists()]
    if tracks:
        cr=crossings(tracks[-1]);np.savetxt(out/'droplet_crossings.csv',cr,delimiter=',',header='z_m,r_m,d_m,nParticle,uz_m_s,ur_m_s',comments='')
        exp=ref('A7.csv');fig,axes=plt.subplots(2,3,figsize=(12,7));coverage={}
        for ax,z in zip(axes.flat,[15,25,35,45,55,65]):
            a=exp[(exp['z_mm']==z)&(exp['r_mm']>=0)];edges=np.r_[0,(a['r_mm'][:-1]+a['r_mm'][1:])/2,a['r_mm'][-1]+1.]
            s=cr[np.isclose(cr[:,0],z*.001)];pred=[];rows=[]
            for lo,hi in zip(edges[:-1],edges[1:]):
                b=s[(s[:,1]*1000>=lo)&(s[:,1]*1000<hi)];area=np.pi*((hi*.001)**2-(lo*.001)**2)
                if not len(b):pred.append(np.nan);rows.append([np.nan]*5);continue
                weights=b[:,3]/np.maximum(abs(b[:,4]),1e-4)
                d32=(weights@b[:,2]**3)/(weights@b[:,2]**2);pred.append(d32*1e6)
                rows.append([d32,weights.sum()/area,float(weights@b[:,4]/weights.sum()),float(weights@b[:,5]/weights.sum()),float((b[:,3]*np.pi/6*b[:,2]**3*np.sign(b[:,4])).sum()/area)])
            np.savetxt(out/f'droplets_{z}mm.csv',np.column_stack((a['r_mm'],rows)),delimiter=',',header='r_mm,D32_m,N_m3,uz_m_s,ur_m_s,signed_volume_flux_m_s',comments='')
            coverage[str(z)]=metric(np.array(pred),a['D32_um']);ax.errorbar(a['r_mm'],a['D32_um'],yerr=a['D32_u_um'],fmt='.',label='Experiment');ax.plot(a['r_mm'],pred,'x-',label='CFD');ax.set(title=f'z={z} mm',xlabel='Radius [mm]',ylabel='D32 [um]')
        axes.flat[0].legend();fig.suptitle('Held-out droplet planes; fixed-D32 ring inlet approximation');fig.tight_layout();fig.savefig(out/'droplet_D32.png',dpi=160);plt.close(fig)
        summary['droplet_D32_metrics']=coverage;summary['droplet_crossings']=len(cr)
        # Compare additional moments on the same annular bins, without filling empty bins.
        moments={}
        for key,label,col,scale,source,experimental,uncertainty in [
            ('number_density','Number density [1/cm3]',2,1e-6,'A7.csv','number_cm3','number_u_cm3'),
            ('volume_flux','Signed volume flux [cm/s]',5,100.,'A7.csv','flux_cm_s','flux_u_cm_s'),
            ('droplet_uz','Axial velocity [m/s]',3,1.,'A8.csv','uz','uz_u'),
            ('droplet_ur','Radial velocity [m/s]',4,1.,'A8.csv','ur','ur_u')]:
            fig,axes=plt.subplots(2,3,figsize=(12,7));moments[key]={}
            for ax,z in zip(axes.flat,[15,25,35,45,55,65]):
                sampled=np.loadtxt(out/f'droplets_{z}mm.csv',delimiter=',',skiprows=1)
                measured=ref(source);measured=measured[(measured['z_mm']==z)&(measured['r_mm']>=0)]
                # Interpolate experiment onto sampled radii; never interpolate missing CFD bins.
                truth=np.interp(sampled[:,0],measured['r_mm'],measured[experimental],left=np.nan,right=np.nan)
                pred=sampled[:,col]*scale;moments[key][str(z)]=metric(pred,truth)
                ax.errorbar(measured['r_mm'],measured[experimental],yerr=measured[uncertainty],fmt='.',label='Experiment')
                ax.plot(sampled[:,0],pred,'x-',label='CFD snapshot');ax.set(title=f'z={z} mm',xlabel='Radius [mm]',ylabel=label)
            axes.flat[0].legend();fig.tight_layout();fig.savefig(out/(key+'.png'),dpi=160);plt.close(fig)
        summary['droplet_moment_metrics']=moments
        summary['droplet_weighting']='spatial nParticle/abs(Uz); equivalent 1 s steady injection; linear track crossing interpolation; number flux correlations unavailable'
    log=(case/'log.simpleSprayFGMFOAM').read_text(errors='replace')
    summary['residuals']={n:[float(v) for v in re.findall(r'Solving for '+n+r', Initial residual = ([\deE+.-]+)',log)] for n in ('Ux','Uy','Uz','p','C','ha','Zmean')}
    summary['max_h_clipping_J_kg']=max(map(float,re.findall(r'max \|h residual\|=([\deE+.-]+)',log)),default=0)
    summary['balance_status']='Full mass/energy balance and convergence study required before validation claim.'
    ledger={}
    for name in ('flowIn','flowOut','evaporation','flowInEnergy','flowOutEnergy','wallPower'):
        files=list((case/'postProcessing'/name).glob('*/*.dat'))
        if files:
            last=sorted(files,key=lambda f:float(f.parent.name))[-1]
            rows=[s for s in last.read_text().splitlines() if s.strip() and not s.startswith('#')]
            if rows:ledger[name]=float(rows[-1].split()[-1])
    if all(k in ledger for k in ('flowIn','flowOut','evaporation')):
        ledger['gas_mass_imbalance_kg_s']=ledger['flowIn']+ledger['flowOut']-ledger['evaporation']
        ledger['gas_mass_relative_imbalance']=abs(ledger['gas_mass_imbalance_kg_s'])/max(abs(ledger['flowIn']),1e-12)
    summary['flux_ledger']=ledger
    (out/'report.json').write_text(json.dumps(summary,indent=2));print(out)
    return summary
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('case',type=Path);a=p.parse_args();report(a.case)
