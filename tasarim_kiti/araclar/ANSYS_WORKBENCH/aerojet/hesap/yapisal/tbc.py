import sys; from pathlib import Path; sys.path.insert(0,str(Path(__file__).resolve().parent)); from sonuc import *
def tbc(ad):
    """YSZ: sıcakta ve soğukta düzlem içi gerilme; sıcakta tam gevşeyip soğuyunca biriken enerji G=h/2 σ:ε"""
    R=yukle(ad); a=R['adim']; h=a.index(1)+1; y=R['ytri']; A=R['A'][y]; out={}
    print('##',ad)
    for t in range(1,len(a)+1):
        if t in R: c=inplane(R,R[t]['ys']); print(t,'sıcak' if a[t-1] else 'soğuk','σ düzlem içi MPa: p1 %.1f medyan %.1f p99 %.1f'%(pay(c.min(1),A,.01),pay(c.mean(1),A,.5),pay(c.max(1),A,.99)))
    if len(a)>h and h+1 in R:
        d=R[h+1]['yme']-R[h]['yme']; d=d.copy(); d[...,3:]*=1.; e=inplane(R,d); n=d.shape[1]; e1,e2=e[:,:n],e[:,n:]; print('soğumada düzlem içi mekanik gerinim değişimi %%: medyan %.3f p1 %.3f min %.3f'%(100*pay(e.mean(1),A,.5),100*pay(e.min(1),A,.01),100*e.min()))
        for E in(25e9,75e9):
            nu=.1; G=E/(1-nu**2)*(e1**2+e2**2+2*nu*e1*e2).mean(1)*.4e-3/2; b=R['m']['bolge'][y]; print('E %d GPa'%(E/1e9),{z:'G medyan %.0f p99 %.0f J/m2'%(pay(G[b==z],A[b==z],.5),pay(G[b==z],A[b==z],.99)) for z in('dış','iç')}); out[E]=G
    return R,out
if __name__=='__main__': [tbc(a) for a in sys.argv[1:]]
