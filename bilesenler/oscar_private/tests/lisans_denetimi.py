#!/usr/bin/env python3
"""OSCAR Private — temiz oda lisans denetimi (yol haritası "Temiz oda kuralları", CI lisans denetimi).

Kullanım:
    python3 -B tests/lisans_denetimi.py [--kaynak OPENFOAM_DIZINI] [--onbellek DOSYA] [--oz-test] [--ozet-md DOSYA]
                                        [--ayrinti]

  --kaynak D     OpenFOAM kaynak ağacı (ör. OpenFOAM-v2106; altındaki tüm *.C / *.H / *.cpp / *.hpp taranır).
                 Verilmezse 3. denetim (benzerlik) ATLANIR ve bu açıkça yazılır (CI'da her zaman verilir).
  --onbellek F   OpenFOAM parmak izi dizini önbelleği (yoksa üretilip yazılır; varsa ve parametreler/kaynak özeti
                 uyuşuyorsa okunur). CI'da actions/cache ile saklanır.
  --oz-test      Denetimlerin kendisini sınar. Yasaklı belirteç: bilinen OpenFOAM satırları yakalanmalı, dizge/yorum
                 içindeki dosya biçimi adları yakalanmamalı. Benzerlik (--kaynak ile): OpenFOAM'dan alınan parçalar tanımlayıcıları yeniden adlandırılıp,
                 yorumları silinip, boşlukları değiştirilip Türkçe yorumla karıştırıldığında YAKALANMALI. Yakalanmazsa
                 GEÇMEZ (denetim kör demektir).
  --ozet-md F    Markdown özet (GitHub $GITHUB_STEP_SUMMARY) bu dosyaya eklenir.
  --ayrinti      Benzerlikte her dosyanın en uzun eşleşen bölgesini (eşik altında olsa da) yazar.

Denetimler (kapsam: OP/src altındaki C++ kaynakları; 1. denetim ayrıca OP/ altındaki tüm metin dosyaları):
  1. Lisans / telif metni: GPL metni, OpenFOAM telif ve afiş satırları, OpenCFD / OpenFOAM Foundation adları.
     OP/ içindeki tüm metin dosyalarında (kaynak, betik, belge) aranır. Tek eşleşme GEÇMEZ. GUI/ (FoamStudio ön ucu,
     OpenFOAM vakası yazar ve marka bildirimi taşır) yalnız BİLGİ olarak listelenir.
  2. Yasaklı belirteçler: OpenFOAM ad alanı, makroları ve sınıf/şablon adları. Yalnız KOD üzerinde aranır:
     yorumlar ve dizge sabitleri önce silinir (OpenFOAM DOSYA BİÇİMİ için zorunlu "FoamFile", "polyBoundaryMesh",
     "volScalarField" gibi dizgiler serbesttir; yorumda "OpenFOAM ile aynı biçim" yazmak serbesttir).
     Bilinçli istisna: satır sonuna  // lisans-denetimi: izin <gerekçe>  yorumu. Gerekçesiz işaret GEÇMEZ.
  3. Benzerlik (winnowing, Schleimer-Wilkerson-Aiken 2003, MOSS yöntemi): C++ kaynağı belirteçlere ayrılır; yorumlar,
     önişlemci satırları atılır; tanımlayıcılar tek simgeye (I), sayılar N'ye, dizgiler S'ye indirilir; anahtar
     sözcükler ve işleçler korunur. Böylece YENİDEN ADLANDIRILMIŞ ve yeniden biçimlendirilmiş kopya da yakalanır.
     OpenFOAM tarafında K belirteçlik her k-gram'ın özeti alınır, W pencerede en küçükler parmak izi olarak tutulur
     (en az K+W-1 belirteçlik ortak bölge kesin yakalanır). OSCAR tarafında TÜM k-gram'lar sorgulanır; aralığı en
     fazla W k-gram olan eşleşmeler tek "ortak bölge"de birleştirilir.
     Ölçütler (dosya başına):
       en uzun eşleşen bölge (art arda eşleşen k-gram'ların kapsadığı belirteç)   >= BOLGE_ESIK  -> GEÇMEZ
       eşleşen belirteç oranı (dosya belirteçlerine göre)                          >  ORAN_ESIK   -> GEÇMEZ
     Eşikler, 2026-12-11'deki ~20 bin satırlık başlangıç denetiminde ölçülen dağılımın üstüne konmuştur
     (bkz. ESIK_NOTU). Bir eşik aşıldığında rapor OpenFOAM tarafındaki dosya ve satırı verir: o bölge elle
     incelenir; gerçekten ortak C++ kalıbıysa (ör. standart döngü) yeniden yazılır ya da eşik gerekçeyle güncellenir.
  4. Yalnız standart başlık kuralı: #include <...> yalnız C++17 standart başlıkları + aşağıdaki platform başlıkları;
     #include "..." yalnız OP/src içindeki dosyalar (dosyanın dizinine ya da src/ köküne göre; derleme -I src verir).
     Sıfır bağımlılık kuralının TEK istisnası HDF5'tir (zlib yalnız HDF5'in içinden kullanılır): <hdf5.h> YALNIZ
     src/io/output/hdf5/H5File.cpp'de ve OSCAR_WITH_HDF5 koşulu altında içerilebilir (DIS_BAGIMLILIK).

Yalnız Python standart kütüphanesi. Çıkış kodu: 0 GEÇTİ, 1 GEÇMEDİ, 2 kullanım hatası.
Bu betik hukuki görüş değildir; mühendislik güvencesidir (yol haritası: "hukuki görüş değil").
"""
import array
import hashlib
import os
import random
import re
import sys
import time
import zlib

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
OP = os.path.dirname(HERE)
SRC = os.path.join(OP, "src")
BU_DOSYA = os.path.abspath(__file__)

