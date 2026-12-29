"""CalculiX girdisi yazar, koşar, sonucu npz'ye toplar. coz.py ag.npz alan.pkl is_adi kaplama(0/1) sinir(serbest|arka|iki) [ek ayarlar json]"""
import sys,pickle,json,subprocess,os,time,numpy as np
from scipy.spatial import cKDTree
ag,alan,ad,kap,sin=sys.argv[1],sys.argv[2],sys.argv[3],int(sys.argv[4]),sys.argv[5]; V=dict(E_ysz=25.,Tdep=700.,Et=2000.,Tek=0.,h_k=1.,nlgeom=1,dongu=1,boyun='serbest'); V.update(json.loads(sys.argv[6]) if len(sys.argv)>6 else {})
G=np.load(ag); X,N,T,sp,sm,uc,by,nm=[G[k] for k in('X','N','T','sp','sm','uc','by','nm')]; nm=int(nm); D=pickle.load(open(alan,'rb')); M=D['M']; R=D['R1' if kap else 'R0']; ns=len(X)
# CFD parçalarından düğümlere (periyodik kopyalarla)
def don(P,a): c,s=np.cos(np.radians(a)),np.sin(np.radians(a)); return np.stack([P[:,0],P[:,1]*c-P[:,2]*s,P[:,1]*s+P[:,2]*c],1)
f=np.concatenate([M['f'],don(M['f'],45),don(M['f'],-45)]); w=np.tile(M['A'],3); q,i=cKDTree(f).query(X,k=8); g=w[i]/(q+.25)**2; g/=g.sum(1)[:,None]; o=lambda a: (np.tile(a,3)[i]*g).sum(1)
Ts,Tb,Th,Tc=[o(R[k])+V['Tek'] for k in('Ts','Tb','Th','Tc')]; p1,p2=o(D['p1'])*1e-6,o(D['p2'])*1e-6; 
if V.get('Tduz'): Ts=Tb=Th=Tc=np.full(ns,float(V['Tduz'])); p1=p2=np.full(ns,.38)
print('eşleme uzaklığı maks',q[:,0].max())
corner=np.zeros(ns,bool); corner[np.unique(T[:,:3])]=True
P0=X[T[:,0]]; lin=X[T[:,:3]].mean(1); rs=np.hypot(lin[:,1]-48,lin[:,2]); lin_=~((rs<19.5)&(lin[:,0]<4.6)); bolge=np.where(~lin_,'kubbe',np.where(np.hypot(lin[:,1],lin[:,2])>45,'dış','iç'))
# katmanlar: (alt ofset, üst ofset) gazdan soğuk yüze; n metalin içine
ny=V.get('ny',1); z=[(-.5+.4*j/ny,-.5+.4*(j+1)/ny,'YSZ') for j in range(ny)]+[(-.1,0.,'BAG')] if kap else []; z+=[(j/nm,(j+1)/nm,'MET') for j in range(nm)]
nod={}; xyz=[]; sic=[]; kim=[]
def sicak(s): return np.where(s<=-.1+1e-9,Ts+(Tb-Ts)*(s+.5)/.4,np.where(s<=0,Tb+(Th-Tb)*(s+.1)/.1,Th+(Tc-Th)*s))
def kat(s,m):
    key=round(s,5); a=nod.setdefault(key,np.zeros(ns,int)); y=np.nonzero(m&(a==0))[0]; a[y]=np.arange(len(y))+1+sum(len(q) for q in xyz); xyz.append(X[y]+N[y]*s); sic.append(sicak(np.full(ns,s))[y]); kim.append(np.stack([y,np.full(len(y),key*1e5)],1)); return a
E_=[];KM=[];TR=[];KT=[]
for l,(a,b,mt) in enumerate(z):
    t=np.arange(len(T)) if mt=='MET' else np.nonzero(lin_)[0]; c=T[t]; m=np.zeros(ns,bool); m[c.ravel()]=True; mk=np.zeros(ns,bool); mk[c[:,:3].ravel()]=True
    A,B=kat(a,m),kat(b,m); O=kat((a+b)/2,mk); E_.append(np.concatenate([A[c[:,:3]],B[c[:,:3]],A[c[:,3:]],B[c[:,3:]],O[c[:,:3]]],1)); KM+= [mt]*len(t); TR.append(t); KT.append(np.full(len(t),l))
