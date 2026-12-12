#!/usr/bin/env bash
# OSCAR Private — İP-8b7 uçtan uca sürücü testi: seri / masaüstü --np / küme --comm tcp|mpi, --decompose, --regions, --reconstruct.
# Kullanım: bash tests/surucu_testi.sh [--catal <polyMesh>] [--is DIZIN] [--ikili B] [--mpi-ikili BM] [--np P]
#                                      [--catal-iter N] [--mpirun "mpirun ..."] [--hizli] [--bolge-yok]
#   --catal D     çatal polyMesh dizini (ör. ornekler/catal/catal_files/dp0/FFF/mesh/foamCase/constant/polyMesh); yoksa çatal
#                 vakaları ATLANDI
#   --is D        çalışma dizini (varsayılan $HOME/op_surucu_testi; OP/ DIŞINDA). Her koşuda alt dizinler yeniden kurulur.
#   --ikili B     hazır oscar_private (verilmezse derle.sh ile D/bin'e derlenir; 0 uyarı şartı)
#   --mpi-ikili   hazır MPI derlemesi (verilmezse mpicxx varsa derle_mpi.sh ile; yoksa MPI ayakları ATLANDI)
#   --np P        rank sayısı (varsayılan 4)       --catal-iter N   çatal SST iterasyon sayısı (varsayılan 40)
#   --hizli       sıkı (K1) ayaklar atlanır         --bolge-yok      bölgeli yol atlanır
# Vakalar ve akış (her vaka için ayrı kökler: ser, np, tcp, mpi):
#   catal_sst     çatal ağı, k-ω SST, N iterasyon, output.reports (debi, ortalama p, kuvvet, hacim)
#   kutu_lam_T    3B kutu kanal (polyMesh'e yazılır), laminer + enerji (ısıl duvar), yakınsayana dek
#   kanal_sst     tests/cases/turb_channel_20 (polyMesh'e yazılır), k-ω SST, yakınsayana dek (yakınsayan türbülanslı vaka)
#   Her vaka: seri | --np P | --decompose P -> --comm tcp (P yerel süreç, Slurm benzetimi) -> --reconstruct |
#             --decompose P -> mpirun -np P --comm mpi -> --reconstruct
# Ölçütler:
#   D2 BİT   aynı P'de --np ≡ TCP ≡ MPI: <N>/ alanları (TCP/MPI: --reconstruct çıktısı), residuals.csv, postProcessing/*.dat,
#            summary.json (elapsed_s, files hariç) SHA aynı
#   K2       varsayılan ayar, seriyle fark (summary sayıları + alanlar; tests/surucu_kontrol.py ölçek kuralı) <= 1e-4
#   K1       sıkı ayar (tüm control.tolerance 1e-12, numerics.p_rel_tol 0, iterasyon sınırına dek): laminer <= 1e-9,
#            türbülanslı <= 1e-7
#   çatal    yakınsamayan (salınımlı ayrılma) vaka: seriyle fark yalnız BİLGİ (D3; bkz. SOZLESME (c) "Masaüstü paralel kip");
#            --np 1 ≡ seri BİT (I1; --np 1 seri yolu kullanır)
#   bölgeli  bolge_uret.py ile 2 bölgelik çatal -> oscar_private --decompose P --regions -> --comm mpi; aynı atamalı tek parça
#            ayrıştırmanın (tests/decomp_regions_test bayt kipi: birleştirilmiş ağ + decompose()+writeProcessorMeshes) --comm mpi
#            çözümüyle processor*/<N>/, residuals.csv, summary, postProcessing BİT AYNI; ayrıca main --regions çıktısı = test
#            sürücüsünün decomposeRegions çıktısı (bayt)
#   hata     küme kipinde processor dizini yok / P≠nParts -> açık HATA, çıkış 1, asılı kalma yok; --np geçersiz -> 2;
#            --np ile --comm -> 2; --help bayrakları
# Çıkış: 0 KALDI yok, 1 en az bir KALDI. Kaynağı DEĞİŞTİRMEZ.
set -u
OPD="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
CATAL=""; IS="${HOME}/op_surucu_testi"; B=""; BM=""; P=4; CITER=40; HIZLI=0; BOLGE=1
MPIRUN="mpirun --oversubscribe"
while [ $# -gt 0 ]; do
  case "$1" in
    --catal) CATAL="$(realpath "$2")"; shift 2;;
    --is) IS="$2"; shift 2;;
    --ikili) B="$(realpath "$2")"; shift 2;;
    --mpi-ikili) BM="$(realpath "$2")"; shift 2;;
    --np) P="$2"; shift 2;;
    --catal-iter) CITER="$2"; shift 2;;
    --mpirun) MPIRUN="$2"; shift 2;;
    --hizli) HIZLI=1; shift;;
    --bolge-yok) BOLGE=0; shift;;
    *) echo "bilinmeyen argüman: $1"; exit 2;;
  esac
