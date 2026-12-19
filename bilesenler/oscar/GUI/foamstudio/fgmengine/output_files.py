"""Stage generated files before replacing an existing library."""
from contextlib import contextmanager
from pathlib import Path
import json
import re
import tempfile


def inspect_output(output, kind):
    """Read-only preflight shared by the desktop and generation worker."""
    out = Path(output).resolve()
    if not out.exists():return []
    if not out.is_dir():raise ValueError('Çıktı yolu bir klasör olmalı: '+str(out))
    fixed = {'manifold.npz', 'manifold.csv'} if kind == 'manifold' else {'table.npz', 'table.csv', 'fgmTable',
                                                                         'fgmCarrierThermo', 'fgmCarrierThermo.json'}
    if kind == 'manifold':
        fixed.update({'equilibrium_comparison.csv','equilibrium_report.md','equilibrium_comparison.png','flame_attempts.csv'})
    marker = out / 'metadata.json'
    if marker.exists():
        meta = json.loads(marker.read_text(encoding='utf-8'))
        schema = meta.get('schema', '')
        expected = schema.startswith('fgm-manifold-') or (not schema and meta.get('axes') == ['phi','c'])
        if not (expected if kind == 'manifold' else schema.startswith('fgm-pdf-')):
            raise ValueError('Output contains another table type; select separate manifold and PDF folders')
    def owned(path):
        return path.name in fixed or path.name == 'metadata.json' or (kind == 'manifold' and
            re.fullmatch(r'flame_(?:\d+|z\d+_(?:h\d+|adiabatic))\.yaml', path.name))
    previous = [p for p in out.iterdir() if p.is_file() and owned(p)]
    return previous


@contextmanager
def output_directory(output, kind, overwrite=False):
    out = Path(output).resolve()
    previous = inspect_output(out, kind)
    if previous and not overwrite:
        raise FileExistsError('Output exists. Enable overwrite or choose a new directory.')
    out.mkdir(parents=True, exist_ok=True)
    marker = out / 'metadata.json'
    # TemporaryDirectory owns only this uniquely generated subdirectory.
    with tempfile.TemporaryDirectory(prefix='.fgm-stage-', dir=out) as temporary:
        stage = Path(temporary)
        yield stage
        files = list(stage.iterdir())
        if not (stage / 'metadata.json').is_file():
            raise RuntimeError('Generation incomplete; previous output preserved')
        # Invalidate completion marker during publication; publish it last.
        marker.unlink(missing_ok=True)
        new_names = {p.name for p in files}
        for p in files:
            if p.name != 'metadata.json':
                p.replace(out / p.name)
        for p in previous:
            if p.name not in new_names:
                p.unlink()
        (stage / 'metadata.json').replace(marker)
