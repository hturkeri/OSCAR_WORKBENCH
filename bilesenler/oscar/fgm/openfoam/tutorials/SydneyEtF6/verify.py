"""Verify geometry, data conversion, field sizes and conserved wedge mass inputs."""
from pathlib import Path
import sys,json,re
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parent))
from prepare import patch_geometry,FRACTION,D,ROOT
case=ROOT/'output/SydneyEtF6/axisymmetric2D'
summary=json.loads((case/'case_summary.json').read_text())
patches=patch_geometry(case)
checks={}
checks['mesh_ok']='Mesh OK.' in (case/'log.checkMesh').read_text()
checks['two_geometric_directions']='2 geometric' in (case/'log.checkMesh').read_text()
for f in (case/'0').iterdir():
    text=f.read_text()
    assert not re.search(r'\b(nan|inf)\b',text,re.I),f
    for name,body in re.findall(r'(\w+)\s*\{([^{}]*)\}',text):
        m=re.search(r'nonuniform List<\w+>\s+(\d+)',body)
        if m:assert int(m[1])==len(patches[name][0]),(f,name)
checks['field_patch_counts_and_finiteness']=True
d=np.genfromtxt(case/'reference/injection_rings.csv',delimiter=',',names=True,dtype=None,encoding='utf-8')
assert abs(sum(d['wedge_mass_kg_s'])/FRACTION-41.1/60000)<1e-13
assert abs(summary['states']['jet']['gas_mass_full_kg_s']-228.9/60000)<1e-13
assert np.all(d['diameter_m']>0)
assert np.all(d['Ux_m_s']>0)
assert np.all((d['r_m']>0)&(d['r_m']<.0125))
checks['full_and_wedge_mass_conservation']=True
checks['positive_injection_diameters_and_axial_velocities']=True
g=np.genfromtxt(case/'reference/gas_profiles_B.csv',delimiter=',',names=True)
assert set(np.round(g['x_D'],2))=={.3,5,10,15,20,25,30}
assert np.allclose(g['r_m_signed'],g['r_D_signed']*D)
checks['seven_measurement_planes_and_units']=True
checks['fgm_table_present']=(case/'constant/fgmTable').exists()
execution=json.loads((case/'execution.json').read_text()) if (case/'execution.json').exists() else {}
checks['solver_run']=execution.get('simpleSprayFGMFOAM',{}).get('returncode')==0
checks['experimentally_validated']=False
(case/'verification.json').write_text(json.dumps(checks,indent=2))
assert all(checks[k] for k in list(checks)[:6])
print(json.dumps(checks,indent=2))
