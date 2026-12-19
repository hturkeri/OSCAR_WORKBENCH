"""Asynchronous CFF import; validate before touching the current case mesh."""
import json
from pathlib import Path
import tempfile

from PySide6.QtWidgets import QMessageBox

from ..core.fluenth5_worker import command, publish
from ..core.runner import FoamJob

BOUNDARY_TYPES = {3: 'wall', 4: 'pressure-inlet', 5: 'pressure-outlet',
                  7: 'symmetry', 8: 'cyclic', 12: 'cyclic', 9: 'pressure-outlet', 10: 'velocity-inlet',
                  20: 'mass-flow-inlet', 36: 'pressure-outlet'}


def start_import(window, source):
    case = Path(window.case_dir).resolve()
    try:
        temporary = tempfile.TemporaryDirectory(prefix='.fluent-h5-', dir=case)
    except OSError as exc:
        QMessageBox.warning(window, 'Read Fluent .msh.h5', str(exc))
        return
    stage = Path(temporary.name)
    log = case / 'log.fluentH5ToFoam'
    program, args = command(Path(source).resolve(), stage, log)
    window.console.write(f'Reading Fluent .msh.h5: {source}')
    window.console.write('Mesh units are read from the file and converted to metres.')

    def done(code):
        try:
            if code != 0:
                detail = log.read_text(encoding='utf-8')[-4000:] if log.exists() else 'Worker did not start.'
                window.console.error(f'Fluent HDF5 import failed. Existing mesh was kept.\n{detail}')
                QMessageBox.warning(window, 'Read Fluent .msh.h5',
                                    f'Could not convert the mesh. Existing mesh was kept.\n\n{detail}')
                return
            if window.case_dir is None or Path(window.case_dir).resolve() != case:
                window.console.warn('Active case changed; converted mesh was not installed.')
                return
            report = json.loads((stage/'constant/polyMesh/conversion.json').read_text(encoding='utf-8'))
            types = {p['name']: BOUNDARY_TYPES[p['zoneType']] for p in report['patches']}
            summary = (f"{report['cells']} cells, {report['faces']} faces; "
                       f"units {report['source_units']}, scale {report['scale_to_metres']:g}.")
            if not window._confirm_replace_mesh(staged=True):
                window.console.write('Fluent HDF5 import cancelled; existing mesh was kept.')
                return
            def initialize():
                window.writer().write_minimal_controldict()
                return window.after_mesh_read(types, display=True, announce=True, new_mesh=True)
            destination = publish(stage, case, reset_results=True, after_install=initialize)
            window.console.write(f'OpenFOAM mesh written to {destination}')
            window.console.write(summary)
            window.console.write('Use Domain > Check / Quality to review the source mesh quality.')
        except (OSError, ValueError, KeyError, TypeError) as exc:
            window.console.error(f'Could not finish Fluent HDF5 import: {exc}')
            QMessageBox.warning(window, 'Read Fluent .msh.h5', str(exc))
        finally:
            temporary.cleanup()

    job = FoamJob('fluentH5ToFoam', args, program=program, cwd=str(case),
                  add_case_arg=False, on_done=done)
    try:
        window.runner.submit(job)
    except Exception:
        temporary.cleanup()
        raise
