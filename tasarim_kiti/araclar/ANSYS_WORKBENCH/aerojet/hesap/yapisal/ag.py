"""Liner + kubbe metalinin (ve kaplamanın) süpürülmüş ikinci derece prizma ağı. ag.py cad.step alan.pkl cikti.npz h_genel h_delik n_metal"""
import sys,pickle,numpy as np,gmsh
from scipy.spatial import cKDTree
cad,alan,out,H,Hd,nm=sys.argv[1],sys.argv[2],sys.argv[3],float(sys.argv[4]),float(sys.argv[5]),int(sys.argv[6])
D=pickle.load(open(alan,'rb')); M=D['M']; k=cKDTree(M['f'])
gmsh.initialize(); gmsh.option.setNumber("General.Terminal",0); m=gmsh.model; o=m.occ; o.importShapes(cad); o.synchronize()
XB=-5.4
sec=[]
for d,t in m.getEntities(2):
    b=m.getBoundingBox(d,t)
    if b[0]<XB or b[3]>86.1: continue
    pr=m.getParametrizationBounds(d,t); pts=[]
    u,v=[np.linspace(pr[0][i],pr[1][i],23)[1:-1] for i in(0,1)]; uv=np.array(np.meshgrid(u,v)).reshape(2,-1).T.ravel()
    X=np.array(m.getValue(d,t,uv)).reshape(-1,3); n=np.array(m.getNormal(t,uv)).reshape(-1,3); q,i=k.query(X); ok=(abs(((X-M['f'][i])*n).sum(1))<.12)&(abs((n*M['n'][i]).sum(1))>.9)&(q<1.5)
    if ok.mean()>.25 and ok.sum()>5: sec.append((t,round(float(ok.mean()),2)))
print('sıcak yüzler',sec)
F=[t for t,_ in sec]
# kenarlar: periyodik eşleme
e={}
for t in F:
    for _,c in m.getBoundary([(2,t)],oriented=False): e.setdefault(c,[]).append(t)
def yon(c):
    a,b=m.getParametrizationBounds(1,c); p=np.array(m.getValue(1,c,np.linspace(a[0],b[0],7))).reshape(-1,3); th=np.degrees(np.arctan2(p[:,2],p[:,1])); return p,th
P={1:[],-1:[]}
for c in e:
    p,th=yon(c)
    if np.ptp(th)<1e-3 and abs(abs(th[0])-22.5)<1e-3: P[int(np.sign(th[0]))].append((c,p))
print('periyodik kenar',len(P[1]),len(P[-1])); C,S=np.cos(np.pi/4),np.sin(np.pi/4); Rot=np.array([[1,0,0],[0,C,-S],[0,S,C]])
A=np.eye(4); A[:3,:3]=Rot
for c,p in P[1]:
    j=[c2 for c2,p2 in P[-1] if min(abs(p2@Rot.T-p).max(),abs(p2[::-1]@Rot.T-p).max())<.02]; assert len(j)==1,(c,j); m.mesh.setPeriodic(1,[c],[j[0]],A.ravel().tolist())
per={c for z in P.values() for c,_ in z}
# delik ve kesilmiş kenarlar
kes=[c for c in e if len(e[c])==1 and c not in per]; ucl=[]; delik=[]
for c in kes:
    b=m.getBoundingBox(1,c); (ucl if b[3]-b[0]<.01 and (b[0]>85.9 or b[0]<-5.2) else delik).append(c)
print('delik kenarı',len(delik),'uç',len(ucl))
# yalnız bu yüzler ağlanır
allF=[t for _,t in m.getEntities(2)]; o_=[t for t in allF if t not in F]
f=m.mesh.field; f.add('Distance',1); f.setNumbers(1,'CurvesList',delik); f.setNumber(1,'Sampling',60); f.add('Threshold',2); f.setNumber(2,'InField',1); f.setNumber(2,'SizeMin',Hd); f.setNumber(2,'SizeMax',H); f.setNumber(2,'DistMin',Hd); f.setNumber(2,'DistMax',4*H); f.setAsBackgroundMesh(2)
for q,v in(('Mesh.MeshSizeExtendFromBoundary',0),('Mesh.MeshSizeFromPoints',0),('Mesh.MeshSizeFromCurvature',0),('Mesh.MeshOnlyVisible',1),('Mesh.Algorithm',6),('Mesh.ElementOrder',2),('Mesh.HighOrderOptimize',0)): gmsh.option.setNumber(q,v)
m.setVisibility(m.getEntities(),0); m.setVisibility([(2,t) for t in F],1,True); m.mesh.generate(2)
tg,X,_=m.mesh.getNodes(); X=np.array(X).reshape(-1,3); sira={int(a):i for i,a in enumerate(tg)}; T6=[];N=np.zeros_like(X)
for t in F:
    ty,_,nn=m.mesh.getElements(2,t); assert list(ty)==[9]; c=np.array([sira[int(z)] for z in nn[0]]).reshape(-1,6)
    nt,xy,uv=m.mesh.getNodes(2,t,True,True); i=np.array([sira[int(z)] for z in nt]); n=np.array(m.getNormal(t,uv)).reshape(-1,3); sg=np.sign((n*M['n'][k.query(X[i])[1]]).sum(1).sum()); n=n*sg
    np.add.at(N,i,n)
    a,b,d=X[c[:,0]],X[c[:,1]],X[c[:,2]]; g=np.cross(b-a,d-a); mn=n[np.searchsorted(np.sort(i),c[:,0],sorter=None)] if False else None
    ref=np.zeros_like(X); ref[i]=n; f_=(g*ref[c[:,0]]).sum(1)<0; c[f_]=c[f_][:,[0,2,1,5,4,3]]; T6.append(c)
T6=np.concatenate(T6); u,inv=np.unique(T6,return_inverse=True); T6=inv.reshape(-1,6); X=X[u]; N=N[u]; N/=np.linalg.norm(N,axis=1)[:,None]
# periyodik düğümler; normal düzlem içinde kalsın
th=np.degrees(np.arctan2(X[:,2],X[:,1])); sp,sm=np.nonzero(abs(th-22.5)<1e-4)[0],np.nonzero(abs(th+22.5)<1e-4)[0]
d,j=cKDTree(X[sm]).query(X[sp]@Rot); print('periyodik düğüm',len(sp),len(sm),'uzaklık',d.max()); assert len(sp)==len(sm); X[sp]=X[sm[j]]@Rot.T
for w,s_ in((sp,1),(sm,-1)): a=np.radians(22.5*s_); dn=np.array([0,-np.sin(a),np.cos(a)]); z=N[w]@dn; print('normalin düzlem dışı bileşeni',abs(z).max()); N[w]-=z[:,None]*dn; N[w]/=np.linalg.norm(N[w],axis=1)[:,None]
N[sp]=N[sm[j]]@Rot.T
uc=(abs(X[:,0]-86)<1e-4); N[uc,0]=0; N[uc]/=np.linalg.norm(N[uc],axis=1)[:,None]
boy=X[:,0].min(); by=np.zeros(len(X),bool); rs=np.hypot(X[:,1]-48,X[:,2]); by=(abs(X[:,0]-boy)<1e-3)&(rs<12)
print('düğüm',len(X),'üçgen',len(T6),'arka uç',uc.sum(),'boyun x=%.2f'%boy,by.sum())
np.savez(out,X=X,N=N,T=T6,sp=sp,sm=sm[j],uc=uc,by=by,nm=nm)
