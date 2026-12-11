"""Sahte araç (polyMesher / OpenFOAM çözücüsü) — detjob ve canlı izleme testleri için (CANLI_IZLEME_PLAN §9).

Kullanım:
  python fake_tool.py --mesh <cfg> [--delay S] [--fail] [--spawn-child] [--cp1254]
  python fake_tool.py <cfg>                       (polyMesher gibi; gecikme FAKE_TOOL_DELAY, hata FAKE_TOOL_FAIL=1)
  python fake_tool.py --list|--tessellate <step> [...]   (yüz listesi)
  python fake_tool.py --solver -case <dir> [--iters N] [--delay S] [--write-interval K] [--ignore-stop]
                      [--fail] [--spawn-child] [--start-time T]
  python fake_tool.py --util <ad> [-case <dir>] [--delay S] [--fail]   (decomposePar / reconstructPar benzeri)
  python fake_tool.py --sleep S                   (yalnız bekler)
Ortak: --spawn-child torun süreç başlatır (pid'i --pid-file'a ya da <cwd>/fake_grandchild.pid'e yazar);
FAKE_TOOL_DELAY / FAKE_TOOL_FAIL / FAKE_TOOL_ITERS / FAKE_TOOL_IGNORE_STOP ortam değişkenleri varsayılanları değiştirir.
Yalnız standart kütüphane.
"""
from __future__ import annotations

import os
import re
import subprocess
import sys
import time
from pathlib import Path

FACES = ["BBOX 0 0 0 50 50 100", "VOLUME 1 196350.0", "FACE 1 plane 1963 0 0 0 Inlet",
         "FACE 2 plane 1963 0 0 100 Outlet", "FACE 3 cylinder 15700 0 0 50 Wall"]


def out(text) -> None:
    if isinstance(text, bytes):
        sys.stdout.buffer.write(text + b"\n")
    else:
        sys.stdout.buffer.write(text.encode("utf-8") + b"\n")
    sys.stdout.buffer.flush()


def opt(args, name, default=None):
    if name in args:
        i = args.index(name)
        if i + 1 < len(args):
            return args[i + 1]
    return default