# ---------------------------------------------------------------- 1. lisans / telif metni
LISANS_DESEN = [
    (r"GNU\s+(Lesser\s+)?General\s+Public\s+License", "GPL/LGPL metni"),
    (r"\bGPL-?[23]\.0|\bGPLv?[23]\b|SPDX-License-Identifier:\s*\S*GPL", "GPL sürüm / SPDX belirteci"),
    (r"either\s+version\s+3\s+of\s+the\s+License", "GPL lisans cümlesi"),
    (r"OpenCFD", "OpenCFD (ESI OpenFOAM telif sahibi)"),
    (r"OpenFOAM\s+Foundation", "OpenFOAM Foundation (telif sahibi)"),
    (r"This\s+file\s+is\s+part\s+of\s+OpenFOAM", "OpenFOAM dosya başlığı"),
    (r"The\s+Open\s+Source\s+CFD\s+Toolbox", "OpenFOAM afişi"),
    (r"F\s*ield\s*\|\s*OpenFOAM|O\s*peration\s*\|", "OpenFOAM afiş sanatı"),
    (r"Copyright\s*\(C\)\s*[0-9 \-,]*\s*(OpenFOAM|OpenCFD|ESI|Henry\s+Weller)", "OpenFOAM telif satırı"),
]
# Çözücü temiz oda kapsamı dışında kalan, yalnız raporlanan alt ağaçlar (OP/'ye göre).
BILGI_KAPSAM = ("GUI/",)
METIN_UZANTI = (".cpp", ".hpp", ".h", ".c", ".cc", ".py", ".sh", ".bat", ".ps1", ".md", ".txt", ".json", ".spec",
                ".cfg", ".toml", ".yml", ".yaml", ".ini", ".html", ".js", ".css")

# ---------------------------------------------------------------- 2. yasaklı belirteçler (yalnız kod)
YASAK_DESEN = [
    (r"\bFoam\s*::", "Foam:: ad alanı"),
    (r"\bnamespace\s+Foam\b", "namespace Foam"),
    (r"\bfvCFD\b|\bFOAM_[A-Z_]+|\bWM_PROJECT\w*", "OpenFOAM derleme/ortam makrosu"),
    (r"\bforAll(Iter|ConstIter|Iters|ConstIters|Reverse)?\s*\(", "forAll* makrosu"),
    (r"\b(FatalErrorIn(Function)?|FatalIOErrorIn(Function)?|WarningIn(Function)?|SeriousErrorIn(Function)?|"
     r"InfoIn(Function)?|NotImplemented|FatalError|FatalIOError)\b", "OpenFOAM hata/ileti makrosu"),
    (r"\b(defineTypeNameAndDebug|defineTemplateTypeNameAndDebug\w*|TypeName|ClassName|"
     r"addToRunTimeSelectionTable|declareRunTimeSelectionTable|defineRunTimeSelectionTable|"
     r"addNamedToRunTimeSelectionTable|makePatchTypeField|makeTemplatePatchTypeField|makePatchFields)\s*\(",
     "OpenFOAM çalışma zamanı seçim / tip makrosu"),
    (r"\b(Info|Pout|Perr|Pin)\s*<<", "OpenFOAM akış nesnesi (Info/Pout)"),
    (r"\b(fvm|fvc)\s*::", "fvm::/fvc:: operatörleri"),
    (r"\b(fvMesh|polyMesh|volScalarField|volVectorField|volTensorField|volSymmTensorField|surfaceScalarField|"
     r"surfaceVectorField|GeometricField|DimensionedField|fvMatrix|fvScalarMatrix|fvVectorMatrix|fvPatchField|"
     r"fvsPatchField|fvPatchScalarField|fvPatchVectorField|fvPatch|fvSolution|fvSchemes|IOdictionary|IOobject|"
     r"autoPtr|refPtr|PtrList|UPtrList|UList|labelUList|scalarField|vectorField|tensorField|dimensionedScalar|"
     r"dimensionedVector|dimensionSet|primitiveMesh|lduMatrix|lduAddressing|objectRegistry|regIOobject|"
     r"incompressibleTurbulenceModel|RASModel|LESModel|simpleControl|pimpleControl|pisoControl)\b",
     "OpenFOAM sınıf adı"),
    (r"\btmp\s*<\s*(vol|surface|fv|Field|scalarField|vectorField)", "OpenFOAM tmp<> şablonu"),
]
IZIN_ISARET = re.compile(r"//\s*lisans-denetimi:\s*izin\b(.*)$")