E_=np.concatenate(E_); KM=np.array(KM); TR=np.concatenate(TR); KT=np.concatenate(KT); xyz=np.concatenate(xyz); sic=np.concatenate(sic); kim=np.concatenate(kim); nn=len(xyz)
# Jacobian denetimi (köşelerde)
v=xyz[E_-1]; J=[np.einsum('ij,ij->i',np.cross(v[:,(k+1)%3]-v[:,k],v[:,(k+2)%3]-v[:,k]),v[:,k+3]-v[:,k]) for k in range(3)]; print('düğüm',nn,'eleman',len(E_),'en küçük jac',np.min(J)); assert np.min(J)>0
# --- malzeme
T0=100.; TT=np.array([293.,373,473,573,673,773,873,973,1023,1073,1123,1173,1248,1400])
aH=np.interp(TT,[299,373,773,873,973,1023,1073,1123,1173,1248],[13.8,13.9,15.,15.3,15.7,15.9,16.,16.2,16.4,16.6])*1e-6; eH=aH*(TT-299); eH-=eH[0]
EH=np.interp(TT,[293,373,473,573,673,773,873,973,1073,1173,1300],[205,202,198,192,187,180,173,165,157,148,136])*1e3
SY=[(293,316),(923,197),(1088,180),(1255,88),(1366,43)]            # 293–1088 K LPBF ölçümü; üstü Haynes dövme
aB=np.interp(TT,[293,1273],[11,18])*1e-6; eB_=lambda t:np.interp(t,TT,aB*(TT-293)); eH_=lambda t:np.interp(t,TT,eH); EB=np.interp(TT,[293,811,1033,1348],[206,180,101,20])*1e3; aY=9e-6
# bağ kaplaması ve YSZ Tdep'te gerilmesiz: ek genleşme, metalin o andaki genleşmesi
eB=eB_(TT)-eB_(V['Tdep'])+eH_(V['Tdep']); eY=aY*(TT-V['Tdep'])+eH_(V['Tdep'])
S=[]; A_=S.append
def mat(ad_,E,nu,eps,pl=None):
    A_('*MATERIAL,NAME=%s\n*ELASTIC'%ad_); [A_('%g,%g,%g'%(e,nu,t)) for e,t in zip(E,TT)]
    A_('*EXPANSION,ZERO=%g'%T0); [A_('%.6e,%g'%(e/(t-T0),t)) for e,t in zip(eps,TT)]
    if pl:
        A_('*PLASTIC,HARDENING=KINEMATIC'); [A_('%g,%g,%g'%q_) for t,s in pl for q_ in((s,0.,t),(s+V['Et']*.05,.05,t))]
