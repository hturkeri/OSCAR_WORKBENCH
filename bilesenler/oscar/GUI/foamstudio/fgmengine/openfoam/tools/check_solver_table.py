"""Check an fgmTable (+ fgmCarrierThermo) against every project FGM solver reader.

Python port of the constructor checks that stop a solver at start-up:
  FGMTable::FGMTable           (libFGMTable: schema, axes, fields, coordinates, Y sum)
  FGMThermo::FGMThermo         (libFGMThermo: referencePressure, R/Cv/hc columns)
  FGMSprayThermo::FGMSprayThermo (libfgmLagrangian: carrier lists, table species, hc match)
reactingFGMFoam and chtMultiRegionReactingFGMFoam need the first two; sprayFGMFoam,
simpleSprayFGMFOAM and chtMultiRegionSimpleSprayFGMFoam also need the third.
The table file is parsed directly (not table.npz), as the solvers do.

    python check_solver_table.py <folder with fgmTable> [--pressure Pa]
Exit code 0 when every solver can start with the folder's files.
"""
from pathlib import Path
import argparse
import json
import re
import sys
import numpy as np

SPRAY_SOLVERS = ('sprayFGMFoam', 'simpleSprayFGMFOAM', 'chtMultiRegionSimpleSprayFGMFoam')
GAS_SOLVERS = ('reactingFGMFoam', 'chtMultiRegionReactingFGMFoam')
RR = 8314.47  # OpenFOAM constant::thermodynamic::RR [J/kmol/K]
TSTD = 298.15
_TOKEN = re.compile(r'"[^"]*"|[(){};]|[^\s(){};"]+')


def parse_dictionary(text):
    """Minimal OpenFOAM dictionary reader for the generated files."""
    text = re.sub(r'//[^\n]*', '', text)
    tokens = _TOKEN.findall(text)
    pos = 0

    def value():
        nonlocal pos
        t = tokens[pos]
        if t == '{':
            pos += 1
            return block('}')
        if t == '(':
            pos += 1
            items = []
            while tokens[pos] != ')':
                items.append(value())
            pos += 1
            return items
        pos += 1
        if t.startswith('"'):
            return t[1:-1]
        if re.fullmatch(r'\d+', t) and pos < len(tokens) and tokens[pos] == '(':
            return value()  # counted list "N ( ... )"
        try:
            return float(t)
        except ValueError:
            return t

    def block(end):
        nonlocal pos
        d = {}
        while pos < len(tokens) and tokens[pos] != end:
            key = tokens[pos]
            pos += 1
            items = []
            while tokens[pos] not in (';', end):
                if tokens[pos] == '{':
                    items.append(value())
                    break
                items.append(value())
            if pos < len(tokens) and tokens[pos] == ';':
                pos += 1
            d[key.strip('"')] = items[0] if len(items) == 1 else items
        pos += 1
        return d
    return block(None)


class SolverStartError(ValueError):
    pass


def require(condition, message):
    if not condition:
        raise SolverStartError(message)


def check_table(d):
    """FGMTable constructor; returns names, flattened columns and reference pressure."""
    require(int(d.get('schemaVersion', 0)) == 3 and d.get('pdfWeighting') == 'Favre',
            'Requires signed-enthalpy Favre schemaVersion 3')
    order = list(d['axisOrder'])
    require(order == ['Zmean', 'Zseg', 'c', 'eta'], f'Unexpected axis order {order}')
    shape = [int(x) for x in d['shape']]
    require(len(shape) == 4, 'Expected 4 dimensions')
    lo, hi = (0, 0, 0, -1), (1, 1, 1, 1)
    axes = []
    for a, name in enumerate(order):
        x = np.asarray(d[name], float)
        require(shape[a] >= 2 and len(x) == shape[a] and abs(x[0]-lo[a]) <= 1e-12
                and abs(x[-1]-hi[a]) <= 1e-12, f'Axis must span full bounds: {name}')
        require(np.isfinite(x).all() and np.all(np.diff(x) > 0), f'Invalid axis {name}')
        axes.append(x)
    require(np.any(np.abs(axes[3]) < 1e-14), 'eta axis must contain zero')
    names = list(d['fieldNames'])
    keys = list(d['fieldKeys'])
    require(len(keys) == len(names), 'Field mapping mismatch')
    require(len(set(names)) == len(names), 'Duplicate field')
    count = int(np.prod(shape))
    data = {}
    for key, name in zip(keys, names):
        col = np.asarray(d['fields'][key], float)
        require(col.size == count, 'Wrong field size')
        require(np.isfinite(col).all(), 'Nonfinite field')
        data[name] = col.reshape(shape)

    def field(n):
        require(n in data, f'Field {n} not found in FGM table')
        return data[n]
    cu, cb, cf, h = field('C_u'), field('C_b'), field('C'), field('h_J_kg')
    ha, hm, hp = field('h_ad_J_kg'), field('h_min_J_kg'), field('h_max_J_kg')
    eta = axes[3][None, None, None, :]
    c = axes[2][None, None, :, None]
    expected = ha+eta*np.where(eta <= 0, ha-hm, hp-ha)
    bad = ((np.abs(cu-cu[:, :, :1, :1]) > 1e-8) | (np.abs(cb-cb[:, :, :1, :1]) > 1e-8)
           | (np.abs(cf-(cu+c*(cb-cu))) > 2e-6)
           | (np.abs(ha-ha[..., :1]) > 1e-3) | (np.abs(hm-hm[..., :1]) > 1e-3)
           | (np.abs(hp-hp[..., :1]) > 1e-3) | (cb < cu-1e-8) | (hm > ha+1e-3) | (ha > hp+1e-3)
           | (np.abs(expected-h) > np.maximum(1e-2, np.abs(expected)*1e-7)))
    require(not bad.any(), f'Inconsistent progress/enthalpy coordinates at {int(np.argmax(bad.ravel()))}')
    for n in ('T_K', 'rho_kg_m3', 'cp_J_kg_K', 'mu_Pa_s', 'lambda_W_m_K'):
        require(np.all(field(n) > 0), f'Nonpositive {n}')
    field('omega_C_kg_m3_s')
    species = [n for n in names if n.startswith('Y_')]
    require(species, 'Species mass fractions do not sum to unity')
    for n in species:
        require(np.all(data[n] >= -1e-8), 'Negative species mass fraction')
    require(np.max(np.abs(sum(data[n] for n in species)-1)) <= 1e-6,
            'Species mass fractions do not sum to unity')
    return names, data, float(d.get('referencePressure', 0))


