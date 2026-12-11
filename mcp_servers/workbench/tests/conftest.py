"""Yalnız ortak yardımcı modülü (wbmcp_support) içe aktarılabilir kılar; donanımlar oradadır.

polymesher MCP testleriyle `conftest` modül adı çakışmasın diye testler `from conftest import` KULLANMAZ.
"""
import sys
from pathlib import Path

_HERE = str(Path(__file__).resolve().parent)
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

from wbmcp_support import *  # noqa: E402,F401,F403  (pytest donanımları)


def pytest_configure(config):
    config.addinivalue_line("markers", "gui_real: gerçek MiHAD GUI'si (PySide6, offscreen) ile canlı kip uçtan uca; "
                                       "PySide6 yoksa atlanır")