def spawn_child(args) -> None:
    pid_file = opt(args, "--pid-file") or str(Path.cwd() / "fake_grandchild.pid")
    p = subprocess.Popen([sys.executable, "-c", "import time\nwhile True: time.sleep(0.2)"],
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    Path(pid_file).write_text(str(p.pid), encoding="utf-8")


def write_polymesh(case: Path, n_cells: int = 6200) -> None:
    d = case / "constant" / "polyMesh"
    d.mkdir(parents=True, exist_ok=True)
    patches = [("Inlet", "patch", 10), ("Outlet", "patch", 10), ("walls", "wall", 50)]
    n_int = 3 * n_cells
    n_faces = n_int + sum(n for _, _, n in patches)
    hdr = ('FoamFile\n{\n    version     2.0;\n    format      ascii;\n    class       %s;\n'
           '    note        "nPoints:%d  nCells:%d  nFaces:%d  nInternalFaces:%d";\n'
           '    location    "constant/polyMesh";\n    object      %s;\n}\n\n')
    for name, cls in (("owner", "labelList"), ("neighbour", "labelList"), ("faces", "faceCompactList"),
                      ("points", "vectorField")):
        (d / name).write_text(hdr % (cls, n_cells + 1, n_cells, n_faces, n_int, name) + "0\n(\n)\n", encoding="utf-8")
    body = ['FoamFile\n{\n    version     2.0;\n    format      ascii;\n    class       polyBoundaryMesh;\n'
            '    location    "constant/polyMesh";\n    object      boundary;\n}\n\n', f"{len(patches)}\n(\n"]
    start = n_int
    for name, t, nf in patches:
        body.append(f"    {name}\n    {{\n        type            {t};\n        nFaces          {nf};\n"
                    f"        startFace       {start};\n    }}\n")
        start += nf
    body.append(")\n")
    (d / "boundary").write_text("".join(body), encoding="utf-8")


def run_mesh(cfg: str, args) -> int:
    delay = float(opt(args, "--delay", os.environ.get("FAKE_TOOL_DELAY", "0.05")))
    fail = "--fail" in args or os.environ.get("FAKE_TOOL_FAIL") == "1"
    if "--spawn-child" in args:
        spawn_child(args)
    text = ""
    try:
        text = Path(cfg).read_text(encoding="utf-8", errors="replace")
    except OSError:
        pass
    m = re.search(r"^output openfoam (\S+)", text, re.M)
    case = Path(m.group(1)) if m else Path("foamCase")
    names = ["Geometri okunuyor", "Yüzey ağı", "Özellik kenarları", "Sınır katmanı", "Tetrahedral hacim",
             "Polihedral dönüşüm", "Yazma"]
    out(f"polyMesher (sahte) cfg={cfg}")
    for i, n in enumerate(names, 1):
        out(f"[STAGE] S{i} begin")
        out(f"[{i}] {n}")
        if i == 4:
            out("[BL] katman=1 kalinlik=0.1 hucre=1200")
            out("[BL] katman=2 kalinlik=0.12 hucre=1200")
        if i == 5:
            out("[TETQ] metric=radius_ratio yon=high min=0.310 max=0.99 esik=0.1 esik_alti=0")
        if i == 6:
            out("[POLYQ] metric=orthogonal_quality yon=high min=0.215 esik=0.1 esik_alti=0")
        if "--cp1254" in args and i == 2:
            out("Türkçe çıktı ğüşıöç".encode("cp1254"))
        time.sleep(delay)
        out(f"[STAGE] S{i} end")
        if fail and i == 5:
            out("RESULT: mesh invalid: 3 negative volumes")
            return 1
    write_polymesh(case)
    f = re.search(r"^output fluent (\S+)", text, re.M)
    if f:
        Path(f.group(1)).parent.mkdir(parents=True, exist_ok=True)
        Path(f.group(1)).write_text("(0 fake)")
    out("points 5000 faces 20000 (internal 18000) cells 6200")
    out("non-orthogonality max 55.25 avg 12.5")
    out("skewness max 1.75")
    out("RESULT: mesh valid, all quality limits met")
    return 0


def run_solver(args) -> int:
    case = Path(opt(args, "-case", "."))
    iters = int(opt(args, "--iters", os.environ.get("FAKE_TOOL_ITERS", "20")))
    delay = float(opt(args, "--delay", os.environ.get("FAKE_TOOL_DELAY", "0.05")))
    wint = int(opt(args, "--write-interval", "5"))
    t0 = int(float(opt(args, "--start-time", "0")))
    ignore = "--ignore-stop" in args or os.environ.get("FAKE_TOOL_IGNORE_STOP") == "1"
    fail = "--fail" in args or os.environ.get("FAKE_TOOL_FAIL") == "1"
    if "--spawn-child" in args:
        spawn_child(args)
    stop = case / "foamstudio.stop"
    start = time.monotonic()

    def write_time(t):
        d = case / str(t)
        d.mkdir(parents=True, exist_ok=True)
        for fld in ("U", "p"):
            (d / fld).write_text(f"// sahte alan {fld} t={t}\n", encoding="utf-8")
    out("/*---------------------------------------------------------------------------*\\")
    out("Starting time loop")
    out("")
    for k in range(1, iters + 1):
        t = t0 + k
        out(f"Time = {t}")
        out("")
        out(f"smoothSolver:  Solving for Ux, Initial residual = {1.0 / (k + 1):.6g}, Final residual = 1e-06, "
            "No Iterations 3")
        out(f"smoothSolver:  Solving for Uy, Initial residual = {0.5 / (k + 1):.6g}, Final residual = 1e-06, "
            "No Iterations 3")
        out(f"GAMG:  Solving for p, Initial residual = {0.8 / (k + 1):.6g}, Final residual = 1e-05, "
            "No Iterations 7")
        out(f"forceCoeffs forceCoeffs1 write:")
        out(f"    Cd = {0.3 + 0.01 / k:.6g}")
        out(f"    Cl = {0.1 + 0.02 / k:.6g}")
        out(f"ExecutionTime = {time.monotonic() - start:.2f} s  ClockTime = {int(time.monotonic() - start)} s")
        out("")
        if fail and k == max(1, iters // 2):
            out("--> FOAM FATAL ERROR: sahte hata")
            return 1
        if k % wint == 0:
            write_time(t)
        if stop.exists() and not ignore:
            out("foamstudioStop: stop dosyası görüldü -> writeNow")
            write_time(t)
            out("End")
            return 0
        time.sleep(delay)
    write_time(t0 + iters)
    out("End")
    return 0


def run_util(args) -> int:
    name = opt(args, "--util", "util")
    delay = float(opt(args, "--delay", os.environ.get("FAKE_TOOL_DELAY", "0.05")))
    out(f"{name} (sahte) başlıyor")
    for i in range(3):
        out(f"{name}: adım {i + 1}")
        time.sleep(delay)
    if "--fail" in args:
        out(f"{name}: HATA")
        return 1
    out(f"{name}: End")
    return 0


def main(argv) -> int:
    args = list(argv)
    if not args:
        out("kullanım: fake_tool.py --mesh <cfg> | --solver -case <dir> | --util <ad>")
        return 2
    if args[0] == "--version":      # v33.6 öncesi exe gibi: sürüm bilgisi yok (mesher_version -> None), ağ koşusu başlatma
        return 1
    if args[0] in ("--list", "--tessellate"):
        for l in FACES:
            out(l)
        if args[0] == "--tessellate" and len(args) >= 3:
            Path(args[2]).write_text("# sahte vtk\n", encoding="utf-8")
        return 0
    if args[0] == "--sleep":
        time.sleep(float(args[1]))
        return 0
    if "--solver" in args:
        return run_solver(args)
    if "--util" in args:
        return run_util(args)
    if "--mesh" in args:
        return run_mesh(opt(args, "--mesh", ""), args)
    return run_mesh(args[0], args)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
