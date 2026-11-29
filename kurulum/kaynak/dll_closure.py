"""persistCAD exe'lerinin MSYS2 clang64 DLL kapanışını bin/'e, Qt eklentilerini bin/<eklenti>/ altına kopyalar.
Kullanım: python dll_closure.py <clang64 kökü> <persistcad/bin>"""
import shutil, subprocess, sys
from pathlib import Path

clang, bindir = Path(sys.argv[1]), Path(sys.argv[2])
src = clang / "bin"
avail = {p.name.lower(): p for p in src.glob("*.dll")}

def deps(f):
    out = subprocess.run(["x86_64-w64-mingw32-objdump", "-p", str(f)], capture_output=True, text=True).stdout
    return [l.split("DLL Name:")[1].strip() for l in out.splitlines() if "DLL Name:" in l]

plugins = []
pq = clang / "share" / "qt6" / "plugins"
for sub, pat in (("platforms", "qwindows.dll"), ("styles", "*.dll"), ("imageformats", "*.dll"),
                 ("iconengines", "*.dll"), ("tls", "*.dll")):
    for p in (pq / sub).glob(pat):
        dst = bindir / sub / p.name
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(p, dst)
        plugins.append(dst)

todo = list(bindir.glob("*.exe")) + plugins
seen, copied = set(), []
while todo:
    f = todo.pop()
    for d in deps(f):
        k = d.lower()
        if k in seen:
            continue
        seen.add(k)
        if k in avail:
            dst = bindir / avail[k].name
            if not dst.exists():
                shutil.copy2(avail[k], dst)
                copied.append(dst.name)
            todo.append(dst)
print(len(copied), "DLL kopyalandı;", len(plugins), "Qt eklentisi")
missing = sorted(k for k in seen if k not in avail and not (bindir / k).exists())
print("sistem/eksik (kontrol):", " ".join(missing))
