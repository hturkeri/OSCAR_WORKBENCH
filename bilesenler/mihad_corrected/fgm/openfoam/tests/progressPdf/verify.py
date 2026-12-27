"""FGMProgressPdf.H against the beta weights of the table generator (pdf_table.py)."""
import subprocess
import sys
import tempfile
from pathlib import Path
import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[3] / 'GUI/foamstudio/fgmengine'))
from pdf_table import beta_weights  # noqa: E402


def main():
    axis = np.linspace(0, 1, 61)
    nodes = [(axis[i], g) for i in (0, 1, 7, 30, 54, 59, 60)
             for g in (0, .01, .1, .5, .9, .99, .999, .9999, 1)]
    between = [(c, g) for c in (.11, .41, .937, .9991) for g in (.07, .55, .945, .9993)]
    with tempfile.TemporaryDirectory() as folder:
        exe = Path(folder) / 'weights'
        subprocess.run(['g++', '-std=c++11', '-O2', '-I', str(HERE / 'stub'), '-I',
                        str(HERE.parents[1] / 'src/FGMCombustion'), str(HERE / 'weights.cpp'), '-o', str(exe)], check=True)
        text = f'{len(axis)}\n' + '\n'.join(map(repr, axis.tolist())) + '\n'
        text += '\n'.join(f'{c!r} {g!r}' for c, g in np.array(nodes + between).tolist())
        out = subprocess.run([str(exe)], input=text, capture_output=True, text=True, check=True).stdout
    got = np.array([line.split() for line in out.splitlines()], float)
    expected = np.array([beta_weights(axis, c, g) for c, g in nodes])
    error = np.abs(got[:len(nodes)] - expected).max()
    assert error < 1e-10, error
    assert got.min() > -1e-12
    assert np.abs(got.sum(axis=1) - 1).max() < 1e-10
    assert np.abs(got @ axis - [c for c, _ in nodes + between]).max() < 1e-10
    # Between the tabulated variances: mean of a flame-like source, percent level
    rate = axis**4 * (1 - axis)
    for (c, g), w in zip(between, got[len(nodes):]):
        exact = beta_weights(axis, c, g) @ rate
        assert abs(w @ rate - exact) < .05 * exact, (c, g, w @ rate, exact)
    print(f'{len(nodes)} nodes, largest difference {error:.1e}; {len(between)} points between nodes: OK')


if __name__ == '__main__':
    main()
