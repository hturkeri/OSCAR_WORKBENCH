"""polyMesher MCP sunucusu giriş betiği.

Kullanım (Windows):
  .venv\\Scripts\\python.exe -I mcp_servers\\polymesher\\run_polymesher_mcp.py --repo <depo>          (stdio sunucu)
  ... run_polymesher_mcp.py --selftest                                                               (kurulum denetimi)
  ... run_polymesher_mcp.py --runner <iş klasörü>                                                    (iç kullanım)
  ... run_polymesher_mcp.py --worker <tür> ...                                                       (iç kullanım)

`-I` ile çalıştırıldığında geçerli klasör sys.path'e girmez; paket klasörü burada eklenir.
"""
import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

from polymesher_mcp.__main__ import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
