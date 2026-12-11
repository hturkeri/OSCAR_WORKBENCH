"""Create Sandia D PDF/case from a pure-methane manifold; insert exact inlet Z nodes."""
from pathlib import Path
import argparse
import json
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from pdf_table import generate
from fgm import Config,generate as generate_manifold
from make_sandia_case import inlet_states,make_case
from prepare_table import prepare

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--manifold',required=True)
    p.add_argument('--pdf',required=True)
    p.add_argument('--case',default=str(Path(__file__).resolve().parents[1]/'tutorials/SandiaD'))
    p.add_argument('--generate-config',help='Explicitly generate/rebuild manifold from this configuration')
    p.add_argument('--mean-count',type=int,default=51)
    p.add_argument('--nx',type=int,default=120)
    p.add_argument('--overwrite',action='store_true')
    a=p.parse_args()
    if a.generate_config:
        cfg=Config.from_dict(json.loads(Path(a.generate_config).read_text(encoding='utf-8-sig')))
        generate_manifold(cfg,a.manifold,overwrite=a.overwrite)
    cfg=json.loads((Path(a.manifold)/'metadata.json').read_text())['config']
    states=inlet_states(cfg)
    generate(a.manifold,a.pdf,mean_count=a.mean_count,extra_means=[states['jet']['Z'],states['pilot']['Z']],overwrite=a.overwrite)
    prepare(a.pdf,Path(a.case)/'constant')
    make_case(a.case,a.nx)