# ---------------------------------------------------------------- 3. benzerlik parametreleri
K = 40              # k-gram uzunluğu (normalleştirilmiş belirteç)
W = 20              # winnowing penceresi -> K+W-1 = 59 belirteçlik ortak bölge kesin yakalanır
BOLGE_ESIK = 120    # en uzun eşleşen bölge (belirteç): >= ise GEÇMEZ
ORAN_ESIK = 0.15    # eşleşen belirteç oranı: > ise GEÇMEZ (yalnız >= 400 belirteçlik dosyalarda)
ORAN_MIN_BELIRTEC = 400
PERIYOT_MAKS = 13   # bu uzunluğa kadar desen tekrarından ibaret k-gram'lar sorgulanmaz (bkz. periyodik_kgramlar)
ESIK_NOTU = """2026-12-11 başlangıç denetimi: 51 dosya / 209 843 belirteç, OpenFOAM-v2106 src+applications+modules
(11 900 dosya, 383 553 parmak izi). En uzun ortak bölge 85 belirteç (src/core/json.hpp: 'bool isX() const { return a == b; }'
erişimci dizisi, genel C++ kalıbı), sonraki 43; en yüksek oran %9.4 (json.hpp, 901 belirteç), büyük dosyalarda <= %1.5.
Öz-test: 150 belirteçlik yeniden adlandırılmış OpenFOAM parçaları 128-147 belirteçlik bölgeyle yakalanır.
Eşik 120 iki dağılımın arasındadır; yaklaşık 8-10 satırdan uzun yapısal kopya GEÇMEZ."""
OZET_SURUM = "winnow-v1"

CPP_UZANTI_OF = (".C", ".H", ".cpp", ".hpp", ".cxx", ".hxx", ".cc", ".h")
CPP_UZANTI_OP = (".cpp", ".hpp", ".h", ".cc")

ANAHTAR = set("""alignas alignof and and_eq asm auto bitand bitor bool break case catch char char16_t char32_t class
compl const constexpr const_cast continue decltype default delete do double dynamic_cast else enum explicit export
extern false float for friend goto if inline int long mutable namespace new noexcept not not_eq nullptr operator or
or_eq private protected public register reinterpret_cast return short signed sizeof static static_assert static_cast
struct switch template this thread_local throw true try typedef typeid typename union unsigned using virtual void
volatile wchar_t while xor xor_eq override final""".split())

_BELIRTEC = re.compile(r"""
    (?P<ws>\s+)
  | (?P<yorum1>//[^\n]*)
  | (?P<yorum2>/\*.*?\*/)
  | (?P<ham>R"(?P<ayr>[^(\s]{0,16})\((?:.|\n)*?\)(?P=ayr)")
  | (?P<dizge>(?:u8|u|U|L)?"(?:\\.|[^"\\\n])*")
  | (?P<kar>(?:u8|u|U|L)?'(?:\\.|[^'\\\n])+')
  | (?P<sayi>\.?[0-9](?:[0-9a-zA-Z_.']|[eEpP][+-])*)
  | (?P<ad>[A-Za-z_][A-Za-z_0-9]*)
  | (?P<isl>::|->\*|->|\.\.\.|<<=|>>=|<=>|\+\+|--|<<|>>|<=|>=|==|!=|&&|\|\||\+=|-=|\*=|/=|%=|&=|\|=|\^=|\.\*|[^\s])
""", re.X | re.S)


def onislemci_sil(metin):
    """Önişlemci satırlarını (devam satırlarıyla) boş satıra çevirir; satır numaraları korunur."""
    out = []
    devam = False
    for s in metin.split("\n"):
        if devam or s.lstrip().startswith("#"):
            devam = s.rstrip().endswith("\\")
            out.append("")
        else:
            out.append(s)
    return "\n".join(out)


def belirtecler(metin):
    """Normalleştirilmiş belirteç listesi: [(simge, satır)]. simge: anahtar sözcük / işleç / I / N / S."""
    metin = onislemci_sil(metin)
    r = []
    satir = 1
    for m in _BELIRTEC.finditer(metin):
        g = m.lastgroup
        t = m.group(0)
        if g in ("ws", "yorum1", "yorum2"):
            pass
        elif g in ("dizge", "ham", "kar"):
            r.append(("S", satir))
        elif g == "sayi":
            r.append(("N", satir))
        elif g == "ad":
            r.append((t if t in ANAHTAR else "I", satir))
        else:
            r.append((t, satir))
        satir += t.count("\n")
    return r


