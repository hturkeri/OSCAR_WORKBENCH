"""Windows v2106 çalışma ortamında decomposePar scotchDecomp'u kendiliğinden yüklemez ("Unknown decompositionMethod
type scotch"); metisDecomp ise kukla derlemedir. CaseWriter controlDict'e libscotchDecomp.dll ekler, METIS'i Scotch'a
çevirir. Linux'ta hiçbir şey değişmez."""
import os
import sys
from types import SimpleNamespace

import pytest

sys.path.insert(0, os.path.dirname(__file__))
from core_support import prj  # noqa: E402,F401
from test_engines_common import ROOT, settings  # noqa: E402


def _copies():
    from workbench.engines.oscar_common import load_foamstudio
    return [load_foamstudio(SimpleNamespace()),
            load_foamstudio(settings(solver_dir=str(ROOT / "bilesenler" / "mihad_corrected")))]


@pytest.mark.parametrize("idx", [0, 1], ids=["oscar", "mihad_corrected"])
@pytest.mark.parametrize("method,windows,cores,want_method,want_lib", [
    ("scotch", True, 4, "scotch", True),
    ("metis", True, 4, "scotch", True),
    ("hierarchical", True, 4, "hierarchical", False),
    ("scotch", True, 1, "scotch", False),
    ("scotch", False, 4, "scotch", False),
    ("metis", False, 4, "metis", False),
])
def test_decomposition_method_and_scotch_library(tmp_path, idx, method, windows, cores, want_method, want_lib):
    fs = _copies()[idx]
    model = fs.model.CaseModel()
    model.run.cores = cores
    model.run.decomposition_method = method
    w = fs.casewriter.CaseWriter(model, tmp_path, windows=windows)
    assert w.decomposition_method == want_method
    libs = str(w.control_dict().get("libs", ""))
    assert ("libscotchDecomp" in libs) == want_lib
    if cores > 1:
        dec = sys.modules[fs.casewriter.__name__.rsplit('.', 1)[0] + '.decomposition']
        body = dec.decompose_par_dict(w.decomposition_method, cores)
        assert body["method"] == want_method
