"""Integration matrix; source OpenFOAM + env.sh first. Writes only a new output dir."""
from pathlib import Path
import argparse
import importlib.util
import json
import re
import shutil
import subprocess
from verify import verify, field


def time_dir(case, value):
    return next(p for p in case.iterdir() if p.is_dir()
                and re.fullmatch(r'[\d.eE+-]+', p.name) and float(p.name) == value)

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location('ignition_prepare', ROOT/'tutorials/methanolSprayIgnition/prepare.py')
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


def run(case, command, log, expected=None):
    result = subprocess.run(command, cwd=case, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    (case/log).write_text(result.stdout)
    if expected:
        assert result.returncode != 0 and expected in result.stdout, result.stdout[-3000:]
    else:
        assert result.returncode == 0, result.stdout[-4000:]
    return result.stdout


def main(source, output):
    output.mkdir(parents=True, exist_ok=False)
    results = {}
    def fresh(name, region='box'):
        case = module.prepare(source, output/name, region)
        run(case, ['blockMesh'], 'log.blockMesh')
        run(case, ['topoSet'], 'log.topoSet')
        return case
    for region in ('box', 'sphere', 'cylinder', 'cellZone'):
        case = fresh(region, region)
        run(case, ['simpleSprayFGMFOAM'], 'log.solver')
        results[region] = verify(case)
        counts = re.findall(r'Current number of parcels\s*=\s*(\d+)', (case/'log.solver').read_text())
        assert counts and max(map(int, counts)) > 0, 'Smoke run must contain actual parcels'
    assert results['box']['cells'] == results['cellZone']['cells'] == 16
    assert results['cylinder']['cells'] == 16
    assert results['sphere']['cells'] == 32

    # Disabled/missing dictionary must yield identical transported fields.
    for name in ('absent', 'disabled'):
        case = fresh(name)
        path = case/'constant/fgmIgnitionProperties'
        if name == 'absent': path.unlink()
        else: path.write_text(path.read_text().replace('enabled true;', 'enabled false;'))
        run(case, ['simpleSprayFGMFOAM'], 'log.solver')
    for name in ('Zmean', 'Zvar', 'C', 'ha', 'T'):
        assert field(time_dir(output/'absent', 6e-5)/name) == field(time_dir(output/'disabled', 6e-5)/name)
    results['disabled_vs_absent'] = True

    # Temperature inverse lookup: target the adiabatic temperature already measured.
    case = fresh('temperature')
    path = case/'constant/fgmIgnitionProperties'
    T = results['box']['targets']['T']
    path.write_text(path.read_text().replace('mode adiabatic;', f'mode temperature; value {T};'))
    run(case, ['simpleSprayFGMFOAM'], 'log.solver')
    results['temperature'] = verify(case)

    case = fresh('partial-progress')
    path = case/'constant/fgmIgnitionProperties'
    path.write_text(path.read_text().replace('normalizedProgress 1;', 'normalizedProgress 0.5;'))
    run(case, ['simpleSprayFGMFOAM'], 'log.solver')
    results['partial-progress'] = verify(case)

    # Restart inside and after the window, preserving written parcels and fields.
    for name, start, active in [('restart-active', '0.00002', True), ('restart-after', '0.00004', False)]:
        case = output/name
        shutil.copytree(output/'box', case)
        path = case/'system/controlDict'
        text = re.sub(r'\bstartTime\s+0;', f'startTime {start};', path.read_text())
        path.write_text(text)
        log = run(case, ['simpleSprayFGMFOAM'], 'log.restart')
        assert ('FGM ignition ON' in log) == active
        assert all(v == 0 for v in field(time_dir(case, 6e-5)/'ignitionMask'))
        if active:
            ids = [i for i,v in enumerate(field(time_dir(case, 3e-5)/'ignitionMask')) if v == 1]
            assert len(ids) == 16
            assert all(abs(field(time_dir(case, 3e-5)/'cNorm')[i]-1)<1e-8 for i in ids)
        results[name] = True

    # All selected cells lie on one rank: empty local selections are valid.
    case = fresh('parallel')
    run(case, ['decomposePar'], 'log.decomposePar')
    run(case, ['mpirun', '-np', '2', 'simpleSprayFGMFOAM', '-parallel'], 'log.solver')
    run(case, ['reconstructPar'], 'log.reconstructPar')
    results['parallel'] = verify(case)

    invalid = [
        ('invalid-box', 'min (0.02 -0.003 -0.003);', 'min (1 -0.003 -0.003);', 'Invalid ignition region coordinates'),
        ('empty', 'max (0.04 0.003 0.003);', 'max (0.0201 0.003 0.003);', 'selects no cell centres'),
        ('variance', 'variance 0;', 'variance 0.2;', 'Invalid ignition time/state'),
        ('progress', 'normalizedProgress 1;', 'normalizedProgress 2;', 'Invalid ignition time/state'),
        ('duration', 'duration 2e-5;', 'duration -1;', 'Invalid ignition time/state'),
        ('temperature-range', 'mode adiabatic;', 'mode temperature; value 100000;', 'outside table bounds'),
    ]
    for name, before, after, marker in invalid:
        case = fresh('reject-'+name)
        path = case/'constant/fgmIgnitionProperties'
        path.write_text(path.read_text().replace(before, after))
        run(case, ['simpleSprayFGMFOAM'], 'log.solver', marker)
        results['reject-'+name] = True
    case = fresh('reject-zone', 'cellZone')
    path = case/'constant/fgmIgnitionProperties'
    path.write_text(path.read_text().replace('ignitionZone;', 'missingZone;'))
    run(case, ['simpleSprayFGMFOAM'], 'log.solver', 'Unknown ignition cellZone')
    results['reject-zone'] = True
    case = fresh('reject-residual')
    path = case/'system/fvSolution'
    path.write_text(path.read_text().replace('SIMPLE {', 'SIMPLE { residualControl { p 1; }'))
    run(case, ['simpleSprayFGMFOAM'], 'log.solver', 'Remove SIMPLE residualControl')
    results['reject-residual'] = True
    case = fresh('steady-regression')
    (case/'constant/fgmIgnitionProperties').unlink()
    shutil.copy2(source/'constant/sprayCloudProperties', case/'constant/sprayCloudProperties')
    # Restore the steady tutorial's iteration scale, not the hybrid physical dt.
    control = case/'system/controlDict'
    text = re.sub(r'\bdeltaT\s+[^;]+;', 'deltaT 1;', control.read_text())
    text = re.sub(r'\bendTime\s+[^;]+;', 'endTime 2;', text)
    control.write_text(text)
    run(case, ['simpleSprayFGMFOAM'], 'log.solver')
    results['steady-regression'] = True
    (output/'verification.json').write_text(json.dumps(results, indent=2))
    print(json.dumps(results, indent=2))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    main(args.source.resolve(), args.output.resolve())