done
IS="$(realpath -m "$IS")"
case "$IS/" in "$OPD"/*) echo "HATA: çalışma dizini OP/ içinde olamaz"; exit 2;; esac
[ "$(id -u)" = 0 ] && MPIRUN="$MPIRUN --allow-run-as-root"
mkdir -p "$IS"
K="python3 -B $OPD/tests/surucu_kontrol.py"
SONUC=(); NK=0
sonuc() { SONUC+=("$(printf '%-9s | %-12s | %-62s | %s' "$2" "$1" "$3" "${4:-}")"); [ "$2" = KALDI ] && NK=$((NK+1)); echo "  [$2] $1: $3 ${4:-}"; }

# ------------------------------------------------------------------ derleme
if [ -z "$B" ]; then
  echo "== derleme (derle.sh)"; bash "$OPD/derle.sh" "$IS/bin/oscar_private" >"$IS/derle.out" 2>&1 && B="$IS/bin/oscar_private" \
    && sonuc derleme GEÇTİ "derle.sh 0 uyarı" || { sonuc derleme KALDI "derle.sh"; cat "$IS/derle.out"; exit 1; }
fi
if [ -z "$BM" ] && command -v mpicxx >/dev/null 2>&1; then
  echo "== derleme (derle_mpi.sh)"; bash "$OPD/derle_mpi.sh" "$IS/bin_mpi/oscar_private_mpi" >"$IS/derle_mpi.out" 2>&1 \
    && BM="$IS/bin_mpi/oscar_private_mpi" && sonuc derleme GEÇTİ "derle_mpi.sh 0 uyarı" || sonuc derleme KALDI "derle_mpi.sh"
fi
command -v mpirun >/dev/null 2>&1 || BM=""

# ------------------------------------------------------------------ yardımcılar
PORT=$((26000 + $$ % 3000))
"$B" --make-secret "$IS/sir.$$" >/dev/null 2>&1 || true
SIR="$IS/sir.$$"
# tcp_kos KOK ARG...  : P yerel süreç, Slurm ortam benzetimi; çıkış kodu = max
tcp_kos() {
  local kok="$1"; shift; local pids=() r rc=0 c
  PORT=$((PORT + 1))
  for ((r = 0; r < P; r++)); do
    ( cd "$kok" && env -u OMPI_COMM_WORLD_RANK SLURM_PROCID=$r SLURM_NTASKS=$P SLURM_JOB_NODELIST=localhost SLURM_JOB_ID=$$ \
        timeout 900 "$B" "$@" --comm tcp --secret-file "$SIR" --port $PORT >"$kok/tcp_r$r.log" 2>&1 ) &
    pids+=($!)
  done
  for p in "${pids[@]}"; do wait "$p"; c=$?; [ $c -gt $rc ] && rc=$c; done
  return $rc
}
mpi_kos() { local kok="$1"; shift; ( cd "$kok" && timeout 900 $MPIRUN -np "$P" "$BM" "$@" --comm mpi >"$kok/mpi.log" 2>&1 ); }
iter_of() { python3 -c "import json,sys;print(json.load(open(sys.argv[1]))['iterations'])" "$1/out/summary.json" 2>/dev/null || echo 0; }

# vaka_kur AD VARYANT JSON(stdin) : kökler $IS/AD_VARYANT/{ser,np,tcp,mpi}; ağ constant/polyMesh (sembolik bağ ya da kopya)
vaka_kur() {
  local ad="$1" mesh="$2" kok
  rm -rf "${IS:?}/$ad"; mkdir -p "$IS/$ad"
  cat >"$IS/$ad/case.json.tmpl"
  for m in ser np tcp mpi; do
    kok="$IS/$ad/$m"; mkdir -p "$kok/0" "$kok/constant"
    ln -s "$mesh" "$kok/constant/polyMesh"
    cp "$IS/$ad/case.json.tmpl" "$kok/case.json"
  done
}

# kos_hepsi AD : 4 kip; sonuç satırları
kos_hepsi() {
  local ad="$1" d="$IS/$1" rc
  ( cd "$d/ser" && timeout 1800 "$B" case.json >run.log 2>&1 ); rc=$?
  sonuc "$ad" "$([ $rc = 0 ] && echo GEÇTİ || echo KALDI)" "seri koşu (çıkış $rc, $(iter_of "$d/ser") it)"
  ( cd "$d/np" && timeout 1800 "$B" case.json --np "$P" >run.log 2>&1 ); rc=$?
  sonuc "$ad" "$([ $rc = 0 ] && echo GEÇTİ || echo KALDI)" "--np $P koşu (çıkış $rc, $(iter_of "$d/np") it)"
  for m in tcp mpi; do
    [ "$m" = mpi ] && [ -z "$BM" ] && { sonuc "$ad" ATLANDI "mpi ayağı (mpicxx/mpirun yok)"; continue; }
    ( cd "$d/$m" && "$B" case.json --decompose "$P" >decompose.log 2>&1 ); rc=$?
    sonuc "$ad" "$([ $rc = 0 ] && [ -f "$d/$m/decomp.json" ] && echo GEÇTİ || echo KALDI)" "$m: --decompose $P (çıkış $rc)"
    if [ "$m" = tcp ]; then tcp_kos "$d/$m" case.json; else mpi_kos "$d/$m" case.json; fi; rc=$?
    sonuc "$ad" "$([ $rc = 0 ] && echo GEÇTİ || echo KALDI)" "$m: --comm $m $P rank (çıkış $rc, $(iter_of "$d/$m") it)"
    ( cd "$d/$m" && "$B" case.json --reconstruct >reconstruct.log 2>&1 ); rc=$?
    sonuc "$ad" "$([ $rc = 0 ] && echo GEÇTİ || echo KALDI)" "$m: --reconstruct (çıkış $rc)" "$(tail -1 "$d/$m/reconstruct.log" | cut -c1-60)"
  done
}

bit_ve_fark() {   # AD TOL TUR(bilgi|olcut)
  local ad="$1" tol="$2" tur="$3" d="$IS/$1" n s r
  n=$(iter_of "$d/np"); s=$(iter_of "$d/ser")
  for m in tcp mpi; do
    [ -f "$d/$m/out/summary.json" ] || continue
    r=$($K bit "$ad np≡$m" "$d/np" "$d/np/out" "$n" "$d/$m" "$d/$m/out" "$(iter_of "$d/$m")"); echo "  $r"
    case "$r" in *GEÇTİ*) sonuc "$ad" GEÇTİ "D2 BİT --np $P ≡ $m $P" "${r#*: }";; *) sonuc "$ad" KALDI "D2 BİT --np $P ≡ $m $P" "${r#*: }";; esac
  done
  if [ -f "$d/tcp/out/summary.json" ] && [ -f "$d/mpi/out/summary.json" ]; then
    r=$($K bitdir "$ad tcp≡mpi processor" "$d/tcp/processor0/$(iter_of "$d/tcp")" "$d/mpi/processor0/$(iter_of "$d/mpi")")
    case "$r" in *GEÇTİ*) sonuc "$ad" GEÇTİ "D2 BİT tcp ≡ mpi processor0/<N>/ (parça dosyaları)";; *) sonuc "$ad" KALDI "D2 BİT tcp ≡ mpi processor0/<N>/" "$r";; esac
  fi
  for m in np tcp mpi; do
    [ -f "$d/$m/out/summary.json" ] || continue
    r=$($K fark "$ad seri↔$m" "$tol" "$d/ser" "$d/ser/out" "$s" "$d/$m" "$d/$m/out" "$(iter_of "$d/$m")" $( [ "$tur" = sabit ] && echo --iter-esit )); echo "  $r"
    if [ "$tur" = bilgi ]; then sonuc "$ad" BİLGİ "seri ↔ $m (yakınsamayan vaka; D3)" "$(echo "${r#*: }" | cut -c1-90)"
    else case "$r" in *GEÇTİ*) sonuc "$ad" GEÇTİ "seri ↔ $m <= $tol" "$(echo "${r#*: }" | cut -c1-90)";; *) sonuc "$ad" KALDI "seri ↔ $m <= $tol" "$(echo "${r#*: }" | cut -c1-90)";; esac; fi
  done
}

# kutu ağını polyMesh olarak yaz: kutu_yaz JSON(stdin) HEDEF
kutu_yaz() {
  local h="$2" tmp="$IS/_kutu_$1"; rm -rf "$tmp"; mkdir -p "$tmp"; cat >"$tmp/k.json"
  ( cd "$tmp" && "$B" k.json --check-mesh --write-mesh "$h" >w.log 2>&1 ) || { echo "kutu ağı yazılamadı ($1)"; cat "$tmp/w.log"; }
}

# ------------------------------------------------------------------ 1) çatal SST (yakınsamayan): BİT + BİLGİ
if [ -n "$CATAL" ] && [ -f "$CATAL/owner" ]; then
  echo "== çatal SST ($CITER iterasyon)"
  vaka_kur catal_sst "$CATAL" <<EOF
{"schema": "oscar-private-case/1",
 "mesh": {"type": "polyMesh", "path": "constant/polyMesh"},
 "physics": {"flow": true, "energy": false, "turbulence": "k-omega-sst"},
 "turbulence": {"intensity": 0.05, "length_scale": 0.007},
 "fluid": {"rho": 1.225, "mu": 1.7894e-05},
 "boundaries": {"inlet": {"type": "velocity-inlet", "velocity_magnitude": 5.0, "turbulent_intensity": 0.05, "length_scale": 0.007},
                "outlet_ana": {"type": "pressure-outlet", "pressure": 0},
                "outlet_kat2": {"type": "pressure-outlet", "pressure": 0, "length_scale": 0.0035},
                "duvar": {"type": "wall"}, "walls": {"type": "wall"}},
 "numerics": {"convection": "linearUpwind", "relax": {"U": 0.7, "p": 0.3, "turbulence": 0.8}},
 "control": {"iterations": $CITER, "log_interval": 10,
             "tolerance": {"U": 1e-12, "p": 1e-12, "turbulence": 1e-12, "continuity": 1e-12}},
 "output": {"dir": "out", "vtu": false, "foam": {"enabled": true},
            "reports": [{"name": "debi_kat2", "kind": "surface", "operation": "mass-flow-rate", "patch": "outlet_kat2"},
                        {"name": "p_giris", "kind": "surface", "operation": "area-weighted-average", "field": "p", "patch": "inlet"},
                        {"name": "kuvvet", "kind": "force", "patches": ["duvar", "walls"]},
                        {"name": "k_hacim", "kind": "volume", "operation": "volume-average", "field": "k"}]}}
EOF
  kos_hepsi catal_sst
  bit_ve_fark catal_sst 1e-4 bilgi
  # I1: --np 1 (seri yol) ≡ seri (BİT)
  d="$IS/catal_sst"; mkdir -p "$d/np1/0" "$d/np1/constant"; ln -s "$CATAL" "$d/np1/constant/polyMesh"; cp "$d/case.json.tmpl" "$d/np1/case.json"
  ( cd "$d/np1" && timeout 1800 "$B" case.json --np 1 >run.log 2>&1 )
  r=$($K bit "catal_sst seri≡np1" "$d/ser" "$d/ser/out" "$(iter_of "$d/ser")" "$d/np1" "$d/np1/out" "$(iter_of "$d/np1")"); echo "  $r"
  case "$r" in *GEÇTİ*) sonuc catal_sst GEÇTİ "I1 BİT --np 1 ≡ seri" "${r#*: }";; *) sonuc catal_sst KALDI "I1 BİT --np 1 ≡ seri" "${r#*: }";; esac
else
  sonuc catal_sst ATLANDI "--catal verilmedi"
fi

# ------------------------------------------------------------------ 2) kutu laminer + enerji (3B) ve 3) kanal SST (yakınsayan)
kutu_yaz lam "$IS/_kutu_lam/constant/polyMesh" <<'EOF'
{"schema": "oscar-private-case/1",
 "mesh": {"type": "box", "n": [48, 12, 8], "min": [0, 0, 0], "max": [0.6, 0.06, 0.04], "grading": [1, 1.5, 1],
          "faces": {"xmin": "inlet", "xmax": "outlet", "ymin": "duvar_alt", "ymax": "duvar_ust", "zmin": "yan", "zmax": "yan"},
          "types": {"duvar_alt": "wall", "duvar_ust": "wall", "yan": "symmetry"}}}
EOF
kutu_yaz sst "$IS/_kutu_sst/constant/polyMesh" <"$OPD/tests/cases/turb_channel_20.json"
LAM_CASE='{"schema": "oscar-private-case/1",
 "mesh": {"type": "polyMesh", "path": "constant/polyMesh"},
 "physics": {"flow": true, "energy": true},
 "fluid": {"rho": 1.0, "mu": 0.002, "cp": 1000, "k": 0.6},
 "boundaries": {"inlet": {"type": "velocity-inlet", "velocity_magnitude": 0.05, "temperature": 300},
                "outlet": {"type": "pressure-outlet", "pressure": 0, "temperature": 300},
                "duvar_alt": {"type": "wall", "thermal": "heat-flux", "heat_flux": 500},
                "duvar_ust": {"type": "wall", "thermal": "temperature", "wall_temperature": 310},
                "yan": {"type": "symmetry"}},
 "initial": {"velocity": [0.05, 0, 0], "temperature": 300},
 "numerics": {"convection": "linearUpwind", "relax": {"U": 0.8, "p": 0.3, "T": 0.95}NUMEK},
 "control": {"iterations": ITER, "log_interval": 100, "tolerance": TOL},
 "output": {"dir": "out", "foam": {"enabled": true},
            "reports": [{"name": "T_cikis", "kind": "surface", "operation": "mass-weighted-average", "field": "T", "patch": "outlet"},
                        {"name": "q_alt", "kind": "surface", "operation": "integral", "field": "T", "patch": "duvar_alt"},
                        {"name": "kuvvet", "kind": "force", "patches": ["duvar_alt", "duvar_ust"]}]}}'
SST_CASE='{"schema": "oscar-private-case/1",
 "mesh": {"type": "polyMesh", "path": "constant/polyMesh"},
 "physics": {"flow": true, "energy": false, "turbulence": "k-omega-sst"},
 "turbulence": {"intensity": 0.05, "length_scale": 0.007},
 "fluid": {"rho": 1.225, "mu": 1.7894e-05},
 "boundaries": {"inlet": {"type": "velocity-inlet", "velocity_magnitude": 10.0},
                "outlet": {"type": "pressure-outlet", "pressure": 0}, "walls": {"type": "wall"}},
 "initial": {"velocity": [10, 0, 0]},
 "numerics": {"convection": "linearUpwind", "relax": {"U": 0.7, "p": 0.3, "turbulence": 0.8}NUMEK},
 "control": {"iterations": ITER, "log_interval": 200, "tolerance": TOL},
 "output": {"dir": "out", "vtu": false, "foam": {"enabled": true},
            "reports": [{"name": "p_giris", "kind": "surface", "operation": "area-weighted-average", "field": "p", "patch": "inlet"},
                        {"name": "kuvvet", "kind": "force", "patches": ["walls"]}]}}'
VARS=("varsayilan|3000|{\"U\": 1e-7, \"p\": 1e-6, \"T\": 1e-9}|{\"U\": 1e-6, \"p\": 1e-5, \"turbulence\": 1e-6}||1e-4|1e-4")
[ $HIZLI = 0 ] && VARS+=("siki|2500|{\"U\": 1e-12, \"p\": 1e-12, \"T\": 1e-12, \"continuity\": 1e-12}|{\"U\": 1e-12, \"p\": 1e-12, \"turbulence\": 1e-12, \"continuity\": 1e-12}|, \"p_rel_tol\": 0|1e-9|1e-7")
for v in "${VARS[@]}"; do
  IFS='|' read -r vad iter tlam tsst numek tollam tolsst <<<"$v"
  echo "== kutu laminer + enerji ($vad)"
  echo "$LAM_CASE" | sed "s/ITER/$iter/; s/TOL/$tlam/; s/NUMEK/$numek/" | vaka_kur "kutu_lam_T_$vad" "$IS/_kutu_lam/constant/polyMesh"
  kos_hepsi "kutu_lam_T_$vad"
  bit_ve_fark "kutu_lam_T_$vad" "$tollam" yakinsayan
  echo "== kanal SST ($vad)"
  echo "$SST_CASE" | sed "s/ITER/$iter/; s/TOL/$tsst/; s/NUMEK/$numek/" | vaka_kur "kanal_sst_$vad" "$IS/_kutu_sst/constant/polyMesh"
  kos_hepsi "kanal_sst_$vad"
  bit_ve_fark "kanal_sst_$vad" "$tolsst" yakinsayan
done

# ------------------------------------------------------------------ 4) bölgeli yol (2 bölgelik çatal)
if [ $BOLGE = 1 ] && [ -n "$CATAL" ] && [ -f "$CATAL/owner" ] && [ -n "$BM" ]; then
  echo "== bölgeli yol (2 bölgelik çatal, --regions, --comm mpi)"
  R="$IS/bolgeli"; rm -rf "$R"; mkdir -p "$R"
  T="$IS/bin/decomp_regions_test"
  if [ ! -x "$T" ]; then
    mkdir -p "$IS/bin"
    # shellcheck disable=SC2046
    g++ -std=c++17 -O2 -ffp-contract=off -Wall -Wextra -pthread -I"$OPD/src" -o "$T" "$OPD/tests/decomp_regions_test_main.cpp" \
      $(find "$OPD/src" -name '*.cpp' ! -name main.cpp | LC_ALL=C sort) >"$IS/decomp_regions_test.derle" 2>&1 || { sonuc bolgeli KALDI "decomp_regions_test derlenemedi"; T=""; }
  fi
  U="python3 -B $OPD/tests/bolge_uret.py"
  if [ -n "$T" ] && $U bol --ag "$CATAL" --cikti "$R/b2" --bolge 2 --kesim duzlem --eksen x >"$R/bol.log" 2>&1 \
     && $U birlestir --manifest "$R/b2/bolgeler.json" --cikti "$R/birlesik/constant/polyMesh" >"$R/birlestir.log" 2>&1; then
    sonuc bolgeli GEÇTİ "bolge_uret.py bol (2 bölge) + birlestir"
    # (a) main üzerinden --decompose P --regions
    ( cd "$R" && "$B" --decompose "$P" --regions "$R/b2/bolgeler.json" --root "$R/reg" >"$R/regions.log" 2>&1 ); rc=$?
    sonuc bolgeli "$([ $rc = 0 ] && [ -f "$R/reg/decomp.json" ] && echo GEÇTİ || echo KALDI)" "oscar_private --decompose $P --regions (çıkış $rc)"
    # (b) aynı atamalı tek parça ayrıştırma (test sürücüsü bayt kipi: O/reg ve O/ref)
    "$T" bayt --manifest "$R/b2/bolgeler.json" --merged "$R/birlesik/constant/polyMesh" --parts "$P" --out "$R/ts" --quiet 1 >"$R/bayt.log" 2>&1; rc=$?
    sonuc bolgeli "$([ $rc = 0 ] && echo GEÇTİ || echo KALDI)" "decomp_regions_test bayt: reg ≡ birleşik ağın aynı atamalı ayrıştırması" "$(grep -m1 '^BAYT' "$R/bayt.log" | cut -c1-60)"
    # tek parça referans kökünde decomp.json yok (yalnız writeProcessorMeshes): küme kipi denetimi için bölgeli kökünkü kopyalanır
    [ -f "$R/ts/ref/decomp.json" ] || cp "$R/reg/decomp.json" "$R/ts/ref/decomp.json"
    # decomp.json 'tool' alanı sürüm/ikili adı içerebilir: yalnız processor dizinleri karşılaştırılır
    ok=1; for k in $(seq 0 $((P - 1))); do $K bitdir x "$R/reg/processor$k" "$R/ts/reg/processor$k" >/dev/null || ok=0; done
    sonuc bolgeli "$([ $ok = 1 ] && echo GEÇTİ || echo KALDI)" "main --regions processor*/ ≡ test sürücüsü decomposeRegions (bayt)"
    for w in reg ref; do
      kok="$R/ts/$w"; [ "$w" = reg ] && kok="$R/reg"
      mkdir -p "$R/case_$w"
      cat >"$R/case_$w/case.json" <<EOF
{"schema": "oscar-private-case/1",
 "mesh": {"type": "polyMesh", "path": "$R/birlesik/constant/polyMesh"},
 "physics": {"flow": true, "energy": false, "turbulence": "k-omega-sst"},
 "turbulence": {"intensity": 0.05, "length_scale": 0.007},
 "fluid": {"rho": 1.225, "mu": 1.7894e-05},
 "boundaries": {"inlet": {"type": "velocity-inlet", "velocity_magnitude": 5.0},
                "outlet_ana": {"type": "pressure-outlet", "pressure": 0},
                "outlet_kat2": {"type": "pressure-outlet", "pressure": 0, "length_scale": 0.0035},
                "duvar": {"type": "wall"}, "walls": {"type": "wall"}},
 "numerics": {"convection": "linearUpwind", "relax": {"U": 0.7, "p": 0.3, "turbulence": 0.8}},
 "control": {"iterations": 15, "log_interval": 5, "tolerance": {"U": 1e-12, "p": 1e-12, "turbulence": 1e-12}},
 "output": {"dir": "$R/case_$w/out", "vtu": false, "foam": {"enabled": true, "case_dir": "$kok"},
            "reports": [{"name": "debi_kat2", "kind": "surface", "operation": "mass-flow-rate", "patch": "outlet_kat2"},
                        {"name": "kuvvet", "kind": "force", "patches": ["duvar", "walls"]}]}}
