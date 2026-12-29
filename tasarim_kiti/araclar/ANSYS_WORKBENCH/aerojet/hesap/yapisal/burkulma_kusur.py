"""Kusurlu, akmalı, büyük yer değiştirmeli koşunun okunması: burkulma_kusur.py is_adi özdeğer_işi şekil_no genlik_mm
Başlangıç kusuru sektöre uymayan bir burkulma şeklidir; kusursuz sekiz eş sektörün yer değiştirmesi bu şekle diktir. Bu yüzden şekle izdüşüm yalnız kusurun büyümesini verir."""
import sys,json,numpy as np; from pathlib import Path; sys.path.insert(0,str(Path(__file__).resolve().parent)); import burkulma as B
def buyume(ad,oz,no,gen):
    f=np.load('is/%s/burk.npz'%oz)['fi'][no].astype(float); f/=np.linalg.norm(f,axis=1).max(); m=np.load('is/%s/model.npz'%ad); P=m['P']; dis=np.hypot(P[:,1],P[:,2])>45; sat=[]
    for t,u in B.frd('is/%s/a.frd'%ad): a=(f*u).sum()/(f*f).sum(); sat.append((t,1+a/gen,float(np.linalg.norm(u,axis=1).max())))
    return sat
if __name__=='__main__':
    s=buyume(sys.argv[1],sys.argv[2],int(sys.argv[3]),float(sys.argv[4])); print('yük payı | kusur kaç katına çıktı | en büyük |u| mm'); [print('%.3f %.3f %.3f'%z) for z in s]; json.dump(s,open('is/%s/buyume.json'%sys.argv[1],'w'))
