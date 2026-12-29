"""Bütün zincir: metal sıcaklığı ve basınç (h17) -> kabuk prizma ağı -> CalculiX (kaplamasız/kaplamalı x serbest/tutulu) -> tablo ve resimler.
    python kos.py <ANSYS_WORKBENCH klasörü> "<turlar.json kaydı>" <cc.step> <ad> [h_genel h_delik]
Gereken: ccx (CalculiX 2.21; yolu CCX ortam değişkeniyle verilebilir), numpy, scipy, gmsh, matplotlib, pyvista. Çalışma dosyaları bulunulan klasöre yazılır.
Aynı anda iki koşu yapılır; CalculiX'i PARDISO ile derlemek SPOOLES'e göre yaklaşık 7 kat hızlandırdı (Tur 13, kaplamasız)."""
import subprocess as sp,sys,os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
K=Path(__file__).resolve().parent; kok,tur,cad,ad=sys.argv[1:5]; h=sys.argv[5:7] or ['2.2','0.9']
def py(*a): r=sp.run([sys.executable,str(K/a[0]),*a[1:]],capture_output=True,text=True); print(r.stdout,flush=True); assert r.returncode==0,r.stderr[-3000:]
if __name__=='__main__':
    py('alan.py',kok,tur,ad+'.pkl={}'); py('ag.py',cad,ad+'.pkl',ad+'_ag.npz',*h,'1'); os.environ.setdefault('NT','2')
    IS=['%d%s'%(k,b) for b in('serbest','arka') for k in(0,1)]
    with ThreadPoolExecutor(2) as p: list(p.map(lambda z: py('coz.py',ad+'_ag.npz',ad+'.pkl','%s_%s'%(ad,z),z[0],z[1:],'{"nlgeom":0,"dongu":%d}'%(z[0]=='0')),IS))
    py('sonuc.py',*['%s_%s'%(ad,z) for z in IS]); py('sekil.py',ad,tur,ad)
