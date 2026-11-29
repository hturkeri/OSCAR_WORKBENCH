"""Refine PDF coordinates without changing manifold chemistry or C bounds."""
from pathlib import Path
import json,sys
import numpy as np
ROOT=Path(__file__).resolve().parents[3];sys.path.insert(0,str(ROOT))
from pdf_table import generate,beta_weights
from openfoam.tools.table_query import Table
base=ROOT/'output/SydneyEtF6';source=base/'manifold-marinov-co-co2'
out=base/'pdf-marinov-co-co2-refined'
meta=json.loads((source/'metadata.json').read_text())
g=[0,.01,.025,.05,.075,.1,.125,.15,.175,.2,.225,.25,.3,.4,.5,.75,1]
means=np.r_[np.geomspace(1e-6,.02,13),3.9/228.9,meta['Z_st']]
generate(source,out,17,g,extra_means=means,max_cpu=2)
table=Table(out/'table.npz')
with np.load(source/'manifold.npz') as a:
    z=a['Z'];cb=a['values'][:,0,int(np.flatnonzero(a['eta']==0)[0]),list(a['columns']).index('C_b')]
query_z=.000216084427902;query_g=.197101873051;C=.000318109307056
direct=float(beta_weights(z,query_z,query_g)@cb)
coarse=Table(base/'pdf-marinov-co-co2/table.npz')
old=float(coarse.at(query_z,query_g,0,0)[coarse.names.index('C_b')])
new=float(table.at(query_z,query_g,0,0)[table.names.index('C_b')])
report={'query':{'Z':query_z,'g':query_g,'C':C},'direct_beta_Cb':direct,'coarse_Cb':old,'refined_Cb':new,
        'coarse_relative_Cb_error':(old-direct)/direct,'refined_relative_Cb_error':(new-direct)/direct,
        'refined_c':C/new,'shape':list(table.values.shape)}
assert C<=new,'Refinement still excludes the reported state'
(out/'interpolation_audit.json').write_text(json.dumps(report,indent=2))
print(json.dumps(report,indent=2))
