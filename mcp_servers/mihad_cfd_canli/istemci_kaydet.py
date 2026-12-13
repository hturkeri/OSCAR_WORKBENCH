#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""MiHAD CFD canlı MCP köprüsünü (mihad-cfd-canli) Claude Code, Claude masaüstü, Codex ve opencode yapılandırmalarına kaydeder.

Workbench MCP sunucusunun kayıt aracını (mcp_servers/workbench/istemci_kaydet.py) sunucu adı ``mihad-cfd-canli`` ve
köprü komutuyla kullanır; diğer girdiler korunur, değişen dosyanın önce .bak yedeği alınır, ikinci çalıştırma dosyayı
değiştirmez.

    python -I istemci_kaydet.py --client {claude,claude-desktop,codex,codex-global,opencode}
        --python ABS --repo ABS [--opencode-format v1|v2|auto] [--dry-run]

Kaydedilen komut: ``<python> -I <repo>/mcp_servers/mihad_cfd_canli/cfd_mcp_kopru.py --repo <repo>``.
"""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SERVER_NAME = "mihad-cfd-canli"


def _base():
    spec = importlib.util.spec_from_file_location("_wb_istemci_kaydet", HERE.parent / "workbench" / "istemci_kaydet.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    m.SERVER_NAME = SERVER_NAME
    # köprü yalnız keşif klasörünü okur (LOCALAPPDATA altında); Codex beyaz listesi buna göre
    m.CODEX_ENV_VARS = ["MIHAD_CFD_MCP_DISCOVERY_DIR", "LOCALAPPDATA", "APPDATA", "XDG_CACHE_HOME"]
    return m


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--script" not in argv:
        argv += ["--script", str(HERE / "cfd_mcp_kopru.py")]
    return _base().main(argv)


if __name__ == "__main__":
    sys.exit(main())