_SIMGE_KOD = {}


def kodla(simge):
    k = _SIMGE_KOD.get(simge)
    if k is None:
        k = zlib.crc32(simge.encode("utf-8")) & 0xFFFFFFFF
        _SIMGE_KOD[simge] = k
    return k


MOD = (1 << 61) - 1
TABAN = 1000003


def kgram_ozetleri(kodlar):
    """Tüm k-gram'ların yuvarlanan polinom özeti (mod 2^61-1). len = n-K+1 (n < K ise boş)."""
    n = len(kodlar)
    if n < K:
        return []
    ust = pow(TABAN, K - 1, MOD)
    h = 0
    for i in range(K):
        h = (h * TABAN + kodlar[i]) % MOD
    out = [h]
    for i in range(K, n):
        h = ((h - kodlar[i - K] * ust) * TABAN + kodlar[i]) % MOD
        out.append(h)
    return out


def winnow(ozetler):
    """Her W pencerenin en küçük özeti (eşitlikte en sağdaki), ardışık tekrarlar bir kez: [(özet, konum)]."""
    from collections import deque
    sec = []
    q = deque()
    son = -1
    for i, h in enumerate(ozetler):
        while q and ozetler[q[-1]] >= h:
            q.pop()
        q.append(i)
        if q[0] <= i - W:
            q.popleft()
        if i >= W - 1 and q[0] != son:
            son = q[0]
            sec.append((ozetler[son], son))
    if ozetler and len(ozetler) < W:
        j = min(range(len(ozetler)), key=lambda k: (ozetler[k], -k))
        sec.append((ozetler[j], j))
    return sec


def dosya_oku(yol):
    with open(yol, "rb") as f:
        return f.read().decode("utf-8", "replace")


# ---------------------------------------------------------------- OpenFOAM dizini
def of_dosyalari(kaynak):
    r = []
    for kok, dizinler, adlar in os.walk(kaynak):
        dizinler[:] = sorted(d for d in dizinler if not d.startswith(".") and d not in ("tutorials", "doc", "Make"))
        for a in sorted(adlar):
            if a.endswith(CPP_UZANTI_OF) and not a.startswith("lnInclude"):
                r.append(os.path.join(kok, a))
    return r


def kaynak_ozeti(dosyalar, kaynak):
    h = hashlib.sha256()
    h.update(("%s K=%d W=%d\n" % (OZET_SURUM, K, W)).encode())
    for d in dosyalar:
        st = os.stat(d)
        h.update(("%s %d\n" % (os.path.relpath(d, kaynak), st.st_size)).encode("utf-8"))
    return h.hexdigest()


def of_dizini_kur(kaynak, onbellek=None):
    """{özet: konum} sözlüğü (konum = dosya_no << 24 | satır) ve dosya adları listesi."""
    dosyalar = of_dosyalari(kaynak)
    if not dosyalar:
        raise RuntimeError("OpenFOAM kaynağında C++ dosyası yok: " + kaynak)
    imza = kaynak_ozeti(dosyalar, kaynak)
    if onbellek and os.path.isfile(onbellek):
        try:
            with open(onbellek, "rb") as f:
                bas = f.readline().decode().split()
                if bas[:2] == ["OPLD", imza]:
                    nd = int(bas[2])
                    adlar = [f.readline().decode("utf-8").rstrip("\n") for _ in range(nd)]
                    oz = array.array("q"); oz.frombytes(f.read(int(bas[3]) * 8))
                    kn = array.array("q"); kn.frombytes(f.read(int(bas[3]) * 8))
                    print("  parmak izi önbelleği okundu: %d dosya, %d parmak izi (%s)" % (nd, len(oz), onbellek))
                    return dict(zip(oz, kn)), adlar
        except Exception as ex:
            print("  önbellek okunamadı (%s); yeniden üretiliyor" % ex)
    t0 = time.time()
    dizin = {}
    adlar = []
    for no, d in enumerate(dosyalar):
        adlar.append(os.path.relpath(d, kaynak))
        bl = belirtecler(dosya_oku(d))
        oz = kgram_ozetleri([kodla(s) for s, _ in bl])
        for h, i in winnow(oz):
            if h not in dizin:
                dizin[h] = (no << 24) | bl[i][1]
    print("  OpenFOAM parmak izi dizini: %d dosya, %d parmak izi, %.0f s" % (len(dosyalar), len(dizin), time.time() - t0))
    if onbellek:
        os.makedirs(os.path.dirname(os.path.abspath(onbellek)), exist_ok=True)
        oz = array.array("q", dizin.keys())
        kn = array.array("q", dizin.values())
        with open(onbellek, "wb") as f:
            f.write(("OPLD %s %d %d\n" % (imza, len(adlar), len(oz))).encode())
            for a in adlar:
                f.write((a + "\n").encode("utf-8"))
            f.write(oz.tobytes())
            f.write(kn.tobytes())
    return dizin, adlar


