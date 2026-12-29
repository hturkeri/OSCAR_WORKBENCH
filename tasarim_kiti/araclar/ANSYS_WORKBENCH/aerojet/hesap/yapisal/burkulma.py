"""Isıl burkulma, 360° tam model (sektöre uymayan şekiller de yakalanır).
    burkulma.py ag.npz alan.pkl is_adi kaplama(0/1) sinir(serbest|arka|iki) [ayarlar json]
Doğrusal özdeğer: çarpan λ, ısıl gerinimin ve basıncın birlikte kaç katında elastik burkulma olduğunu verir (λ<1: çalışma sıcaklığına varmadan).
CalculiX'in *BUCKLE adımı sıcaklık yükü kabul etmediği için özdeğer burada çözülür (C3D15 ile aynı eleman, PARDISO + ARPACK). E sıcaklığa bağlı; soğuk yapının
tekdüze genleşmesi ısıl gerinimden çıkarılır, tutulu uçlar sıfır yer değiştirmedir. Basıncın yüzeyle dönmesi (izleyen yük) sayılmaz.
ayarlar: {"yuk":"hepsi|isil|basinc", "kusur":[özdeğer işi, şekil no, genlik mm]} ; kusur verilirse büyük yer değiştirmeli, akmalı ısınma koşusu yapılır.
"silindir": [R, L, eksenel gerinim] sınaması için ag/alan yerine düz silindir kurar."""
import sys,json,os,re,subprocess,time,pickle,numpy as np
from scipy.spatial import cKDTree
SYT=[(293,316),(923,197),(1088,180),(1255,88),(1366,43)]; TT=np.array([293.,373,473,573,673,773,873,973,1023,1073,1123,1173,1248,1400])
_e=np.interp(TT,[299,373,773,873,973,1023,1073,1123,1173,1248],[13.8,13.9,15.,15.3,15.7,15.9,16.,16.2,16.4,16.6])*1e-6*(TT-299); _e-=_e[0]
EH=np.interp(TT,[293,373,473,573,673,773,873,973,1073,1173,1300],[205,202,198,192,187,180,173,165,157,148,136])*1e3
EB=np.interp(TT,[293,811,1033,1348],[206,180,101,20])*1e3; aB=np.interp(TT,[293,1273],[11,18])*1e-6*(TT-293)
eH=lambda t:np.interp(t,TT,_e); TD=700.; eB=lambda t:np.interp(t,TT,aB)-np.interp(TD,TT,aB)+eH(TD); eY=lambda t:9e-6*(t-TD)+eH(TD)

