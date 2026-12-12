#!/usr/bin/env bash
# OSCAR Private — İP-8b2 testi: dağıtık momentum tahmincisi + gradyanlar (C.2 işleç denetimi).
# Kullanım: bash tests/par_mom_testi.sh [--catal <polyMesh>] [--parts 1,2,3,4,8] [--tcp-parts 2,4] [--mpi-parts 2,4]
#                                       [--methods rcb,graph] [--poli-hucre N] [--mpi-yok] [--tcp-yok] [--hizli]
#   1. par_mom_test'i -O2 -Wall -Wextra ile derler (0 uyarı şart)
#   2. vakalar: tests/cases/{poiseuille,zigzag_poiseuille,cavity,heated_channel,turb_channel_20}.json, turb_channel_20'nin
#      laminer türevi, zigzag_poiseuille'in upwind türevi, (--catal) çatal SST vakası (regresyon.py catal_vaka tanımı), (numpy varsa) tests/ag_uret.py poli
#      ağıyla par_kanal3b türevi (sınırlayıcı açık ve kapalı). --hizli: türbülanslı/çatal/poli atlanır.
#   3. par_mom_test (OSCAR_PAR_CHECK=1): seri referans + Thread P listesi (rcb, graph) + TCP; M1-M6 bit denetimleri,
#      K2 bilgi satırları, bozma (H1/H2/H3 atlama) testleri. PARCHECK mom_* özetleri her (vaka/kip) için seri ile aynı
#      olmalı; BOZMA1/BOZMA2 koşularında en az bir özet FARKLI olmalı.
#   4. mpicxx ve mpirun varsa (--mpi-yok verilmediyse): -DOSCAR_WITH_MPI derlemesi (0 uyarı) ve her P için mpirun -np P.
# Ortam: OP_PM_OUT çıktı dizini (varsayılan $HOME/op_build_ip8b2; OP/ DIŞINDA), CXX, MPICXX, MPIRUN. Kaynağı DEĞİŞTİRMEZ.
set -u
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
OUT="${OP_PM_OUT:-$HOME/op_build_ip8b2}"
CXX="${CXX:-g++}"
MPICXX="${MPICXX:-mpicxx}"
MPIRUN="${MPIRUN:-mpirun}"
CATAL=""; PARTS="1,2,3,4,8"; TPARTS="2,4"; MPARTS="2,4"; METHODS="rcb,graph"; POLIN=30000; MPI=1; TCP=1; HIZLI=0
while [ $# -gt 0 ]; do
  case "$1" in
    --catal) CATAL="$(realpath "$2")"; shift 2;;
    --parts) PARTS="$2"; shift 2;;
    --tcp-parts) TPARTS="$2"; shift 2;;
    --mpi-parts) MPARTS="$2"; shift 2;;
    --methods) METHODS="$2"; shift 2;;
    --poli-hucre) POLIN="$2"; shift 2;;
    --mpi-yok) MPI=0; shift;;
    --tcp-yok) TCP=0; shift;;
    --hizli) HIZLI=1; shift;;
    -h|--help) sed -n 2,14p "${BASH_SOURCE[0]}"; exit 0;;
    *) echo "bilinmeyen argüman: $1"; exit 2;;
  esac