def periyodik_kgramlar(kodlar):
    """k-gram'ın kendisi PERIYOT_MAKS'tan kısa bir desenin tekrarıysa 1 (ör. art arda std::printf("..."); satırları,
    seçenek tablosu). Böyle saf tekrar dizileri yapı taşımaz; OpenFOAM'daki benzer tekrar dizileriyle eşleşmeleri
    yanlış alarmdır, sorgudan çıkarılır."""
    n = len(kodlar)
    m = max(n - K + 1, 0)
    sonuc = bytearray(m)
    for p in range(1, PERIYOT_MAKS + 1):
        es = [1 if kodlar[t] == kodlar[t + p] else 0 for t in range(n - p)]
        on = [0]
        for e in es:
            on.append(on[-1] + e)
        L = K - p
        for i in range(m):
            if not sonuc[i] and i + L <= len(es) and on[i + L] - on[i] == L:
                sonuc[i] = 1
    return sonuc


def benzerlik(metin, dizin):
    """(belirteç sayısı, eşleşen belirteç, en uzun bölge belirteç, bölge (op_satır1, op_satır2, of_konum))."""
    bl = belirtecler(metin)
    n = len(bl)
    kodlar = [kodla(s) for s, _ in bl]
    oz = kgram_ozetleri(kodlar)
    periyodik = periyodik_kgramlar(kodlar)
    kapsanan = bytearray(n)
    # OpenFOAM tarafı yalnız winnow'lanmış parmak izlerini tutar: ortak bir bölgede eşleşen k-gram'lar seyrektir ama
    # ardışık iki eşleşme arası en fazla W k-gram'dır (her W pencerenin seçilen en küçüğü bölgede de vardır).
    # Bu yüzden aralığı <= W olan eşleşmeler tek bölgede birleştirilir: bölge = ilk..son eşleşme + K - 1 belirteç.
    vur = [i for i, h in enumerate(oz) if h in dizin and not periyodik[i]]
    en, enb = 0, None
    a = 0
    while a < len(vur):
        b = a
        while b + 1 < len(vur) and vur[b + 1] - vur[b] <= W:
            b += 1
        i, j = vur[a], vur[b]
        for t in range(i, j + K):
            kapsanan[t] = 1
        uz = j - i + K
        if uz > en:
            en, enb = uz, (bl[i][1], bl[j + K - 1][1], dizin[oz[i]])
        a = b + 1
    return n, sum(kapsanan), en, enb


# ---------------------------------------------------------------- yardımcılar
def kod_metni(metin):
    """Yorumları ve dizge/karakter sabitlerini boşlukla değiştirir (satır yapısı korunur); izin işaretleri için
    özgün satırlar ayrıca okunur."""
    def degis(m):
        g = m.lastgroup
        t = m.group(0)
        if g in ("yorum1", "yorum2", "dizge", "ham", "kar"):
            return re.sub(r"[^\n]", " ", t)
        return t
    return _BELIRTEC.sub(degis, metin)


def op_kaynaklari():
    r = []
    for kok, dizinler, adlar in os.walk(SRC):
        dizinler.sort()
        for a in sorted(adlar):
            if a.endswith(CPP_UZANTI_OP):
                r.append(os.path.join(kok, a))
    return r


def op_metin_dosyalari():
    r = []
    for kok, dizinler, adlar in os.walk(OP):
        dizinler[:] = sorted(d for d in dizinler if d not in ("__pycache__", ".git", "bin", "build", "node_modules"))
        for a in sorted(adlar):
            p = os.path.join(kok, a)
            if a.endswith(METIN_UZANTI) and os.path.abspath(p) != BU_DOSYA:
                r.append(p)
    return r


