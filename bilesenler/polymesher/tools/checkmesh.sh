#!/bin/bash
# OpenFOAM checkMesh harness for a case written by polyMesher.
# usage: tools/checkmesh.sh <caseDir> [extra checkMesh options]
# Adds a minimal system/controlDict, fvSchemes, fvSolution when missing (existing files are never overwritten),
# runs   checkMesh -allGeometry -allTopology   and prints the report; the full log is kept in <caseDir>/checkMesh.log.
# Environment: Ubuntu package "openfoam" (v1912): . /usr/share/openfoam/etc/bashrc  (override with $FOAM_BASHRC).
# Exit status: 0 = "Mesh OK.", 1 = checkMesh reported failed checks, 2 = could not run.
case_=$1
[ -n "$case_" ] && [ -d "$case_/constant/polyMesh" ] || { echo "usage: $0 <caseDir> (needs constant/polyMesh)" >&2; exit 2; }
shift
BASHRC=${FOAM_BASHRC:-/usr/share/openfoam/etc/bashrc}
# always source: /usr/bin/checkMesh is on PATH without the environment, which then fails on the etc/controlDict lookup
if [ -f "$BASHRC" ]; then . "$BASHRC" >/dev/null 2>&1
elif ! command -v checkMesh >/dev/null 2>&1; then echo "OpenFOAM environment $BASHRC not found" >&2; exit 2; fi
mkdir -p "$case_/system"
hdr() { printf 'FoamFile\n{\n    version 2.0;\n    format ascii;\n    class dictionary;\n    object %s;\n}\n' "$1"; }
[ -f "$case_/system/controlDict" ] || { hdr controlDict; cat <<'EOT'
application     checkMesh;
startFrom       startTime;
startTime       0;
stopAt          endTime;
endTime         1;
deltaT          1;
writeControl    timeStep;
writeInterval   1;
EOT
} > "$case_/system/controlDict"
[ -f "$case_/system/fvSchemes" ] || { hdr fvSchemes; cat <<'EOT'
ddtSchemes { default steadyState; }
gradSchemes { default Gauss linear; }
divSchemes { default none; }
laplacianSchemes { default Gauss linear corrected; }
interpolationSchemes { default linear; }
snGradSchemes { default corrected; }
EOT
} > "$case_/system/fvSchemes"
[ -f "$case_/system/fvSolution" ] || { hdr fvSolution; echo 'solvers {}'; } > "$case_/system/fvSolution"
log="$case_/checkMesh.log"
checkMesh -case "$case_" -allGeometry -allTopology "$@" > "$log" 2>&1
rc=$?
# the report starts after "Create polyMesh"/"Mesh stats"; drop the banner and the fatal-trap preamble
sed -n '/^Create polyMesh\|^Mesh stats\|^Checking\|^FOAM FATAL/,$p' "$log" | grep -v '^\(Time\|Exec\|Date\|Host\|PID\|Case\|nProcs\|I/O\|fileModif\|allowSys\|trapFpe\) *[:=]' \
    | sed -n '/^Mesh stats/,$p'
grep -q "^Mesh OK" "$log" && exit 0
[ $rc -ne 0 ] && grep -q "FOAM FATAL" "$log" && exit 2
exit 1
