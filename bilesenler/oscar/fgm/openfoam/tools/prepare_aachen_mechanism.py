"""Convert the stock Aachen five-species global mechanism for Cantera FGM.

Chemistry/NASA thermo are from the OpenCFD v2412 tutorial. Cantera requires
collision transport data, unlike the stock uniform Sutherland dictionary.
The n-heptane transport parameters are the LLNL v3.1 NC7H16 entry; the other
four species use Cantera's bundled GRI transport data. These are not a claim
of identical transport to the original CFD tutorial.
"""
from pathlib import Path
import argparse
import json
import cantera as ct
from cantera import ck2yaml


def prepare(case):
    case=Path(case); folder=case/'chemkin'
    original=(folder/'chem.inp').read_text()
    (folder/'chem-cantera.inp').write_text(original.replace('SPECIE\n','SPECIES\n'),encoding='ascii')
    raw=folder/'aachen-no-transport.yaml'
    ck2yaml.convert(input_file=str(folder/'chem-cantera.inp'),thermo_file=str(folder/'therm.dat'),out_name=str(raw),permissive=True)
    base=ct.Solution(str(raw)); gri=ct.Solution('gri30.yaml')
    species=base.species()
    for sp in species:
        if sp.name=='C7H16':
            tr=ct.GasTransportData()
            tr.set_customary_units('nonlinear',diameter=6.253,well_depth=459.6,rotational_relaxation=1.)
            sp.transport=tr
        else:
            sp.transport=gri.species(sp.name).transport
    gas=ct.Solution(thermo='ideal-gas',kinetics='gas',species=species,reactions=base.reactions(),transport_model='mixture-averaged')
    gas.write_yaml(str(folder/'aachen.yaml'))
    gas.TPY=800,5e6,{'O2':.234,'N2':.766}
    oxidizer=','.join(f'{n}:{x:.17g}' for n,x in zip(gas.species_names,gas.X) if x>0)
    config=dict(mechanism=str(folder/'aachen.yaml').replace('\\','/'),fuel='C7H16:1',oxidizer=oxidizer,
        fuel_temperature=320.,oxidizer_temperature=800.,pressure=5e6,z_count=7,z_cluster_power=3.,
        flame_timeout=45.,c_count=31,width=.03,progress='CO2:1,H2O:1',slope=.15,curve=.25,
        defect_number=7,minimum_temperature=250.,temperature_rise=500.,flame_type='counterflow-premixed',counterflow_k=500.)
    (case/'config.smoke.json').write_text(json.dumps(config,indent=2)+'\n',encoding='utf-8')
    config.update(z_count=31,c_count=101,defect_number=11,flame_timeout=120.)
    (case/'config.production.json').write_text(json.dumps(config,indent=2)+'\n',encoding='utf-8')


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('case',type=Path)
    prepare(p.parse_args().case)