STD_BASLIK = set("""algorithm any array atomic bitset cassert cctype cerrno cfenv cfloat charconv chrono cinttypes
climits clocale cmath codecvt complex condition_variable csetjmp csignal cstdarg cstddef cstdint cstdio cstdlib
cstring ctime cuchar cwchar cwctype deque exception execution filesystem forward_list fstream functional future
initializer_list iomanip ios iosfwd iostream istream iterator limits list locale map memory memory_resource mutex new
numeric optional ostream queue random ratio regex scoped_allocator set shared_mutex sstream stack stdexcept streambuf
string string_view system_error thread tuple type_traits typeindex typeinfo unordered_map unordered_set utility
valarray variant vector""".split())
# Platform başlıkları (POSIX / Windows / MPI arka ucu). Yeni dış bağımlılık (ör. HDF5, zlib) buraya gerekçeyle eklenir.
PLATFORM = set("""windows.h winsock2.h ws2tcpip.h direct.h io.h process.h
unistd.h fcntl.h poll.h netdb.h signal.h errno.h spawn.h arpa/inet.h netinet/in.h netinet/tcp.h sys/socket.h sys/stat.h
sys/types.h sys/wait.h sys/prctl.h sys/time.h sys/resource.h sys/mman.h sys/sysinfo.h
mpi.h""".split())
# Sıfır bağımlılık kuralının tek istisnası (kullanıcı kararı 2026-12-11): başlık -> izinli TEK dosya (OP/src'ye göre).
# Kütüphane statik bağlanır (ucuncu_taraf/hdf5_derle.sh); include koşulu OSCAR_WITH_HDF5'tir.
DIS_BAGIMLILIK = {"hdf5.h": "io/output/hdf5/H5File.cpp"}


# ---------------------------------------------------------------- denetimler
def denetim_lisans_metni():
    """(bulgular, bilgi). GUI/ (FoamStudio: OpenFOAM vakası yazan/süren ön uç; afiş ve OpenCFD anmaları birlikte
    çalışabilirlik ve marka bildirimi içindir) BİLGİ olarak raporlanır, çözücü temiz oda kapsamı dışındadır."""
    bulgu, bilgi = [], []
    for p in op_metin_dosyalari():
        hedef = bilgi if os.path.relpath(p, OP).replace(os.sep, "/").startswith(BILGI_KAPSAM) else bulgu
        t = dosya_oku(p)
        for desen, ad in LISANS_DESEN:
            for m in re.finditer(desen, t, re.I):
                sat = t.count("\n", 0, m.start()) + 1
                hedef.append("%s:%d  %s  (%r)" % (os.path.relpath(p, OP), sat, ad, m.group(0)[:60]))
    return bulgu, bilgi


def denetim_yasak_belirtec():
    bulgu, izinler = [], []
    for p in op_kaynaklari():
        ozgun = dosya_oku(p).split("\n")
        kod = kod_metni("\n".join(ozgun)).split("\n")
        for i, s in enumerate(kod):
            for desen, ad in YASAK_DESEN:
                m = re.search(desen, s)
                if not m:
                    continue
                izin = IZIN_ISARET.search(ozgun[i])
                yer = "%s:%d  %s  (%s)" % (os.path.relpath(p, OP), i + 1, ad, m.group(0).strip())
                if izin and izin.group(1).strip():
                    izinler.append(yer + "  izin: " + izin.group(1).strip())
                else:
                    bulgu.append(yer + ("  [izin işareti gerekçesiz]" if izin else ""))
    return bulgu, izinler


def denetim_baslik():
    bulgu = []
    yerel = {os.path.relpath(p, SRC).replace(os.sep, "/") for p in op_kaynaklari()}
    for p in op_kaynaklari():
        for i, s in enumerate(dosya_oku(p).split("\n")):
            m = re.match(r'\s*#\s*include\s*([<"])([^>"]+)[>"]', s)
            if not m:
                continue
            q, h = m.group(1), m.group(2).strip()
            rel = os.path.relpath(p, SRC).replace(os.sep, "/")
            if q == "<" and h in DIS_BAGIMLILIK:
                if rel != DIS_BAGIMLILIK[h]:
                    bulgu.append("%s:%d  <%s> yalnız src/%s içinde içerilebilir (tek dış bağımlılık kapısı)"
                                 % (os.path.relpath(p, OP), i + 1, h, DIS_BAGIMLILIK[h]))
                continue
            if q == "<" and h not in STD_BASLIK and h not in PLATFORM:
                bulgu.append("%s:%d  standart/platform dışı başlık <%s>" % (os.path.relpath(p, OP), i + 1, h))
            if q == '"':
                # derleyici sırası: önce dosyanın kendi dizini, sonra -I src (src/ köküne göre "core/forRange.hpp")
                adaylar = [os.path.normpath(os.path.join(os.path.dirname(p), h)), os.path.normpath(os.path.join(SRC, h))]
                if not any(os.path.relpath(a, SRC).replace(os.sep, "/") in yerel for a in adaylar):
                    bulgu.append('%s:%d  src/ dışında yerel başlık "%s"' % (os.path.relpath(p, OP), i + 1, h))
    return bulgu


