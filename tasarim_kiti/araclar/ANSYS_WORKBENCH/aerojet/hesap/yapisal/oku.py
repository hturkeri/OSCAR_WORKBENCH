import re,sys,numpy as np
SY=np.array([(293,316),(923,197),(1088,180),(1255,88),(1366,43)],float)
def oku(y):
    """a.dat: {(ad,küme,zaman):dizi}; her adımın son çıktısı kalır"""
    import mmap; b=open(y,'rb').read(); h=[(m.start(),m.end(),m[1].decode().strip(),m[2].decode().strip(),float(m[3])) for m in re.finditer(rb'\n (\S[^\n]*?) ?for set (\S+) and time\s+(\S+)\n',b)]
    D={}
    for j,(a,e,ad,k,t) in enumerate(h):
        if abs(t-round(t))>1e-6: continue
        s=b[e:h[j+1][0] if j+1<len(h) else None].strip().split(b"\n\n")[0]; n=len(s.strip().split(b'\n')[0].split()); 
        v=np.array(s.replace(b" L",b"").split(),float); n-=s.strip().split(b"\n")[0].endswith(b"L")
        if len(v)%n: continue
        D[(ad.split()[0]+('E' if 'elast' in ad or 'mech' in ad else ''),k,int(round(t)))]=v.reshape(-1,n)
    return D
def mises(s): return np.sqrt(.5*((s[:,0]-s[:,1])**2+(s[:,1]-s[:,2])**2+(s[:,2]-s[:,0])**2)+3*(s[:,3:6]**2).sum(1))
