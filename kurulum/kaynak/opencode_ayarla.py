"""MiHAD Workbench kurulumu: opencode MCP yapilandirmasi ve kurulum sinamasi (yalniz standart kutuphane).

Kurulum sihirbazi bunu gomulu Python ile calistirir:
    python\\python.exe -I araclar\\opencode_ayarla.py            -> <kurulum>\\opencode.json yazar
    python\\python.exe -I araclar\\opencode_ayarla.py --sina     -> ayrica uc MCP sunucusunu el sikismayla sinar
    python\\python.exe -I araclar\\opencode_ayarla.py --genel    -> ayrica %USERPROFILE%\\.config\\opencode\\opencode.json'a
                                                                 (varsa korunarak) ekler: opencode her klasorde gorur
Sonuc: logs\\opencode_kurulum.txt
"""
import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

KOK = Path(__file__).resolve().parent.parent
PY = KOK / "python" / "python.exe"
GUNLUK = KOK / "logs" / "opencode_kurulum.txt"
CMD = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "cmd.exe"


def sunucular() -> dict:
    kok = str(KOK)
    return {
        "workbench": {"type": "local",
                      "command": [str(PY), "-I", str(KOK / "mcp_servers/workbench/run_workbench_mcp.py"), "--repo", kok],
                      "timeout": {"startup": 30000, "execution": 600000}},
        "polymesher": {"type": "local",
                       "command": [str(PY), "-I", str(KOK / "mcp_servers/polymesher/run_polymesher_mcp.py"), "--repo", kok],
                       "timeout": {"startup": 30000, "execution": 600000}},
        "mitcad": {"type": "local",
                   "command": [str(CMD), "/d", "/c", str(KOK / "bilesenler/mitcad/mitcad_mcp_sunucu.bat")],
                   "environment": {"MITCAD_MCP_KIP": "connect"},
                   "timeout": {"startup": 60000, "execution": 600000}},
    }


def yorumsuz(metin: str) -> str:
    out, i, n, dizgi = [], 0, len(metin), False
    while i < n:
        c = metin[i]
        if dizgi:
            out.append(c)
            if c == "\\" and i + 1 < n:
                out.append(metin[i + 1])
                i += 2
                continue
            dizgi = c != '"'
            i += 1
        elif c == '"':
            dizgi = True
            out.append(c)
            i += 1
        elif metin.startswith("//", i):
            j = metin.find("\n", i)
            i = n if j < 0 else j
        elif metin.startswith("/*", i):
            j = metin.find("*/", i + 2)
            i = n if j < 0 else j + 2
        else:
            out.append(c)
            i += 1
    return "".join(out)


def yaz(yol: Path, birlestir: bool) -> str:
    veri = {}
    if birlestir and yol.exists():
        metin = yol.read_text(encoding="utf-8")
        try:
            veri = json.loads(yorumsuz(metin))
        except ValueError:
            return f"ATLANDI {yol}: ayristirilamadi (elle ekleyin)"
        yol.with_suffix(yol.suffix + ".yedek").write_text(metin, encoding="utf-8")
    veri.setdefault("$schema", "https://opencode.ai/config.json")
    mcp = veri.setdefault("mcp", {})
    hedef = mcp.setdefault("servers", {})
    hedef.update(sunucular())
    yol.parent.mkdir(parents=True, exist_ok=True)
    yol.write_text(json.dumps(veri, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return f"YAZILDI {yol}"


def el_sikis(ad: str, ayar: dict, bekle: float = 40.0) -> str:
    ortam = dict(os.environ)
    ortam.update(ayar.get("environment", {}))
    if ad == "mitcad":
        ortam["MITCAD_MCP_KIP"] = "workspace"  # sinama arayuzsuz: acik MitCad penceresi gerekmez
    istek = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize",
         "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "kurulum", "version": "1"}}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
    ]
    try:
        p = subprocess.Popen(ayar["command"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                             cwd=str(KOK), env=ortam, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except OSError as e:
        return f"{ad}: BASLATILAMADI ({e})"
    try:
        for m in istek:
            p.stdin.write((json.dumps(m) + "\n").encode("utf-8"))
        p.stdin.flush()
        bas, araclar = time.time(), None
        while time.time() - bas < bekle:
            satir = p.stdout.readline()
            if not satir:
                break
            try:
                m = json.loads(satir)
            except ValueError:
                continue
            if m.get("id") == 2:
                araclar = len(m.get("result", {}).get("tools", []))
                break
        return f"{ad}: TAMAM ({araclar} arac)" if araclar else f"{ad}: YANIT YOK"
    finally:
        try:
            p.stdin.close()
        except OSError:
            pass
        try:
            p.wait(timeout=5)
        except subprocess.TimeoutExpired:
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], capture_output=True)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--sina", action="store_true")
    ap.add_argument("--genel", action="store_true")
    a = ap.parse_args()
    satirlar = [time.strftime("%Y-%m-%d %H:%M:%S") + f"  kok={KOK}", yaz(KOK / "opencode.json", birlestir=False)]
    if a.genel:
        satirlar.append(yaz(Path.home() / ".config" / "opencode" / "opencode.json", birlestir=True))
    rc = 0
    if a.sina:
        for ad, ayar in sunucular().items():
            s = el_sikis(ad, ayar)
            satirlar.append(s)
            if "TAMAM" not in s:
                rc = 1
    GUNLUK.parent.mkdir(parents=True, exist_ok=True)
    with GUNLUK.open("a", encoding="utf-8") as f:
        f.write("\n".join(satirlar) + "\n")
    print("\n".join(satirlar))
    return rc


if __name__ == "__main__":
    sys.exit(main())
