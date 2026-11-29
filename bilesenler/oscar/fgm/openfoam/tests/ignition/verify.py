"""Check written fields of the 320-cell methanolSprayIgnition tutorial."""
from pathlib import Path
import json
import math
import re
import sys


def field(path, count=320):
    text = Path(path).read_text()
    uniform = re.search(r'internalField\s+uniform\s+([^;]+);', text)
    if uniform:
        return [float(uniform[1])] * count
    match = re.search(r'internalField\s+nonuniform\s+List<scalar>\s+(\d+)\s*\((.*?)\)\s*;', text, re.S)
    if not match:
        raise ValueError(f'Cannot read scalar internalField: {path}')
    values = list(map(float, match[2].split()))
    assert len(values) == int(match[1]) == count
    assert all(math.isfinite(x) for x in values)
    return values


def verify(case):
    case = Path(case)
    log = (case / 'log.solver').read_text()
    assert 'End' in log and 'FOAM FATAL' not in log
    target = re.search(r'FGM ignition configured: cells=(\d+) volume=\S+ window=\S+ Zmin=(\S+) variance=(\S+) reference C=(\S+) cNorm=(\S+) ha=(\S+) T=(\S+)', log)
    assert target, 'Missing ignition configuration report'
    n = int(target[1])
    values = dict(zip(('Zmean', 'Zvar', 'C', 'cNorm', 'ha', 'T'), map(float, target.groups()[1:])))
    times = {float(p.name): p for p in case.iterdir() if p.is_dir() and re.fullmatch(r'[\d.eE+-]+', p.name)}
    chosen = None
    for t in (1e-5, 2e-5, 3e-5, 4e-5, 5e-5, 6e-5):
        directory = times[t]
        mask = field(directory / 'ignitionMask')
        active = 2e-5 <= t < 4e-5
        assert sum(mask) == (n if active else 0), (t, sum(mask), n)
        if active:
            ids = [i for i, m in enumerate(mask) if m == 1]
            if chosen is not None:
                assert ids == chosen
            chosen = ids
            local_z = field(directory / 'Zmean')
            assert all(local_z[i] >= values['Zmean']-1e-8 for i in ids), (t, 'Z floor')
            for name, expected in values.items():
                if name == 'Zmean':
                    continue
                actual = field(directory / name)
                # C and T are reference values only at the configured mixture.
                checked = ([i for i in ids if abs(local_z[i]-values['Zmean']) < 1e-8]
                           if name in ('C', 'T') else ids)
                # Log uses OpenFOAM's default precision, field files use 12 digits.
                assert all(math.isclose(actual[i], expected, rel_tol=2e-5, abs_tol=1e-8) for i in checked), (t, name)
            for name, tolerance in [('FGM_CResidual', 1e-8), ('FGM_hResidual', 1e-2)]:
                assert max(abs(field(directory / name)[i]) for i in ids) < tolerance
            species = [field(p) for p in directory.glob('fgm_Y_*')]
            assert species, 'Tabulated species were not written'
            assert all(abs(sum(y[i] for y in species)-1) < 1e-6 for i in ids)
            progress_species = [field(directory/('fgm_Y_'+s)) for s in ('CO2', 'H2O', 'CO')]
            physical_C = field(directory/'C')
            assert all(abs(sum(y[i] for y in progress_species)-physical_C[i]) < 1e-6 for i in ids)
            assert any(abs(v-values['Zmean']) > 1e-4 for i, v in enumerate(field(directory/'Zmean')) if i not in ids)
    released = field(times[6e-5] / 'C')
    assert any(abs(released[i]-values['C']) > 1e-5 for i in chosen), 'C did not evolve after release'
    result = {'cells': n, 'active_times': [2e-5, 3e-5], 'release_verified': True, 'targets': values}
    (case / 'ignition-verification.json').write_text(json.dumps(result, indent=2))
    return result


if __name__ == '__main__':
    print(json.dumps(verify(sys.argv[1]), indent=2))
