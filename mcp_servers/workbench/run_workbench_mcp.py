"""MiHAD MCP sunucusu giriş betiği.

Kullanım (Windows):
  .venv\\Scripts\\python.exe -I mcp_servers\\workbench\\run_workbench_mcp.py --repo <depo>        (stdio sunucu)
  ... run_workbench_mcp.py --selftest --repo <depo>                                              (kurulum denetimi)
  ... run_workbench_mcp.py --job <iş klasörü> --repo <depo>                                       (iç kullanım: güncelleme işçisi)
  ... run_workbench_mcp.py --version

`-I` ile çalıştırıldığında geçerli klasör sys.path'e girmez; paket klasörü burada eklenir.
"""
import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

from workbench_mcp.__main__ import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
