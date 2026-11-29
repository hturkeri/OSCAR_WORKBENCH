"""Generate methanol manifolds/PDFs with the existing generator, not synthetic thermo."""
import argparse,json,multiprocessing,sys
from pathlib import Path
import numpy as np
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[2];sys.path.insert(0,str(ROOT))

def pdf_from_manifold(source,destination,smoke=False):
    from pdf_table import generate
    source=Path(source);destination=Path(destination)
    if smoke:return generate(source,destination,7,[0,.25,1],max_cpu=2)
    # Retain the full manifold; start the CFD study with every second c/eta node.
    sampled=source.parent/'manifold-case'
    if sampled.exists():raise FileExistsError(sampled)
    sampled.mkdir()
    with np.load(source/'manifold.npz') as d:
        content={k:d[k] for k in d.files};content['values']=content['values'][:,::2,::2,:]
        content['c']=content['c'][::2];content['eta']=content['eta'][::2]
        np.savez_compressed(sampled/'manifold.npz',**content)
    meta=json.loads((source/'metadata.json').read_text());meta['config']['c_count']=len(content['c']);meta['config']['defect_number']=len(content['eta'])
    meta['benchmark_sampling']={'source':str(source.resolve()),'c_stride':2,'eta_stride':2,'requires_table_convergence_study':True}
    (sampled/'metadata.json').write_text(json.dumps(meta,indent=2))
    return generate(sampled,destination,31,[0,.0625,.25,.5625,1],max_cpu=10)

if __name__=='__main__':
    multiprocessing.freeze_support()
    p=argparse.ArgumentParser();p.add_argument('--smoke',action='store_true');p.add_argument('--output',type=Path,default=ROOT/'output/NISTmethanolSpray');p.add_argument('--existing-manifold',type=Path)
    a=p.parse_args();a.output.mkdir(parents=True,exist_ok=True)
    from fgm import Config,generate
    tag='-smoke' if a.smoke else '';source=a.existing_manifold or a.output/('manifold'+tag)
    if not a.existing_manifold:
        cfg=json.loads((HERE/('config.smoke.json' if a.smoke else 'config.research.json')).read_text());cfg['mechanism']=str(HERE/'mechanism/methanol.yaml')
        generate(Config.from_dict(cfg),source)
    pdf_from_manifold(source,a.output/('pdf'+tag),a.smoke)
