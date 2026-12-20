"""Export an existing Favre PDF table with ideal-gas thermo auxiliary fields."""
from pathlib import Path
import argparse
import json
import sys
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from pdf_table import export_foam, load_mechanism, thermo_auxiliary


def prepare(source, destination, mechanism=None):
    source,destination=Path(source),Path(destination)
    meta=json.loads((source/'metadata.json').read_text(encoding='utf-8'))
    cfg=meta['source_metadata']['config']
    if mechanism:
        cfg['mechanism']=str(mechanism)
    gas=load_mechanism(cfg,search=(source,Path(meta.get('source',source)),source.parent/'manifold'))
    with np.load(source/'table.npz') as data:
        axes={key:data[key].copy() for key in ('Zmean','Zseg','c','eta')}
        names=list(map(str,data['columns']));values=data['values'].copy()
    # A solver-ready PDF table already has R/Cv/hc; they are recomputed, never duplicated.
    names,values=thermo_auxiliary(gas,names,values,cfg['pressure'])
    destination.mkdir(parents=True,exist_ok=True)
    export_foam(destination/'fgmTable',axes,names,values,cfg['pressure'])
    np.savez_compressed(destination/'table.npz',**axes,columns=np.array(names),values=values)
    meta.update(columns=names,shape=list(values.shape),thermo_auxiliary='R and hFormation(298.15 K) linear in Favre Y; Cv=Cp-R. No chemistry reevaluation at mean T.')
    (destination/'tableMetadata.json').write_text(json.dumps(meta,indent=2),encoding='utf-8')
    return axes,names,values,meta


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('source');p.add_argument('destination')
    args=p.parse_args();prepare(args.source,args.destination)
