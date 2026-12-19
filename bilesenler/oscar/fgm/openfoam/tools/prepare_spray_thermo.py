"""Export Cantera NASA7 carrier thermo and conservative FGM spray weights.

Input is the prepared OpenFOAM constant/tableMetadata.json. No liquid property
model is invented: configure OpenFOAM liquids separately for the injected fuel.
"""
from pathlib import Path
import argparse
import json
import re
import sys
import cantera as ct
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

# Absolute numerical budgets on dimensionless conserved coordinates. These
# allow ppm-level discretization drift, not a different stream or mechanism.
Z_ABSOLUTE_BUDGET = 5e-6
ELEMENT_ABSOLUTE_BUDGET = 1e-5

def validate_coordinates(y,zmean,progress,zw,cw,elements,fuel_y,oxidizer_y,element_names):
    if not np.isfinite(y).all() or np.min(y)<-1e-8 or np.max(abs(y.sum(axis=-1)-1))>1e-6:
        raise ValueError('Taşıyıcı tablosunda geçersiz tür kütle kesirleri.')
    z=np.broadcast_to(zmean,y.shape[:-1]);z_error=float(np.max(abs(y@zw-z)))
    calculated_c=y@cw;c_error=float(np.max(abs(calculated_c-progress)))
    if not np.allclose(calculated_c,progress,rtol=1e-6,atol=2e-7):
        raise ValueError(f'İlerleme değişkeni/tür ağırlıkları tutarsız; en büyük C farkı {c_error:.9g}.')
    errors={}
    for name,row in zip(element_names,elements):
        expected=z*(row@fuel_y)+(1-z)*(row@oxidizer_y)
        errors[name]=float(np.max(abs(y@row-expected)))
    if z_error>Z_ABSOLUTE_BUDGET or max(errors.values(),default=0)>ELEMENT_ABSOLUTE_BUDGET:
        raise ValueError(f'Tablo korunumu sayısal sınırı aşıyor: max |ΔZ|={z_error:.9g} (sınır {Z_ABSOLUTE_BUDGET:g}); element hataları={errors} (sınır {ELEMENT_ABSOLUTE_BUDGET:g}). Mekanizma/akımlar ve alev çözümünü kontrol edin.')
    report=dict(max_absolute_Z_error=z_error,max_absolute_C_error=c_error,
                max_absolute_element_errors=errors,Z_absolute_budget=Z_ABSOLUTE_BUDGET,
                element_absolute_budget=ELEMENT_ABSOLUTE_BUDGET,
                strict_Z_check_passed=bool(np.allclose(y@zw,z,rtol=1e-6,atol=2e-7)),
                table_modified=False)
    if not report['strict_Z_check_passed']:
        print(f'Sayısal korunum notu: max |ΔZ|={z_error:.9g}; {Z_ABSOLUTE_BUDGET:g} mutlak sınır içinde. Element korunumu da doğrulandı; tablo değiştirilmedi.',flush=True)
    return report