EOF
      ( cd "$R/case_$w" && timeout 900 $MPIRUN -np "$P" "$BM" case.json --comm mpi >"$R/case_$w/mpi.log" 2>&1 ); rc=$?
      sonuc bolgeli "$([ $rc = 0 ] && echo GEÇTİ || echo KALDI)" "--comm mpi $P rank, $w kökü (çıkış $rc)"
    done
    r=$($K bit "bolgeli reg≡ref" "$R/reg" "$R/case_reg/out" 15 "$R/ts/ref" "$R/case_ref/out" 15); echo "  $r"
    case "$r" in *GEÇTİ*) sonuc bolgeli GEÇTİ "BİT: bölgeli ≡ aynı atamalı tek parça (residuals, summary, postProcessing)" "${r#*: }";;
                 *) sonuc bolgeli KALDI "BİT: bölgeli ≡ aynı atamalı tek parça" "${r#*: }";; esac
    ok=1; for k in $(seq 0 $((P - 1))); do $K bitdir x "$R/reg/processor$k/15" "$R/ts/ref/processor$k/15" >/dev/null || ok=0; done
    sonuc bolgeli "$([ $ok = 1 ] && echo GEÇTİ || echo KALDI)" "BİT: processor*/15/ alan dosyaları (bölgeli ≡ tek parça)"
  else
    sonuc bolgeli KALDI "bölge üretimi" "$(tail -1 "$R/bol.log" 2>/dev/null)"
  fi