done
case "$(realpath -m "$OUT")/" in "$DIR"/*) echo "HATA: çıktı dizini kaynak klasörünün içinde" >&2; exit 2;; esac
mkdir -p "$OUT"
FAIL=0
SRCS=()
while IFS= read -r f; do [ "$(basename "$f")" = main.cpp ] || SRCS+=("$f"); done < <(find "$DIR/src" -name '*.cpp' | LC_ALL=C sort)
T="$OUT/par_mom_test"
$CXX -std=c++17 -O2 -Wall -Wextra -pthread -I"$DIR/src" "$DIR/tests/par_mom_main.cpp" "${SRCS[@]}" -o "$T" >"$OUT/derle.log" 2>&1 \
  || { cat "$OUT/derle.log"; echo "DERLEME BAŞARISIZ"; exit 1; }
NW=$(grep -c "warning:" "$OUT/derle.log"); echo "par_mom_test derlendi, uyarı: $NW"; [ "$NW" -eq 0 ] || { cat "$OUT/derle.log"; exit 1; }

# ---- vakalar
V="$OUT/vakalar"; rm -rf "$V"; mkdir -p "$V"
POLI=""
if [ "$HIZLI" -eq 0 ] && python3 -c "import numpy" 2>/dev/null; then
  python3 -B "$DIR/tests/ag_uret.py" poli --cikti "$OUT/poli" --hucre "$POLIN" --bicim binary | tail -1 && POLI="$OUT/poli/constant/polyMesh"
fi
python3 -B - "$DIR/tests/cases" "$V" "$HIZLI" "$CATAL" "$POLI" <<'EOF'
import json, os, sys
src, dst, hizli, catal, poli = sys.argv[1], sys.argv[2], sys.argv[3] == "1", sys.argv[4], sys.argv[5]
def yaz(ad, d):
    with open(os.path.join(dst, ad + ".json"), "w", encoding="utf-8") as f:
        json.dump(d, f, indent=1)
def oku(ad):
    return json.load(open(os.path.join(src, ad + ".json"), encoding="utf-8"))
for ad in ["poiseuille", "zigzag_poiseuille", "cavity", "heated_channel"]:
    yaz(ad, oku(ad))
u = oku("zigzag_poiseuille"); u["numerics"]["convection"] = "upwind"; yaz("zigzag_upwind", u)
if not hizli:
    t = oku("turb_channel_20"); yaz("turb_channel_20", t)
    l = oku("turb_channel_20"); l["physics"]["turbulence"] = "laminar"; l.pop("turbulence", None)
    l["numerics"]["relax"].pop("turbulence", None); l["control"]["tolerance"].pop("turbulence", None)
    yaz("turb_channel_20_laminer", l)
    if catal:
        yaz("catal", {"schema": "oscar-private-case/1", "mesh": {"type": "polyMesh", "path": catal},
            "physics": {"flow": True, "energy": False, "turbulence": "k-omega-sst"},
            "turbulence": {"intensity": 0.05, "length_scale": 0.007}, "fluid": {"rho": 1.225, "mu": 1.7894e-05},
            "boundaries": {"inlet": {"type": "velocity-inlet", "velocity_magnitude": 5.0, "turbulent_intensity": 0.05,
                                     "length_scale": 0.007},
                           "outlet_ana": {"type": "pressure-outlet", "pressure": 0},
                           "outlet_kat2": {"type": "pressure-outlet", "pressure": 0, "length_scale": 0.0035},
                           "duvar": {"type": "wall"}, "walls": {"type": "wall"}},
            "numerics": {"convection": "linearUpwind", "relax": {"U": 0.7, "p": 0.3, "turbulence": 0.8}},
            "control": {"iterations": 2}, "output": {"dir": "out_catal", "vtu": False}})
    if poli:
        p = oku("par_kanal3b"); p["mesh"] = {"type": "polyMesh", "path": poli}; yaz("poli", p)
        q = json.loads(json.dumps(p)); q["numerics"]["limit_gradients"] = False; yaz("poli_sinirlayicisiz", q)
EOF
CASES=()
for c in poiseuille zigzag_poiseuille zigzag_upwind cavity heated_channel turb_channel_20 turb_channel_20_laminer catal poli poli_sinirlayicisiz; do
  [ -f "$V/$c.json" ] && CASES+=(--case "$V/$c.json")
done
echo "vakalar: $(ls "$V" | sed 's/\.json//' | tr '\n' ' ')"

# PARCHECK karşılaştırıcı: KOSU <vaka/kip> <etiket> başlıkları altında; referans = "seri" koşusu
pc_karsilastir() {
  awk '
    /^KOSU / { key=$2; lab=$0; sub(/^KOSU [^ ]+ /, "", lab); cur=key "|" lab; seri=(lab=="seri"); boz=(lab ~ /BOZMA[12]$/);
               runs[cur]=1; rkey[cur]=key; rboz[cur]=boz; next }
    /^PARCHECK / { if (seri) ref[key "|" $2]=$3; else { n[cur]++; if (ref[rkey[cur] "|" $2] != $3) d[cur]++ } }
    END {
      bad=0; nr=0;
      for (r in runs) { if (r ~ /\|seri$/) continue; nr++;
        if (rboz[r]) { if (d[r]+0 == 0) { print "  [HATA] PARCHECK bozma yakalanmadı: " r; bad=1 } }
        else if (n[r]+0 == 0) { print "  [HATA] PARCHECK satırı yok: " r; bad=1 }
        else if (d[r]+0 > 0) { print "  [HATA] PARCHECK farkı (" d[r] "/" n[r] "): " r; bad=1 } }
      if (nr == 0) { print "  [HATA] PARCHECK: hiç paralel koşu yok"; bad=1 }
      printf "  PARCHECK: %d paralel koşu, seri ile karşılaştırıldı: %s\n", nr, bad ? "BAŞARISIZ" : "TÜMÜ BİT AYNI (bozmalar yakalandı)";
      exit bad }' "$1"
}

ARGS=("${CASES[@]}" --parts "$PARTS" --tcp-parts "$TPARTS" --methods "$METHODS")
[ "$TCP" -eq 1 ] || ARGS+=(--no-tcp)
OSCAR_PAR_CHECK=1 "$T" "${ARGS[@]}" > "$OUT/par_mom.log" 2>&1 || FAIL=1
grep -vE "^(PARCHECK|KOSU|Çarpıklık)" "$OUT/par_mom.log"
pc_karsilastir "$OUT/par_mom.log" || FAIL=1

if [ "$MPI" -eq 1 ] && command -v "$MPICXX" >/dev/null 2>&1 && command -v "$MPIRUN" >/dev/null 2>&1; then
  TM="$OUT/par_mom_test_mpi"
  "$MPICXX" -std=c++17 -O2 -Wall -Wextra -pthread -DOSCAR_WITH_MPI -I"$DIR/src" "$DIR/tests/par_mom_main.cpp" "${SRCS[@]}" \
    -o "$TM" >"$OUT/derle_mpi.log" 2>&1 || { cat "$OUT/derle_mpi.log"; echo "MPI DERLEMESİ BAŞARISIZ"; exit 1; }
  NW=$(grep -c "warning:" "$OUT/derle_mpi.log"); echo "par_mom_test_mpi derlendi, uyarı: $NW"; [ "$NW" -eq 0 ] || { cat "$OUT/derle_mpi.log"; exit 1; }
  EXTRA=()
  "$MPIRUN" --version 2>/dev/null | grep -qi "open mpi" && EXTRA+=(--oversubscribe) && [ "$(id -u)" = 0 ] && EXTRA+=(--allow-run-as-root)
  IFS=',' read -r -a PL <<< "$MPARTS"
  for P in "${PL[@]}"; do
    OSCAR_PAR_CHECK=1 "$MPIRUN" "${EXTRA[@]}" -n "$P" "$TM" --mpi "${CASES[@]}" --methods "$METHODS" >"$OUT/par_mom_mpi_P$P.log" 2>&1 \
      || { FAIL=1; echo "  [HATA] MPI P=$P"; }
    grep -E " mpi |SONUÇ|HATA|İSTİSNA" "$OUT/par_mom_mpi_P$P.log"
    pc_karsilastir "$OUT/par_mom_mpi_P$P.log" || FAIL=1
  done
else
  echo "  (MPI yok ya da --mpi-yok: MPI arka ucu atlandı)"
fi
[ "$FAIL" -eq 0 ] && echo "par_mom_testi: GEÇTİ" || { echo "par_mom_testi: GEÇMEDİ"; exit 1; }
