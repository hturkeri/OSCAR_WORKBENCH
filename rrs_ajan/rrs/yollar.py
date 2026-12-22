"""Depo içi yollar ve dış araçların (mitcad-cli, polyMesher, OpenFOAM / MiHAD Corrected) bulunması."""
from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

PAKET = Path(__file__).resolve().parent
AJAN = PAKET.parent                      # rrs_ajan/
DEPO = AJAN.parent                       # OSCAR_WORKBENCH/
BILESENLER = DEPO / "bilesenler"
COZUCU = BILESENLER / "mihad_corrected"  # etkin tek CFD çözücüsü (OSCAR ve OSCAR Private emekli)
VERI = PAKET / "veri"


def swirler_yolu() -> Path:
    return BILESENLER / "swirler"


def swirler_ice_aktar():
    """bilesenler/swirler (Swirler Designer) hesap modülünü içe aktarır (OCC gerekmez)."""
    p = str(swirler_yolu())
    if p not in sys.path:
        sys.path.insert(0, p)
    from swirler import design, params, presets  # noqa: F401
    return design, params, presets


def depo_ice_aktar():
    """Workbench paketini (workbench.engines.*) içe aktarılabilir yapar."""
    p = str(DEPO)
    if p not in sys.path:
        sys.path.insert(0, p)


def foamstudio_ice_aktar():
    """MiHAD Corrected FoamStudio (Qt'siz çekirdek: foamstudio.core.model / casewriter)."""
    p = str(COZUCU / "GUI")
    if p not in sys.path:
        sys.path.insert(0, p)
    from foamstudio.core import casewriter, model  # noqa: F401
    return model, casewriter


def _ilk_dosya(adaylar) -> str:
    for a in adaylar:
        if not a or not Path(a).is_file():
            continue
        if os.name != "nt" and str(a).lower().endswith(".exe"):
            continue                       # Windows derlemesi Linux'ta çalışmaz
        return str(a)
    return ""


def mitcad_cli() -> str:
    """`RRS_MITCAD_CLI` / `MTAGWB_MITCAD_CLI` ortam değişkeni, PATH ya da bilesenler/mitcad altındaki derleme."""
    for env in ("RRS_MITCAD_CLI", "MTAGWB_MITCAD_CLI"):
        if os.environ.get(env):
            return os.environ[env]
    for ad in ("mitcad-cli", "mitcad-cli.exe"):
        w = shutil.which(ad)
        if w:
            return w
    kok = BILESENLER / "mitcad"
    aday = []
    for alt in ("", "uygulama", "bin", "uygulama/bin", "build/dev/bin", "build/release/bin"):
        for ad in ("mitcad-cli.exe", "mitcad-cli"):
            aday.append(kok / alt / ad)
    return _ilk_dosya(aday)


def polymesher() -> str:
    for env in ("RRS_POLYMESHER", "MTAGWB_POLYMESHER"):
        if os.environ.get(env):
            return os.environ[env]
    kok = BILESENLER / "polymesher"
    return _ilk_dosya([kok / "polyMesher.exe", kok / "polyMesher", shutil.which("polyMesher") or ""])


def araclar() -> dict:
    """Hangi dış araçların bu makinede bulunduğu (ajan iş akışını buna göre seçer)."""
    try:
        foamstudio_ice_aktar()
        fs = True
    except Exception:  # pragma: no cover - ortam bağımlı
        fs = False
    foam = bool(shutil.which("simpleFoam") or os.environ.get("WM_PROJECT_DIR") or os.environ.get("RRS_FOAM_ROOT"))
    return {"mitcad_cli": mitcad_cli() or None, "polymesher": polymesher() or None,
            "foamstudio": fs, "openfoam": foam, "python": sys.executable}
