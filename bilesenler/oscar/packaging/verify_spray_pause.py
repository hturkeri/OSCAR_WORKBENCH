"""Exercise GUI pause/resume handlers against real Windows spray solver jobs."""
from pathlib import Path
import argparse
import json
import re
import shutil
import subprocess
import sys
import tempfile
from types import SimpleNamespace
from unittest.mock import Mock

from PySide6.QtCore import QCoreApplication, QEventLoop, QTimer

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'GUI'))
from foamstudio.core.foamenv import FoamInstallation
from foamstudio.core.runner import FoamJob, FoamRunner
from foamstudio.ui.graphics import CaseData
from foamstudio.ui.mainwindow import MainWindow


def verify(source, ranks, solver):
    inst = FoamInstallation.detect(ROOT / 'openfoam')
    output = ROOT / 'output'
    output.mkdir(exist_ok=True)
    case = Path(tempfile.mkdtemp(prefix=f'pause-{ranks}-', dir=output))
    for name in ('0', 'constant', 'system'):
        shutil.copytree(source / name, case / name)
    if solver == 'sprayFGMFoam':
        schemes = case / 'system/fvSchemes'
        schemes.write_text(schemes.read_text().replace('default steadyState;', 'default Euler;'))
        solution = case / 'system/fvSolution'
        solution.write_text(solution.read_text().replace('k|epsilon)', 'k|epsilon)(Final)?').replace('solvers {', 'solvers { "(rho|rhoFinal)" { solver diagonal; } pFinal { solver GAMG; tolerance 1e-8; relTol .01; maxIter 100; smoother GaussSeidel; }') +
                            '\nPIMPLE { nOuterCorrectors 1; nCorrectors 1; nNonOrthogonalCorrectors 0; }\n')
    control = case / 'system/controlDict'
    control.write_text(re.sub(r'writeInterval\s+[^;]+;', 'writeInterval 50;', control.read_text()))
    cloud = case / 'constant/sprayCloudProperties'
    cloud.write_text(cloud.read_text().replace('thermo:mu cell;', 'thermo:mu cell; thermo_mu cell;'))
    if ranks > 1:
        (case / 'system/decomposeParDict').write_text(
            'FoamFile {version 2.0; format ascii; class dictionary; object decomposeParDict;}\n'
            f'numberOfSubdomains {ranks}; method simple; simpleCoeffs {{n ({ranks} 1 1);}}\n')
        subprocess.run([str(inst.exe('decomposePar')), '-case', str(case)], env=inst.environment(),
                       check=True, capture_output=True, timeout=60)

    runner = FoamRunner()
    runner.configure(inst, case)
    loop = QEventLoop()
    errors, lines, snapshots = [], [], []
    pause_file = case / 'oscar-pause-test'
    window = SimpleNamespace(runner=runner, _pause_file=pause_file, _pause_state='running',
                             _stop_requested=False, _collector=None, solver_running=True,
                             parser=None, console=Mock(), _flush_row=Mock(), _busy_changed=Mock())
    app = solver
    args = ['-oscarPauseFile', pause_file.name]
    job = FoamJob(app, args, log_name='solver.log')
    if ranks > 1:
        job = FoamJob(app, ['-n', str(ranks), str(inst.exe(app)), '-parallel', '-case', str(case), *args],
                      program=str(inst.mpi_bin / 'mpiexec.exe'), env=inst.environment(), log_name='solver.log')

    def fail(exc):
        errors.append(str(exc))
        runner.kill()
        loop.quit()

    def load_snapshot(time, then, on_error):
        data = CaseData(case)
        data.read(time=time)
        assert data.time == time and {'U', 'p'}.issubset(data.fields), (data.time, data.fields)
        assert data.decomposed == (ranks > 1)
        parcels = sum(cloud.n_points for cloud in data.clouds.values())
        assert parcels > 0, 'No parcels in paused snapshot'
        snapshot = {'time': time, 'parcels': parcels, 'pid': runner.proc.processId()}
        snapshots.append(snapshot)
        steps_at_pause = sum(line.startswith('Time = ') for line in lines)

        def resume():
            try:
                assert window._pause_state == 'paused'
                assert runner.proc.processId() == snapshot['pid']
                assert steps_at_pause == sum(line.startswith('Time = ') for line in lines)
                MainWindow.calculate(window)
            except Exception as exc:
                fail(exc)

        then()
        QTimer.singleShot(1800, resume)

    window.reload_graphics = load_snapshot

    def receive(line):
        lines.append(line)
        try:
            MainWindow._on_runner_line(window, line)
            if line.startswith('OSCAR_RESUMED ') and len(snapshots) == 1:
                assert runner.proc.processId() == snapshots[0]['pid']
                MainWindow.stop_calculation(window)
        except Exception as exc:
            fail(exc)

    runner.line.connect(receive)
    finished = []
    runner.job_finished.connect(lambda _app, code: finished.append(code))
    runner.queue_finished.connect(loop.quit)
    watchdog = QTimer()
    watchdog.setSingleShot(True)
    watchdog.timeout.connect(lambda: fail(RuntimeError('Pause verification timed out')))
    watchdog.start(90000)
    runner.submit(job)
    MainWindow.stop_calculation(window)
    loop.exec()
    watchdog.stop()
    assert not errors, (case, errors)
    assert finished == [0] and len(snapshots) == 2, (case, finished, snapshots)
    assert snapshots[0]['time'] < snapshots[1]['time']
    assert snapshots[0]['pid'] == snapshots[1]['pid']
    assert sum(line.startswith('OSCAR_RESUMED ') for line in lines) == 2
    counts = [int(n) for n in re.findall(r'parcels added\s*=\s*(\d+)', '\n'.join(lines))]
    assert counts == list(range(20, 201, 20)), (case, counts)
    return {'solver': solver, 'ranks': ranks, 'snapshots': snapshots, 'injected': counts, 'case': str(case)}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(__doc__)
    parser.add_argument('case', type=Path, help='Prepared steadyCarrierTransient20 case')
    parser.add_argument('--solver', choices=('simpleSprayFGMFOAM', 'sprayFGMFoam'),
                        default='simpleSprayFGMFOAM')
    args = parser.parse_args()
    app = QCoreApplication([])
    report = [verify(args.case.resolve(), ranks, args.solver) for ranks in (1, 2)]
    (ROOT / f'output/pause-validation-{args.solver}.json').write_text(json.dumps(report, indent=2))
    print(json.dumps(report, indent=2))




