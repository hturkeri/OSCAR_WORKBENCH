"""OSCAR kurulum hücresi: ağın azami non-ortogonalliğine göre laplasyen düzeltmesi ve düzeltici sayısı."""
import threading
from types import SimpleNamespace

import pytest

from workbench.core.registry import CellType
from workbench.engines.base import EngineContext
from workbench.engines.setup_oscar import OscarSetupEngine


def _ctx(tmp_path, metrics, verdict=None, inputs_type=CellType.MESH):
    logs = []
    outputs = {"metrics": metrics}
    if verdict:
        outputs["verdict"] = verdict
    mesh = SimpleNamespace(type=inputs_type, outputs=outputs)
    cell = SimpleNamespace(settings={}, outputs={})
    ctx = EngineContext(project=None, cell=cell, workdir=tmp_path, inputs=[mesh], params={}, log=logs.append,
                        cancel=threading.Event(), settings=None)
    return ctx, logs


def _model(non_orthogonal="corrected", n=0):
    return SimpleNamespace(methods=SimpleNamespace(non_orthogonal=non_orthogonal, n_non_orth_correctors=n))


@pytest.mark.parametrize("no, want, ncorr", [(45.0, "corrected", 0), (59.9, "corrected", 0),
                                              (65.0, "limited-0.5", 1), (70.0, "limited-0.33", 2),
                                              (84.0, "limited-0.33", 2)])
def test_thresholds(tmp_path, no, want, ncorr):
    ctx, logs = _ctx(tmp_path, {"non_orthogonality_max": no})
    m = _model()
    OscarSetupEngine()._non_ortho_methods(ctx, m)
    assert (m.methods.non_orthogonal, m.methods.n_non_orth_correctors) == (want, ncorr)
    assert bool(logs) == (no >= 60.0)


def test_only_strengthens_user_choice(tmp_path):
    ctx, _ = _ctx(tmp_path, {"non_orthogonality_max": 65.0})
    m = _model("limited-0.33", 3)
    OscarSetupEngine()._non_ortho_methods(ctx, m)
    assert (m.methods.non_orthogonal, m.methods.n_non_orth_correctors) == ("limited-0.33", 3)
    m = _model("uncorrected", 0)
    OscarSetupEngine()._non_ortho_methods(ctx, m)
    assert (m.methods.non_orthogonal, m.methods.n_non_orth_correctors) == ("uncorrected", 1)


def test_no_mesh_metrics_or_non_mesh_input(tmp_path):
    ctx, logs = _ctx(tmp_path, {"cells": 10.0})
    m = _model()
    OscarSetupEngine()._non_ortho_methods(ctx, m)
    assert (m.methods.non_orthogonal, m.methods.n_non_orth_correctors, logs) == ("corrected", 0, [])
    ctx, _ = _ctx(tmp_path, {"non_orthogonality_max": 80.0}, inputs_type=CellType.EXTERNAL_DATA)
    OscarSetupEngine()._non_ortho_methods(ctx, m)
    assert m.methods.n_non_orth_correctors == 0


def test_limits_exceeded_warning(tmp_path):
    ctx, logs = _ctx(tmp_path, {"non_orthogonality_max": 50.0}, verdict="valid_limits_exceeded")
    OscarSetupEngine()._non_ortho_methods(ctx, _model())
    assert any("kalite sınırlarını aşıyor" in l for l in logs)


def test_mesher_version(tmp_path):
    import os
    import stat
    import sys
    from workbench.engines.mesh_polymesher import mesher_version
    if os.name == "nt":
        pytest.skip("kabuk betiği gerekiyor")
    new = tmp_path / "pm_new"
    new.write_text("#!/bin/sh\n[ \"$1\" = --version ] && echo 'polyMesher v33.6' && exit 0\nexit 2\n")
    old = tmp_path / "pm_old"
    old.write_text("#!/bin/sh\necho 'usage: polyMesher --list model.step' >&2\nexit 2\n")
    for f in (new, old):
        f.chmod(f.stat().st_mode | stat.S_IEXEC)
    assert mesher_version(str(new)) == "33.6"
    assert mesher_version(str(old)) is None
    assert mesher_version(str(tmp_path / "yok")) is None
