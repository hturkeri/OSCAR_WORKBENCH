"""Burkulma şekilleri: burkulma_sekil.py "<başlık>" <çıktı.png> is_adi:"etiket" [...]  (ilk özdeğer şekli, radyal yer değiştirme, büyütülmüş)"""
import sys,numpy as np,pyvista as pv,matplotlib; matplotlib.use('Agg'); import matplotlib.pyplot as plt; pv.OFF_SCREEN=True
def yuz(ad): m=np.load('is/%s/model.npz'%ad); Yz=m['Yz']; return m,np.nonzero(Yz[:,1]==0.)[0],Yz[:,0].astype(int)
def alan(ad,w):
    """tüm düğümlerdeki w vektörünü metalin sıcak yüzüne taşır"""
    m,k,y=yuz(ad); u=np.zeros_like(m['X']); u[y[k]]=w[k]; return m['X'],m['T'],u
def ciz(X,T,u,buyut,lim):
    F=np.concatenate([T[:,[0,3,5]],T[:,[3,1,4]],T[:,[5,4,2]],T[:,[3,4,5]]]); r=np.hypot(X[:,1],X[:,2]); g=pv.PolyData(X+buyut*u,np.insert(F,0,3,1).ravel()); g['q']=(u[:,1]*X[:,1]+u[:,2]*X[:,2])/r; c=X[T[:,:3]].mean(1); ic=np.tile((np.hypot(c[:,1],c[:,2])<45)&(c[:,0]>4),4); G=[]
    for L,dis in(([g.extract_cells(np.nonzero(ic)[0]),g.extract_cells(np.nonzero(~ic&(np.tile(c[:,2],4)<0))[0])],0),([g],1)):
        p=pv.Plotter(window_size=(1300,1080)); p.set_background('white'); [p.add_mesh(h,scalars='q',cmap='jet',clim=(-lim,lim),ambient=.55,diffuse=.5,specular=0,show_scalar_bar=False) for h in L]
        p.camera_position=[(165,85,290),(41,0,0),(0,1,0)]; p.camera.zoom(1.2); G.append(p.screenshot(return_img=True)); p.close()
    return G
def sekil(baslik,cik,isler):
    fig,ax=plt.subplots(2,len(isler),figsize=(8*len(isler),14.4),layout='constrained',squeeze=False)
    for j,z in enumerate(isler):
        ad,et=z.split(':',1); D=np.load('is/%s/burk.npz'%ad); X,T,u=alan(ad,D['fi'][0]); n_=np.linalg.norm(u,axis=1); j_=n_.argmax(); u=u/n_[j_]*(1 if (u[j_,1:]*X[j_,1:]).sum()<0 else -1)
        for a,g in zip(ax[:,j],ciz(X,T,u,2.5,1)): a.imshow(g); a.axis('off')
        ax[0,j].set_title('%s\nelastik burkulma çarpanı λ = %s'%(et,('%.1f'%D['lam'][0]).replace('.',',')),fontsize=22)
    c=fig.colorbar(plt.cm.ScalarMappable(plt.Normalize(-1,1),'jet'),ax=ax,orientation='horizontal',aspect=40,pad=.01); c.set_label('Radyal yer değiştirme (en büyüğü 1; şekil 2,5 mm olacak kadar büyütüldü)',fontsize=19); c.ax.tick_params(labelsize=17); fig.suptitle(baslik,fontsize=25); fig.savefig(cik,dpi=80); plt.close(fig)
if __name__=='__main__': sekil(sys.argv[1],sys.argv[2],sys.argv[3:])
