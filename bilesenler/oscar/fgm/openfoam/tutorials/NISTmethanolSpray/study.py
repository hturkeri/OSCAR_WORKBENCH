"""Prepare the independent mesh/parcel/radiation cases; running is opt-in."""
import argparse,json
from pathlib import Path
from prepare import prepare
from run import run

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--pdf',required=True,type=Path);p.add_argument('--output',required=True,type=Path);p.add_argument('--run',action='store_true');p.add_argument('--platform',default='windows',choices=['windows','linux'])
    a=p.parse_args();a.output.mkdir(parents=True,exist_ok=True)
    matrix=[('cold-coarse','coarse',12,True,False),('reacting-coarse','coarse',12,False,False),
            ('reacting-medium','medium',12,False,False),('reacting-fine','fine',12,False,False),
            ('parcels-low','medium',6,False,False),('parcels-high','medium',24,False,False),
            ('radiation-P1','medium',12,False,True)]
    results=[]
    for name,mesh,parcels,cold,rad in matrix:
        case=a.output/name;prepare(a.pdf,case,mesh,cold,parcels,2000,a.platform,rad)
        results.append({'case':str(case),'status':'prepared, not run'});(a.output/'study.json').write_text(json.dumps(results,indent=2))
        if a.run:
            run(case);results[-1]['status']='solver exited; convergence/validation must be assessed'
            (a.output/'study.json').write_text(json.dumps(results,indent=2))
