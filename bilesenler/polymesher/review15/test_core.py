"""3x3x4 mesh with two merged corner cells, pinched only at a wall vertex."""
from pathlib import Path
import sys,tempfile
sys.path.insert(0,str(Path(__file__).resolve().parent))
import scale,columns,pm_gate
from repair import foam_binary,np
from finish import compact
from stage_repair import check_stage

def hourglass(case):
    scale.generate(case,3,3,4)
    d=case/'constant/polyMesh'
    m=foam_binary.read_binary_polymesh(str(case))
    xyz=m['points']*1000
    xyz[32,:2]=.12
    def renumber(i):return 9 if i==18 else i-int(i>18)
    faces=[]
    for i,first in enumerate(m['owner']):
        a=renumber(first)
        b=renumber(m['neighbour'][i]) if i<len(m['neighbour']) else -1
        if a==b:continue
        z=m['conn'][4*i:4*i+4]
        if b>=0 and a>b:a,b,z=b,a,z[::-1]
        faces.append((a,b,z))
    faces.sort(key=lambda x:(x[1]<0,x[0],x[1]))
    v=np.concatenate([x[2] for x in faces])
    columns.output(d,np.arange(0,len(v)+1,4,dtype=np.int32),v,np.array([x[0] for x in faces],np.int32),
                   np.array([x[1] for x in faces if x[1]>=0],np.int32),[66])
    compact(d,{},xyz,np.ones(len(xyz),bool))
    return xyz

if __name__=='__main__':
    with tempfile.TemporaryDirectory() as td:
        root=Path(td);case=root/'hourglass'
        xyz=hourglass(case)
        before=pm_gate.check(case,root/'first')
        print(pm_gate.summary(before),before['metrics'])
        assert before['sets']['concaveCells']['count']==1
        after=check_stage(case,root/'logs')
        print(pm_gate.summary(after),after['metrics'])
        assert after['status']=='PASS' and 'original' in after
        result=foam_binary.read_binary_polymesh(str(case))
        bnd=result['conn'][result['offsets'][len(result['neighbour'])]:]
        assert np.array_equal(result['points'][bnd],xyz[bnd])
        assert result['neighbour'].max()==35
        print('Local core split PASS, 35 -> 36 cells, wall vertices preserved')

