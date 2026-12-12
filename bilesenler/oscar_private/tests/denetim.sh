#!/usr/bin/env bash
# OSCAR Private — bağımsız denetim betiği (D-3). Her dalga sonunda koşulur; kaynağı DEĞİŞTİRMEZ.
# Kullanım: bash tests/denetim.sh [--taban DIZIN] [--hepsi] [--is DIZIN]
#   --taban DIZIN  Karşılaştırma tabanı (SHA-256): DIZIN/src altındaki dosyalarla OP/src birebir aynı mı?
#                  (varsayılan: yok -> yalnız manifest üretilir; $OP_TABAN ortam değişkeni de olur)
#   --hepsi        Sanitizer koşusuna cavity ve turbulent_channel vakalarını da kat (yavaş)
#   --is DIZIN     Çalışma/çıktı dizini (varsayılan $HOME/d3_build). OP/ İÇİNDE OLAMAZ.
# Denetimler:
#   1. Dosya envanteri: istenmeyen dosya (__pycache__, out_*, *.o/*.exe/*.pyc, bin/, build/, ikili) taraması, SHA-256 manifest
#   2. Bağımlılık yasağı: #include sınıflandırması (yalnız C++17 std; windows.h/direct.h yalnız _WIN32 altında;
#      sys/stat.h yalnız POSIX kolunda; "..." include'ları src/ içinde bulunmalı) + lisans/telif/kopya ifadesi taraması
#   3. Derleme: -Wall -Wextra (0 olmalı -> GEÇMEZ) ve katı küme -Wpedantic -Wshadow -Wconversion (UYARI olarak raporlanır)
#   4. Sanitizer (-fsanitize=address,undefined): poiseuille, conduction, heated_channel (+ --hepsi) koşusu, bulgu taraması
#   5. Denetim sonrası OP/ içeriği değişmedi mi (betik OP/ içine yazmaz)
# Çıkış kodu: 0 = tüm denetimler GEÇTİ (UYARI olabilir), 1 = en az bir GEÇMEDİ, 2 = kullanım hatası.
set -u
export LC_ALL=C.UTF-8 2>/dev/null || true

OP="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
IS="${HOME}/d3_build"
TABAN="${OP_TABAN:-}"
HEPSI=0
CXX="${CXX:-g++}"
while [ $# -gt 0 ]; do
  case "$1" in
    --taban) TABAN="$2"; shift 2;;
    --hepsi) HEPSI=1; shift;;
    --is) IS="$2"; shift 2;;
    -h|--help) sed -n 2,20p "${BASH_SOURCE[0]}"; exit 0;;
    *) echo "bilinmeyen argüman: $1"; exit 2;;
  esac
