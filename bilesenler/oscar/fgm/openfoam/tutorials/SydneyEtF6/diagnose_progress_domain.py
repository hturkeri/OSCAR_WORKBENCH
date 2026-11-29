"""Reproduce the reported strict-C failure without clipping or changing chemistry."""
from pathlib import Path
import sys,json
import numpy as np
ROOT=Path(__file__).resolve().parents[3]
sys.path.insert(0,str(ROOT))
from openfoam.tools.table_query import Table
from pdf_table import beta_weights
base=ROOT/'output/SydneyEtF6'
z,g,C=.000216084427902,.197101873051,.000514386217894
t=Table(base/'pdf-marinov/table.npz')
row=t.at(z,g,0,0);u,b=[float(row[t.names.index(k)]) for k in ('C_u','C_b')]
with np.load(base/'manifold-marinov/manifold.npz') as a:
    ei=int(np.flatnonzero(a['eta']==0)[0]);names=list(a['columns'])
    direct=float(beta_weights(a['Z'],z,g)@a['values'][:,0,ei,names.index('C_b')])
try:
    t.progress_coordinate(z,g,C)
except ValueError as e:
    failure=str(e)
else:
    raise AssertionError('Expected strict-C domain rejection')
r={'reported_state':{'Z':z,'g':g,'C':C},'C_u':u,'C_b':b,
   'normalized_c':(C-u)/(b-u),'relative_upper_excess_percent':100*(C-b)/(b-u),
   'direct_beta_C_b_same_manifold':direct,'direct_beta_c':C/direct,
   'strict_query_error':failure,
   'finding':'Direct beta integration also rejects the state; PDF interpolation resolution alone does not resolve this failure.',
   'unresolved':'Transport/source overshoot versus joint-PDF/manifold realizability requires the failing run fields and equation-stage audit; this single point does not distinguish them.',
   'previous_smoke':'The 20-iteration log used bounded queries and is not a passing test of the current strict-C solver.',
   'changes':'No C, source, C_b or rejection tolerance modified.'}
(base/'axisymmetric2D/progress_domain_diagnostic.json').write_text(json.dumps(r,indent=2))
print(json.dumps(r,indent=2))
