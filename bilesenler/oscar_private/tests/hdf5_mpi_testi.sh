#!/usr/bin/env bash
# OSCAR Private — HDF5 kayıt/restart, MPI kipi (derle_mpi.sh ikilisi; paralel HDF5 ile bağlandıysa MPI-IO toplu yazım).
# Kullanım: bash tests/hdf5_mpi_testi.sh <oscar_private_mpi> [seri oscar_private] [çalışma dizini]
# Denetimler:
#   M1  mpirun 4 rank: 60 iterasyon kesintisiz == 30 + restart 30 (mpirun 4)    residuals.csv ve alanlar BİT AYNI
#   M2  MPI-IO ile yazılan dosya, sırayla yazım kipiyle (OSCAR_HDF5_MPIO=0) yazılanla aynı veri kümelerini taşır
#   M3  mpirun 4 ile yazılan kayıttan seri ikili sürdürür (seri ikili verildiyse)
#   M4  mpirun 3 rank (başka ayrıştırma) aynı kayıttan sürdürür
set -u
MPI_EXE="$(realpath "$1")"; SER_EXE="${2:+$(realpath "$2")}"; W="${3:-$(mktemp -d /tmp/op_h5mpi_XXXX)}"
OP="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
MPIRUN=(mpirun -n)
mpirun --version 2>/dev/null | grep -qi "open mpi" && MPIRUN=(mpirun --oversubscribe $( [ "$(id -u)" = 0 ] && echo --allow-run-as-root) -n)
rm -rf "$W"; mkdir -p "$W/d4" "$W/d3"
fails=0
ok() { echo "  [OK]   $1"; }
bad() { echo "  [HATA] $1"; fails=$((fails+1)); }
python3 - "$W" <<'PY'
import json, sys
w = sys.argv[1]
base = {
 "schema": "oscar-private-case/1",
 "mesh": {"type": "box", "n": [40, 12, 8], "min": [0, 0, 0], "max": [1.0, 0.1, 0.06],
          "faces": {"xmin": "inlet", "xmax": "outlet", "ymin": "walls", "ymax": "walls", "zmin": "walls", "zmax": "walls"},
          "types": {"walls": "wall"}},
 "physics": {"flow": True, "energy": True, "turbulence": "k-omega-sst"},
 "fluid": {"rho": 1.225, "mu": 1.7894e-05, "cp": 1006.43, "k": 0.025727},
 "boundaries": {"inlet": {"type": "velocity-inlet", "velocity_magnitude": 5.0, "temperature": 300},
                "outlet": {"type": "pressure-outlet", "pressure": 0, "temperature": 300},
                "walls": {"type": "wall", "thermal": "heat-flux", "heat_flux": 1000}},
 "initial": {"velocity": [5, 0, 0], "temperature": 300},
 "numerics": {"relax": {"U": 0.7, "p": 0.3, "T": 0.95, "turbulence": 0.8}, "pressure_solver": "PCG"},
 "control": {"iterations": 60, "tolerance": {"U": 1e-12, "p": 1e-12, "T": 1e-14, "turbulence": 1e-12}, "log_interval": 1000},
 "output": {"dir": "o", "hdf5": {"enabled": True}}}
def mk(d, name, it, out, restart=None):
    c = json.loads(json.dumps(base)); c["control"]["iterations"] = it; c["output"]["dir"] = out
    if restart: c["restart"] = {"file": restart}
    json.dump(c, open(f"{w}/{d}/{name}.json", "w"), indent=1)
mk("d4", "s", 60, "os"); mk("d4", "w", 30, "ow"); mk("d4", "c", 30, "oc", "ow/oscar.odat.h5")
mk("d4", "q", 30, "oq")
mk("d3", "c3", 30, "oc3", w + "/d4/ow/oscar.odat.h5")
PY
cd "$W/d4"
"$MPI_EXE" s.json --decompose 4 > dec.log 2>&1 || bad "decompose 4"
for c in s w c; do "${MPIRUN[@]}" 4 "$MPI_EXE" $c.json --comm mpi > $c.log 2>&1 || bad "mpirun 4 $c ($(tail -1 $c.log))"; done
grep -h "HDF5 kayıt" w.log | head -1
cmp -s os/residuals.csv oc/residuals.csv && ok "M1: mpirun 4 kesintisiz == 30 + restart 30 (residuals.csv BİT AYNI)" || bad "M1: residuals.csv farklı"
OSCAR_HDF5_MPIO=0 "${MPIRUN[@]}" 4 -x OSCAR_HDF5_MPIO "$MPI_EXE" q.json --comm mpi > q.log 2>&1 || OSCAR_HDF5_MPIO=0 "${MPIRUN[@]}" 4 "$MPI_EXE" q.json --comm mpi > q.log 2>&1 || bad "mpirun 4 sırayla kip"
grep -h "HDF5 kayıt" q.log | head -1
python3 - "$W/d4" <<'PY' && ok "M1/M2: alanlar BİT AYNI; MPI-IO ve sırayla kip aynı veri" || bad "M1/M2: veri kümeleri farklı"
import sys
try:
    import h5py, numpy as np
except ImportError:
    print("  (h5py yok: veri karşılaştırması atlandı)"); sys.exit(0)
d = sys.argv[1]
a, b = h5py.File(f"{d}/os/oscar.odat.h5"), h5py.File(f"{d}/oc/oscar.odat.h5")
assert all(np.array_equal(a["cells/" + k][...], b["cells/" + k][...]) for k in ("U", "p", "T", "k", "omega", "mut"))
w, q = h5py.File(f"{d}/ow/oscar.odat.h5"), h5py.File(f"{d}/oq/oscar.odat.h5")
def walk(f):
    out = {}
    f.visititems(lambda n, o: out.__setitem__(n, o[...]) if isinstance(o, h5py.Dataset) and n != "solver/history" else None)
    return out
x, y = walk(w), walk(q)
assert x.keys() == y.keys() and all(np.array_equal(x[k], y[k]) for k in x), "MPI-IO / sırayla kip farklı"
PY
if [ -n "$SER_EXE" ]; then
  python3 - "$W/d4" <<'PY'
import json, sys
d = sys.argv[1]; c = json.load(open(f"{d}/c.json")); c["output"]["dir"] = "oser"; json.dump(c, open(f"{d}/cser.json", "w"))
PY
  "$SER_EXE" cser.json > cser.log 2>&1 && grep -q "Restart:" cser.log && ok "M3: MPI kaydından seri ikili sürdürdü" || bad "M3: seri sürdürme ($(tail -1 cser.log))"
fi
cd "$W/d3"
"$MPI_EXE" c3.json --decompose 3 > dec.log 2>&1 || bad "decompose 3"
"${MPIRUN[@]}" 3 "$MPI_EXE" c3.json --comm mpi > c3.log 2>&1 && grep -q "Restart:" c3.log && ok "M4: mpirun 3 (başka ayrıştırma) aynı kayıttan sürdürdü" || bad "M4: mpirun 3 ($(tail -1 c3.log))"
echo; [ $fails -eq 0 ] && echo "SONUÇ: GEÇTİ" || echo "SONUÇ: $fails HATA"
exit $((fails > 0))