done
mkdir -p "$IS" || { echo "çalışma dizini oluşturulamadı: $IS"; exit 2; }
IS="$(cd "$IS" && pwd)"
case "$IS/" in "$OP"/*) echo "HATA: çalışma dizini OP/ içinde olamaz ($IS)"; exit 2;; esac
SRC="$OP/src"
FAIL=0; WARN=0
gec()  { echo "  [GEÇTİ]  $*"; }
gecmez() { echo "  [GEÇMEDİ] $*"; FAIL=$((FAIL+1)); }
uyari() { echo "  [UYARI]  $*"; WARN=$((WARN+1)); }

find "$OP" -mindepth 1 | sort > "$IS/oncesi.lst"

echo "== OSCAR Private denetimi: $OP  (çalışma: $IS, derleyici: $($CXX --version | head -1))"

# ------------------------------------------------------------------ 1. envanter / taşıma bütünlüğü
echo "-- 1. Dosya envanteri ve bütünlük"
( cd "$OP" && find src -type f -print0 | xargs -0 sha256sum | sort -k2 ) > "$IS/manifest.sha256"
NSRC=$(wc -l < "$IS/manifest.sha256")
echo "  src dosyası: $NSRC ; manifest: $IS/manifest.sha256 ; birleşik özet: $(awk '{print $1}' "$IS/manifest.sha256" | sha256sum | cut -c1-16)"
if [ -n "$TABAN" ]; then
  if [ -d "$TABAN/src" ]; then
    ( cd "$TABAN" && find src -type f -print0 | xargs -0 sha256sum | sort -k2 ) > "$IS/taban.sha256"
    if diff -q "$IS/manifest.sha256" "$IS/taban.sha256" >/dev/null; then gec "src, tabanla ($TABAN/src) dosya dosya SHA-256 aynı ($NSRC dosya)"
    else gecmez "src tabandan farklı:"; diff "$IS/taban.sha256" "$IS/manifest.sha256" | sed 's/^/      /'; fi
  else gecmez "taban dizini yok: $TABAN/src"; fi
else
  echo "  (taban verilmedi: --taban DIZIN ile karşılaştırma yapılır)"
fi
# kaynak düzeni (kategoriler + katman yönü; docs/KAYNAK_DUZENI.md)
if python3 -B "$OP/tests/kaynak_duzeni.py" --sessiz > "$IS/kaynak_duzeni.out" 2>&1; then gec "kaynak düzeni (tests/kaynak_duzeni.py)"
else gecmez "kaynak düzeni ihlali:"; sed 's/^/      /' "$IS/kaynak_duzeni.out"; fi
# istenmeyen dosyalar
# GUI/ (FoamStudio kopyası, OSCAR Private arayüzü) bu çözücü denetiminin dosya-hijyeni adımlarına girmez:
# görseller (png/ico), CRLF betikleri vardır; kendi testleri GUI/tests altındadır. Kişisel yol taraması GUI'yi de kapsar.
ISTENMEYEN=$(find "$OP" -path "$OP/GUI" -prune -o \( -name '__pycache__' -o -name '*.pyc' -o -name '*.o' -o -name '*.obj' -o -name '*.a' -o -name '*.so' \
  -o -name '*.exe' -o -name '*.dll' -o -name '*.out' -o -name 'a.out' -o -name '*.log' -o -name '*.stop' -o -name '*.vtu' -o -name '*.vtp' \
  -o -name 'out_*' -o -name 'results' -o -name 'build' -o -name 'bin' -o -name '.git' -o -name '*.orig' -o -name '*.rej' -o -name '*~' \) -print 2>/dev/null)
if [ -z "$ISTENMEYEN" ]; then gec "istenmeyen dosya/dizin yok (__pycache__, out_*, ikili, derleme artığı)"
else
  # bin/ yalnız derle_windows.sh çıktısıdır -> UYARI; diğerleri GEÇMEDİ
  while IFS= read -r f; do
    case "$f" in "$OP/bin"|"$OP/bin/"*) uyari "bin/ mevcut (derle_windows.sh çıktısı klasör içinde): ${f#$OP/}";;
                 *) gecmez "istenmeyen: ${f#$OP/}";; esac
  done <<< "$ISTENMEYEN"
fi
# ikili dosya (ELF/PE/Mach-O/NUL baytı) taraması
IKILI=""
while IFS= read -r f; do
  case "$f" in "$OP/bin/oscar_private.exe") continue;; esac   # beklenen derleme çıktısı (yukarıda UYARI)
  if [ -s "$f" ] && [ "$(head -c 4096 "$f" | tr -d '\000' | wc -c)" != "$(head -c 4096 "$f" | wc -c)" ]; then IKILI="$IKILI ${f#$OP/}"; fi
done < <(find "$OP" -path "$OP/GUI" -prune -o -type f -print)
[ -z "$IKILI" ] && gec "ikili (NUL baytlı) dosya yok" || gecmez "ikili dosya(lar):$IKILI"
# CRLF / BOM
CR=$(grep -rlI --exclude-dir=GUI $'\r' "$OP" 2>/dev/null | sed "s|$OP/||" | tr '\n' ' ')
[ -z "$CR" ] && gec "CRLF satır sonu yok" || uyari "CRLF satır sonu: $CR"
# beklenen üst düzey yapı
for d in src tests docs; do [ -d "$OP/$d" ] || gecmez "beklenen dizin yok: $d"; done
for f in OKUBENI.md derle.sh derle_windows.sh docs/SOZLESME.md tests/regresyon.py tests/vturead.py; do [ -f "$OP/$f" ] || gecmez "beklenen dosya yok: $f"; done

# ------------------------------------------------------------------ 2. bağımlılık yasağı
echo "-- 2. Bağımlılık yasağı"
STD="algorithm any array atomic bitset cassert cctype cerrno cfenv cfloat charconv chrono cinttypes climits clocale cmath codecvt complex condition_variable cstdarg cstddef cstdint cstdio cstdlib cstring ctime cuchar cwchar cwctype deque exception execution filesystem forward_list fstream functional future initializer_list iomanip ios iosfwd iostream istream iterator limits list locale map memory memory_resource mutex new numeric optional ostream queue random ratio regex scoped_allocator set shared_mutex sstream stack stdexcept streambuf string string_view strstream system_error thread tuple type_traits typeindex typeinfo unordered_map unordered_set utility valarray variant vector"
awk -v std="$STD" -v srcdir="$SRC" '
BEGIN { n=split(std,a," "); for(i=1;i<=n;i++) S[a[i]]=1; depth=0
  n=split("windows.h direct.h winsock2.h ws2tcpip.h",wa," "); for(i=1;i<=n;i++) WINH[wa[i]]=1
  n=split("sys/stat.h sys/types.h sys/socket.h sys/wait.h netinet/in.h netinet/tcp.h arpa/inet.h netdb.h unistd.h poll.h spawn.h fcntl.h",pa," "); for(i=1;i<=n;i++) POSIXH[pa[i]]=1
  n=split("errno.h signal.h",ca," "); for(i=1;i<=n;i++) CSTD[ca[i]]=1 }
FNR==1 { depth=0 }
{
  line=$0; sub(/\r$/,"",line)
  if (match(line,/^[ \t]*#[ \t]*(ifdef|ifndef|if)[ \t]+/)) { c=line; sub(/^[ \t]*#[ \t]*(ifdef|ifndef|if)[ \t]+/,"",c); kind=line; sub(/^[ \t]*#[ \t]*/,"",kind); sub(/[ \t].*/,"",kind);
      gsub(/[ \t]+$/,"",c); if(kind=="ifndef") c="!" c; depth++; cond[depth]=c; next }
  if (match(line,/^[ \t]*#[ \t]*else/)) { if(depth>0){ if(substr(cond[depth],1,1)=="!") cond[depth]=substr(cond[depth],2); else cond[depth]="!" cond[depth] } next }
  if (match(line,/^[ \t]*#[ \t]*endif/)) { if(depth>0) depth--; next }
  if (match(line,/^[ \t]*#[ \t]*include[ \t]*[<"]/)) {
    h=line; sub(/^[ \t]*#[ \t]*include[ \t]*/,"",h); q=substr(h,1,1); sub(/^[<"]/,"",h); sub(/[>"].*/,"",h)
    win=0; nonwin=0; lin=0; mpi=0; h5=0; for(i=1;i<=depth;i++){ if(cond[i]=="_WIN32"||cond[i]=="defined(_WIN32)") win=1; if(cond[i]=="!_WIN32"||cond[i]=="!defined(_WIN32)") nonwin=1; if(cond[i]=="__linux__"||cond[i]=="defined(__linux__)") lin=1; if(cond[i]=="OSCAR_WITH_MPI"||cond[i]=="defined(OSCAR_WITH_MPI)") mpi=1; if(cond[i]=="OSCAR_WITH_HDF5"||cond[i]=="defined(OSCAR_WITH_HDF5)") h5=1 }
    sinif="";
    if (q=="\"") { if ((getline t < (srcdir "/" h)) >= 0) { sinif="YEREL" } else sinif="YASAK(yerel dosya yok)"; close(srcdir "/" h) }
    else if (h in S) sinif="STD"
    else if (h in WINH) sinif= win ? "PLATFORM(_WIN32)" : "YASAK(_WIN32 dışında Windows başlığı)"
    else if (h in CSTD) sinif="STD(C)"
    else if (h=="sys/prctl.h") sinif= (nonwin && lin) ? "PLATFORM(POSIX+__linux__)" : "YASAK(POSIX/__linux__ kolu dışında sys/prctl.h)"
    else if (h=="mpi.h") sinif= mpi ? "KOSULLU(OSCAR_WITH_MPI; kümenin MPI kurulumu, varsayılan derlemede yok)" : "YASAK(OSCAR_WITH_MPI dışında mpi.h)"
    else if (h=="hdf5.h") sinif= (h5 && FILENAME ~ /io\/output\/hdf5\/H5File\.cpp$/) ? "KOSULLU(OSCAR_WITH_HDF5; tek dış bağımlılık, statik)" : "YASAK(hdf5.h yalnız io/output/hdf5/H5File.cpp içinde, OSCAR_WITH_HDF5 altında)"
    else if (h in POSIXH) sinif= nonwin ? "PLATFORM(POSIX)" : "YASAK(POSIX kolu dışında " h ")"
    else sinif="YASAK(standart dışı)"
    printf "%s:%d\t%s\t%s\t%s\n", FILENAME, FNR, h, (q=="\""?"\"\"":"<>"), sinif
  }
}' $(find "$SRC" -name '*.cpp' -o -name '*.hpp' | LC_ALL=C sort) | sed "s|$SRC/|src/|" > "$IS/includes.tsv"
NINC=$(wc -l < "$IS/includes.tsv")
echo "  toplam #include: $NINC (liste: $IS/includes.tsv)"
awk -F'\t' '{c[$4]++} END{for(k in c) printf "    %-34s %d\n", k, c[k]}' "$IS/includes.tsv" | sort
if grep -q 'YASAK' "$IS/includes.tsv"; then gecmez "yasak include:"; grep 'YASAK' "$IS/includes.tsv" | sed 's/^/      /'
else gec "tüm include'lar std / yerel / koşullu platform"; fi
echo "  kullanılan std başlıkları: $(awk -F'\t' '$4=="STD"{print $2}' "$IS/includes.tsv" | sort -u | tr '\n' ' ')"
# dış proje adı / lisans / telif taraması (kod + belge + betik)
LIC=$(grep -rnIiE '\bgpl\b|lgpl|copyright|licen[sc]e|spdx|\(c\) *(19|20)[0-9][0-9]|all rights reserved|©|nlohmann|\beigen\b|petsc|hypre|amgcl|boost|include *[<"]vtk|foamstudio|copied from|taken from|adapted from|derived from' \
  "$OP/src" "$OP/derle.sh" "$OP/derle_windows.sh" "$OP/tests/regresyon.py" "$OP/tests/vturead.py" 2>/dev/null | sed "s|$OP/||")
if [ -z "$LIC" ]; then gec "lisans/telif/kopya ifadesi yok (src, betikler)"; else uyari "lisans/telif/dış-proje ifadesi eşleşmeleri (elle değerlendir):"; echo "$LIC" | sed 's/^/      /'; fi
OF=$(grep -rnIiE 'openfoam' "$OP/src" | sed "s|$OP/||")
[ -n "$OF" ] && { echo "  OpenFOAM anmaları (yalnız dosya biçimi uyumu kabul; her satırı değerlendir):"; echo "$OF" | sed 's/^/      /'; }
# OpenFOAM kodu izi: FOAM_ makroları / Foam:: ad alanı / fvCFD
# İstisna (kontrollü): src/io/output/foam_output.cpp'de OpenFOAM DOSYA BİÇİMİ başlığı için zorunlu sınıf adı dizgileri
# ("volScalarField"/"volVectorField", tırnak içinde). Bu dizgiler satırdan silinip desen yeniden aranır; satırda
# başka bir iz kalırsa yine GEÇMEZ.
FOAMDESEN='Foam::|namespace Foam|fvCFD|fvMesh|volScalarField|FOAM_|WM_PROJECT|#include *"(fv|vol|surface)[A-Za-z]*\.H"'
FOAMKOD=$(grep -rnIE "$FOAMDESEN" "$OP/src" | sed "s|$OP/||" | while IFS= read -r satir; do
  case "$satir" in
    src/io/output/foam_output.cpp:*) printf '%s\n' "$satir" | sed -E 's/"vol(Scalar|Vector)Field"//g' | grep -qE "$FOAMDESEN" && printf '%s\n' "$satir" ;;
    *) printf '%s\n' "$satir" ;;
  esac
done)
[ -z "$FOAMKOD" ] && gec "OpenFOAM kod izi yok (Foam::, fvMesh, volScalarField, FOAM_*)" || gecmez "OpenFOAM kod izi: $FOAMKOD"
# kişisel yol / gizli bilgi taraması (OP/ içindeki tüm metin dosyaları; D-3 Dalga 1 eklemesi)
KISISEL=$(grep -rnIE 'C:\\\\Users|C:/Users|/sessions/|/home/claude|ghp_|sk-[A-Za-z0-9]{20}|BEGIN (RSA|PRIVATE)' "$OP" --exclude-dir=__pycache__ --exclude=denetim.sh 2>/dev/null | sed "s|$OP/||")
[ -z "$KISISEL" ] && gec "kişisel yol/gizli bilgi izi yok (OP/ metin dosyaları)" || gecmez "kişisel yol/gizli bilgi: $KISISEL"
# derleme betikleri harici kütüphane bağlıyor mu
if grep -nE -- '-l[a-zA-Z]|-I */|-L */|pkg-config|find_package|FetchContent' "$OP/derle.sh" "$OP/derle_windows.sh" >/dev/null 2>&1; then
  uyari "derleme betiklerinde -l/-I/-L/pkg-config: $(grep -nE -- '-l[a-zA-Z]|-I */|-L */|pkg-config' "$OP/derle.sh" "$OP/derle_windows.sh" | tr '\n' ' ')"
else gec "derleme betikleri harici kütüphane/-I/-L içermiyor"; fi

# ------------------------------------------------------------------ 3. derleme sağlamlığı
if [ "${D3_HIZLI:-0}" -eq 1 ]; then echo "-- 3. (atlandı: D3_HIZLI=1)"; else
echo "-- 3. Derleme uyarıları"
: > "$IS/wallextra.log"; : > "$IS/strict.log"
for f in $(find "$SRC" -name '*.cpp' | LC_ALL=C sort); do
  "$CXX" -std=c++17 -O2 -Wall -Wextra -I"$SRC" -fsyntax-only "$f" >> "$IS/wallextra.log" 2>&1
  "$CXX" -std=c++17 -O1 -Wall -Wextra -Wpedantic -Wshadow -Wconversion -I"$SRC" -fsyntax-only "$f" >> "$IS/strict.log" 2>&1
done
NE=$(grep -c 'error:' "$IS/strict.log")
NWE=$(grep 'warning:' "$IS/wallextra.log" | sort -u | wc -l)
NWS=$(grep 'warning:' "$IS/strict.log" | sort -u | wc -l)
[ "$NE" -eq 0 ] && gec "derleme hatası yok" || gecmez "derleme hatası: $NE (bkz. $IS/strict.log)"
[ "$NWE" -eq 0 ] && gec "-Wall -Wextra: 0 uyarı" || { gecmez "-Wall -Wextra: $NWE uyarı (bkz. $IS/wallextra.log)"; grep 'warning:' "$IS/wallextra.log" | sort -u | head -20 | sed 's/^/      /'; }
if [ "$NWS" -eq 0 ]; then gec "katı küme (-Wpedantic -Wshadow -Wconversion): 0 uyarı"
else
  uyari "katı küme: $NWS tekil uyarı (bkz. $IS/strict.log); türlere göre:"
  grep 'warning:' "$IS/strict.log" | sort -u | sed -E 's/.*\[(-W[^]]*)\]$/\1/' | sort | uniq -c | sed 's/^/      /'
  echo "    dosyalara göre:"; grep 'warning:' "$IS/strict.log" | sort -u | awk -F: '{print $1}' | sed "s|$OP/||" | sort | uniq -c | sed 's/^/      /'
  grep 'warning:' "$IS/strict.log" | sort -u | head -12 | sed "s|$OP/||; s/^/      /"
fi
# derle.sh kendi kapısı (0 uyarı) — çıktı çalışma dizinine
if bash "$OP/derle.sh" "$IS/derle_o2/oscar_private" >"$IS/derle_sh.out" 2>&1; then gec "derle.sh başarılı ve 0 uyarı"; else gecmez "derle.sh başarısız: $(tail -3 "$IS/derle_sh.out" | tr '\n' ' ')"; fi

fi

# ------------------------------------------------------------------ 4. sanitizer
echo "-- 4. Sanitizer (ASan+UBSan) koşusu"
SAN="$IS/op_san"
if { [ -x "$SAN" ] && [ -z "$(find "$SRC" -newer "$SAN" -type f)" ]; } || "$CXX" -std=c++17 -O1 -g -fsanitize=address,undefined -fno-omit-frame-pointer -I"$SRC" -o "$SAN" $(find "$SRC" -name "*.cpp" | LC_ALL=C sort) >"$IS/san_build.log" 2>&1; then
  gec "sanitizer derlemesi başarılı"
  RUN="$IS/runs"; mkdir -p "$RUN"; cp -r "$OP/tests/cases/." "$RUN/"   # önceki koşunun çıktıları (out_*) kalır; summary.json yeniden yazılır
  # (vaka:iterasyon) — iterasyon verilirse kısa koşu için "iterations" sed ile değiştirilir (kopya üzerinde)
  VAKALAR="poiseuille:0 conduction:0 heated_channel:0 turb_channel_20:40 thermal_turb_channel:40 skew_poiseuille:150 zigzag_poiseuille:150"
  [ "$HEPSI" -eq 1 ] && VAKALAR="$VAKALAR cavity:0 turbulent_channel:0 turb_channel_44:0 turb_channel_62:0 turb_channel_resolved:0"
  for cv in $VAKALAR; do
    c="${cv%%:*}"; it="${cv##*:}"; cf="$RUN/$c.json"
    if [ "${it:-0}" -gt 0 ]; then cf="$RUN/${c}_kisa.json"; sed -E "s/\"iterations\": *[0-9]+/\"iterations\": $it/" "$RUN/$c.json" > "$cf"; fi
    od=$(sed -nE 's/.*"dir": *"([^"]+)".*/\1/p' "$cf" | head -1)
    if [ -f "$IS/$c.san.ok" ] && [ "$IS/$c.san.ok" -nt "$SAN" ] && [ "$IS/$c.san.ok" -nt "$OP/tests/cases/$c.json" ]; then cat "$IS/$c.san.ok"; continue; fi
    rm -rf "$RUN/$od"; t0=$(date +%s)
    ASAN_OPTIONS=detect_leaks=1:halt_on_error=1 UBSAN_OPTIONS=print_stacktrace=1:halt_on_error=1 \
      timeout 900 "$SAN" "$cf" > "$IS/$c.san.log" 2>&1; rc=$?
    dt=$(( $(date +%s) - t0 ))
    nb=$(grep -ciE 'runtime error|AddressSanitizer|LeakSanitizer|UndefinedBehaviorSanitizer' "$IS/$c.san.log")
    if [ "$rc" -eq 0 ] && [ "$nb" -eq 0 ] && [ -s "$RUN/$od/summary.json" ]; then gec "$c (it=${it}): çıkış 0, sanitizer bulgusu 0, summary.json var (${dt}s)" | tee "$IS/$c.san.ok"
    else gecmez "$c: çıkış=$rc, sanitizer satırı=$nb (bkz. $IS/$c.san.log)"; grep -iE 'runtime error|Sanitizer|HATA' "$IS/$c.san.log" | head -5 | sed 's/^/      /'; fi
  done
  # yeni vaka anahtarları için geçersiz değer senaryoları (İP-3): her biri sanitizer altında temiz ve çıkış 1 olmalı
  python3 -B - "$RUN/thermal_turb_channel.json" "$IS/gecersiz" <<'PYEOF'
import json, sys, os
base = json.load(open(sys.argv[1])); out = sys.argv[2]; os.makedirs(out, exist_ok=True)
def mk(name, f):
    c = json.loads(json.dumps(base)); f(c); json.dump(c, open(os.path.join(out, name + '.json'), 'w'))
mk('E_kucuk', lambda c: c['turbulence'].update(E=0.5))
mk('E_bir', lambda c: c['turbulence'].update(E=1.0))
mk('E_inf', lambda c: c['turbulence'].update(E=1e999))
mk('E_metin', lambda c: c['turbulence'].update(E='abc'))
mk('kappa_sifir', lambda c: c['turbulence'].update(kappa=0))
mk('kappa_negatif', lambda c: c['turbulence'].update(kappa=-0.41))
mk('wf_sacma', lambda c: c['turbulence'].update(wall_function='xyz'))
mk('wf_sayi', lambda c: c['turbulence'].update(wall_function=3))
mk('ow_sacma', lambda c: c['turbulence'].update(omega_wall='xyz'))
mk('wsc_metin', lambda c: c['turbulence'].update(wall_strain_correction='evet'))
mk('bilinmeyen_anahtar', lambda c: c['turbulence'].update(E_typo=9.8))
mk('skew_negatif', lambda c: c['mesh'].update(skew=-0.1))
mk('skew_buyuk', lambda c: c['mesh'].update(skew=0.95))
mk('skew_bir', lambda c: c['mesh'].update(skew=1))
mk('skew_inf', lambda c: c['mesh'].update(skew=1e999))
mk('skew_metin', lambda c: c['mesh'].update(skew='x'))
mk('skew_dizi', lambda c: c['mesh'].update(skew=[0.1]))
mk('skew_n1', lambda c: c['mesh'].update(skew=0.5, n=[1, 20, 1]))
mk('skew_n2', lambda c: c['mesh'].update(skew=0.9, n=[2, 2, 1]))
mk('zigzag_negatif', lambda c: c['mesh'].update(zigzag=-5))
mk('zigzag_buyuk', lambda c: c['mesh'].update(zigzag=50))
mk('zigzag_inf', lambda c: c['mesh'].update(zigzag=1e999))
mk('zigzag_skew', lambda c: c['mesh'].update(zigzag=25, skew=0.5))
mk('zigzag_ters', lambda c: c['mesh'].update(zigzag=45, n=[10, 40, 1]))
mk('zigzag_n1', lambda c: c['mesh'].update(zigzag=25, n=[3, 1, 1]))
# İP-3z2: numerics.skew_correction
mk('sc_limit_sifir', lambda c: c['numerics'].update(skew_correction={'limit': 0}))
mk('sc_limit_negatif', lambda c: c['numerics'].update(skew_correction={'limit': -0.5}))
mk('sc_limit_buyuk', lambda c: c['numerics'].update(skew_correction={'limit': 11}))
mk('sc_limit_inf', lambda c: c['numerics'].update(skew_correction={'limit': 1e999}))
mk('sc_bound_sacma', lambda c: c['numerics'].update(skew_correction={'bound': 'xyz'}))
mk('sc_dizi', lambda c: c['numerics'].update(skew_correction=[0.5]))
mk('sc_metin', lambda c: c['numerics'].update(skew_correction='neighbours'))
mk('sc_bilinmeyen', lambda c: c['numerics'].update(skew_correction={'limit': 0.5, 'bund': 'cell'}))
mk('sc_kapali', lambda c: c['numerics'].update(skew_correction={'enabled': False}))
mk('sc_gecerli', lambda c: c['numerics'].update(skew_correction={'enabled': True, 'limit': 10, 'bound': 'cell'}))
PYEOF
  for f in "$IS"/gecersiz/*.json; do
    b=$(basename "$f" .json)
    "$SAN" "$f" --check > "$IS/gecersiz/$b.log" 2>&1; rc=$?
    nb=$(grep -ciE 'runtime error|AddressSanitizer|LeakSanitizer' "$IS/gecersiz/$b.log")
    case "$b" in
      skew_n1|skew_n2|zigzag_n1|bilinmeyen_anahtar|sc_bilinmeyen|sc_kapali|sc_gecerli) exp_ok=1;;   # geçerli sınır durumu / yalnız UYARI verilen bilinmeyen anahtar: çıkış 0 beklenir
      E_metin|skew_metin|skew_dizi|wsc_metin) exp_ok=2;;   # tür uyuşmazlığı: Json::num/boolean sessizce varsayılana düşer (UYARI olarak raporla)
      *) exp_ok=0;;
    esac
    if [ "$nb" -ne 0 ]; then gecmez "geçersiz-değer $b: sanitizer bulgusu=$nb"
    elif [ "$exp_ok" -eq 2 ] && [ "$rc" -eq 0 ]; then uyari "tür uyuşmazlığı $b: hata verilmedi, değer sessizce varsayılana düştü (Json::num/boolean yumuşak tür)"
    elif [ "$exp_ok" -eq 1 ] && [ "$rc" -eq 0 ]; then gec "sınır-değer $b: --check çıkış 0, bulgu 0"
    elif [ "$exp_ok" -eq 0 ] && [ "$rc" -eq 1 ]; then gec "geçersiz-değer $b: çıkış 1, bulgu 0 ($(grep -m1 -iE 'HATA|hata' "$IS/gecersiz/$b.log" | cut -c1-80))"
    else gecmez "$b: çıkış=$rc (beklenen $([ $exp_ok -eq 1 ] && echo 0 || echo 1)); bkz. $IS/gecersiz/$b.log"; fi
  done
  # hata yolları: bozuk girdi sanitizer altında temiz ve çıkış 1 olmalı
  echo '{bad' > "$IS/bad_json.json"; echo '{"mesh":{"type":"box","n":[0,1,1]}}' > "$IS/bad_n.json"
  for b in bad_json bad_n; do
    "$SAN" "$IS/$b.json" > "$IS/$b.san.log" 2>&1; rc=$?
    nb=$(grep -ciE 'runtime error|AddressSanitizer|LeakSanitizer' "$IS/$b.san.log")
    [ "$rc" -eq 1 ] && [ "$nb" -eq 0 ] && gec "hata yolu $b: çıkış 1, bulgu 0" || gecmez "hata yolu $b: çıkış=$rc, bulgu=$nb"
  done
  "$SAN" "$RUN/poiseuille.json" --check-mesh --write-mesh "$IS/wm" > "$IS/checkmesh.san.log" 2>&1; rc=$?
  nb=$(grep -ciE 'runtime error|AddressSanitizer|LeakSanitizer' "$IS/checkmesh.san.log")
  [ "$rc" -eq 0 ] && [ "$nb" -eq 0 ] && gec "--check-mesh --write-mesh: çıkış 0, bulgu 0" || gecmez "--check-mesh/--write-mesh: çıkış=$rc, bulgu=$nb"
else
  gecmez "sanitizer derlemesi başarısız (bkz. $IS/san_build.log)"
fi

# ------------------------------------------------------------------ 4b. SHA-256/HMAC doğruluğu, TCP ve Windows exe
echo "-- 4b. SHA-256/HMAC (python hashlib/hmac ile çapraz sınama), platform başlıkları, Windows exe"
echo "  platform (koşullu) başlıklar:"; awk -F"\t" '$4 ~ /^PLATFORM/ {printf "      %s  <%s>  %s\n",$1,$2,$4}' "$IS/includes.tsv" | sort -u | head -60
cat > "$IS/sha_drv.cpp" <<'CPPEOF'
#include "parallel/communication/comm_tcp.hpp"
#include <cstdio>
#include <iostream>
#include <string>
int main() {   // satır: "S <hex>" -> sha256 ; "H <hexkey> <hexmsg>" -> hmac
    auto unhex = [](const std::string& h) { std::string o; for (size_t i = 0; i + 1 < h.size(); i += 2) o.push_back(static_cast<char>(std::stoi(h.substr(i, 2), nullptr, 16))); return o; };
    std::string t, a, b;
    while (std::cin >> t) {
        if (t == "S") { std::cin >> a; if (a == "-") a.clear(); std::string m = unhex(a); std::cout << oscar::toHex(oscar::sha256(m.data(), m.size())) << "\n"; }
        else { std::cin >> a >> b; if (a == "-") a.clear(); if (b == "-") b.clear(); std::cout << oscar::toHex(oscar::hmacSha256(unhex(a), unhex(b))) << "\n"; }
    }
}
CPPEOF
if "$CXX" -std=c++17 -O1 -fsanitize=address,undefined -pthread -I"$SRC" "$IS/sha_drv.cpp" "$SRC/parallel/communication/comm_tcp.cpp" "$SRC/parallel/communication/comm_thread.cpp" -o "$IS/sha_drv" > "$IS/sha_drv.log" 2>&1; then
  python3 -B - "$IS/sha_drv" <<'PYEOF'
import hashlib, hmac, os, random, subprocess, sys
random.seed(7); lines=[]; exp=[]
lens=list(range(0,140))+[247,255,256,257,1000,4095,65537]
for n in lens:
    m=os.urandom(n); lines.append('S '+(m.hex() or '-')); exp.append(hashlib.sha256(m).hexdigest())
for kl in [0,1,31,32,63,64,65,100,200]:
    for ml in [0,1,55,56,64,100,1000]:
        k=os.urandom(kl); m=os.urandom(ml); lines.append('H %s %s'%(k.hex() or '-', m.hex() or '-')); exp.append(hmac.new(k,m,hashlib.sha256).hexdigest())
# RFC'den bağımsız standart vektörler: "abc", boş, 1e6 'a'
for m in [b'abc', b'', b'a'*1000000]:
    lines.append('S '+(m.hex() or '-')); exp.append(hashlib.sha256(m).hexdigest())
out=subprocess.run([sys.argv[1]],input='\n'.join(lines)+'\n',capture_output=True,text=True)
got=out.stdout.split()
bad=[i for i,(g,e) in enumerate(zip(got,exp)) if g!=e]
print('SHA/HMAC sınaması: %d vektör, uyuşmayan %d, çıkış %d, sanitizer çıktısı %d bayt'%(len(exp),len(bad),out.returncode,len(out.stderr)))
sys.exit(1 if bad or len(got)!=len(exp) or out.returncode or out.stderr else 0)
PYEOF
  [ $? -eq 0 ] && gec "SHA-256/HMAC-SHA256 hashlib/hmac ile bire bir (ASan/UBSan temiz)" || gecmez "SHA-256/HMAC uyuşmazlığı"
else gecmez "sha_drv derlenemedi ($IS/sha_drv.log)"; fi
EXE="$OP/bin/oscar_private.exe"
if [ -f "$EXE" ]; then
  YENI=$(find "$OP/src" -type f -newer "$EXE" | sed "s|$OP/||" | tr '\n' ' ')
  [ -z "$YENI" ] && gec "exe tüm src dosyalarından yeni" || gecmez "exe eski (şu src dosyaları exe'den yeni): $YENI"
  [ -z "$(find "$OP/derle_windows.sh" -newer "$EXE")" ] || uyari "derle_windows.sh exe'den yeni"
  if command -v x86_64-w64-mingw32-objdump >/dev/null 2>&1 || command -v objdump >/dev/null 2>&1; then
    OD=$(command -v x86_64-w64-mingw32-objdump || command -v objdump)
    echo "  exe DLL bağımlılıkları: $("$OD" -p "$EXE" 2>/dev/null | awk '/DLL Name/{print $3}' | sort -u | tr '\n' ' ')"
  fi
  echo "  exe SHA-256: $(sha256sum "$EXE" | cut -c1-64)"
  KY=$(grep -aoE 'C:\\Users[^"[:cntrl:]]{0,40}|/home/[a-z]+[^"[:cntrl:]]{0,30}|/sessions/[^"[:cntrl:]]{0,30}' "$EXE" | sort -u | head -5)
  [ -z "$KY" ] && gec "exe içinde kişisel yol/kullanıcı adı izi yok" || gecmez "exe içinde kişisel yol izi: $KY"
fi

# ------------------------------------------------------------------ 5. OP/ değişmedi mi
echo "-- 5. OP/ içeriği"
find "$OP" -mindepth 1 | sort > "$IS/sonrasi.lst"
if diff -q "$IS/oncesi.lst" "$IS/sonrasi.lst" >/dev/null; then gec "denetim OP/ içine dosya yazmadı/silmedi"
else gecmez "OP/ içeriği denetim sırasında değişti:"; diff "$IS/oncesi.lst" "$IS/sonrasi.lst" | sed 's/^/      /'; fi

echo "== SONUÇ: GEÇMEDİ=$FAIL  UYARI=$WARN  ->  $([ "$FAIL" -eq 0 ] && echo GEÇER || echo GEÇMEZ)"
[ "$FAIL" -eq 0 ] && exit 0 || exit 1
