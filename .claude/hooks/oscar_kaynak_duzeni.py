#!/usr/bin/env python3
"""Claude Code PostToolUse kancası: bilesenler/oscar_private/src altında bir dosya yazılınca / düzenlenince kaynak
düzeni denetleyicisini (bilesenler/oscar_private/tests/kaynak_duzeni.py) koşar. İhlal varsa çıktıyı stderr'e yazar ve
2 ile çıkar: Claude Code bunu ajana geri bildirir, ajan dosyayı doğru kategoriye taşır (docs/KAYNAK_DUZENI.md).
Başka dosyalarda hiçbir şey yapmaz. Yalnız Python standart kütüphanesi."""
import json
import os
import subprocess
import sys

try:
    veri = json.load(sys.stdin)
except ValueError:
    sys.exit(0)
girdi = veri.get("tool_input") or {}
yol = (girdi.get("file_path") or girdi.get("notebook_path") or "").replace("\\", "/")
if "bilesenler/oscar_private/src/" not in yol and not yol.endswith("bilesenler/oscar_private/docs/kaynak_duzeni.json"):
    sys.exit(0)
kok = os.environ.get("CLAUDE_PROJECT_DIR") or os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
betik = os.path.join(kok, "bilesenler", "oscar_private", "tests", "kaynak_duzeni.py")
if not os.path.isfile(betik):
    sys.exit(0)
r = subprocess.run([sys.executable, "-B", betik, "--sessiz"], capture_output=True, text=True, encoding="utf-8")
if r.returncode == 1:
    sys.stderr.write(r.stdout + r.stderr)
    sys.stderr.write("\nOSCAR Private kaynak düzeni ihlali: .claude/skills/oscar-private-kaynak-duzeni/SKILL.md adımlarıyla "
                     "düzeltin (dosyayı doğru kategoriye taşıyın ya da bağımlılığı tersine çevirin).\n")
    sys.exit(2)
sys.exit(0)
