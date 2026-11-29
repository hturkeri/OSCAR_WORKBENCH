"""Ethanol manifold and PDF through this project's fgm.py/pdf_table.py."""
from pathlib import Path
import json, sys, multiprocessing, argparse
import numpy as np
HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[2]
sys.path.insert(0,str(ROOT))

if __name__=='__main__':
    multiprocessing.freeze_support()
    from fgm import Config,generate
    from pdf_table import generate as pdf
    import cantera as ct
    p=argparse.ArgumentParser();p.add_argument('--config',type=Path,default=HERE/'config.marinov.json');p.add_argument('--tag',default='marinov');p.add_argument('--pdf-only',action='store_true');a=p.parse_args()
    out=ROOT/'output/SydneyEtF6'
    cfg=json.loads(a.config.read_text())
    cfg['mechanism']=str(ROOT/cfg['mechanism'])
    gas=ct.Solution(cfg['mechanism'])
    gas.set_equivalence_ratio(1,cfg['fuel'],cfg['oxidizer'])
    zst=gas.mixture_fraction(cfg['fuel'],cfg['oxidizer'])
    if not a.pdf_only:generate(Config.from_dict(cfg),out/('manifold-'+a.tag))
    metadata=json.loads((out/('manifold-'+a.tag)/'metadata.json').read_text())
    hot=[f for f in metadata['flames'] if 0<f['Z']<1 and f['Tmax_K']-f['inlet_T_K']>200 and not f.get('progress_degenerate',False)]
    if not hot:raise RuntimeError('No hot, nondegenerate interior flame. Do not export a nonburning table.')
    if any(f['status']=='interpolated' for f in metadata['flame_attempts']):
        print('NOTICE: Some mixture fraction slices are interpolated; inspect flame_attempts.csv.',flush=True)
    # Resolve the lean/coflow PDF envelope: the old four-g grid understated Cb.
    segregations=[0,.01,.025,.05,.075,.1,.125,.15,.175,.2,.225,.25,.3,.4,.5,.75,1]
    means=np.r_[np.geomspace(1e-6,.02,13),3.9/228.9,zst]
    pdf(out/('manifold-'+a.tag),out/('pdf-'+a.tag),17,segregations,extra_means=means,max_cpu=2)
