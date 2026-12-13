"""MiHAD CFD (FoamStudio) canlı MCP köprüsü (stdio). ``mihad-canli`` köprüsünün aynısı, başka katalog ve keşif klasörü.

Kullanım:
  python cfd_mcp_kopru.py --connect            # açık MiHAD CFD penceresine bağlan (en son etkinleşen)
  python cfd_mcp_kopru.py --connect --instance ID
  python cfd_mcp_kopru.py --list-instances     # {"instances": [...]} (jeton yazılmaz)

Köprü mantığı ``mcp_servers/mihad_canli/mihad_mcp_kopru.py``'den gelir; katalog
``bilesenler/oscar/GUI/foamstudio/core/live_catalog.py`` dosya yolundan yüklenir (foamstudio paketi, PySide6 ve
workbench içe aktarılmaz). Pencere yokken initialize / tools/list'i köprü yanıtlar, araçlara "MiHAD CFD açık değil" der.
"""
from __future__ import annotations

import importlib.util
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
if "--repo" in sys.argv[:-1]:
    REPO = Path(sys.argv[sys.argv.index("--repo") + 1]).resolve()


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    sys.modules[name] = m
    spec.loader.exec_module(m)
    return m


def catalog_path() -> Path:
    env = os.environ.get("MIHAD_CFD_GUI_DIR")
    gui = Path(env) if env else REPO / "bilesenler" / "oscar" / "GUI"
    return gui / "foamstudio" / "core" / "live_catalog.py"


def _base():
    """mihad-canli köprüsünü workbench kataloğu yerine CFD kataloğuyla yükler."""
    cat = _load("_mihad_cfd_live_catalog", catalog_path())
    # mihad_mcp_kopru, içe aktarırken workbench.core.mcp_live_catalog ister: yerine CFD kataloğunu koy
    import types
    pkg_wb = sys.modules.setdefault("workbench", types.ModuleType("workbench"))
    pkg_core = sys.modules.setdefault("workbench.core", types.ModuleType("workbench.core"))
    saved = sys.modules.get("workbench.core.mcp_live_catalog")
    sys.modules["workbench.core.mcp_live_catalog"] = cat
    pkg_core.mcp_live_catalog = cat
    pkg_wb.core = pkg_core
    try:
        k = _load("_mihad_cfd_kopru_base", HERE.parent / "mihad_canli" / "mihad_mcp_kopru.py")
    finally:
        if saved is not None:
            sys.modules["workbench.core.mcp_live_catalog"] = saved
    k.cat = cat
    k.NOT_RUNNING = ("MiHAD CFD açık değil: Workbench'te çözüm kurulum hücresine (ör. C1) sağ tık > Düzenle ile ya da "
                     "FoamStudio.bat ile MiHAD CFD penceresini açın ve tekrar deneyin. Pencere açılınca köprü "
                     "kendiliğinden bağlanır.")
    k.CUT = "MiHAD CFD bağlantısı bu çağrı sırasında kesildi: pencereyi kontrol edip tekrar deneyin"

    def log(*a):
        print("[mihad-cfd-kopru]", *a, file=sys.stderr, flush=True)
    k.log = log
    return k


def main(argv=None):
    k = _base()
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--list-instances" in argv:
        import json
        inst = []
        for r, p in k.live_records(0.5):
            p[0].close()
            inst.append({x: r.get(x) for x in ("instance", "pid", "host", "port", "title", "case", "activated_ms",
                                                "dirty", "busy")})
        print(json.dumps({"instances": inst, "discovery_dir": str(k.cat.discovery_dir()),
                          "tools": len(k.cat.all_tools())}, ensure_ascii=False))
        return 0
    return k.main(argv)


if __name__ == "__main__":
    sys.exit(main())
