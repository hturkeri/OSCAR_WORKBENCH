"""Export an existing Favre PDF table with ideal-gas thermo auxiliary fields."""
from pathlib import Path
import argparse
import json
import sys
import numpy as np
import cantera as ct
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from pdf_table import export_foam, validate_zseg


def load_mechanism(cfg, source, meta):
    """Cantera mechanism of the table: the stored path first, then a file of the same name next to the
    manifold / PDF table (fgm.py keeps a copy there), the engine folder and Cantera's data path.
    The stored path is lost when Workbench rebuilds the case folder or the case is moved.
    A fallback found here is written back into cfg['mechanism']."""
    stored = str(cfg['mechanism'])
    name = Path(stored.replace('\\', '/')).name
    here = Path(__file__).resolve().parents[2]
    folders = [source, Path(str(meta.get('source', source))), source.parent / 'manifold',
               here / 'mechanisms', here]
    candidates = [stored] + [str(f / name) for f in folders]
    if name != stored:
        candidates.append(name)
    errors = []
    for candidate in dict.fromkeys(candidates):
        try:
            gas = ct.Solution(candidate)
        except Exception as error:  # CanteraError / OSError / ValueError
            lines = [l for l in str(error).splitlines() if l.strip() and not l.startswith('*')]
            errors.append(f'{candidate}: {lines[-1] if lines else type(error).__name__}')
            continue
        if candidate != stored:
            print(f'FGM mechanism {stored} not found; using {candidate}', flush=True)
            # tableMetadata.json carries the working path to the next steps (spray carrier thermo).
            cfg['mechanism'] = str(Path(candidate).resolve()) if Path(candidate).is_file() else candidate
        return gas
    raise ValueError(f'FGM mechanism cannot be loaded for the solver thermo fields (R, Cv, hc): {stored}. '
                     'Select the mechanism again under Species > FGM (or copy it next to the manifold). Tried: '
                     + '; '.join(errors[:4]))


def prepare(source, destination, mechanism=None):
    source,destination=Path(source),Path(destination)
    meta=json.loads((source/'metadata.json').read_text(encoding='utf-8'))
    cfg=meta['source_metadata']['config']
    if mechanism:
        cfg['mechanism']=str(mechanism)
    with np.load(source/'table.npz') as data:
        axes={key:data[key].copy() for key in ('Zmean','Zseg','c','eta')}
        axes['Zseg']=validate_zseg(axes['Zseg'], for_solver=True)
        names=list(map(str,data['columns']));values=data['values'].copy()
    if values.ndim != 5 or values.shape[1] != axes['Zseg'].size:
        raise ValueError('Zseg size does not match PDF table shape')
    gas=load_mechanism(cfg,source,meta)
    y=values[...,[names.index('Y_'+name) for name in gas.species_names]]
    R=np.einsum('...i,i->...',y,ct.gas_constant/gas.molecular_weights)
    gas.TP=298.15,cfg['pressure']
    hf=gas.standard_enthalpies_RT*ct.gas_constant*gas.T/gas.molecular_weights
    hc=np.einsum('...i,i->...',y,hf)
    cv=values[...,names.index('cp_J_kg_K')]-R
    if np.any(cv<=0):raise ValueError('Nonpositive Cv')
    names+=['R_J_kg_K','cv_J_kg_K','hc_J_kg']
    values=np.concatenate([values,np.stack([R,cv,hc],axis=-1)],axis=-1)
    destination.mkdir(parents=True,exist_ok=True)
    export_foam(destination/'fgmTable',axes,names,values)
    with (destination/'fgmTable').open('a',encoding='ascii') as stream:
        stream.write(f'\nreferencePressure {cfg["pressure"]:.17g};\n')
    np.savez_compressed(destination/'table.npz',**axes,columns=np.array(names),values=values)
    meta.update(columns=names,shape=list(values.shape),thermo_auxiliary='R and hFormation(298.15 K) linear in Favre Y; Cv=Cp-R. No chemistry reevaluation at mean T.')
    (destination/'tableMetadata.json').write_text(json.dumps(meta,indent=2),encoding='utf-8')
    return axes,names,values,meta


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('source');p.add_argument('destination')
    args=p.parse_args();prepare(args.source,args.destination)
