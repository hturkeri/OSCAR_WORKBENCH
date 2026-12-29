"""alan.py ANSYS_WORKBENCH_klasörü "<turlar.json kaydı>" çıktı.pkl={h17 ayarları json} ... : h17 metal sıcaklığı (kaplamasız, kaplamalı) + iki yüzdeki basınç"""
import sys,json,pickle; from pathlib import Path; H=Path(__file__).resolve().parents[1]; sys.path.insert(0,str(H))
import numpy as np, h17_liner_sicakligi as h
from aero_oku import Vaka
T=json.load(open(H/'turlar.json',encoding='utf8'))[sys.argv[2]]; s=Vaka(sys.argv[1],T); p=s.al('p')
for c,k in [a.split('=',1) for a in sys.argv[3:]]:
    k=json.loads(k); M,R0=h.coz(s,**k); _,R1=h.coz(s,ysz_mm=.4,bag_mm=.1,**k); print(c,[{b:round(R['Tw'][M['bolge']==b].max()) for b in('dış','iç')} for R in(R0,R1)])
    pickle.dump(dict(M={a:v for a,v in M.items() if isinstance(v,np.ndarray)},R0=R0,R1=R1,p1=p[s.own[M['yuz']]],p2=p[s.own[M['es']]]),open(c,'wb'))
