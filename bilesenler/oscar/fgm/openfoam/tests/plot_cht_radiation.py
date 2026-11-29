"""Plot radiation benchmarks against stock solvers and independent steady BVP."""
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np
from check_cht_radiation import ROOT,independent_solution
from check_cht import latest
from check_smoke import scalar_field

fig,axes=plt.subplots(1,2,figsize=(11,4.3),layout='constrained')
for ax,mode in zip(axes,('steady','transient')):
    x=(np.arange(16)+.5)*.01/16
    for kind,style in (('fgm','-o'),('reference','--')):
        time=latest(ROOT/'tutorials/chtRadiationFine'/(mode+'_'+kind))
        ax.plot(np.r_[x,x+.01]*1000,
                np.r_[scalar_field(time/'gas/T',16),scalar_field(time/'wall/T',16)],
                style,ms=3,label='FGM' if kind=='fgm' else 'OpenFOAM reference')
    if mode=='steady':
        sol=independent_solution();xx=np.linspace(0,.01,100);tw=sol.sol(.01)[0]
        ax.plot(np.r_[xx,xx+.01]*1000,np.r_[sol.sol(xx)[0],tw-(tw-300)*xx/.01],
                ':',lw=2,label='Independent P1 + conduction BVP')
    ax.axvline(10,color='.5',lw=.7)
    ax.set(xlabel='x [mm]',ylabel='Temperature [K]',
           title='Steady radiation + CHT' if mode=='steady' else 'Transient radiation + CHT, t = 0.02 s')
    ax.grid(alpha=.25);ax.legend(fontsize=8)
fig.savefig(ROOT/'tests/cht_radiation_profiles.png',dpi=180)
