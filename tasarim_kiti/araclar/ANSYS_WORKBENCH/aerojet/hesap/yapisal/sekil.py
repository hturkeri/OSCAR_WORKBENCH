"""Şekiller: 3B liner üzerinde alan (yan yana kaplamasız/kaplamalı)"""
import sys; from pathlib import Path; sys.path.insert(0,str(Path(__file__).resolve().parent)); from sonuc import *
import pyvista as pv, matplotlib; matplotlib.use('Agg'); import matplotlib.pyplot as plt
pv.OFF_SCREEN=True
def m_per(m):
    from scipy.spatial import cKDTree
    X=m['X']; th=np.degrees(np.arctan2(X[:,2],X[:,1])); a,b=np.nonzero(abs(th-22.5)<1e-4)[0],np.nonzero(abs(th+22.5)<1e-4)[0]; c=np.sqrt(.5); R=np.array([[1,0,0],[0,c,-c],[0,c,c]]); d,j=cKDTree(X[b]).query(X[a]@R); assert d.max()<1e-4; return a,b[j]
def dugum(R,q,tri=None):
    m=R['m']; T=m['T'][:,:3] if tri is None else m['T'][tri,:3]; A=R['A'] if tri is None else R['A'][tri]; n=len(m['X']); w=np.zeros(n); v=np.zeros(n)
    for k in range(3): np.add.at(w,T[:,k],A); np.add.at(v,T[:,k],A*q)
    # periyodik düğümler
    sp,sm=m_per(m); w[sp]=w[sm]=w[sp]+w[sm]; v[sp]=v[sm]=v[sp]+v[sm]
    return np.divide(v,w,out=np.full(n,np.nan),where=w>0)
def goruntu(R,q,lim,cmap='jet',taban=0.,tri=None,sekil=0,adim=None):
    m=R['m']; T=m['T'] if tri is None else m['T'][tri]; v=dugum(R,q,tri); X=m['X']+m['N']*taban
    if sekil: 
        kim=m['kim']; k=kim[:,1]==round(taban*1e5); u=np.zeros_like(X); u[kim[k,0].astype(int)]=R[adim]['u'][k]; X=X+sekil*u
    F=np.concatenate([T[:,[0,3,5]],T[:,[3,1,4]],T[:,[5,4,2]],T[:,[3,4,5]]]); vm_=v.copy(); 
    for a,b,c in((0,1,3),(1,2,4),(2,0,5)): vm_[T[:,c]]=(v[T[:,a]]+v[T[:,b]])/2
    def don(a): c,s=np.cos(np.radians(a)),np.sin(np.radians(a)); g=pv.PolyData(np.stack([X[:,0],X[:,1]*c-X[:,2]*s,X[:,1]*s+X[:,2]*c],1),np.insert(F,0,3,1).ravel()); g['q']=vm_; return g
    tam=pv.merge([don(45*j) for j in range(8)]); c=tam.cell_centers().points; ic=(np.hypot(c[:,1],c[:,2])<45)&(c[:,0]>4); G=[]
    for L in([tam.extract_cells(np.nonzero(ic)[0]),tam.extract_cells(np.nonzero(~ic)[0]).clip('z',origin=(0,0,0))],[tam]):
        p=pv.Plotter(window_size=(1300,1080)); p.set_background('white')
        for g in L: p.add_mesh(g,scalars='q',cmap=cmap,clim=lim,ambient=.82,diffuse=.2,specular=0,show_scalar_bar=False)
        p.camera_position=[(165,85,290),(41,0,0),(0,1,0)]; p.camera.zoom(1.2); G.append(p.screenshot(return_img=True)); p.close()
    return G
def levha(kol,ust,lim,etiket,y,cmap='jet',ek=''):
    fig,ax=plt.subplots(2,len(kol),figsize=(8*len(kol),14.6),layout='constrained',squeeze=False)
    for j,(G,t) in enumerate(kol):
        for a,g in zip(ax[:,j],G): a.imshow(g); a.axis('off')
        ax[0,j].set_title(t,fontsize=23)
    c=fig.colorbar(plt.cm.ScalarMappable(plt.Normalize(*lim),cmap),ax=ax,orientation='horizontal',aspect=40,pad=.01,extend='max'); c.set_label(etiket,fontsize=20); c.ax.tick_params(labelsize=18); fig.suptitle(ust,fontsize=25); fig.savefig(y,dpi=90); plt.close(fig)
def hepsi(on,ad,cik):
    """on: koşu öneki (is/<on>_0serbest ...), ad: başlık, cik: çıktı yolu öneki"""
    from tbc import tbc
    h=lambda R:R['adim'].index(1)+1; U=('Kaplamasız','Kaplamalı (0,1 mm bağ + 0,4 mm YSZ)'); S=[yukle('%s_%dserbest'%(on,k)) for k in(0,1)]
    levha([(goruntu(R,(R[h(R)]['vm']/R[h(R)]['sy']).max(1),(0,1)),u) for R,u in zip(S,U)],ad+', arka uç serbest: çalışma sıcaklığında gerilme / akma sınırı',(0,1),'von Mises gerilmesi / o sıcaklıktaki akma sınırı (1: akıyor)',cik+'_gerilme_serbest.png')
    K=[yukle('%s_%darka'%(on,k)) for k in(0,1)]
    levha([(goruntu(R,100*R[h(R)]['pe'].max(1),(0,1)),u) for R,u in zip(K,U)],ad+', arka uç tutulu: ilk ısınmada kalıcı şekil değişimi',(0,1),'Eşdeğer plastik gerinim (%)',cik+'_plastik_tutulu.png')
    R,G=tbc('%s_1serbest'%on); levha([(goruntu(R,G[E],(0,300),taban=-.5,tri=R['ytri']),u) for E,u in((25e9,'Yeni kaplama (25 GPa)'),(75e9,'Sinterlenmiş kaplama (75 GPa)'))],ad+': soğuyunca kaplamayı soymaya çalışan enerji',(0,300),'Soyulma enerjisi G (J/m²)',cik+'_kaplama_soyulma.png')
if __name__=='__main__': hepsi(*sys.argv[1:4])
