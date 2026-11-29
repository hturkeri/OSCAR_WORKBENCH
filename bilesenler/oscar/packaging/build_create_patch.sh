#!/usr/bin/env bash
# Source a compatible v2106 MinGW build environment before running this script.
set -eo pipefail
: "${WM_PROJECT_DIR:?Source OpenFOAM v2106 MinGW environment first}"
: "${FOAM_LIBBIN:?OpenFOAM libraries are required}"
if [[ "$WM_COMPILER" != Mingw || "$WM_PROJECT_VERSION" != v2106 ]]; then
    echo 'Requires the v2106 MinGW cross-build environment' >&2; exit 1
fi
repo=$(cd "$(dirname "$0")/.." && pwd)
python3 - "$repo" <<'PY'
from pathlib import Path
import sys, tarfile
root=Path(sys.argv[1]);out=root/'build/createPatch-source';out.mkdir(parents=True,exist_ok=True)
with tarfile.open(root/'openfoam/sources/OpenFOAM-v2106-sources.tar.gz') as tar:
    for m in tar.getmembers():
        marker='/applications/utilities/mesh/manipulation/createPatch/'
        if marker in m.name and m.isfile():
            relative=m.name.split(marker,1)[1]
            if relative not in ('createPatch.C','Make/files','Make/options'):continue
            dst=out/relative;dst.parent.mkdir(parents=True,exist_ok=True);dst.write_bytes(tar.extractfile(m).read())
p=out/'Make/files';p.write_text(p.read_text().replace('$(FOAM_APPBIN)','$(FOAM_USER_APPBIN)'))
PY
export FOAM_USER_APPBIN="$repo/build/createPatch-bin"
mkdir -p "$FOAM_USER_APPBIN"
wmake -j 4 "$repo/build/createPatch-source"
cp "$FOAM_USER_APPBIN/createPatch.exe" "$repo/openfoam/bin/createPatch.exe"
echo 'Rebuilt openfoam/bin/createPatch.exe from bundled upstream v2106 source'
