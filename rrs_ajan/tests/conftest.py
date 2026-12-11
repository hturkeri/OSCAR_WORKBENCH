import sys
from pathlib import Path

import pytest

AJAN = Path(__file__).resolve().parents[1]
if str(AJAN) not in sys.path:
    sys.path.insert(0, str(AJAN))

ORNEK = AJAN / "ornekler" / "isterler_ornek.json"


@pytest.fixture(scope="session")
def ist():
    from rrs import isterler
    return isterler.yukle(ORNEK)


@pytest.fixture(scope="session")
def on(ist, tmp_path_factory):
    from rrs import on_tasarim
    d = tmp_path_factory.mktemp("calisma")
    o = on_tasarim.on_tasarim(ist, d / "01_on_tasarim")
    o["_dizin"] = d
    return o