sat=lambda a: '\n'.join(', '.join(map(str,r)) for r in np.array_split(a,max(1,(len(a)+11)//12)))
A_('*NODE,NSET=HEP'); A_('\n'.join('%d,%.8g,%.8g,%.8g'%(k+1,*r) for k,r in enumerate(xyz.tolist())))
for mt in dict.fromkeys(KM):
    m=np.nonzero(KM==mt)[0]; A_('*ELEMENT,TYPE=C3D15,ELSET=%s'%mt); A_('\n'.join('%d,%s,\n%s'%(e+1,','.join(map(str,E_[e,:8])),','.join(map(str,E_[e,8:]))) for e in m))
mat('HX',EH,.32,eH,None if V.get('elastik') else SY); 
if kap: mat('NICR',EB,.3,eB); mat('YSZM',np.full(len(TT),V['E_ysz']*1e3),.1,eY)
for mt,q_ in(('MET','HX'),('BAG','NICR'),('YSZ','YSZM')):
    if mt in KM: A_('*SOLID SECTION,ELSET=%s,MATERIAL=%s'%(mt,q_))
SP,SM=[],[]; tum=[a for a in nod.values()]
for a in tum: k_=(a[sp]>0); assert (k_==(a[sm]>0)).all(); SP.append(a[sp][k_]); SM.append(a[sm][k_])
SP,SM=np.concatenate(SP),np.concatenate(SM); UC=np.concatenate([a[uc][a[uc]>0] for a in tum]); BY=nod[0.0][by]; BY=BY[BY>0]
A_('*NSET,NSET=SIL\n'+sat(np.unique(np.r_[SP,SM,UC,BY]))); A_('*TRANSFORM,NSET=SIL,TYPE=C\n0,0,0,1,0,0'); A_('\n'.join('*EQUATION\n2\n%d,%d,1.,%d,%d,-1.'%(a,d,b,d) for a,b in zip(SP,SM) for d in(1,2,3)))
bas=set(SP.tolist()); UC=np.array([n for n in UC if n not in bas]); BY=np.array(sorted(BY)); A_('*NSET,NSET=UC\n'+sat(UC)); A_('*NSET,NSET=BY\n'+sat(BY))
al=0. if V.get('Tduz') else eH_(470.)            # soğuk taşıyıcı yapının 293->470 K genleşmesi
YP={1:[],2:[]}
ilk=KT==0; 
alt=np.where((KM=='MET')&(KT==KT[KM=='MET'].min()),1,0) if kap else ilk.astype(int)
def yuk(o_):
    s=[]; pe1=p1[T].mean(1); pe2=p2[T].mean(1); ref=.38
    for e in np.nonzero(KT==KT.max())[0]: s.append('%d,P2,%.6g'%(e+1,(pe2[TR[e]]-ref)*o_))
    for e in np.nonzero(KT==0)[0]: s.append('%d,P1,%.6g'%(e+1,(pe1[TR[e]]-ref)*o_))
    if kap:
        for e in np.nonzero((KT==KT[KM=='MET'].min())&~lin_[TR])[0]: s.append('%d,P1,%.6g'%(e+1,(pe1[TR[e]]-ref)*o_))
    return '\n'.join(s)
A_('*INITIAL CONDITIONS,TYPE=TEMPERATURE\nHEP,%g'%(T0 if kap else 293.)); ro=np.hypot(xyz[:,1],xyz[:,2])
def adim(sicakmi):
    s=['*STEP,INC=100'+(',NLGEOM' if V['nlgeom'] else ',NLGEOM=NO'),'*STATIC\n%g,1.,1e-4,%g'%((.125,.25) if sicakmi else (.25,.5)),'*TEMPERATURE']; s.append('\n'.join('%d,%.3f'%(k+1,t) for k,t in enumerate(sic)) if sicakmi else 'HEP,293.')
    u=al if sicakmi else 0.; s.append('*BOUNDARY,OP=NEW'); ek=[]
    if sin in('arka','iki'): s+= ['%d,1,1,%.7g\n%d,2,3,0.'%(n,u*ro[n-1],n) for n in UC]
    if sin=='serbest': s+=['BY,3,3,0.','%d,2,2,0.'%BY[0]]
    if sin=='iki': s+=['BY,3,3,%.7g'%(-u*(86-xyz[BY-1,0].mean()))]
    if V['boyun']=='rijit': s+=['%d,1,1,%.7g\n%d,2,2,0.'%(n,u*ro[n-1],n) for n in BY if not(n==BY[0] and sin=='serbest')]
    s.append('*DLOAD,OP=NEW'); s.append(yuk(1. if sicakmi else 0.))
    s.append('*NODE PRINT,NSET=HEP,FREQUENCY=100,GLOBAL=YES\nU'); s.append('*NODE PRINT,NSET=UC,TOTALS=ONLY,FREQUENCY=100\nRF'); [s.append('*EL PRINT,ELSET=%s,FREQUENCY=100\n%s'%(mt,'S,ME,E' if mt=='YSZ' else 'S' if V.get('elastik') else 'S,PEEQ')) for mt in dict.fromkeys(KM)]; s.append('*END STEP'); return '\n'.join(s)
ST=([0] if kap else [])+([1] if V.get('Tduz') else [1,0])+([1,0] if V['dongu'] else [])
if V.get('tek'): ST=([0] if kap else [])+[1]
for q_ in ST: A_(adim(q_))
os.makedirs('is/'+ad,exist_ok=True); open('is/%s/a.inp'%ad,'w').write('\n'.join(S)+'\n'); np.savez('is/%s/model.npz'%ad,xyz=xyz,E=E_,KM=KM,TR=TR,KT=KT,sic=sic,bolge=bolge,X=X,N=N,T=T,ns=ns,uc=UC,adim=ST,kim=kim)
t=time.time(); r=subprocess.run(os.environ.get('CCX','ccx')+' a > a.log 2>&1',shell=True,cwd='is/'+ad,env={**os.environ,'OMP_NUM_THREADS':os.environ.get('NT','1')}); print(ad,'bitti',r.returncode,'%.0f s'%(time.time()-t)); print(subprocess.run('tail -5 a.log; tail -4 a.sta; ls -la a.dat; grep -i -c warning a.log',shell=True,cwd='is/'+ad,capture_output=True,text=True).stdout)
