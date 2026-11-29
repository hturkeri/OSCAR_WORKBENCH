"""Exercise compiled Windows table/source queries without changing physical C."""
from pathlib import Path
import json, os, subprocess, sys
import numpy as np

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT))
from windows_runtime import NativeRuntime
from openfoam.tools.table_query import Table

out=ROOT/'output/lookup-endpoint-validation'
out.mkdir(exist_ok=True)
case=ROOT/'output/SydneyEtF6/axisymmetric2D-co-co2'
t=Table(case/'constant/table.npz')
rows=[]; expected=[]
for z,g in ((.000216084427902,.197101873051),(.03,.2),(0.,0.)):
    base=t.at(z,g,0,0)
    u,b=[base[t.names.index(n)] for n in ('C_u','C_b')]
    for C in (u-1e-5,u,(u+b)/2,b,b+1e-5):
        c=t.progress_coordinate(z,g,C)
        h=t.at(z,g,c,0)[t.names.index('h_ad_J_kg')]
        rows.append([z,g*z*(1-z),C,h])
        q,val=t.query(*rows[-1]);expected.append([*q,*val])
rows=np.array(rows);expected=np.array(expected)
np.savetxt(out/'queries.txt',rows,fmt='%.17g')
np.savetxt(out/'sources.txt',np.column_stack((rows,np.zeros(len(rows)),np.ones(len(rows)))),fmt='%.17g')
rt=NativeRuntime()
env=rt.environment()
env['PATH']=str(ROOT/'openfoam/platforms/linux64MingwDPInt32Opt/lib')+os.pathsep+env['PATH']
for name,inp,dest in (('fgmQueryTable','queries.txt','windows-query.txt'),('fgmProgressSourceTest','sources.txt','windows-source.txt')):
    exe=ROOT/'openfoam/platforms/linux64MingwDPInt32Opt/bin'/f'{name}.exe'
    result=subprocess.run([str(exe),str(case/'constant/fgmTable'),str(out/inp),str(out/dest)],env=env,capture_output=True,text=True)
    (out/f'{name}.log').write_text(result.stdout+result.stderr)
    assert result.returncode==0,(name,result.returncode,result.stdout,result.stderr)
actual=np.loadtxt(out/'windows-query.txt');source=np.loadtxt(out/'windows-source.txt')
np.testing.assert_allclose(actual,expected,rtol=2e-10,atol=1e-8)
np.testing.assert_array_equal(source[:,2],rows[:,2])
ends=(actual[:,2]==0)|(actual[:,2]==1)
np.testing.assert_array_equal(source[ends,1],0)
np.testing.assert_array_equal(source[~ends,1],source[~ends,0])
report={'passed':True,'query_count':len(rows),'compiled_properties_match_reference':True,
        'physical_C_preserved':True,'endpoint_source_zero':True,'interior_source_unchanged':True,
        'examples':[{'C':float(r[2]),'Cu':float(s[3]),'Cb':float(s[4]),'lookup_c':float(a[2]),'C_after_query':float(s[2])} for r,s,a in zip(rows,source,actual)]}
(out/'validation.json').write_text(json.dumps(report,indent=2))
print(json.dumps({k:v for k,v in report.items() if k!='examples'},indent=2))
