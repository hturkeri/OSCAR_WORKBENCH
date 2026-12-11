"""Headless mesh worker and transactional publication for the GUI importer."""
from __future__ import annotations

import argparse
from contextlib import redirect_stdout, redirect_stderr
import json
from pathlib import Path
import sys
import traceback


def command(source, stage, log):
    args = ['--fluent-h5-worker', str(source), '--case', str(stage), '--log', str(log)]
    if getattr(sys, 'frozen', False):
        return sys.executable, args
    entry = Path(__file__).resolve().parents[2] / 'run_foamstudio.py'
    return sys.executable, [str(entry)] + args


def main(argv):
    parser = argparse.ArgumentParser(description='MiHAD CFD Fluent HDF5 mesh worker')
    parser.add_argument('source', type=Path)
    parser.add_argument('--case', required=True, type=Path)
    parser.add_argument('--log', required=True, type=Path)
    args = parser.parse_args(argv)
    # A frozen GUI executable has no stdout/stderr. Always retain worker errors.
    with args.log.open('w', encoding='utf-8') as log, redirect_stdout(log), redirect_stderr(log):
        try:
            from .fluenth5 import convert
            print(f'Reading Fluent HDF5: {args.source}', flush=True)
            report = convert(args.source, args.case)
            print(json.dumps(report, indent=2), flush=True)
            return 0
        except Exception:
            traceback.print_exc()
            return 2


def publish(stage, case):
    """Install a completed staged mesh, restoring the old mesh if rename fails."""
    stage, case = Path(stage).resolve(), Path(case).resolve()
    if stage.parent != case or not stage.name.startswith('.fluent-h5-'):
        raise ValueError('Mesh staging directory must belong to the selected case')
    source = stage / 'constant/polyMesh'
    for name in ('points', 'faces', 'owner', 'neighbour', 'boundary', 'conversion.json'):
        if not (source / name).is_file():
            raise ValueError(f'Incomplete converted mesh: {name}')
    destination = case / 'constant/polyMesh'
    destination.parent.mkdir(parents=True, exist_ok=True)
    backup = stage / 'previous-polyMesh'
    if destination.exists():
        destination.rename(backup)
    try:
        source.rename(destination)
    except OSError:
        if backup.exists():
            backup.rename(destination)
        raise
    return destination
