"""Build compact evidence from real reports. Fail if an expected success did not occur."""
import csv,json,re
from pathlib import Path
D=Path(__file__).resolve().parent
def load(rel):
    return json.loads((D/rel).read_text(encoding='utf8'))
def build():
    data=[]
    def add(name,stats,report,gen=None):
        if report['status']=='PASS':
            assert all(report['checks'][mode]['status']=='PASS' for mode in ('basic','full'))
        data.append(dict(test=name,cells=stats.get('cells'),status=report['status'],
          basic=report['checks']['basic']['status'],full=report['checks']['full']['status'],
          **{k:report['metrics'].get(k) for k in ('maxNonOrtho','maxSkewness','minWeight','minDeterminant','minVolume')},
          **{k:report['sets'].get(k,{}).get('count',0) if report['status']!='ERROR' else None for k in ('concaveCells','lowQualityTetFaces','underdeterminedCells','concaveFaces','warpedFaces','shortEdges')},
          layerColumns=stats.get('layers',{}).get('columns'),inversions=stats.get('layers',{}).get('inversions'),
          generated_s=gen,repair_s=stats.get('seconds'),check_s=report['seconds'],sha256=report['sha256']))
    for name in ['box','fine','pipe','pipe5layers','wide','wide3']:
        d=load('finalcheck/'+name+'.json')
        assert d['final']['status']=='PASS'
        add(name,d['repair'],d['final'],d['generated'])
    d=load('curved12/boru12.json')
    assert d['final']['status']=='PASS'
    add('boru12',d['repair'],d['final'],d['generated'])
    for name in ['wide','wide3']:
        for version in ['review7','review15']:
            d=load('paired/'+name+'_'+version+'.json')
            assert d['report']['status']=='PASS'
            add(name+'_'+version,d,d['report'])
    d=load('polyfixed/repair.json')
    add('box_large_raw',{'cells':d['cells']},load('poly1/raw/summary.json'),load('poly1/mesh.log.json')['seconds'])
    add('box_large_fixed',d,d['report'])
    for n in (1,5,10):
        base='control%dM/'%n
        add('hex_%dM'%n,{'cells':n*1000000},load(base+'audit/summary.json'),load(base+'create.log.json')['seconds'])
    for name in ['pipe5','pipe10']:
        if not (D/name/'raw/summary.json').exists():continue
        r=load(name+'/raw/summary.json')
        count=int(re.search(r'(?m)^\s*cells:\s*(\d+)',(D/name/'raw/basic.txt').read_text(encoding='latin1'))[1])
        add(name+'_raw',{'cells':count},r,load(name+'/mesh.log.json')['seconds'])
    if (D/'pipe5final/repair.json').exists():
        d=load('pipe5final/repair.json')
        add('pipe5_candidate',d,d['report'])
    with (D/'Dogrulama.csv').open('w',encoding='utf-8-sig',newline='') as file:
        w=csv.DictWriter(file,fieldnames=list(data[0]))
        w.writeheader()
        w.writerows(data)
    return data
if __name__=='__main__':
    for d in build():print(d['test'],d['cells'],d['status'])

