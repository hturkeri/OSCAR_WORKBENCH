#!/usr/bin/env bash
# A1 (DENEYSEL, v33.6): iki bolgeli uctan uca zincir (docs/bolgeli_ag_sozlesmesi.md, bolum 9).
#   1. tools/a0_bolge_bol.py: vaka bir duzlemle iki govdeye bolunur (arayuz yamasi 'arayuz_1')
#   2. polyMesher iki surec: b1 'interfaceWrite arayuz_1 arayuz_1.pmif', b2 'interfaceRead arayuz_1 arayuz_1.pmif'
#   3. tools/bolge_manifest.py -> bolgeler.json v1;  4. oscar_private --decompose N --regions bolgeler.json --root reg
#   5. tools/bolge_kok_boundary.py (global yama listesi, --reconstruct icin);  6. checkMesh -parallel (OpenFOAM varsa)
#   7. oscar_private case.json --comm mpi|tcp (N rank);  8. --reconstruct;  9. ayni vaka tek surec agiyla (--np N) -> rapor karsilastirmasi
# Kullanim:
#   bolge_uctan_uca.sh --pm <polyMesher> --op <oscar_private> [--op-mpi <oscar_private_mpi>] --cfg <vaka.cfg> --duzlem "px py pz nx ny nz"
#                      --is <is_dizini> --vaka-json <case.json sablonu> [--np 4] [--comm mpi|tcp] [--mpirun "mpirun ..."]
# case.json sablonunda MESH ve KOK yer tutuculari bu betik tarafindan doldurulur.  Her adim <is>/durum.txt'ye bir satir yazar;
# biten adim yeniden calistirilmaz (isaret dosyalari <is>/.adim_*): kesilen bir kosu ayni komutla surdurulur.
set -u
PM=""; OP=""; OPM=""; CFG=""; DUZ=""; IS=""; VJ=""; NP=4; COMM=mpi; MPIRUN="mpirun --allow-run-as-root --oversubscribe"
while [ $# -gt 0 ]; do
  case "$1" in
    --pm) PM="$(realpath "$2")"; shift 2;; --op) OP="$(realpath "$2")"; shift 2;; --op-mpi) OPM="$(realpath "$2")"; shift 2;;
    --cfg) CFG="$(realpath "$2")"; shift 2;; --duzlem) DUZ="$2"; shift 2;; --is) IS="$2"; shift 2;; --vaka-json) VJ="$(realpath "$2")"; shift 2;;
    --np) NP="$2"; shift 2;; --comm) COMM="$2"; shift 2;; --mpirun) MPIRUN="$2"; shift 2;;
    -h|--help) sed -n 2,14p "$0"; exit 0;;
    *) echo "bilinmeyen arguman: $1"; exit 2;;
  esac
done
[ -n "$PM" ] && [ -n "$OP" ] && [ -n "$CFG" ] && [ -n "$DUZ" ] && [ -n "$IS" ] && [ -n "$VJ" ] || { sed -n 9,11p "$0"; exit 2; }
[ "$COMM" = mpi ] && [ -z "$OPM" ] && { echo "--comm mpi icin --op-mpi gerekli"; exit 2; }
T="$(cd "$(dirname "$0")" && pwd)"
mkdir -p "$IS"; IS="$(realpath "$IS")"; cd "$IS" || exit 1
D="$IS/durum.txt"; touch "$D"
yaz() { echo "$(date +%H:%M:%S) $*" | tee -a "$D"; }
adim() { [ -f "$IS/.adim_$1" ]; }
bitti() { touch "$IS/.adim_$1"; }
CDIR="$(dirname "$CFG")"
# 1. bolme
if ! adim bol; then
  # shellcheck disable=SC2086
  python3 "$T/a0_bolge_bol.py" "$CFG" "$IS" $DUZ >bol.log 2>&1 || { yaz "KALDI bolme"; tail -3 bol.log; exit 1; }
  cp bolge1.cfg b1.cfg; cp bolge2.cfg b2.cfg
  sed -i 's/^output openfoam bolge1Case/output openfoam b1Case/' b1.cfg; sed -i 's/^output openfoam bolge2Case/output openfoam b2Case/' b2.cfg
  printf 'regionName b1\ninterfaceWrite arayuz_1 arayuz_1.pmif\n' >>b1.cfg
  printf 'regionName b2\ninterfaceRead arayuz_1 arayuz_1.pmif\n' >>b2.cfg
  bitti bol; yaz "GECTI bolme ($DUZ)"
