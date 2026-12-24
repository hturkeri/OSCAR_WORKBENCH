"""Compare the released executable and both modes on identical, fresh inputs."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / "review15"))
import pm_gate


def measure(exe, cfg, src, mode):
    with tempfile.TemporaryDirectory() as temp:
        wd = Path(temp)
        shutil.copy2(src, wd / src.name)
        (wd / "mesh.cfg").write_text(cfg, encoding="ascii")
        env = dict(os.environ, PATH=str(ROOT) + os.pathsep + os.environ["PATH"])
        out = subprocess.run([str(exe), "mesh.cfg"], cwd=wd, env=env, stdout=subprocess.PIPE,
                             stderr=subprocess.STDOUT, timeout=120).stdout.decode("utf8","replace")
        case = wd / re.search(r"^output openfoam (\S+)", cfg, re.M)[1]
        assert "RESULT: mesh valid" in out, out[-500:]
        if mode == "off":
            assert out.count('"status":"disabled"') >= 2
        if mode == "on":
            assert "[QUALITY finish]" in out
        r = pm_gate.check(case, wd / "audit")
        assert r["status"] != "ERROR", r["reasons"]
        return dict(status=r["status"], sha256=r["sha256"], metrics=r["metrics"],
                    sets={k:v["count"] for k,v in r["sets"].items()})


def main():
    old = ROOT / "polyMesher_v33.6_yedek.exe"
    new = HERE / "build/polyMesher.exe"
    result = {}
    for name in ("box", "boru_first"):
        path = ROOT / "review15/run" / (name + ".cfg")
        text = path.read_text(encoding="ascii", errors="ignore") + "\nthreads 2\ntetThreads 1\n"
        src = path.parent / re.search(r"^geometry (\S+)", text, re.M)[1]
        result[name] = {}
        for mode in ("previous", "off", "on"):
            cfg = text + ("reviewQuality off\n" if mode == "off" else "")
            r = measure(old if mode == "previous" else new, cfg, src, mode)
            result[name][mode] = r
            print(name, mode, r["status"], r["sets"], r["sha256"][:12], flush=True)
        assert result[name]["on"]["status"] == "PASS"
    folder = HERE / "results"
    folder.mkdir(exist_ok=True)
    (folder / "comparison.json").write_text(json.dumps(result, indent=2), encoding="utf8")


if __name__ == "__main__":
    main()
