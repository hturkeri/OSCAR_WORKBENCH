#!/usr/bin/env bash
# Builds FoamStudio-Setup-<ver>.exe on Linux (Ubuntu): per-user NSIS installer that bundles a
# relocatable Windows CPython 3.12 + all wheels.  Needs: nsis, gcc-mingw-w64-x86-64, python3/pip.
# Usage: installer/build_installer.sh /path/to/cpython-3.12.*-x86_64-pc-windows-msvc-install_only_stripped.tar.gz
# (python-build-standalone release asset from github.com/astral-sh/python-build-standalone)
set -euo pipefail
SRC="$(cd "$(dirname "$0")/.." && pwd)"
TAR="${1:?path to the python-build-standalone Windows tarball}"
B="$SRC/build/installer"
rm -rf "$B" && mkdir -p "$B/payload" "$B/wheels"
tar xzf "$TAR" -C "$B/payload"                                    # -> payload/python
pip download -q --platform win_amd64 --python-version 3.12 --implementation cp --abi cp312 \
    --only-binary=:all: -d "$B/wheels" -r "$SRC/requirements.txt"
pip install -q --no-deps --no-compile --target "$B/payload/python/Lib/site-packages" \
    --platform win_amd64 --python-version 3.12 --implementation cp --abi cp312 \
    --only-binary=:all: "$B"/wheels/*.whl
# trim what FoamStudio does not need
P="$B/payload/python"
rm -rf "$P"/{include,libs,tcl,Scripts} "$P"/Lib/{test,idlelib,tkinter,turtledemo,ensurepip} \
       "$P"/DLLs/_tkinter.pyd "$P"/DLLs/tcl*.dll "$P"/DLLs/tk*.dll "$P"/Lib/site-packages/pip* \
       "$P"/Lib/site-packages/bin "$P"/Lib/site-packages/PySide6/{qml,examples,glue,scripts,typesystems,include}
rm -f "$P"/Lib/site-packages/PySide6/*.exe
rm -rf "$P"/Lib/site-packages/numpy/tests "$P"/Lib/site-packages/numpy/*/tests "$P"/Lib/site-packages/matplotlib/tests
# application
mkdir -p "$B/payload/app"
cp -r "$SRC/foamstudio" "$SRC/run_foamstudio.py" "$SRC/README_TR.md" "$SRC/docs" "$B/payload/app/"
cp "$SRC/installer/foamstudio.ico" "$B/payload/app/"
find "$B/payload" -name __pycache__ -prune -exec rm -rf {} +
# launcher FoamStudio.exe (icon + starts python\pythonw.exe app\run_foamstudio.py)
( cd "$B" && printf '1 ICON "%s"\n' "$SRC/installer/foamstudio.ico" > res.rc &&
  x86_64-w64-mingw32-windres res.rc -O coff -o res.o &&
  x86_64-w64-mingw32-gcc -O2 -municode -mwindows -static -o payload/FoamStudio.exe \
      "$SRC/installer/launcher.c" res.o )
cp "$SRC/installer/installer.nsi" "$B/"
( cd "$B" && makensis -V2 installer.nsi )
ls -la "$B"/FoamStudio-Setup-*.exe
