import numpy as np, json, csv
import matplotlib; matplotlib.use('Agg'); import matplotlib.pyplot as plt
A='/mnt/project-files/sk54_manifold_16p4bar/manifold/'; B='/tmp/lf/manifold_sk54_52/'
a=np.load(A+'manifold.npz'); b=np.load(B+'manifold.npz'); cols=list(a['columns']); assert cols==list(b['columns'])
Z=a['Z']; assert np.abs(Z-b['Z']).max()<1e-12
va=a['values'][:,:,5,:]; vb=b['values'][:,:,5,:]; c=a['c']
ma={round(f['Z'],10):f for f in json.load(open(A+'metadata.json'))['flames']}; mb={round(f['Z'],10):f for f in json.load(open(B+'metadata.json'))['flames']}
tab={r['Z'][:12]:r for r in csv.DictReader(open('/mnt/project-files/sk54_manifold_16p4bar/alev_tablosu.csv'))}
iT,iw,ih=cols.index('T_K'),cols.index('omega_C_kg_m3_s'),cols.index('h_J_kg')
sp=['Y_CO','Y_CO2','Y_H2O','Y_O2','Y_OH','Y_NC12H26','Y_H2']
rows=[]
for i in range(1,len(Z)-1):
    fa=ma[round(Z[i],10)]; fb=mb[round(Z[i],10)]
    dT=np.abs(va[i,:,iT]-vb[i,:,iT]); pk=max(vb[i,:,iw].max(),1e-300)
    r=dict(i=i,Z=Z[i],phi=fb['phi'],dT_max=dT.max(),c_at_dT=c[dT.argmax()],dT_lowc=dT[c<=0.3].max(),
        om_peak_ct=va[i,:,iw].max(),om_peak_own=vb[i,:,iw].max(),dom_pct=100*np.abs(va[i,:,iw]-vb[i,:,iw]).max()/pk,
        dCb=fa['progress_burned']-fb['progress_burned'],
        dh_ct=fa['relative_h_drift']*max(abs(fa['inlet_h_J_kg']),1e5),dh_own=fb['flame_h_error_J_kg'],
        Tcorr_ct=fa['max_temperature_correction_K'],Tcorr_own=fb['max_temperature_correction_K'],
        t_own=fb['solve_seconds'],pts_ct=fa['grid_points'],pts_own=fb['grid_points'],width_ct=fa.get('domain_width_m'),numerics=fa.get('numerics'))
    for s in sp: r['d'+s]=np.abs(va[i,:,cols.index(s)]-vb[i,:,cols.index(s)]).max()
    rows.append(r)
json.dump(rows,open('/tmp/lf/cmp/tum_alevler.json','w'),indent=1,default=float)
phi=np.array([r['phi'] for r in rows])
for r in rows: print('%2d phi=%8.3f dT=%7.2f@c=%.2f dTlowc=%6.2f dom=%6.2f%% peak ct/own %.4g/%.4g dh_ct=%8.1f Tcorr_ct=%.2f w=%.4f %s'%(r['i'],r['phi'],r['dT_max'],r['c_at_dT'],r['dT_lowc'],r['dom_pct'],r['om_peak_ct'],r['om_peak_own'],r['dh_ct'],r['Tcorr_ct'],r['width_ct'] or 0,r['numerics']))
fig,ax=plt.subplots(2,2,figsize=(13,9),layout='constrained')
ax[0,0].loglog(phi,[max(r['dT_max'],1e-3) for r in rows],'o-',ms=3,color='#1f5fa8'); ax[0,0].set_ylabel('En büyük |T_Cantera(c) − T_yeni(c)| [K]')
ax[0,1].loglog(phi,[max(r['dom_pct'],1e-3) for r in rows],'o-',ms=3,color='#b5482a'); ax[0,1].set_ylabel('En büyük ω_C farkı [tepe değerin %\'si]')
ax[1,0].loglog(phi,[max(r['dh_ct'],1e-12) for r in rows],'o-',ms=3,color='#c8501e',label='Cantera counterflow (düzeltme öncesi)'); ax[1,0].loglog(phi,[max(r['dh_own'],1e-12) for r in rows],'s-',ms=3,color='#1f5fa8',label='Yeni çözücü'); ax[1,0].set_ylabel('Alev boyunca en büyük |h − h_giriş| [J/kg]'); ax[1,0].legend(frameon=False)
ax[1,1].semilogx(phi,[r['om_peak_ct'] for r in rows],'o-',ms=3,color='#c8501e',label='Cantera counterflow'); ax[1,1].semilogx(phi,[r['om_peak_own'] for r in rows],'s--',ms=3,color='#1f5fa8',label='Yeni çözücü'); ax[1,1].set_ylabel('ω_C tepe değeri [kg/m³/s]'); ax[1,1].legend(frameon=False)
for x in ax.ravel(): x.set_xlabel('Eşdeğerlik oranı φ'); x.grid(alpha=.25); x.spines[['top','right']].set_visible(False)
fig.suptitle('50 alev: Cantera counterflow manifoldu ve yeni çözücü, aynı Z düğümleri (η = 0)')
fig.savefig('/tmp/lf/cmp/tum_alevler.png',dpi=200)