fi
# 2. polyMesher iki surec + tek surec referansi
for b in b1 b2; do
  if ! adim pm_$b; then
    s=$(date +%s); "$PM" $b.cfg >pm_$b.log 2>&1; rc=$?; e=$(date +%s)
    [ $rc = 0 ] || { yaz "KALDI polyMesher $b (rc $rc)"; grep -m3 -E "ERROR|rror" pm_$b.log; exit 1; }
    bitti pm_$b; yaz "GECTI polyMesher $b $(($e - $s)) s $(grep -m1 '^RESULT' pm_$b.log | cut -c1-60)"
  fi
done
if ! adim pm_tek; then
  mkdir -p tek; tr -d '\r' <"$CFG" >tek/tek.cfg
  g=$(awk '$1=="geometry"{print $2}' tek/tek.cfg); cp "$CDIR/$g" tek/
  sl=$(awk '$1=="surfaceLoad"{print $2}' tek/tek.cfg); [ -n "$sl" ] && [ -f "$CDIR/$sl" ] && cp "$CDIR/$sl" tek/
  sed -i 's/^output openfoam .*/output openfoam tekCase/' tek/tek.cfg
  ( cd tek && "$PM" tek.cfg >pm_tek.log 2>&1 ) || { yaz "KALDI polyMesher tek surec"; exit 1; }
  bitti pm_tek; yaz "GECTI polyMesher tek surec $(grep -m1 '^RESULT' tek/pm_tek.log | cut -c1-60)"
fi
# 3. manifest
if ! adim manifest; then
  read -r px py pz nx ny nz <<<"$DUZ"
  PL="\"type\": \"plane\", \"point\": [$px, $py, $pz], \"normal\": [$nx, $ny, $nz], \"units\": \"geometry\""
  python3 "$T/bolge_manifest.py" "$IS/bolgeler.json" b1Case b2Case --kok "$IS/reg" \
    --kesim b1="{$PL, \"side\": \"negative\"}" --kesim b2="{$PL, \"side\": \"positive\"}" >manifest.log 2>&1 \
    || { yaz "KALDI manifest"; cat manifest.log; exit 1; }
  bitti manifest; yaz "GECTI manifest $(tail -1 manifest.log)"
fi
# 4. OSCAR --decompose N --regions
if ! adim decomp; then
  "$OP" --decompose "$NP" --regions "$IS/bolgeler.json" --root "$IS/reg" >decomp.log 2>&1 || { yaz "KALDI --regions"; tail -5 decomp.log; exit 1; }
  grep -q "^UYARI" decomp.log && yaz "NOT --regions uyari: $(grep -m1 '^UYARI' decomp.log)"
  python3 "$T/bolge_kok_boundary.py" "$IS/reg" "$IS/bolgeler.json" >>decomp.log 2>&1 || { yaz "KALDI kok boundary"; exit 1; }
  bitti decomp; yaz "GECTI --decompose $NP --regions ($(python3 -c "import json;d=json.load(open('$IS/reg/decomp.json'));g=d['global'];r=d['regions']['interfaces'];print('hucre', g['nCells'], 'arayuz yuz', [x['nFaces'] for x in r], 'bit-ayni olmayan nokta cifti', [x['nPointPairsNotBitIdentical'] for x in r])"))"
fi
# 5. checkMesh -parallel
if ! adim checkmesh && command -v checkMesh >/dev/null 2>&1; then
  mkdir -p reg/system
  printf 'FoamFile { version 2.0; format ascii; class dictionary; object controlDict; }\napplication checkMesh; startFrom startTime; startTime 0; stopAt endTime; endTime 1; deltaT 1; writeControl timeStep; writeInterval 1;\n' >reg/system/controlDict
  printf 'FoamFile { version 2.0; format ascii; class dictionary; object decomposeParDict; }\nnumberOfSubdomains %s;\nmethod scotch;\n' "$NP" >reg/system/decomposeParDict
  printf 'FoamFile { version 2.0; format ascii; class dictionary; object fvSchemes; }\nddtSchemes { default steadyState; } gradSchemes { default Gauss linear; } divSchemes { default none; } laplacianSchemes { default Gauss linear corrected; } interpolationSchemes { default linear; } snGradSchemes { default corrected; }\n' >reg/system/fvSchemes
  printf 'FoamFile { version 2.0; format ascii; class dictionary; object fvSolution; }\n' >reg/system/fvSolution
  ( set +u; cd reg && { [ -f /usr/share/openfoam/etc/bashrc ] && source /usr/share/openfoam/etc/bashrc >/dev/null 2>&1; true; } \
    && timeout 170 $MPIRUN -np "$NP" checkMesh -parallel >../checkMesh_parallel.log 2>&1 )
  c=$(grep -m1 -E '^ +cells:' checkMesh_parallel.log | awk '{print $2}')
  if grep -q "^Mesh OK" checkMesh_parallel.log; then bitti checkmesh; yaz "GECTI checkMesh -parallel: Mesh OK, $c hucre"
  else yaz "KALDI checkMesh -parallel ($(grep -m1 -E 'Failed|FATAL|\*\*\*' checkMesh_parallel.log))"; fi
