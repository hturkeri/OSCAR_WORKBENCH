"""kesit_ciz.py: Tur 12 z=0 kesiti, ustunde Tur 11 r9 (kesikli). ANSYS_WORKBENCH klasorunde: py -3.11 aerojet\\hesap\\kesit_ciz.py
Ozgun hali: calisma_mcp\\swirler_dudak_yuvarlatma\\tur12\\kesit.py; yalniz dosya yollari degisti. Etiketler elle yazilidir, cizgiler STEP'ten gelir."""
import numpy as np; from pathlib import Path as Yol
import matplotlib; matplotlib.use('Agg'); import matplotlib.pyplot as plt
from matplotlib.path import Path; from matplotlib.patches import PathPatch; from matplotlib.lines import Line2D
from OCP.STEPControl import STEPControl_Reader
from OCP.TopExp import TopExp_Explorer
from OCP.TopAbs import *
from OCP.TopoDS import TopoDS
from OCP.BRepAdaptor import BRepAdaptor_Curve
from OCP.BRepAlgoAPI import BRepAlgoAPI_Common
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeFace
from OCP.BRepTools import BRepTools_WireExplorer
from OCP.GeomAbs import *
from OCP.gp import *
KOK=Yol(__file__).resolve().parents[2]; CAD=KOK/'calisma_mcp/swirler_dudak_yuvarlatma'; CIKTI=KOK/'aerojet/sonuclar/tur12_kesit.png'
def kesit(f):
    r=STEPControl_Reader(); assert int(r.ReadFile(str(f)))==1; r.TransferRoots()
    q=BRepAlgoAPI_Common(r.OneShape(),BRepBuilderAPI_MakeFace(gp_Pln(gp_Pnt(0,0,0),gp_Dir(0,0,1)),-60.,130.,-10.,100.).Face()).Shape(); v=[];c=[]; e=TopExp_Explorer(q,TopAbs_WIRE)
    while e.More():
        x=BRepTools_WireExplorer(TopoDS.Wire_s(e.Current())); P=[]
        while x.More():
            a=BRepAdaptor_Curve(x.Current()); t=np.linspace(a.FirstParameter(),a.LastParameter(),2 if a.GetType()==GeomAbs_Line else 60)
            if x.Current().Orientation()==TopAbs_REVERSED: t=t[::-1]
            P+=[(a.Value(float(k)).X(),a.Value(float(k)).Y()) for k in t]; x.Next()
        v+=P+[P[0]]; c+=[Path.MOVETO]+[Path.LINETO]*(len(P)-1)+[Path.CLOSEPOLY]; e.Next()
    return Path(v,c)
A,B=kesit(CAD/'tur12/cc.step'),kesit(CAD/'tur11/r9/cc.step')
fig,ax=plt.subplots(1,2,figsize=(20,12.5),gridspec_kw={'width_ratios':[1,1.35]})
for a,l in((ax[0],((-19,12),(26,70))),(ax[1],((-9.5,6),(51,66)))):
    a.set_facecolor('#aeb3bb'); a.add_patch(PathPatch(A,fc='#dcebf7',ec='#123a5e',lw=1.8)); a.add_patch(PathPatch(B,fc='none',ec='#c2410c',lw=1.3,ls=(0,(5,3))))
    a.set(xlim=l[0],ylim=l[1],aspect='equal'); a.set_xlabel('x, motor ekseni (mm)',fontsize=13); a.set_ylabel('y (mm)',fontsize=13); a.tick_params(labelsize=12); a.grid(alpha=.25)
q=dict(boxstyle='round,pad=.3',fc='white',ec='#444',lw=.7); ok=dict(arrowstyle='->',color='#222',lw=1.2)
def n(a,t,p,m): a.annotate(t,xy=p,xytext=m,fontsize=13,bbox=q,arrowprops=ok,ha='center',va='center')
a=ax[0]; a.set_title('Kubbe ve swirler, z = 0 kesiti',fontsize=15); a.text(-6.3,48,'Göbek / enjektör yeri\nr = 4,6 mm (değişmedi)',ha='center',va='center',fontsize=13)
n(a,'Şaft duvarı 1,00 mm\niç yarıçap 9,5 mm',(-11,58),(-10,62.5)); n(a,'Düz kubbe\naynı yerde',(3.2,64.5),(-3,66.5)); a.axhline(48,color='#222',lw=.6,ls=':')
a.legend(handles=[plt.Rectangle((0,0),1,1,fc='#aeb3bb',ec='#123a5e'),plt.Rectangle((0,0),1,1,fc='#dcebf7',ec='#123a5e'),Line2D([],[],color='#c2410c',ls=(0,(5,3)),lw=1.3)],labels=['Tur 12 metal','Tur 12 akış hacmi','Tur 11 (r9)'],loc='lower left',fontsize=12)
a=ax[1]; a.set_title('Kanal çıkışı (yakın)',fontsize=15); n(a,'Göbek ucu x = 1,0',(1,52.4),(3.8,51.8)); n(a,'Daralan koni, 15,3°',(-3.6,56.84),(-3.6,54.3)); n(a,'En dar yer\nyarıçap 8,28 mm, x = −1,1',(-1.11,56.28),(2.7,54.6))
n(a,'Kavis R 3,4 mm',(1.3,57.4),(4,57.6)); n(a,'Metal her yerde 1,00 mm',(1.95,61),(-3.2,63.2)); n(a,'Kanat firar kenarı\nx = −5,3',(-5.3,53.2),(-7.7,51.9))
fig.suptitle('Tur 12 kubbe ve swirler. Düz çizgi Tur 12, turuncu kesikli Tur 11',fontsize=17); fig.tight_layout(); fig.savefig(CIKTI,dpi=110)