else
  sonuc bolgeli ATLANDI "--catal / MPI yok ya da --bolge-yok"
fi

# ------------------------------------------------------------------ 5) hata yolları ve CLI
echo "== hata yolları / CLI"
H="$IS/hata"; rm -rf "$H"; mkdir -p "$H/0" "$H/constant"; ln -s "$IS/_kutu_lam/constant/polyMesh" "$H/constant/polyMesh"
sed "s/ITER/5/; s/TOL/{}/; s/NUMEK//" <<<"$LAM_CASE" >"$H/case.json"
t0=$(date +%s); tcp_kos "$H" case.json; rc=$?; t1=$(date +%s)
grep -q "HATA: küme kipi:.*decomp.json" "$H/tcp_r0.log" && st=$(python3 -c "import json;print(json.load(open('$H/out/summary.json'))['status'])" 2>/dev/null)
sonuc hata "$([ $rc = 1 ] && [ "${st:-}" = error ] && [ $((t1 - t0)) -lt 60 ] && echo GEÇTİ || echo KALDI)" "tcp, processor dizini yok -> HATA, çıkış 1, summary error" "çıkış $rc, $((t1 - t0)) s"
( cd "$H" && "$B" case.json --decompose 2 >/dev/null 2>&1 )
t0=$(date +%s); tcp_kos "$H" case.json; rc=$?; t1=$(date +%s)
sonuc hata "$([ $rc = 1 ] && grep -q "ayrıştırma 2 parçalı" "$H/tcp_r0.log" && echo GEÇTİ || echo KALDI)" "tcp, nParts=2 ≠ P=$P -> HATA, çıkış 1" "çıkış $rc, $((t1 - t0)) s"
if [ -n "$BM" ]; then
  mpi_kos "$H" case.json; rc=$?
  sonuc hata "$([ $rc = 1 ] && grep -q "ayrıştırma 2 parçalı" "$H/mpi.log" && echo GEÇTİ || echo KALDI)" "mpi, nParts=2 ≠ P=$P -> HATA, çıkış 1" "çıkış $rc"