fi
# 6. cozum: bolgeli (kume kipi) ve tek surec agi (--np)
for w in reg tek; do
  mkdir -p "case_$w"
  if [ $w = reg ]; then MESH="$IS/reg/constant/polyMesh"; KOK="$IS/reg"; else MESH="$IS/tek/tekCase/constant/polyMesh"; KOK="$IS/tek/tekCase"; fi
  sed -e "s#MESH#$MESH#g" -e "s#KOK#$KOK#g" -e "s#OUTDIR#$IS/case_$w/out#g" "$VJ" >"case_$w/case.json"
done
if ! adim coz_reg; then
  if [ "$COMM" = mpi ]; then
    ( cd case_reg && timeout 3000 $MPIRUN -np "$NP" "$OPM" case.json --comm mpi >coz.log 2>&1 ); rc=$?
  else
    "$OP" --make-secret "$IS/sir" >/dev/null 2>&1; PORT=$((27000 + $$ % 2000)); pids=(); rc=0
    for ((r = 0; r < NP; r++)); do
      ( cd case_reg && SLURM_PROCID=$r SLURM_NTASKS=$NP SLURM_JOB_NODELIST=localhost SLURM_JOB_ID=$$ timeout 3000 "$OP" case.json --comm tcp \
          --secret-file "$IS/sir" --port $PORT >coz_r$r.log 2>&1 ) & pids+=($!)
    done
    for p in "${pids[@]}"; do wait "$p"; c=$?; [ $c -gt $rc ] && rc=$c; done
  fi
  [ $rc = 0 ] || { yaz "KALDI cozum bolgeli --comm $COMM (rc $rc)"; exit 1; }
  bitti coz_reg; yaz "GECTI cozum bolgeli --comm $COMM $NP rank ($(python3 -c "import json;d=json.load(open('$IS/case_reg/out/summary.json'));print('iter', d['iterations'], d['status'])"))"
fi
if ! adim reconstruct; then
  ( cd case_reg && "$OP" case.json --reconstruct >reconstruct.log 2>&1 ) || { yaz "KALDI --reconstruct"; tail -3 case_reg/reconstruct.log; exit 1; }
  bitti reconstruct; yaz "GECTI --reconstruct ($(ls -d reg/[1-9]* 2>/dev/null | head -1))"
fi
if ! adim coz_tek; then
  ( cd case_tek && timeout 3000 "$OP" case.json --np "$NP" >coz.log 2>&1 ) || { yaz "KALDI cozum tek surec agi"; exit 1; }
  bitti coz_tek; yaz "GECTI cozum tek surec agi --np $NP ($(python3 -c "import json;d=json.load(open('$IS/case_tek/out/summary.json'));print('iter', d['iterations'], d['status'])"))"
fi
python3 - "$IS" <<'EOF' | tee -a "$D"
import json, sys, os, glob
IS = sys.argv[1]
def son(w):
    r = {}
    for f in glob.glob(os.path.join(IS, 'case_%s' % w, 'out', 'postProcessing', '*', '0', '*.dat')) + \
             glob.glob(os.path.join(IS, w if w == 'reg' else 'tek/tekCase', 'postProcessing', '*', '0', '*.dat')):
        ad = f.split(os.sep)[-3]
        sat = [l for l in open(f) if l.strip() and not l.startswith('#')]
        if sat: r[ad] = [float(x) for x in sat[-1].replace('(', ' ').replace(')', ' ').split()[1:]]
    return r
a, b = son('reg'), son('tek')
print('KARSILASTIRMA (bolgeli 2 surec / tek surec agi; fiziksel buyuklukler, son iterasyon):')
for k in sorted(set(a) & set(b)):
    for i, (x, y) in enumerate(zip(a[k], b[k])):
        rel = abs(x - y) / max(abs(y), 1e-30)
        print('  %-14s[%d] bolgeli %.6g  tek %.6g  bagil fark %.2e' % (k, i, x, y, rel))
EOF
yaz "BITTI"
