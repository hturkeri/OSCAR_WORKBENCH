"""Bileşen adaptörleri (SPEC §7). `default_registry(fake=False)`; ortam MTAGWB_FAKE_ENGINES=1 sahte motorları seçer."""
from __future__ import annotations

import os

from .base import (CellEngine, EngineCancelled, EngineContext, EngineError, EngineRegistry, EngineResult,  # noqa: F401
                   launch_gui, read_json_atomic, run_process)

#: DX motorları için kabul edilen ek kimlikler (SystemTemplate.engine_ids çekirdekte tanımlanır)
DOE_IDS = ("dx_doe", "dx", "design_of_experiments")
OPT_IDS = ("optimization", "dx_opt", "dx_optimization")
#: SystemTemplate'ın başka adlar kullanması ihtimaline karşı gerçek motorların takma adları
ALIASES = {"persistcad": ("geometry_persistcad", "persistCAD"), "polymesher": ("mesh_polymesher", "polyMesher"),
           "oscar_setup": ("setup_oscar",), "oscar_solution": ("solution_oscar",), "oscar_results": ("results_oscar",),
           "swirler_design": ("swirler", "swirler_designer"),
           "oscar_private_setup": ("setup_oscar_private",), "oscar_private_solution": ("solution_oscar_private",),
           "oscar_private_results": ("results_oscar_private",)}


def _fake_requested(fake: bool) -> bool:
    return bool(fake) or os.environ.get("MTAGWB_FAKE_ENGINES", "").strip().lower() not in ("", "0", "false", "no")


def default_registry(fake: bool = False) -> EngineRegistry:
    from .dx_engines import DirectOptimizationEngine, DoeEngine
    from .external_data import ExternalDataEngine
    from .requirements_engine import RequirementsEngine
    reg = EngineRegistry()
    if _fake_requested(fake):
        from . import fake as f
        engines = [f.FakeGeometry(), f.FakeMesh(), f.FakeSetup(), f.FakeSolution(), f.FakeResults(),
                   f.FakeSwirlerDesign(), f.FakePrivateSetup(), f.FakePrivateSolution(), f.FakePrivateResults()]
    else:
        from .geometry_persistcad import PersistCadEngine
        from .mesh_polymesher import PolyMesherEngine
        from .results_oscar_private import OscarPrivateResultsEngine
        from .setup_oscar_private import OscarPrivateSetupEngine
        from .solution_oscar_private import OscarPrivateSolutionEngine
        from .results_oscar import OscarResultsEngine
        from .setup_oscar import OscarSetupEngine
        from .solution_oscar import OscarSolutionEngine
        from .swirler_design import SwirlerDesignEngine
        engines = [PersistCadEngine(), PolyMesherEngine(), OscarSetupEngine(), OscarSolutionEngine(),
                   OscarResultsEngine(), SwirlerDesignEngine(),
                   OscarPrivateSetupEngine(), OscarPrivateSolutionEngine(), OscarPrivateResultsEngine()]
    from .oscar_private_common import exclude_private
    for e in engines:
        if e.engine_id in ("oscar_setup", "oscar_solution", "oscar_results"):
            exclude_private(e)         # OpenFOAM hücreleri OSCAR Private hücrelerinden veri almaz (karışma yok)
        reg.register(e, *ALIASES.get(e.engine_id, ()))
    reg.register(ExternalDataEngine())
    reg.register(RequirementsEngine(), "isterler")
    reg.register(DoeEngine(), *DOE_IDS)
    reg.register(DirectOptimizationEngine(), *OPT_IDS)
    return reg
