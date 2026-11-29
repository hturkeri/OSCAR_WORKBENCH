"""Static geometry and measured-input preview; no simulated solution is shown."""
from pathlib import Path
import csv,json,shutil
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle
import numpy as np
ROOT=Path(__file__).resolve().parents[3]
HERE=Path(__file__).resolve().parent
case=ROOT/'output/SydneyEtF6/axisymmetric2D'
s=json.loads((case/'case_summary.json').read_text())
shutil.copy2(HERE/'README.txt',case/'README.txt')
with (case/'geometry_dimensions.csv').open('w',newline='',encoding='utf-8') as f:
    w=csv.writer(f);w.writerow(['quantity','value','unit','basis'])
    w.writerows([['jet_diameter',10.5,'mm','experiment'],['jet_wall_thickness',.5,'mm','experiment'],['pilot_outer_diameter',25,'mm','experiment'],['outer_lip_thickness',.2,'mm','experiment'],['coflow_diameter',104,'mm','official database'],['domain_length',787.5,'mm','model choice'],['domain_outer_radius',110.25,'mm','model choice'],['wedge_angle',5,'degree','axisymmetric approximation'],['spray_injection_x',3.15001,'mm','first measured plane plus numerical offset']])
with (case/'boundary_conditions.csv').open('w',newline='',encoding='utf-8') as f:
    w=csv.writer(f);w.writerow(['patch','U_m_s','T_K','Zmean','C','ha_J_kg','basis'])
    for name,state in s['states'].items():
        w.writerow([name,state.get('U',state.get('U_bulk_applied')),state['T'],state['Z'],state['C'],state['ha'],'298K assumption; mass-scaled measured velocity' if name=='jet' else 'adiabatic ethanol-air surrogate; not measured pilot' if name=='pilot' else 'nominal velocity; 298K assumption'])
fig,ax=plt.subplots(1,3,figsize=(14,4.8),gridspec_kw={'width_ratios':[1.4,1,1]})
colors=['#3268ae','#777777','#e47d26','#777777','#47a89b','#a8cbc3']
edges=[0,5.25,5.75,12.5,12.7,52,110.25]
labels=['Jet','Inner lip','Pilot','Outer lip','Coflow','Ambient']
ax[0].add_patch(Rectangle((0,0),787.5,110.25,facecolor='#f0f4f8',edgecolor='#26364a'))
for xd in [5,10,15,20,25,30]:
    ax[0].axvline(xd*10.5,color='#aebaca',lw=.6)
    ax[0].text(xd*10.5,114,str(xd),ha='center',fontsize=7)
for i in range(6):ax[0].plot([0,0],[edges[i],edges[i+1]],color=colors[i],lw=5)
ax[0].set(xlim=(-10,800),ylim=(-5,125),xlabel='Axial x [mm]',ylabel='Radius r [mm]',title='Computational domain | 75D x 10.5D')
ax[0].text(405,63,'2D axisymmetric RANS\n5-degree wedge / 15,444 cells',ha='center',fontsize=10)
ax[0].text(160,122,'Measurement planes x/D',fontsize=8)
for i in range(5):
    ax[1].add_patch(Rectangle((-1,edges[i]),1,edges[i+1]-edges[i],facecolor=colors[i]))
    if i in (0,2,4):ax[1].text(.2,(edges[i]+min(edges[i+1],17))/2,labels[i],va='center')
ax[1].axvline(3.15,color='#a6344b',ls='--',label='Spray at x=3.15 mm')
ax[1].set(xlim=(-2,6),ylim=(0,17),xlabel='Axial x [mm]',ylabel='Radius r [mm]',title='Exit-plane approximation')
ax[1].legend(loc='upper right',fontsize=7)
d=np.genfromtxt(case/'reference/applied_jet_profile.csv',delimiter=',',names=True)
ax[2].plot(d['r_m']*1000,d['Ux_m_s'],'o-',color=colors[0],label='Applied gas inlet')
ax[2].axhline(36,color='gray',ls=':',label='Nominal 36 m/s')
ax[2].set(xlabel='Radius r [mm]',ylabel='Axial velocity [m/s]',title='Measured profile, mass normalized')
ax[2].legend(fontsize=8);ax[2].grid(alpha=.2)
fig.suptitle('Sydney EtF6 / Experiment B — geometry and inputs (no CFD results)',fontsize=13)
fig.tight_layout();fig.savefig(case/'geometry_and_inlet.png',dpi=180);plt.close(fig)
print(case/'geometry_and_inlet.png')
