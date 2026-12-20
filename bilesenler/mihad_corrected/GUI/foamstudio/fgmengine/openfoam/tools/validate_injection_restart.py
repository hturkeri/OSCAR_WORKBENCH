"""Native Windows MPI regression: coneInjection must keep injecting after restart.
Run with the GUI Python: python openfoam/tools/validate_injection_restart.py --ranks 2
Requires the locally prepared steadyCarrierTransient20 tutorial table and mesh.
"""
from pathlib import Path
import argparse, hashlib, json, re, shutil, subprocess, sys, tempfile

root = Path(__file__).resolve().parents[2]
repository = root.parent
sys.path.insert(0, str(repository / 'GUI'))
from foamstudio.core.foamenv import FoamInstallation


def main():
    parser = argparse.ArgumentParser(__doc__)
    parser.add_argument('--ranks', type=int, default=2)
    parser.add_argument('--checkpoint-case', type=Path)
    args = parser.parse_args()
    inst = FoamInstallation.detect(repository / 'openfoam')
    (root / 'output').mkdir(exist_ok=True)
    case = Path(tempfile.mkdtemp(prefix=f'injection-restart-{args.ranks}-', dir=root / 'output'))
    source = args.checkpoint_case or root / 'openfoam/tutorials/steadyCarrierTransient20'
    for name in ('0', 'constant', 'system'):
        shutil.copytree(source / name, case / name)
    if args.checkpoint_case:
        for rank in range(args.ranks):
            src = source / f'processor{rank}'
            for name in ('constant', '0', '0.0001'):
                shutil.copytree(src / name, case / src.name / name)
    p = case / 'constant/sprayCloudProperties'
    s = p.read_text().replace('duration 1e-4; parcelsPerInjector 200;',
                             'duration .01; parcelsPerInjector 20000;')
    s = s.replace('massTotal 1e-11;', 'massTotal 1e-7;')
    if 'thermo_mu' not in s:
        s = s.replace('thermo:mu cell;', 'thermo:mu cell; thermo_mu cell;')
    p.write_text(s)
    (case / 'system/decomposeParDict').write_text(
        'FoamFile { version 2.0; format ascii; class dictionary; object decomposeParDict; }\n'
        f'numberOfSubdomains {args.ranks}; method simple; simpleCoeffs {{ n ({args.ranks} 1 1); delta .001; }}')

    def control(start, end):
        p = case / 'system/controlDict'; s = p.read_text()
        for key, value in dict(startFrom='startTime', startTime=start, endTime=end,
                               deltaT='1e-5', writeInterval=10).items():
            s = re.sub(r'\b' + key + r'\s+[^;]+;', f'{key} {value};', s)
        p.write_text(s)

    def run(app, label, mpi=False):
        command = [str(inst.exe(app)), '-case', case.as_posix()]
        if mpi:
            command = [str(inst.mpi_bin / 'mpiexec.exe'), '-n', str(args.ranks), *command, '-parallel']
        with (case / label).open('w') as log:
            result = subprocess.run(command, env=inst.environment(), stdout=log,
                                    stderr=subprocess.STDOUT, timeout=600,
                                    creationflags=subprocess.CREATE_NO_WINDOW)
        text = (case / label).read_text(errors='replace')
        assert result.returncode == 0 and 'FOAM FATAL' not in text, text[-3000:]
        return [int(v) for v in re.findall(r'parcels added\s*=\s*(\d+)', text)]

    if not args.checkpoint_case:
        control(0, .0001); run('decomposePar', 'log.decompose')
        assert run('simpleSprayFGMFOAM', 'log.first', True) == list(range(20, 201, 20))
    files = [p for rank in range(args.ranks)
             for p in (case / f'processor{rank}/0.0001').rglob('*') if p.is_file()]
    hashes = {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in files}
    control(.0001, .0002)
    restarted = run('simpleSprayFGMFOAM', 'log.restart', True)
    assert restarted == list(range(220, 401, 20)), restarted
    control(.0002, .01)
    continued = run('simpleSprayFGMFOAM', 'log.long-restart', True)
    assert continued == list(range(420, 20001, 20)), continued[:20]
    assert all(hashlib.sha256(p.read_bytes()).hexdigest() == h for p, h in hashes.items())
    report = dict(ranks=args.ranks, first_restart_counts=restarted,
                  second_restart_steps=len(continued), final_count=continued[-1],
                  end_time=.01, checkpoint_preserved=True,
                  checkpoint_source=str(source), case=str(case))
    (case / 'validation.json').write_text(json.dumps(report, indent=2))
    print(json.dumps(report, indent=2), flush=True)

if __name__ == '__main__':
    main()
