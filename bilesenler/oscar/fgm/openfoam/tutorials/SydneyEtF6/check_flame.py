"""Time a stoichiometric flame using the unmodified project FGM flame routine."""
from pathlib import Path
import sys,json,time
import cantera as ct
import numpy as np
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[2];sys.path.insert(0,str(ROOT))
from fgm import Config,solve_reference_flame,stream_enthalpies,set_inlet
if __name__=='__main__':
    cfg=Config.from_dict(json.loads((HERE/'config.marinov.json').read_text()));cfg.mechanism=str(ROOT/cfg.mechanism)
    gas=ct.Solution(cfg.mechanism);gas.transport_model='unity-Lewis-number'
    gas.set_equivalence_ratio(1,cfg.fuel,cfg.oxidizer);z=gas.mixture_fraction(cfg.fuel,cfg.oxidizer)
    hf,ho=stream_enthalpies(gas,cfg);h=set_inlet(gas,cfg,z,0,hf,ho)
    out=ROOT/'output/SydneyEtF6/stoichiometric-check';out.mkdir(parents=True,exist_ok=True)
    t=time.monotonic();vals,summary=solve_reference_flame(cfg,gas,{gas.species_index(n):1 for n in ['CO2','H2O','CO']},z,h,np.linspace(0,1,41),np.linspace(-1,1,7),out,0,print)
    summary['elapsed_s']=time.monotonic()-t
    (out/'result.json').write_text(json.dumps(summary,indent=2));print(json.dumps(summary,indent=2))
