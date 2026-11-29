"""Direct droplet radiation heating/cooling versus independent ODE."""
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np
import json
from check_parcel_radiation import ROOT,check

fig,axes=plt.subplots(1,2,figsize=(11,4.4),layout='constrained')
for ax,name in zip(axes,('heating','cooling')):
    report,data=check(ROOT/'tutorials/parcelRadiationValidation'/name)
    initial=json.loads((ROOT/'tutorials/parcelRadiationValidation'/name/'initial_state.json').read_text())
    for i,key in enumerate(('gas','parcel')):
        t0=initial['Tgas' if i==0 else 'Tparcel']
        ax.plot(np.r_[0,data['time']],np.r_[0,data[key]-t0],'-o',ms=4,label='FGM '+('gas' if i==0 else 'droplets'))
        ax.plot(np.r_[0,data['time']],np.r_[0,data['exact'][i]-t0],'k:',lw=1.4,label='Independent ODE' if i==0 else None)
    ax.set(xlabel='Time [s]',ylabel='Temperature change from initial state [K]',
           title='Hot gas heats cold droplets' if name=='heating' else 'Hot droplets heat cold gas')
    ax.grid(alpha=.25);ax.legend(fontsize=8)
fig.savefig(ROOT/'tests/parcel_radiation_profiles.png',dpi=180)