def don(P,a): c,s=np.cos(np.radians(a)),np.sin(np.radians(a)); return np.stack([P[:,0],P[:,1]*c-P[:,2]*s,P[:,1]*s+P[:,2]*c],1)
def yaz(a): return '\n'.join(', '.join(map(str,r)) for r in np.array_split(a,max(1,(len(a)+11)//12)))

def tam(X,N,T,sp,sm):
    """45° sektör yüzeyini 8 kez döndürür, +22,5° düğümlerini sonraki sektörün −22,5° düğümleriyle birleştirir."""
    n=len(X); no=np.arange(8*n).reshape(8,n)
    for k in range(8): no[k,sp]=no[(k+1)%8,sm]
    XX=np.concatenate([don(X,45*k) for k in range(8)]); NN=np.concatenate([don(N,45*k) for k in range(8)]); TT_=np.concatenate([no[k][T] for k in range(8)]); u,i=np.unique(TT_,return_inverse=True); return XX[u],NN[u],i.reshape(-1,6),u%n,np.repeat(np.arange(8),len(T))

def kur(ag,alan,ad,kap,sin,V):
    if V.get('silindir'):
        R0,L,ex=V['silindir']; nx,nt=V.get('bol',[24,10]); x=np.linspace(0,L,2*nx+1); t=np.radians(np.linspace(-22.5,22.5,2*nt+1)); xx,tt=np.meshgrid(x,t,indexing='ij'); X=np.stack([xx,R0*np.cos(tt),R0*np.sin(tt)],-1).reshape(-1,3); N=X*[0,1/R0,1/R0]; J=lambda i,j:i*(2*nt+1)+j; T=[]
        for i in range(0,2*nx,2):
            for j in range(0,2*nt,2): a,b,c,d=J(i,j),J(i+2,j),J(i+2,j+2),J(i,j+2); m=J(i+1,j+1); T+=[[a,b,c,J(i+1,j),J(i+2,j+1),m],[a,c,d,m,J(i+1,j+2),J(i,j+1)]]
        T=np.array(T); th=tt.ravel(); sm,sp=np.nonzero(th<t[0]+1e-9)[0],np.nonzero(th>t[-1]-1e-9)[0]; n=len(X); Ts=Tb=Th=Tc=np.full(n,293.); p1=p2=np.zeros(n); uc=(X[:,0]<1e-9)|(X[:,0]>L-1e-9); by=0*uc; 
        g=np.cross(X[T[:,1]]-X[T[:,0]],X[T[:,2]]-X[T[:,0]]); T=T if (g*N[T[:,0]]).sum()>0 else T[:,[0,2,1,5,4,3]]
    else:
        G=np.load(ag); X,N,T,sp,sm,uc,by=[G[k] for k in('X','N','T','sp','sm','uc','by')]; D=pickle.load(open(alan,'rb')); M=D['M']; R=D['R1' if kap else 'R0']
        f=np.concatenate([don(M['f'],a) for a in(0,45,-45)]); w=np.tile(M['A'],3); q,i=cKDTree(f).query(X,k=8); g=w[i]/(q+.25)**2; g/=g.sum(1)[:,None]; o=lambda a:(np.tile(a,3)[i]*g).sum(1); Ts,Tb,Th,Tc=[o(R[k]) for k in('Ts','Tb','Th','Tc')]; p1,p2=o(D['p1'])*1e-6,o(D['p2'])*1e-6
    c=X[T[:,:3]].mean(1); rs=np.hypot(c[:,1]-48,c[:,2]); li=~((rs<19.5)&(c[:,0]<4.6)); nT=len(T); X,N,T,kay,_=tam(X,N,T,sp,sm); li=np.tile(li,8); Ts,Tb,Th,Tc,p1,p2=[a[kay] for a in(Ts,Tb,Th,Tc,p1,p2)]; uc,by=uc[kay].astype(bool),by[kay].astype(bool); ns=len(X)
    Z=[(-.5,-.1,'YSZ'),(-.1,0.,'BAG')] if kap else []; Z+=[(0.,1.,'MET')] if not V.get('silindir') else [(-.5,.5,'MET')]
    nod={}; P=[]; TE=[]; ES=[]; E=[]; KM=[]; TR=[]; say=0; tut_uc=[]; tut_by=[]; Yz=[]
    def kat(s,m):
        nonlocal say; a=nod.setdefault(s,np.zeros(ns,int)); y=np.nonzero(m&(a==0))[0]; a[y]=np.arange(len(y))+say+1; say+=len(y); t=Ts+(Tb-Ts)*(s+.5)/.4 if s<=-.1 else np.where(s<=0,Tb+(Th-Tb)*(s+.1)/.1,Th+(Tc-Th)*s); P.append(X[y]+N[y]*s); TE.append(t[y]); Yz.append(np.stack([y,np.full(len(y),s)],1)); return a
    for a_,b_,mt in Z:
        t=np.arange(len(T)) if mt=='MET' else np.nonzero(li)[0]; c_=T[t]; m=np.zeros(ns,bool); m[c_.ravel()]=True; mk=np.zeros(ns,bool); mk[c_[:,:3].ravel()]=True
        A,B=kat(a_,m),kat(b_,m); O=kat(round((a_+b_)/2,5),mk); E.append(np.concatenate([A[c_[:,:3]],B[c_[:,:3]],A[c_[:,3:]],B[c_[:,3:]],O[c_[:,:3]]],1)); KM+=[mt]*len(t); TR.append(t)
    P,TE,Yz=np.concatenate(P),np.concatenate(TE),np.concatenate(Yz); E=np.concatenate(E); KM=np.array(KM); TR=np.concatenate(TR); UC=np.sort(np.concatenate([a[uc][a[uc]>0] for a in nod.values()])); a0=nod[Z[-1][0]]; BY=a0[by]; BY=BY[BY>0]
    return dict(P=P,TE=TE,E=E,KM=KM,TR=TR,UC=UC,BY=BY,X=X,N=N,T=T,p1=p1,p2=p2,li=li,Yz=Yz,kay=kay)

def girdi(Q,ad,kap,sin,V):
    P,E,KM,TR,UC,BY=[Q[k] for k in('P','E','KM','TR','UC','BY')]; S=[]; A=S.append; ro=np.hypot(P[:,1],P[:,2]); kus=V.get('kusur'); nl=kus is not None
    if nl and kus[2]: d=np.load('is/%s/burk.npz'%kus[0])['fi'][kus[1]].astype(float); P=P+d/np.linalg.norm(d,axis=1).max()*kus[2]
    A('*NODE,NSET=HEP'); A('\n'.join('%d,%.9g,%.9g,%.9g'%(k+1,*r) for k,r in enumerate(P.tolist())))
    eT=Q['TE'][E-1].mean(1); al=0. if V.get('silindir') else eH(470.); mats=[]
    for mt in dict.fromkeys(KM):
        m=np.nonzero(KM==mt)[0]; grup=np.zeros(len(m),int) if nl or mt=='YSZ' or V.get('silindir') else np.round(eT[m]/25).astype(int)
        for g in np.unique(grup):
            e_=m[grup==g]; ad_='%s%d'%(mt,g); A('*ELEMENT,TYPE=C3D15,ELSET=%s'%ad_); A('\n'.join('%d,%s,\n%s'%(e+1,','.join(map(str,E[e,:8])),','.join(map(str,E[e,8:]))) for e in e_)); mats.append((ad_,mt,g))
    for ad_,mt,g in mats:
        A('*MATERIAL,NAME=M%s\n*ELASTIC'%ad_)
        if nl:
            for k,t in enumerate(TT): A({'MET':'%g,.32,%g'%(EH[k],t),'BAG':'%g,.3,%g'%(EB[k],t),'YSZ':'25000,.1,%g'%t}[mt])
            A('*EXPANSION,ZERO=100'); [A('%.6e,%g'%({'MET':eH,'BAG':eB,'YSZ':eY}[mt](t)/(t-100),t)) for t in TT]
            if mt=='MET': A('*PLASTIC,HARDENING=ISOTROPIC'); [A('%g,%g,%g'%q) for t,s in SYT for q in((s,0.,t),(s+100.,.05,t))]
        else:
            t=g*25.; A('%g,%g'%((EH[0],V.get('nu',.32)) if V.get('silindir') else (np.interp(t,TT,EH),.32) if mt=='MET' else (np.interp(t,TT,EB),.3) if mt=='BAG' else (V.get('E_ysz',25e3),.1)))
            A('*EXPANSION,TYPE=ORTHO\n1.,0.,0.' if V.get('silindir') else '*EXPANSION\n1.')
        A('*SOLID SECTION,ELSET=%s,MATERIAL=M%s'%(ad_,ad_))
    A('*NSET,NSET=UC\n'+yaz(UC)); A('*NSET,NSET=BY\n'+yaz(np.sort(BY)) if len(BY) else '**'); A('*NSET,NSET=SIL\nUC'+(',BY' if len(BY) else '')); A('*TRANSFORM,NSET=SIL,TYPE=C\n0,0,0,1,0,0')
    A('*INITIAL CONDITIONS,TYPE=TEMPERATURE\nHEP,%g'%((100. if kap else 293.) if nl else 0.))
    y=V.get('yuk','hepsi'); pe1,pe2=[Q[k][Q['T']].mean(1) for k in('p1','p2')]; son=len(Q['T']); em=np.nonzero(KM=='MET')[0]
    def basinc():
        s=[]; ref=0. if V.get('silindir') else .38
        for e in em: s.append('%d,P2,%.6g'%(e+1,pe2[TR[e]]-ref))
        dis=np.nonzero(KM=='YSZ')[0] if kap else em
        for e in dis: s.append('%d,P1,%.6g'%(e+1,pe1[TR[e]]-ref))
        if kap:
            for e in em[~Q['li'][TR[em]]]: s.append('%d,P1,%.6g'%(e+1,pe1[TR[e]]-ref))
        return '*DLOAD\n'+'\n'.join(s)
    def bc(u):
        s=['*BOUNDARY']
        if sin in('arka','iki'): s+=['%d,1,1,%.7g\n%d,2,3,0.'%(n,u*ro[n-1],n) for n in UC]
        if sin=='serbest': s+=['BY,3,3,0.','%d,2,2,0.'%BY[0]]; k=BY[np.argmin(np.abs(P[BY-1]@don(P[BY[:1]-1],90)[0][...]))] ; s+=['%d,1,2,%.7g'%(BY[0],u*ro[BY[0]-1])] if 0 else []
        if sin=='iki': s+=['BY,3,3,%.7g'%(-u*(86-P[BY-1,0].mean()))] if not V.get('silindir') else []
        return '\n'.join(s)
    if 1:
        A('*STEP,INC=400,NLGEOM\n*STATIC\n%s'%V.get('artim','.05,1.,1e-5,.1')); A(bc(al)); A('*TEMPERATURE\n'+'\n'.join('%d,%.3f'%(k+1,t) for k,t in enumerate(Q['TE']))); A(basinc()); A('*NODE FILE,FREQUENCY=1\nU\n*END STEP')
    return '\n'.join(S)+'\n'

def frd(y):
    """frd'deki yer değiştirme blokları: [(zaman/değer, dizi)]"""
    b=open(y,'rb').read(); C=[]; n=int(re.search(rb'\n    2C\s+(\d+)',b)[1])
    for m in re.finditer(rb'\n  100CL\s*\S*\s*(\S+)[^\n]*\n -4  DISP[^\n]*\n((?: -5[^\n]*\n)+)',b):
        a=np.frombuffer(b,'S1',count=0) ; s=b[m.end():b.index(b'\n -3',m.end())]; L=s.split(b'\n'); w=np.array([[l[13:25],l[25:37],l[37:49]] for l in L if l[:3]==b' -1'],dtype='S12').astype(float); C.append((float(m[1]),w))
    return C
def mod(i,k): return frd(i+'/a.frd')[k][1]

# --- doğrusal özdeğer: C3D15 ile aynı ikinci derece prizma, 9 tümleme noktası; K φ = −λ Kσ φ
def sekil(r,s_,z):
    l=1-r-s_; a,b=(1-z)/2,(1+z)/2; L=[l,r,s_]; dL=[(-1,-1),(1,0),(0,1)]; N=[];D=[]
    for w,dw,sg in((a,-.5,-1),(b,.5,1)):
        for k in range(3): N.append(L[k]*w*(2*L[k]-1)-L[k]*(1-z*z)/2); D.append([dL[k][0]*(w*(4*L[k]-1)-(1-z*z)/2),dL[k][1]*(w*(4*L[k]-1)-(1-z*z)/2),L[k]*(2*L[k]-1)*dw+L[k]*z])
    alt=[]
    for w,dw in((a,-.5),(b,.5)):
        for p,q in((0,1),(1,2),(2,0)): alt.append((4*L[p]*L[q]*w,[4*w*(dL[p][c]*L[q]+L[p]*dL[q][c]) for c in(0,1)]+[4*L[p]*L[q]*dw]))
    for k in range(3): alt.append((L[k]*(1-z*z),[dL[k][0]*(1-z*z),dL[k][1]*(1-z*z),-2*z*L[k]]))
    return np.array(N+[q[0] for q in alt]),np.array(D+[q[1] for q in alt])
GP=[(r,s_,z,w/6*v) for z,v in((-.6**.5,5/9),(0.,8/9),(.6**.5,5/9)) for r,s_,w in((1/6,1/6,1),(2/3,1/6,1),(1/6,2/3,1))]
def ozdeger(Q,sin,V,n=12):
    from scipy.sparse import coo_matrix,csr_matrix; from scipy.sparse.linalg import eigsh,LinearOperator; from pypardiso import PyPardisoSolver
    P,E,KM,TE,TR=Q['P'],Q['E']-1,Q['KM'],Q['TE'],Q['TR']; ne,nd=len(E),3*len(P); sil=V.get('silindir'); y=V.get('yuk','hepsi'); al=0. if sil else eH(470.)
    dof=(3*E[:,:,None]+np.arange(3)).reshape(ne,45); K=np.zeros((ne,45,45)); F=np.zeros((ne,45)); sak=[]; I=np.zeros((6,3,3))
    for a,(p,q) in enumerate(((0,0),(1,1),(2,2),(0,1),(0,2),(1,2))): I[a,p,q]=1; I[a,q,p]=1
    met,ysz,bag=[KM==k for k in('MET','YSZ','BAG')]
    for r,s_,z,w in GP:
        N,D=sekil(r,s_,z); J=np.einsum('na,enb->eab',D,P[E]); dj=np.linalg.det(J); assert dj.min()>0; G=np.einsum('eab,nb->ena',np.linalg.inv(J),D); T=TE[E]@N if False else TE[E[:,:3]]@np.array([1-r-s_,r,s_])*(1-z)/2+TE[E[:,3:6]]@np.array([1-r-s_,r,s_])*(1+z)/2
        Em=np.where(met,np.interp(T,TT,EH),np.where(bag,np.interp(T,TT,EB),V.get('E_ysz',25e3))); nu=np.where(met,V.get('nu',.32),np.where(bag,.3,.1)); eps=np.where(met,eH(T),np.where(bag,eB(T),eY(T)))-al
        lam,m=Em*nu/(1+nu)/(1-2*nu),Em/2/(1+nu); C=np.zeros((ne,6,6)); C[:,:3,:3]=lam[:,None,None]; 
        for k in range(3): C[:,k,k]+=2*m; C[:,3+k,3+k]=m
        B=np.einsum('apq,enq->eanp',I,G).reshape(ne,6,45); e0=np.zeros((ne,6)); e0[:,:3]=eps[:,None]
        if sil: e0[:]=0; e0[:,0]=sil[2]
        if y=='basinc': e0[:]=0
        CB=C@B; K+=np.einsum('eai,eaj->eij',B,CB)*(dj*w)[:,None,None]; F+=np.einsum('eaj,ea->ej',CB,e0)*(dj*w)[:,None]; sak.append((G,CB,C,e0,dj*w))
    f=np.bincount(dof.ravel(),F.ravel(),nd)
    if not sil and y!='isil':                                                                             # basınç: altı düğümlü üçgen yüz, 3 noktalı tümleme
        pe=[Q[k][Q['T']].mean(1)-.38 for k in('p1','p2')]
        def yuzy(e_,idx,p,isr):
            X=P[E[e_][:,idx]]
            for r,s_ in((1/6,1/6),(2/3,1/6),(1/6,2/3)):
                l=1-r-s_; N=np.array([l*(2*l-1),r*(2*r-1),s_*(2*s_-1),4*l*r,4*r*s_,4*s_*l]); dr=np.array([1-4*l,4*r-1,0,4*(l-r),4*s_,-4*s_]); ds=np.array([1-4*l,0,4*s_-1,-4*r,4*r,4*(l-s_)]); n_=np.cross(np.einsum('n,enk->ek',dr,X),np.einsum('n,enk->ek',ds,X))/6
                np.add.at(f,(3*E[e_][:,idx][:,:,None]+np.arange(3)),-isr*(p[:,None]*n_)[:,None,:]*N[None,:,None])
        em=np.nonzero(met)[0]; ust,alt_=[3,4,5,9,10,11],[0,1,2,6,7,8]; yuzy(em,ust,pe[1][TR[em]],1)
        d=np.nonzero(ysz)[0] if ysz.any() else em; yuzy(d,alt_,pe[0][TR[d]],-1)
        if ysz.any(): d=em[~Q['li'][TR[em]]]; yuzy(d,alt_,pe[0][TR[d]],-1)
    tut=np.zeros(nd,bool); UC,BY=Q['UC']-1,Q['BY']-1
    if sin in('arka','iki'): tut[(3*UC[:,None]+np.arange(3)).ravel()]=True
    if sin in('serbest','iki') and len(BY): tut[3*BY]=True
    if sin=='serbest': a=BY[np.argmax(P[BY,1])]; b=BY[np.argmin(P[BY,1])]; tut[[3*a+1,3*a+2,3*b+2]]=True
    ser=np.nonzero(~tut)[0]; ns=len(ser); no=np.full(nd,-1,'i4'); no[ser]=np.arange(ns); nd_=no[dof]; ia,ib=np.meshgrid(range(45),range(45),indexing='ij')
    def top(M):                                                                                             # yalnız üst üçgen, bellek için parça parça
        T=csr_matrix((ns,ns))
        for k in range(0,ne,8000):
            i,j=nd_[k:k+8000][:,ia.ravel()].ravel(),nd_[k:k+8000][:,ib.ravel()].ravel(); ok=(i>=0)&(j>=i); T=T+coo_matrix((M(slice(k,k+8000)).reshape(-1)[ok],(i[ok],j[ok])),(ns,ns)).tocsr()
        return T
    def carp(U): d=U.diagonal(); return lambda x:(lambda x:U@x+U.T@x-d*x)(np.asarray(x).ravel())
    Ku=top(lambda q:K[q]); del K; cz=PyPardisoSolver(mtype=2); cz.factorize(Ku); cz.set_phase(33); coz=lambda b:cz._call_pardiso(Ku,np.ascontiguousarray(b,float)); u=np.zeros(nd); u[ser]=coz(f[ser]).ravel(); ue=u[dof]; KS=np.zeros((ne,15,15)); vm=[]
    for G,CB,C,e0,w in sak:
        s=np.einsum('eaj,ej->ea',CB,ue)-np.einsum('eab,eb->ea',C,e0); S=np.einsum('ea,apq->epq',s,I); KS+=np.einsum('enp,epq,emq->enm',G,S,G)*w[:,None,None]; vm.append(np.sqrt(.5*((s[:,0]-s[:,1])**2+(s[:,1]-s[:,2])**2+(s[:,2]-s[:,0])**2)+3*(s[:,3:]**2).sum(1)))
    Us=top(lambda q:np.einsum('enm,pq->enpmq',KS[q],np.eye(3))); g_,s_=carp(Ku),carp(Us); lo=lambda h:LinearOperator((ns,ns),matvec=h,dtype=float)
    mu,fi=eigsh(lo(lambda x:-s_(x)),k=n,M=lo(g_),Minv=lo(lambda b:coz(np.asarray(b).ravel()).ravel()),which='LA',tol=V.get('tol',1e-4),ncv=max(40,3*n)); o=np.argsort(-mu); mu=mu[o]; M=np.zeros((n,nd)); M[:,ser]=fi[:,o].T; art=max(np.linalg.norm(g_(fi[:,o[k]])*mu[k]+s_(fi[:,o[k]]))/np.linalg.norm(g_(fi[:,o[k]])*mu[k]) for k in range(n))
    return 1/mu,M.reshape(n,-1,3),u.reshape(-1,3),np.array(vm),art
def tablo(ad,k=0):
    """şeklin en büyük yeri ve çevresel dalga sayısı (x = en büyük yerin ±2 mm bandında, 8 sektör)"""
    D=np.load('is/%s/burk.npz'%ad); P=np.load('is/%s/model.npz'%ad)['P']; out=[]
    for l,f in zip(D['lam'],D['fi']):
        a=np.linalg.norm(f,axis=1); j=a.argmax(); r=np.hypot(P[:,1],P[:,2]); b=(abs(P[:,0]-P[j,0])<2)&(abs(r-r[j])<3); th=np.arctan2(P[b,2],P[b,1]); ur=(f[b,1]*P[b,1]+f[b,2]*P[b,2])/r[b]; c=[abs((ur*np.exp(1j*m*th)).mean()) for m in range(40)]; m=int(np.argmax(c)); out.append((float(l),'dış' if r[j]>45 and P[j,0]>4.6 else 'iç' if P[j,0]>4.6 else 'kubbe',round(float(P[j,0]),1),m,'sektöre uyar' if m%8==0 else 'uymaz'))
    return out
def kos(ad): t=time.time(); subprocess.run(os.environ.get('CCX','ccx')+' a > a.log 2>&1',shell=True,cwd='is/'+ad,env={**os.environ,'OMP_NUM_THREADS':os.environ.get('NT','2')}); return time.time()-t
if __name__=='__main__':
    ag,alan,ad,kap,sin=sys.argv[1],sys.argv[2],sys.argv[3],int(sys.argv[4]),sys.argv[5]; V=json.loads(sys.argv[6]) if len(sys.argv)>6 else {}
    Q=kur(ag,alan,ad,kap,sin,V); os.makedirs('is/'+ad,exist_ok=True); np.savez('is/%s/model.npz'%ad,**{k:v for k,v in Q.items()}); print(ad,'düğüm',len(Q['P']),'eleman',len(Q['E']),flush=True); t=time.time()
    if 'kusur' in V: open('is/%s/a.inp'%ad,'w').write(girdi(Q,ad,kap,sin,V)); kos(ad)
    else:
        lam,fi,u,vm,art=ozdeger(Q,sin,V,V.get('n',12)); np.savez('is/%s/burk.npz'%ad,lam=lam,fi=fi.astype('f4'),u=u); print(ad,'λ:',lam.round(3),'| artık %.1e | vM elastik maks %.0f | |u| maks %.3f'%(art,vm.max(),np.linalg.norm(u,axis=1).max())); [print('  ',*z) for z in tablo(ad)[:6]]
    print('%.0f s'%(time.time()-t))
