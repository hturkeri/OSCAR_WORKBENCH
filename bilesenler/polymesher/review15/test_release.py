"""Regression of release-specific paths independent of the archived STEP outputs."""
from pathlib import Path
import sys,shutil,json,tempfile
D=Path(__file__).resolve().parent
sys.path.insert(0,str(D))
import switch,stage_repair,pm_gate,scale
from repair import foam_binary,np,chains
from unittest.mock import patch
with tempfile.TemporaryDirectory() as td:
    wd=Path(td)
    c=wd/'mesh'
    scale.generate(c,4,5,12)
    m=foam_binary.read_binary_polymesh(str(c))
    v=m['conn'].reshape(-1,4)
    start=len(m['neighbour'])
    ranges=np.flatnonzero((m['points'][v[start:],2]==0).all(axis=1))+start
    assert len(ranges)==20
    # Extract only the bottom wall for the traversal fixture.
    m['patches']=[dict(startFace=int(i),nFaces=1,type='wall',name='floor') for i in ranges]
    stack=chains(m,12)
    assert np.array_equal(stack,np.arange(390).reshape(13,30).T)
    print('12-layer columns match analytic vertex indices')
    before=pm_gate.digest(c/'constant/polyMesh')
    with patch.object(stage_repair,'repair',side_effect=AssertionError('Unexpected edit')):
        r=stage_repair.check_stage(c,wd/'checks')
        assert r['status']=='PASS' and before==r['sha256']
    print('Passing mesh retained')
    # A rejected optional polish must never change an already accepted case.
    r['metrics']['maxSkewness']=3.15
    with patch.object(pm_gate,'check',return_value=r),patch.object(stage_repair,'repair',return_value={'path':'rejected','status':'FAIL'}):
        result=stage_repair.check_stage(c,wd/'checks')
        assert result['status']=='PASS' and before==pm_gate.digest(c/'constant/polyMesh')
    print('Rejected optional polish retained the checked input')
    root=wd/'install'
    (root/'review15').mkdir(parents=True)
    (root/'review15/PolyMesher_Kalite.cmd').touch()
    bat=root/'run.bat';bat.write_bytes(b'@echo old\r\n')
    switch.activate(root,'on');switch.activate(root,'off')
    assert bat.read_bytes()==b'@echo old\r\n'
    bat.write_bytes(b'@echo edited')
    try:switch.activate(root,'on')
    except RuntimeError:pass
    else:raise AssertionError('Edited launcher overwritten')
    assert bat.read_bytes()==b'@echo edited'
    print('Rollback and conflict protection passed')
