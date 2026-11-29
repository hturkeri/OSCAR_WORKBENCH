"""Recheck an existing matrix after rerunning a failed case, without solving again."""
from pathlib import Path
import json
import re
import sys
from verify import verify, field
from run import time_dir


def audit(root):
    root = Path(root)
    results = {}
    for name in ('box', 'sphere', 'cylinder', 'cellZone', 'temperature', 'partial-progress', 'parallel'):
        results[name] = verify(root/name)
    for name, count in [('box', 16), ('sphere', 32), ('cylinder', 16), ('cellZone', 16), ('parallel', 16)]:
        assert results[name]['cells'] == count
    for name in ('Zmean', 'Zvar', 'C', 'ha', 'T'):
        assert field(time_dir(root/'absent', 6e-5)/name) == field(time_dir(root/'disabled', 6e-5)/name)
    results['disabled_vs_absent'] = True
    for name, active in [('restart-active', True), ('restart-after', False)]:
        log = (root/name/'log.restart').read_text()
        assert 'End' in log and 'FOAM FATAL' not in log
        assert ('FGM ignition ON' in log) == active
        assert all(v == 0 for v in field(time_dir(root/name, 6e-5)/'ignitionMask'))
        if active:
            mask = field(time_dir(root/name, 3e-5)/'ignitionMask')
            c = field(time_dir(root/name, 3e-5)/'cNorm')
            assert sum(mask) == 16
            assert all(abs(c[i]-1) < 1e-8 for i,m in enumerate(mask) if m == 1)
        results[name] = True
    markers = {
        'invalid-box': 'Invalid ignition region coordinates',
        'empty': 'selects no cell centres',
        'variance': 'Invalid ignition time/state',
        'progress': 'Invalid ignition time/state',
        'duration': 'Invalid ignition time/state',
        'temperature-range': 'outside table bounds',
        'zone': 'Unknown ignition cellZone',
        'residual': 'Remove SIMPLE residualControl',
    }
    for suffix, marker in markers.items():
        name = 'reject-'+suffix
        log = (root/name/'log.solver').read_text()
        assert 'FOAM FATAL' in log and marker in log
        results[name] = True
    log = (root/'steady-regression/log.solver').read_text()
    assert 'End' in log and 'FOAM FATAL' not in log
    assert re.search(r'\bdeltaT\s+1;', (root/'steady-regression/system/controlDict').read_text())
    results['steady-regression'] = True
    counts = {}
    for name in ('box', 'sphere', 'cylinder', 'cellZone'):
        values = re.findall(r'Current number of parcels\s*=\s*(\d+)', (root/name/'log.solver').read_text())
        counts[name] = max(map(int, values))
    report = {'checks': results, 'max_parcels': counts, 'passed': len(results)}
    (root/'verification.json').write_text(json.dumps(report, indent=2))
    print(json.dumps({'passed': len(results), 'max_parcels': counts}, indent=2))


if __name__ == '__main__':
    audit(Path(sys.argv[1]))
