"""Ayrık hücre işi testleri için motor kaydı (MTAGWB_ENGINE_FACTORY="detjob_fakes.celljob_registry:make_registry").

Sahte motorlar + GERÇEK PolyMesherEngine / OscarSetupEngine / OscarSolutionEngine (araçlar fake_tool.py ile taklit
edilir; bkz. tests/test_celljobs.py). İşçi süreci de bu kaydı kullanır (ctx.json'daki sys_path ile bulunur).
"""
from __future__ import annotations


def make_registry():
    from workbench.engines import ALIASES, default_registry
    from workbench.engines.mesh_polymesher import PolyMesherEngine
    from workbench.engines.oscar_private_common import exclude_private
    from workbench.engines.setup_oscar import OscarSetupEngine
    from workbench.engines.solution_oscar import OscarSolutionEngine
    reg = default_registry(fake=True)
    for e in (PolyMesherEngine(), OscarSetupEngine(), OscarSolutionEngine()):
        if e.engine_id in ("oscar_setup", "oscar_solution"):
            exclude_private(e)
        reg.register(e, *ALIASES.get(e.engine_id, ()))
    return reg