def denetim_benzerlik(dizin, adlar, ayrinti):
    bulgu, satirlar = [], []
    for p in op_kaynaklari():
        n, kap, en, enb = benzerlik(dosya_oku(p), dizin)
        oran = kap / n if n else 0.0
        rel = os.path.relpath(p, OP)
        yer = ""
        if enb:
            of = adlar[enb[2] >> 24]
            yer = "OP satır %d-%d ~ %s:%d" % (enb[0], enb[1], of, enb[2] & 0xFFFFFF)
        satirlar.append((rel, n, oran, en, yer))
        if en >= BOLGE_ESIK:
            bulgu.append("%s: en uzun eşleşen bölge %d belirteç (>= %d) — %s" % (rel, en, BOLGE_ESIK, yer))
        if n >= ORAN_MIN_BELIRTEC and oran > ORAN_ESIK:
            bulgu.append("%s: eşleşen belirteç oranı %.1f%% (> %.0f%%)" % (rel, 100 * oran, 100 * ORAN_ESIK))
    satirlar.sort(key=lambda r: (-r[3], -r[2]))
    print("  %-34s %8s %8s %7s  %s" % ("dosya", "belirteç", "eşleşen", "bölge", "en uzun bölge"))
    for rel, n, oran, en, yer in (satirlar if ayrinti else satirlar[:10]):
        print("  %-34s %8d %7.2f%% %7d  %s" % (rel, n, 100 * oran, en, yer))
    toplam = sum(r[1] for r in satirlar)
    print("  toplam %d dosya, %d belirteç; en kötü bölge %d (eşik %d), en kötü oran %.2f%% (eşik %.0f%%)" % (
        len(satirlar), toplam, max([r[3] for r in satirlar] or [0]), BOLGE_ESIK,
        100 * max([r[2] for r in satirlar if r[1] >= ORAN_MIN_BELIRTEC] or [0]), 100 * ORAN_ESIK))
    return bulgu, satirlar


OZ_YASAK = ["Foam::fvMesh mesh(runTime);", "forAll(cells, celli) { }", "Info<< \"x\" << endl;",
            "tmp<volScalarField> tA = fvc::div(phi);", "FatalErrorInFunction << \"x\";",
            "addToRunTimeSelectionTable(fvPatchScalarField, X, dictionary);", "namespace Foam {"]
OZ_SERBEST = ['const char* c = "volScalarField";  // OpenFOAM ile aynı FoamFile sınıf adı',
              "int forAllCount = 0;  /* Foam::fvMesh yorumda serbest */", 'w << "polyBoundaryMesh";',
              "double information = 1.0; tmpVal = 2;"]


def oz_test_belirtec():
    """Yasaklı belirteç taramasının kendisini sınar: OZ_YASAK satırlarının hepsi yakalanmalı, OZ_SERBEST hiçbiri."""
    def vur(satir):
        k = kod_metni(satir)
        return any(re.search(d, k) for d, _ in YASAK_DESEN)
    kacan = [x for x in OZ_YASAK if not vur(x)]
    yanlis = [x for x in OZ_SERBEST if vur(x)]
    return kacan, yanlis


def oz_test(kaynak, dizin):
    """OpenFOAM'dan 8 dosya seçer, her birinden 150 belirteçlik bir parçayı 'temiz oda ihlali' gibi dönüştürür:
    tanımlayıcılar yeniden adlandırılır, yorumlar silinir, satırlar yeniden kırılır, araya Türkçe yorum konur.
    Her parça BOLGE_ESIK'e ulaşan bölgeyle yakalanmalı. Ayrıca özgün OSCAR kodu ile karışık bir dosyada da yakalanmalı."""
    rnd = random.Random(20261211)
    dosyalar = [d for d in of_dosyalari(kaynak) if d.endswith(".C")]
    secilen = []
    for d in rnd.sample(dosyalar, min(400, len(dosyalar))):
        t = dosya_oku(d)
        if len(belirtecler(t)) > 600:
            secilen.append((d, t))
        if len(secilen) == 8:
            break
    op_ornek = dosya_oku(op_kaynaklari()[0])
    sonuc = []
    for d, t in secilen:
        kod = onislemci_sil(t)
        parca = [m for m in _BELIRTEC.finditer(kod) if m.lastgroup not in ("ws", "yorum1", "yorum2")]
        bas = len(parca) // 3
        parca = parca[bas:bas + 150]
        yeniad = {}
        cikti = []
        for k, m in enumerate(parca):
            g, s = m.lastgroup, m.group(0)
            if g == "ad" and s not in ANAHTAR:
                s = yeniad.setdefault(s, "degisken_%d" % len(yeniad))
            cikti.append(s)
            if k % 9 == 8:
                cikti.append("\n    // Türkçe açıklama: burada %d. adım\n" % k)
        sahte = op_ornek + "\n" + " ".join(cikti) + "\n"
        n, kap, en, _ = benzerlik(sahte, dizin)
        sonuc.append((os.path.relpath(d, kaynak), en, en >= BOLGE_ESIK))
    return sonuc