def check_thermo(data, table_pressure, thermo_pressure):
    """FGMThermo constructor (thermophysicalProperties referencePressure)."""
    require(thermo_pressure > 0, 'Invalid table pressure settings')
    require(abs(thermo_pressure-table_pressure) <= thermo_pressure*1e-8,
            'Table and thermo reference pressures differ; run prepare_table.py '
            f'(table {table_pressure:g} Pa, thermo {thermo_pressure:g} Pa)')
    for n in ('R_J_kg_K', 'cv_J_kg_K', 'hc_J_kg'):
        require(n in data, f'Field {n} not found in FGM table')


def janaf_hc(entry, ratio):
    """OpenFOAM janafThermo Hc = Ha(Tstd)-Hs(Tstd) = formation enthalpy per kg."""
    td = entry['thermodynamics']
    W = float(entry['specie']['molWeight'])
    a = np.asarray(td['lowCpCoeffs'] if TSTD < float(td['Tcommon']) else td['highCpCoeffs'], float)
    a = a*ratio*RR/W
    T = TSTD
    return ((((a[4]/5*T+a[3]/4)*T+a[2]/3)*T+a[1]/2)*T+a[0])*T+a[5]


def check_carrier(carrier, data):
    """FGMSprayThermo constructor."""
    ratio = float(carrier['mechanismGasConstant'])/RR
    species = list(carrier['species'])
    fields = list(carrier['tableFields'])
    for key in ('Zweights', 'Cweights'):
        require(len(carrier[key]) == len(species), 'Carrier field/weight counts differ')
    require(len(fields) == len(species), 'Carrier field/weight counts differ')
    carrier.get('compatibleVapors')
    require('compatibleVapors' in carrier, 'keyword compatibleVapors is undefined')
    hc = 0.
    for name, column in zip(species, fields):
        require(column in data, f'Field {column} not found in FGM table')
        entry = carrier[name]
        for key in ('highCpCoeffs', 'lowCpCoeffs'):
            require(len(entry['thermodynamics'][key]) == 7, f'{name}: {key} needs 7 values')
        hc = hc+data[column]*janaf_hc(entry, ratio)
    error = float(np.max(np.abs(hc-data['hc_J_kg'])))
    require(error <= 2., f'Carrier/PDF formation enthalpy mismatch ({error:.3g} J/kg)')
    return error


def check_folder(folder, pressure=None):
    folder = Path(folder)
    names, data, table_pressure = check_table(parse_dictionary((folder/'fgmTable').read_text()))
    report = dict(fields=len(names), referencePressure=table_pressure, solvers={})
    thermo_pressure = table_pressure if pressure is None else pressure
    try:
        check_thermo(data, table_pressure, thermo_pressure)
    except SolverStartError as error:
        report['solvers'] = {s: str(error) for s in GAS_SOLVERS+SPRAY_SOLVERS}
        return report
    report['solvers'].update({s: 'ok' for s in GAS_SOLVERS})
    carrier_file = folder/'fgmCarrierThermo'
    if not carrier_file.is_file():
        spray = 'fgmCarrierThermo missing'
    else:
        try:
            report['carrier_hc_error_J_kg'] = check_carrier(parse_dictionary(carrier_file.read_text()), data)
            spray = 'ok'
        except SolverStartError as error:
            spray = str(error)
    report['solvers'].update({s: spray for s in SPRAY_SOLVERS})
    return report


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('folder')
    p.add_argument('--pressure', type=float, help='thermophysicalProperties referencePressure '
                   '(default: the table value, as FoamStudio writes it)')
    a = p.parse_args()
    try:
        report = check_folder(a.folder, a.pressure)
    except (SolverStartError, KeyError) as error:
        print(json.dumps(dict(error=f'FGMTable: {error}'), indent=2))
        return 1
    print(json.dumps(report, indent=2))
    return 0 if all(v == 'ok' for v in report['solvers'].values()) else 1


if __name__ == '__main__':
    sys.exit(main())