def prepare(constant, liquid_name=None, metadata=None, mechanism=None):
    """constant: folder with table.npz; metadata defaults to its tableMetadata.json
    (prepared case) or metadata.json (pdf_table.py output)."""
    constant = Path(constant)
    if metadata is None:
        metadata = constant / 'tableMetadata.json'
        if not metadata.is_file():
            metadata = constant / 'metadata.json'
    meta = json.loads(Path(metadata).read_text(encoding='utf-8'))
    cfg = meta['source_metadata']['config']
    from pdf_table import load_mechanism
    gas = load_mechanism(cfg, mechanism, search=(constant, Path(meta.get('source', constant))))
    weights = dict(item.strip().split(':') for item in cfg['progress'].split(','))
    weights = {k: float(v) for k, v in weights.items()}
    beta = np.zeros(gas.n_species)
    for element, factor in [('C', 2.), ('H', .5), ('O', -1.), ('S', 2.)]:
        if element in gas.element_names:
            beta += factor * np.array([gas.n_atoms(i, element) for i in range(gas.n_species)]) / gas.molecular_weights
    gas.TPX = cfg['fuel_temperature'], cfg['pressure'], cfg['fuel']
    beta_f = beta @ gas.Y
    fuel_y = gas.Y.copy()
    gas.TPX = cfg['oxidizer_temperature'], cfg['pressure'], cfg['oxidizer']
    beta_o = beta @ gas.Y
    oxidizer_y = gas.Y.copy()
    if abs(beta_f-beta_o) < 1e-12:
        raise ValueError('Degenerate Bilger stream coordinates')
    zw = (beta-beta_o)/(beta_f-beta_o)
    cw = np.array([weights.get(name, 0.) for name in gas.species_names])
    from liquid_names import carrier_species_aliases
    aliases = carrier_species_aliases(gas.species_names, liquid_name)
    elements = np.array([[gas.n_atoms(i,e)*gas.atomic_weight(e)/gas.molecular_weights[i]
                         for i in range(gas.n_species)] for e in gas.element_names])
    predicted = np.outer(elements@fuel_y,zw)+np.outer(elements@oxidizer_y,1-zw)
    compatible = [aliases[i] for i in range(gas.n_species)
                  if np.max(abs(elements[:,i]-predicted[:,i])) < 1e-8 and -1e-8 <= zw[i] <= 1+1e-8]
    # Verify weights against the actual table, not metadata alone.
    with np.load(constant/'table.npz') as data:
        names = list(map(str,data['columns']))
        values = data['values']
        y = values[...,[names.index('Y_'+n) for n in gas.species_names]]
        conservation=validate_coordinates(y,data['Zmean'][:,None,None,None],values[...,names.index('C')],
                                          zw,cw,elements,fuel_y,oxidizer_y,gas.element_names)
    def nums(values): return ' '.join(f'{v:.17g}' for v in values)
    text = ['FoamFile { version 2.0; format ascii; class dictionary; object fgmCarrierThermo; }',
            f'mechanismGasConstant {ct.gas_constant:.17g};',
            'species ('+' '.join(aliases)+');',
            'tableFields ('+' '.join('"Y_'+n+'"' for n in gas.species_names)+');',
            'Zweights ('+nums(zw)+');', 'Cweights ('+nums(cw)+');',
            'compatibleVapors ('+' '.join(compatible)+');']
    report = []
    for i, (name, alias) in enumerate(zip(gas.species_names, aliases)):
        sp = gas.species(i)
        if not isinstance(sp.thermo, ct.NasaPoly2):
            raise ValueError(f'{name}: only NASA7 two-region thermo supported')
        coeff = sp.thermo.coeffs
        gas.TPX = 300., cfg['pressure'], {name: 1}
        mu1 = gas.viscosity
        gas.TP = 1000., cfg['pressure']
        mu2 = gas.viscosity
        r = mu1/mu2*(1000./300.)**1.5
        ts = (1000.-r*300.)/(r-1.)
        As = mu1*(300.+ts)/300.**1.5
        if As <= 0 or ts <= -min(200., sp.thermo.min_temp):
            raise ValueError(f'{name}: invalid Sutherland fit')
        text += [f'{alias}\n{{',
                 f' specie {{ molWeight {gas.molecular_weights[i]:.17g}; }}',
                 ' thermodynamics {',
                 f'  Tlow {sp.thermo.min_temp:.17g}; Thigh {sp.thermo.max_temp:.17g}; Tcommon {coeff[0]:.17g};',
                 '  highCpCoeffs ('+nums(coeff[1:8])+');',
                 '  lowCpCoeffs ('+nums(coeff[8:15])+');', ' }',
                 f' transport {{ As {As:.17g}; Ts {ts:.17g}; }}', '}']
        report.append(dict(species=name, alias=alias, Zweight=float(zw[i]), Cweight=float(cw[i])))
    (constant/'fgmCarrierThermo').write_text('\n'.join(text)+'\n',encoding='utf-8',newline='\n')
    (constant/'fgmCarrierThermo.json').write_text(json.dumps(dict(
        mechanism=cfg['mechanism'], species=report,conservation=conservation,
        transport='Pure-species Sutherland fit at 300 and 1000 K; Eucken conductivity from OpenFOAM. Bulk properties remain PDF values.'),indent=2),encoding='utf-8')
    return zw, cw


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('constant',type=Path)
    prepare(parser.parse_args().constant)
