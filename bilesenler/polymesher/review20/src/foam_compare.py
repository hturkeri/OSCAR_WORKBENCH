from pathlib import Path
from pm_gate import read_set
import json,csv,re,gzip,numpy as np
P=Path(__file__).resolve().parents[1]
def inspect():
    mesh=P/'work/check/constant/polyMesh'
    text=(P/'work/geometry.log').read_text(encoding='latin1')
    assert text.rstrip().endswith('End')
    result=json.loads((P/'20/after.json').read_text())
    target=list(csv.DictReader((P/'20/targets.csv').open()))
    cells=np.array([int(c['cell'])for c in target])
    report=dict(sha256=result['sha256'],failed=int(re.search(r'Failed (\d+) mesh checks',text)[1]))
    report['meanAngle']=float(re.search(r'non-orthogonality Max: [\d.]+ average: ([\d.]+)',text)[1])
    for name in ('lowQualityTetFaces','concaveCells','underdeterminedCells','lowWeightFaces','lowVolRatioFaces','concaveFaces','warpedFaces','shortEdges'):
        kind,ids=read_set(mesh/'sets'/name)
        x=np.unique(ids);assert len(x)==len(ids)
        report[name]=len(ids)
        if name=='lowQualityTetFaces':
            assert x[-1]<result['faces']
            touch=np.zeros(result['cells'],bool)
            for field in ('owner','neighbour'):
                with gzip.open(mesh/(field+'.gz'),'rb')as f:
                    raw=f.read()
                i=raw.index(b'(')+1
                nums=np.frombuffer(raw,dtype='<i4',offset=i,count=(len(raw)-i-2)//4)
                assert len(nums)==(result['faces']if field=='owner'else result['pairs']+result['extraFaces'])
                touch[nums[x[x<len(nums)]]]=True
            actual=touch[cells]
            key='tet20'
        elif name in ('concaveCells','underdeterminedCells'):
            actual=np.isin(cells,x)
            key='concave20' if name=='concaveCells' else 'lowDet20'
        else:continue
        report[key]=int(sum(actual))
        report[key+'Differences']=int(sum(actual!=np.array([int(t[key])for t in target])))
    print(report)
    (P/'20/openfoam.json').write_text(json.dumps(report,indent=2))
if __name__=='__main__':inspect()