def main(argv):
    kaynak = onbellek = ozet_md = None
    oz = ayrinti = False
    i = 0
    while i < len(argv):
        a = argv[i]
        if a == "--kaynak" and i + 1 < len(argv):
            kaynak = argv[i + 1]; i += 2; continue
        if a == "--onbellek" and i + 1 < len(argv):
            onbellek = argv[i + 1]; i += 2; continue
        if a == "--ozet-md" and i + 1 < len(argv):
            ozet_md = argv[i + 1]; i += 2; continue
        if a == "--oz-test":
            oz = True; i += 1; continue
        if a == "--ayrinti":
            ayrinti = True; i += 1; continue
        print(__doc__)
        return 2
    if kaynak and not os.path.isdir(kaynak):
        print("HATA: OpenFOAM kaynak dizini yok: " + kaynak)
        return 2
    t0 = time.time()
    ozet = []   # (denetim, durum, not)

    print("1. Lisans / telif metni (OP/ metin dosyaları)")
    b, bilgi = denetim_lisans_metni()
    for s in b:
        print("   GEÇMEZ  " + s)
    for s in bilgi:
        print("   BİLGİ   " + s)
    ozet.append(("lisans/telif metni", "GEÇMEDİ" if b else "GEÇTİ",
                 "%d bulgu; GUI/ ön ucunda %d birlikte çalışabilirlik/marka anması (bilgi)" % (len(b), len(bilgi))))

    print("2. Yasaklı OpenFOAM belirteçleri (src/, yorum ve dizgeler hariç)")
    b, izin = denetim_yasak_belirtec()
    for s in b:
        print("   GEÇMEZ  " + s)
    for s in izin:
        print("   İZİNLİ  " + s)
    ozet.append(("yasaklı belirteç", "GEÇMEDİ" if b else "GEÇTİ", "%d bulgu, %d gerekçeli izin" % (len(b), len(izin))))

    if oz:
        kacan, yanlis = oz_test_belirtec()
        for x in kacan:
            print("   ÖZ-TEST KAÇTI   " + x)
        for x in yanlis:
            print("   ÖZ-TEST YANLIŞ ALARM  " + x)
        ozet.append(("yasaklı belirteç öz-testi", "GEÇMEDİ" if kacan or yanlis else "GEÇTİ",
                     "%d/%d yakalandı, %d yanlış alarm" % (len(OZ_YASAK) - len(kacan), len(OZ_YASAK), len(yanlis))))

    print("3. Benzerlik (winnowing, K=%d W=%d) OpenFOAM kaynağına karşı" % (K, W))
    if kaynak:
        dizin, adlar = of_dizini_kur(kaynak, onbellek)
        b, satirlar = denetim_benzerlik(dizin, adlar, ayrinti)
        for s in b:
            print("   GEÇMEZ  " + s)
        en = max([r[3] for r in satirlar] or [0])
        ozet.append(("benzerlik (winnowing)", "GEÇMEDİ" if b else "GEÇTİ",
                     "%d dosya; en uzun ortak bölge %d belirteç (eşik %d)" % (len(satirlar), en, BOLGE_ESIK)))
        if oz:
            print("   öz-test: dönüştürülmüş OpenFOAM parçaları yakalanmalı")
            st = oz_test(kaynak, dizin)
            for rel, en, ok in st:
                print("   %s  %-60s bölge %d" % ("yakalandı " if ok else "KAÇTI     ", rel, en))
            kac = sum(1 for r in st if not r[2])
            ozet.append(("benzerlik öz-testi", "GEÇMEDİ" if kac or not st else "GEÇTİ",
                         "%d/%d parça yakalandı" % (len(st) - kac, len(st))))
    else:
        print("   ATLANDI: --kaynak verilmedi (CI'da OpenFOAM-v2106 kaynağıyla koşar)")
        ozet.append(("benzerlik (winnowing)", "ATLANDI", "--kaynak yok"))

    print("4. Yalnız standart başlık kuralı (src/)")
    b = denetim_baslik()
    for s in b:
        print("   GEÇMEZ  " + s)
    ozet.append(("yalnız standart başlık", "GEÇMEDİ" if b else "GEÇTİ", "%d bulgu" % len(b)))

    print("\n%-26s %-9s %s" % ("denetim", "durum", "not"))
    for a, d, n in ozet:
        print("%-26s %-9s %s" % (a, d, n))
    genel = all(d != "GEÇMEDİ" for _, d, _ in ozet)
    print("\nSüre: %.0f s\nGENEL (lisans denetimi): %s" % (time.time() - t0, "GEÇTİ" if genel else "GEÇMEDİ"))
    if ozet_md:
        with open(ozet_md, "a", encoding="utf-8") as f:
            f.write("### OSCAR Private: temiz oda lisans denetimi\n\n| denetim | durum | not |\n|---|---|---|\n")
            for a, d, n in ozet:
                f.write("| %s | %s | %s |\n" % (a, {"GEÇTİ": "✅", "GEÇMEDİ": "❌"}.get(d, "⏭") + " " + d, n))
            f.write("\n")
    return 0 if genel else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