fi
for a in "--np 0" "--np x" "--np" "--np 2 --comm tcp"; do
  # shellcheck disable=SC2086
  ( cd "$H" && "$B" case.json $a >np.log 2>&1 ); rc=$?
  sonuc hata "$([ $rc = 2 ] && grep -q "^HATA" "$H/np.log" && echo GEÇTİ || echo KALDI)" "'$a' -> kullanım hatası (2)" "çıkış $rc"
done
( cd "$H" && "$B" case.json --np 2 --version >v.log 2>&1 ); rc=$?
sonuc hata "$([ $rc = 0 ] && grep -q "^OSCAR Private" "$H/v.log" && echo GEÇTİ || echo KALDI)" "--version önceliği (--np ile)"
"$B" --help >"$H/help.log" 2>&1; ok=1
for f in --np --comm --reduce --decompose --regions --reconstruct; do grep -q -- "$f" "$H/help.log" || ok=0; done
sonuc hata "$([ $ok = 1 ] && echo GEÇTİ || echo KALDI)" "--help: --np --comm --reduce --decompose --regions --reconstruct"
rm -f "$SIR"

echo
printf '%-9s | %-12s | %-62s | %s\n' durum vaka ölçüt değer
printf -- '-%.0s' $(seq 1 150); echo
for s in "${SONUC[@]}"; do echo "$s"; done
echo "KALDI: $NK"
[ $NK = 0 ]
