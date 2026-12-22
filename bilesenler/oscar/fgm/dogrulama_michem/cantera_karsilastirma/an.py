import numpy as np, json, glob, sys
F=__import__('os').path.dirname(__import__('os').path.dirname(__import__('os').path.dirname(__import__('os').path.abspath(__file__)))); sys.path.insert(0,F)
import cantera as ct
import matplotlib; matplotlib.use('Agg'); import matplotlib.pyplot as plt
mech=glob.glob(F+'/mechanisms/Yao2017_SK54/*.yaml')[0]
gas=ct.Solution(mech); W=gas.molecular_weights; sp=gas.species_names
iC=[sp.index('CO'),sp.index('CO2')]
cg=np.linspace(0,1,401)
rows=[]; fig,ax=plt.subplots(3,3,figsize=(15,11),layout='constrained')
style={'own_K500':('#1f5fa8','-','Yeni çözücü, K = 500 1/s'),'own_K50':('#1f5fa8','--','Yeni çözücü, K = 50 1/s'),'ct_free_short':('#c8501e',':','Cantera serbest alev (aynı giriş uzaklığı)')}
for r,iz in enumerate((7,24,32)):
    d=np.load(f'z{iz:03d}.npz'); j=json.load(open(f'z{iz:03d}.json'))
    gas.TPY=j['Tu'],16.4e5,d['own_K50__Y'][0]; Cu=gas.Y[iC].sum(); gas.equilibrate('HP'); Ceq=gas.Y[iC].sum(); Teq=gas.T
    P={}
    for t in style:
        Y=d[t+'__Y']; C=Y[:,iC].sum(1); c=(C-Cu)/(Ceq-Cu); cm=np.maximum.accumulate(c); k=np.r_[True,np.diff(cm)>1e-12]
        om=(d[t+'__w'][:,iC]*W[iC]).sum(1)
        f=lambda v: np.interp(cg,cm[k],v[k],right=np.nan)
        P[t]=dict(T=f(d[t+'__T']),om=f(om),cend=cm[-1],ompeak=om.max(),**{s:f(Y[:,sp.index(s)]) for s in ('CO','CO2','H2O','O2','OH','NC12H26','H2')})
        col,ls,lab=style[t]
        ax[r,0].plot(cg,P[t]['T'],color=col,ls=ls,lw=2,label=lab); ax[r,1].plot(cg,P[t]['om'],color=col,ls=ls,lw=2)
        ax[r,2].plot(cg,P[t]['CO'],color=col,ls=ls,lw=2); ax[r,2].plot(cg,P[t]['OH']*10,color=col,ls=ls,lw=1)
    ax[r,0].set_ylabel(f"φ = {j['phi']:.2f}\nT [K]"); ax[r,1].set_ylabel('ω_C [kg/m³/s]'); ax[r,2].set_ylabel('Y_CO (kalın), 10·Y_OH (ince)')
    def cmpd(a,b,label):
        m=np.isfinite(P[a]['T'])&np.isfinite(P[b]['T'])
        row=dict(iz=iz,phi=j['phi'],pair=label,c_max=float(cg[m].max()),
            dT_max=float(np.nanmax(abs(P[a]['T']-P[b]['T'])[m])),c_at_dT=float(cg[m][np.nanargmax(abs(P[a]['T']-P[b]['T'])[m])]),
            dom_max_pct=float(100*np.nanmax(abs(P[a]['om']-P[b]['om'])[m])/P[a]['ompeak']),
            ompeak_a=float(P[a]['ompeak']),ompeak_b=float(P[b]['ompeak']))
        for s in ('CO','CO2','H2O','O2','OH','NC12H26','H2'): row['dY_'+s]=float(np.nanmax(abs(P[a][s]-P[b][s])[m]))
        rows.append(row)
    cmpd('own_K50','ct_free_short','yeni K50 - Cantera serbest')
    cmpd('own_K500','own_K50','yeni K500 - yeni K50')
    cmpd('own_K500','ct_free_short','yeni K500 - Cantera serbest')
    j['Teq']=Teq; json.dump(j,open(f'z{iz:03d}.json','w'),indent=1)
for a in ax.ravel(): a.grid(alpha=.25); a.spines[['top','right']].set_visible(False)
for a in ax[2]: a.set_xlabel('İlerleme değişkeni c (CO+CO2, dengeye göre)')
ax[0,0].legend(frameon=False,fontsize=9); ax[0,0].set_title('Sıcaklık'); ax[0,1].set_title('İlerleme kaynağı'); ax[0,2].set_title('CO ve OH')
fig.suptitle('SK54 n-dodekan, hava 713 K, yakıt 300 K, 16.4 bar, birim Lewis')
fig.savefig('karsilastirma.png',dpi=200)
json.dump(rows,open('farklar.json','w'),indent=1)
for x in rows: print({k:(round(v,4) if isinstance(v,float) else v) for k,v in x.items()})
for iz in (7,24,32):
    j=json.load(open(f'z{iz:03d}.json')); print(iz,'%.3f'%j['phi'],'Teq %.2f'%j['Teq'],{k:{a:(round(float(b),4) if not isinstance(b,str) else b) for a,b in v.items()} for k,v in j.items() if isinstance(v,dict)})
