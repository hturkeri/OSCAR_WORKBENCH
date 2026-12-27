#!/bin/bash
# Source after OpenFOAM's etc/bashrc, or use "bash env.sh tool ..." to
# verify a Python runner's inherited PATH without altering the parent shell.
if [[ ${WM_PROJECT_VERSION:-} != v2106 && ${WM_PROJECT_VERSION:-} != 2106 ]] ||
   [[ ${FOAM_API:-2106} != 2106 || ${WM_PROJECT_DIR:-} != /* || ! ${WM_OPTIONS:-} =~ ^[[:alnum:]_+-]+$ ]]; then
    echo "OSCAR requires the OpenCFD OpenFOAM v2106 environment." >&2
    return 1 2>/dev/null || exit 1
fi
FGM_PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)" || { return 1 2>/dev/null || exit 1; }
if ! python3 -B - "$FGM_PROJECT_DIR/.." "$WM_PROJECT_DIR" <<'PY'
import sys
sys.path.insert(0, sys.argv[1])
from oscar_version import require_v2106
require_v2106(sys.argv[2])
PY
then
    echo "OSCAR requires a verified OpenFOAM v2106 root." >&2
    return 1 2>/dev/null || exit 1
fi
if [[ ! ${FOAM_APPBIN:-} -ef "$WM_PROJECT_DIR/platforms/$WM_OPTIONS/bin" ||
      ! ${FOAM_LIBBIN:-} -ef "$WM_PROJECT_DIR/platforms/$WM_OPTIONS/lib" ]]; then
    echo "OSCAR requires FOAM_APPBIN and FOAM_LIBBIN from the active v2106 root." >&2
    return 1 2>/dev/null || exit 1
fi

oscar_require_tools() {
    local tool expected found
    for tool in "$@"; do
        case "$tool" in
            blockMesh|checkMesh|topoSet|decomposePar|reconstructPar|rhoSimpleFoam|chtMultiRegionSimpleFoam|chtMultiRegionFoam|simpleFoam) expected="$FOAM_APPBIN/$tool" ;;
            *) expected="$FGM_PROJECT_DIR/platforms/$WM_OPTIONS/bin/$tool" ;;
        esac
        found=$(command -v "$tool") || found=
        if [[ ! -x "$expected" || ! "$found" -ef "$expected" ]]; then
            echo "OSCAR requires the v2106 tool $expected. Check PATH and source env.sh." >&2
            return 1
        fi
    done
}

if [[ ${BASH_SOURCE[0]} == "$0" ]]; then
    oscar_require_tools "$@" || exit 1
else
    export PATH="$FGM_PROJECT_DIR/platforms/$WM_OPTIONS/bin:$FOAM_APPBIN:$PATH"
    export LD_LIBRARY_PATH="$FGM_PROJECT_DIR/platforms/$WM_OPTIONS/lib:$FOAM_LIBBIN${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
fi
