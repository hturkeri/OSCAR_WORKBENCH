import sys; from pathlib import Path; sys.path.insert(0,str(Path(__file__).resolve().parent)); from oku import *
from functools import lru_cache
@lru_cache(20)
def yukle(ad):
    D=oku('is/%s/a.dat'%ad); m=dict(np.load('is/%s/model.npz'%ad)); T,E,TR,KM,xyz=m['sic'],m['E'],m['TR'],m['KM'],m['xyz']; bo=m['bolge']; nt=len(m['T']); R=dict(m=m,adim=m['adim'].tolist(),nt=nt)
    a=m['X'][m['T'][:,0]]; b=m['X'][m['T'][:,1]]; c=m['X'][m['T'][:,2]]; R['A']=np.linalg.norm(np.cross(b-a,c-a),axis=1)/2
    al=lambda p,k,t:next((v for q,v in D.items() if q[0].startswith(p) and q[1]==k and q[2]==t),None)
    met=KM=='MET'; em=np.nonzero(met)[0]; nm=len(em)//nt; R['nm']=nm
    # tümleme noktası z: C3D15 9 nokta = 3 düzlem × 3; ilk üçü altta
    Zi=np.repeat([-.7745967,0,.7745967],3); Tn=T[E-1]
    def Tip(e): return Tn[e][:,:3].mean(1)[:,None]*(1-Zi)/2+Tn[e][:,3:6].mean(1)[:,None]*(1+Zi)/2
    for t,ti in enumerate(R['adim'],1):
        s=al('stress','MET',t); 
        if s is None or (al('equiv','MET',t) is not None and len(al('equiv','MET',t))!=len(s)): continue
        sg=s[:,2:8].reshape(len(em),9,6); vm=mises(s[:,2:8]).reshape(-1,9); pe=al('equiv','MET',t); pe=pe[:,2].reshape(-1,9) if pe is not None else 0*vm; Te=Tip(em) if ti else np.full(vm.shape,293.); sy=np.interp(Te,SY[:,0],SY[:,1]); f=lambda q:np.moveaxis(q.reshape(nm,nt,9),0,1).reshape(nt,-1)
        R[t]=dict(vm=f(vm),sy=f(sy),pe=f(pe),T=f(Te),s=np.moveaxis(sg.reshape(nm,nt,9,6),0,1)); u=al('disp','HEP',t)[:,1:4]; R[t]['u']=u
        ye=np.nonzero(KM=='YSZ')[0]
        if len(ye):
            ny=len(ye)//(KM=='BAG').sum(); sy_=al('stress','YSZ',t)[:,2:8].reshape(ny,-1,9,6); me=al('mechan','YSZ',t); R[t]['ys']=np.moveaxis(sy_,0,1).reshape(sy_.shape[1],-1,6); R[t]['yme']=np.moveaxis(me[:,2:8].reshape(ny,-1,9,6),0,1).reshape(sy_.shape[1],-1,6); R['ytri']=TR[KM=='BAG']; R[t]['yT']=np.moveaxis(Tip(ye).reshape(ny,-1,9),0,1).reshape(sy_.shape[1],-1)
    return R
def pay(q,A,p): i=np.argsort(q); c=np.cumsum(A[i])/A.sum(); return q[i][np.searchsorted(c,p)]
def tablo(ad):
    R=yukle(ad); b=R['m']['bolge']; A=R['A']; X=R['m']['X']; T=R['m']['T']; print('##',ad)
    for t,ti in enumerate(R['adim'],1):
        if t not in R: continue
        r=R[t]; q=(r['vm']/r['sy']); pe=r['pe'].max(1); mb=q.max(1)
        for z in('dış','iç','kubbe'):
            m=b==z; j=np.nonzero(m)[0][pe[m].argmax()] if pe[m].max()>1e-6 else np.nonzero(m)[0][mb[m].argmax()]
            print(t,'sıcak' if ti else 'soğuk','%-5s'%z,'vM maks %.0f p99 %.0f ort %.0f | oran p50 %.2f p99 %.2f | PEEQ%% maks %.3f p99 %.3f | akan alan%% %.1f'%(r['vm'][m].max(),pay(r['vm'].max(1)[m],A[m],.99),(r['vm'].mean(1)[m]@A[m])/A[m].sum(),pay(mb[m],A[m],.5),pay(mb[m],A[m],.99),100*pe[m].max(),100*pay(pe[m],A[m],.99),100*A[m][pe[m]>1e-4].sum()/A[m].sum()),'yer',X[T[j,0]].round(1),'açı %.1f'%np.degrees(np.arctan2(X[T[j,0],2],X[T[j,0],1])))
        u=r['u']; xyz=R['m']['xyz']; ro=np.hypot(xyz[:,1],xyz[:,2]); ur=(u[:,1]*xyz[:,1]+u[:,2]*xyz[:,2])/ro
        uc=np.abs(xyz[:,0]-86)<1e-3; print('   arka uç ur dış %.3f iç %.3f, ux dış %.3f iç %.3f ; toplam |u| maks %.3f'%(ur[uc&(ro>45)].mean(),ur[uc&(ro<45)].mean(),u[uc&(ro>45),0].mean(),u[uc&(ro<45),0].mean(),np.linalg.norm(u,axis=1).max()))
        if 'ys' in r:
            # düzlem içi asal gerilme/gerinim: yüzey normaline göre
            c=inplane(R,r['ys']); y=R['ytri']; An=A[y]; print('   YSZ düzlem içi σ (MPa) min %.1f p1 %.1f p50 %.1f p99 %.1f maks %.1f'%(c.min(),*[pay(c.min(1),An,p) for p in(.01,.5)],pay(c.max(1),An,.99),c.max()))
def inplane(R,s,ort=False):
    m=R['m']; T=m['T'][R['ytri'],:3]; n=m['N'][T].mean(1); n/=np.linalg.norm(n,axis=1)[:,None]; a=np.cross(n,[1.,0,0]); k=np.linalg.norm(a,axis=1)<.3; a[k]=np.cross(n[k],[0,1.,0]); a/=np.linalg.norm(a,axis=1)[:,None]; b=np.cross(n,a)
    S=np.empty(s.shape[:2]+(3,3)); 
    for i,(p,q) in enumerate(((0,0),(1,1),(2,2),(0,1),(0,2),(1,2))): S[...,p,q]=S[...,q,p]=s[...,i]
    aa=np.einsum('ti,tkij,tj->tk',a,S,a); bb=np.einsum('ti,tkij,tj->tk',b,S,b); ab=np.einsum('ti,tkij,tj->tk',a,S,b); o=(aa+bb)/2; d=np.sqrt(((aa-bb)/2)**2+ab**2); return np.concatenate([o-d,o+d],1)
if __name__=='__main__': [tablo(a) for a in sys.argv[1:]]
