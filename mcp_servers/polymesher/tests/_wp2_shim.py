"""Test-only helpers of WP2: makes the WP2 modules importable before WP1's real modules exist.

``install()`` puts ``mcp_servers/polymesher`` on sys.path and, for every WP1 module that is missing
(errors, pmlib, textdecode), registers a tiny stand-in in sys.modules.  Real modules always win."""
from __future__ import annotations

import importlib
import importlib.util
import sys
import types
from pathlib import Path

PKG_DIR = Path(__file__).resolve().parents[1]
REPO = PKG_DIR.parents[1]
MESHER = REPO / "bilesenler" / "polymesher"
ENGINES = REPO / "workbench" / "engines"
DATA = MESHER / "tests" / "data"
ORNEK = MESHER / "ornek"

_installed = False


def _missing(name: str) -> bool:
    try:
        importlib.import_module(f"polymesher_mcp.{name}")
        return False
    except ImportError:
        return True


def install() -> None:
    global _installed
    if _installed:
        return
    if str(PKG_DIR) not in sys.path:
        sys.path.insert(0, str(PKG_DIR))
    pkg = importlib.import_module("polymesher_mcp")
    if _missing("errors"):
        m = types.ModuleType("polymesher_mcp.errors")

        class PmMcpError(Exception):
            def __init__(self, message_tr: str = ""):
                super().__init__(message_tr)
                self.message_tr = message_tr

        m.PmMcpError = PmMcpError
        sys.modules["polymesher_mcp.errors"] = m
        pkg.errors = m
    if _missing("textdecode"):
        m = types.ModuleType("polymesher_mcp.textdecode")

        def decode_line(raw: bytes) -> str:
            try:
                return raw.decode("utf-8")
            except UnicodeDecodeError:
                return raw.decode("cp1254", errors="replace")

        m.decode_line = decode_line
        sys.modules["polymesher_mcp.textdecode"] = m
        pkg.textdecode = m
    if _missing("pmlib"):
        m = types.ModuleType("polymesher_mcp.pmlib")
        cache: dict = {}

        def _paths():
            for p in (str(MESHER), str(MESHER / "tools")):
                if p not in sys.path:
                    sys.path.insert(0, p)

        def pmgui(name):
            _paths()
            return importlib.import_module(f"pmgui.{name}")

        def mesher_cfg():
            if "mc" not in cache:
                spec = importlib.util.spec_from_file_location("pm_mcp_mesher_cfg", ENGINES / "mesher_cfg.py")
                mod = importlib.util.module_from_spec(spec)
                sys.modules["pm_mcp_mesher_cfg"] = mod
                spec.loader.exec_module(mod)
                cache["mc"] = mod
            return cache["mc"]

        def mesher_tool(name):
            _paths()
            return importlib.import_module(name)

        def init(cfg=None):
            _paths()

        m.pmgui, m.mesher_cfg, m.mesher_tool, m.init = pmgui, mesher_cfg, mesher_tool, init
        sys.modules["polymesher_mcp.pmlib"] = m
        pkg.pmlib = m
    _installed = True
