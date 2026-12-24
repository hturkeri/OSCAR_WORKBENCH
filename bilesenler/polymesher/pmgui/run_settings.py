"""Settings of the volume size field, the volume transition limit, face planarity, dual cleanup and the surface size
options, plus the cfg lines written for them (no Qt: unit-testable).  Pattern of ``pmgui.bl_settings``.

Where the values live in the GUI project state (all persisted in the project file; missing keys -> defaults):

  state["sizing"]  (surface step: a change makes the surface and everything after it out of date)
      growth               growthRate            "Uzunluk büyüme oranı" (>= 1; the existing key)
      faceSizing           auto | uniform | graded | local
      surfaceCurvature     surfaceCurvature on   (off = default; implied by faceSizing local)
      surfaceGrowthMode    default | value | off ; surfaceGrowth (g >= 1)  -> surfaceGrowth <g> | off
      gapCells, gapPatches, gapAngle  -> gapCells <N> [patches a b ...], gapAngle <deg>
      narrowFaceCells      narrowFaceCells <N>
      narrowFaceSpread     narrowFaceSpread <n>  (0 = off = v28; only with narrowFaceCells > 0)
      surfaceImprove       surfaceImprove on
      boiBelowMinSize      boiBelowMinSize on    (box BOI / boiBody sizes below minSize inside / around the BOI)
  state["volume"]  (volume step only)
      maxVolumeRatio       maxVolumeRatio <tau>  (0 = off = report only)
      sizeSources, capStart, capThicknessRatio, capGapCells, sizeGrowth, sizeFieldMode, volumeSizeScale
      featureEdges         featureEdges wall | union (decided on the wall surface / cap + sharp wall edges; volume
                           only, needs BL-first + layers)
      cadFeatures          cadFeatures off  (v33.2; on = default = nothing written; off = v33.1 feature edge rule: an edge
                           between two CAD faces is no feature edge unless patch / angle says so; all runs, all methods)
      planarFaces, facePlanarTol, planarSplit, planarStrict
      edgeMerge, smallFace, smoothTarget, smoothPerturb
      meshFormat           meshFormat ascii      (binary = default since v27.1 = nothing written)

An untouched project writes NONE of these lines (every line is written only when the value differs from the backend
default), so the mesh stays byte-identical to the one made before these controls existed.  A control the backend
ignores in the current combination is reported by ``effects`` (greyed out in the GUI) and is not written either.

Keywords, ranges and defaults were checked against ``readConfig`` of polyMesher.cpp and docs/hacim_buyume.md,
docs/duzlem_yuzler.md, docs/tet_poly_donusum.md, docs/yuzey_iyilestirme.md."""
from . import bl_settings

FACE_SIZINGS = ("auto", "uniform", "graded", "local")
SURFACE_GROWTH_MODES = ("default", "value", "off")
SIZE_SOURCES = ("wall", "cap")
SIZE_GROWTHS = ("envelope", "graph", "source")
SIZE_MODES = ("geometric", "field")
FEATURE_EDGES = ("cap", "wall", "union")
MESH_FORMATS = ("binary", "ascii")  # binary: default since v27.1 (user decision: fast GUI loading of large meshes)

# literal copies live in polymesher_gui.default_state() (tests compare them with these)
SIZING_DEFAULTS = {"surfaceCurvature": False, "surfaceGrowthMode": "default", "surfaceGrowth": 1.2, "gapCells": 0,
                   "gapPatches": [], "gapAngle": 45.0, "narrowFaceCells": 0, "narrowFaceSpread": 0,
                   "surfaceImprove": False, "boiBelowMinSize": False}
VOLUME_DEFAULTS = {"maxVolumeRatio": 0.0, "sizeSources": "wall", "capStart": False, "capThicknessRatio": 3.0,
                   "capGapCells": 2.0, "sizeGrowth": "envelope", "sizeFieldMode": "geometric", "volumeSizeScale": 1.0,
                   "featureEdges": "union", "cadFeatures": True, "planarFaces": True, "facePlanarTol": 0.05, "planarSplit": True,
                   "planarStrict": False, "edgeMerge": True, "smallFace": True, "smoothTarget": True,
                   "smoothPerturb": True, "meshFormat": "binary", "checkMeshLimits": True}
GROWTH_DEFAULT = 1.2

# ------------------------------------------------------------------------------------------- texts (Turkish)
TIP_GROWTH_LENGTH = (
    "growthRate (≥ 1; 1 = sabit boyut). Hedef hücre UZUNLUĞU, sınırdan / BL kapağından uzaklaştıkça bu oranla büyür: "
    "h ≤ h_s + (g − 1)·uzaklık.\n"
    "Bu bir hacim oranı değildir: izotrop ölçeklemede uzunluk oranı g, hacim oranı g³'e karşılık gelir (1.2 → 1.728); "
    "bu değer gerçek komşu hücreler arasında zorlanmaz.\n"
    "Katman kalınlık büyümesinden (Sınır Tabakası paneli) ve komşu hacim oranı sınırından (Hacim Ağı paneli) bağımsızdır."
)
TIP_VOLUME_RATIO = (
    "maxVolumeRatio (τ > 1; kapalı = yalnız rapor). Ortak yüz paylaşan iki hücrenin hacim oranı R = max(Vi/Vj, Vj/Vi) "
    "için üst sınır.\n"
    "Uzunluk büyüme oranından bağımsızdır (g³ ile bağlı değildir). Bir sınır girilirse arka uç çekirdekte yerel bir "
    "iyileştirme dener (küçük hücrenin ortak yüzleri büyük komşunun içine kaydırılır, kalite denetimiyle) ve sınırın "
    "üstünde kalanları raporlar. BL-BL ve BL-çekirdek geçişleri yalnız raporlanır; BL-çekirdek arayüzünde yan etki "
    "görülebilir (ölçüm: τ düştükçe BL-çekirdek τ üstü yüz sayısı artabilir).\n"
    "Kutudaki en küçük değer (1) 'kapalı' demektir."
)
TIP_GROWTH_LAYER = (
    "layers … growth (r ≥ 1). Ardışık BL katman KALINLIKLARININ oranı: h_i = h1·r^(i−1).\n"
    "Bu, katman kalınlık büyümesidir; hedef hücre uzunluğunun büyümesi (Uzunluk büyüme oranı, growthRate) ve komşu "
    "hücre hacim oranı sınırı (Komşu hacim oranı sınırı, maxVolumeRatio) ayrı değerlerdir ve birbirine bağlı değildir."
)
LABEL_GROWTH_LENGTH = "Uzunluk büyüme oranı"
LABEL_VOLUME_RATIO = "Komşu hacim oranı sınırı"
LABEL_GROWTH_LAYER = "Katman kalınlık büyümesi"

EXPERIMENTAL = "deneysel öneri (yalnız swirler üzerinde ölçüldü)"

TIPS = {
    "meshFormat": "meshFormat binary|ascii (varsayılan binary, v27.1'den beri). binary: OpenFOAM polyMesh ikili "
                  "(format binary; arch LSB;label=32;scalar=64; yüzler faceCompactList, OpenFOAM'un kendi ikili "
                  "yazıcısıyla aynı düzen) ve Fluent .msh ikili bölümlerle (3010 düğüm, 2013 yüz, 2018 periyodik) "
                  "yazılır. Dosyalar ≈ 2 kat küçük, yazma ≈ 4-8 kat, arayüzde büyük ağın açılması ≈ 10 kat hızlı; "
                  "koordinatlar tam double olarak saklanır (ASCII'de 15 anlamlı hane). ascii: dosyalar v26/v27 ile "
                  "bayt bayt aynı metin. Bir vakayı Fluent'te / OpenFOAM'da ilk kez açarken kontrol edin; sorun "
                  "olursa ascii seçin. ASCII bekleyen basit araçlar (ör. fluent3DMeshToFoam) ikili Fluent "
                  "dosyasını okuyamaz.",
    "sizeSources": "sizeSources: envelope kaynakları. wall (varsayılan): BL'den ÖNCEKİ yüzey ağı; cap: BL bittikten sonra "
                   "gerçek çekirdek sınırı (kapak koordinatı ve kapak teğet boyutu). Yalnız BL-önce + katman varken "
                   "etkili. Deneysel öneri: tek başına karışık sonuç verdi, capStart ile birlikte önerilir.",
    "capStart": "capStart: ilk çekirdek boyutu, gerçek son katman kalınlığı t_N ve kalan aralıkla sınırlanır: "
                "h_başlangıç = min(h_kap, k·t_N, D_çekirdek/n). Yüzey ağı değişmez, yalnız hacim hedefi küçülür. "
                "Kapak kaynaklarını gerektirir (sizeSources cap'i kendiliğinden getirir). Deneysel öneri: yalnız iki "
                "swirler koşusunda ölçüldü; hücre sayısı ≈ %4 artar.",
    "capThicknessRatio": "capThicknessRatio k (varsayılan 3; 0 = terim kapalı): h_başlangıç ≤ k · t_N. İlk seçimdir, "
                         "referans sabiti değildir.",
    "capGapCells": "capGapCells n (varsayılan 2; 0 = terim kapalı): h_başlangıç ≤ D_çekirdek / n, D_çekirdek kalan "
                   "çekirdek aralığı. İlk seçimdir, referans sabiti değildir.",
    "sizeGrowth": "sizeGrowth: boyutun hacme yayılma yöntemi. envelope (varsayılan): tüm yüzey düğümlerine düz çizgi "
                  "uzaklığından en küçük değer, taşıyıcı yok. graph: alan içi en kısa yol (taşıyıcı tet ağı, ≈ +2 s). "
                  "source: kaynak koordinatından doğrudan uzaklık (eğim sınırı sağlanmaz). graph / source swirlerde "
                  "hacim geçişini iyileştirmedi.",
    "sizeFieldMode": "sizeFieldMode: yalnız graph / source için. geometric (varsayılan): kaynaklar sınır / BL kapağı; "
                     "field: mevcut boyut alanı taşıyıcı düğümlerde değerlendirilir ve yalnız küçültülür. envelope "
                     "ile etkisizdir.",
    "volumeSizeScale": "volumeSizeScale f ∈ (0, 1] (varsayılan 1): tet üreticisine verilen hacim hedef uzunluğunun "
                       "çarpanı. Hücre sayısını doğrudan artırır; üreticinin hedefin ≈ 1.43 katı kenar üretmesini "
                       "düzeltmez, yalnız ölçekler.",
    "planarFaces": "planarFaces on|off (varsayılan açık): yüz düzleştirme aşaması. Kapalıyken çıktı önceki sürümle "
                   "bayt bayt aynıdır.",
    "facePlanarTol": "facePlanarTol (varsayılan 0.05): yüz eğriliği W = d / D_h bu değerin üstündeyse yüz işlenir "
                     "(d: köşelerin ortalama düzleme uzaklıklarının yarı aralığı, D_h = 4A/P). Küçük tolerans daha çok "
                     "yüz ekler: 0.02'de %15–41, 0.01'de %54–66 (0.05'te %0.7–8).",
    "planarSplit": "planarSplit on|off (varsayılan açık): noktaları taşımanın yetmediği yüzler mevcut köşeleri arasındaki "
                   "köşegenlerle parçalara bölünür. Kapalıyken yalnız nokta taşıma yapılır, toleransın üstünde yüz "
                   "kalabilir.",
    "planarStrict": "planarStrict on|off (varsayılan kapalı). UYARI: açıkken düzlemsellik KALİTE SINIRLARININ ÖNÜNE "
                    "geçer: kalite sınırını aşacak kesimler de yapılır ve bazı hücreler non-ortogonallik / çarpıklık / "
                    "orthogonal quality sınırlarının dışında kalabilir (yalnız hücreyi geçersiz kılan kesim yapılmaz). "
                    "Kapalıyken böyle bir kesim yapılmaz, yüz toleransın üstünde kalır ve sayılır.",
    "edgeMerge": "edgeMerge on|off (varsayılan açık): dual ağda kısa kenarların birleştirilmesi (kalite kapılı).",
    "smallFace": "smallFace on|off (varsayılan açık): çok küçük yüzlerin kaldırılması (kalite kapılı).",
    "smoothTarget": "smoothTarget on|off (varsayılan açık): düşük kaliteli hücrelerin düğümleri için 10 örnekli hedef "
                    "araması ile yumuşatma.",
    "smoothPerturb": "smoothPerturb on|off (varsayılan açık): düşük kaliteli hücrelerin düğümlerinin belirleyici "
                     "(deterministik) pertürbasyonu. Dördü de kapalıyken ağ önceki sürümle bayt bayt aynıdır.",
    "faceSizing local": "local: boyut her CAD yüzünde ve eğrisinde KONUMA göre hesaplanır (yerel CAD eğriliği, yüz "
                        "boyutu, gapCells, narrowFaceCells → en küçüğü). UYARI: yüzey boyutunu değiştirir; "
                        "'en-boy oranı' katman modunda BL ilk yüksekliği h1 = L_b / A1 de değişir. "
                        "surfaceGrowth / gapCells ile birlikte kullanılması önerilir. Yüzler arası boyut oranı kullanılmaz.",
    "surfaceCurvature": "surfaceCurvature on|off (varsayılan kapalı): son yüzey geçişinde yerel CAD eğrilik sınırı "
                        "(hiçbir zaman mevcut boyutun üstüne çıkmaz). faceSizing local ile zaten açıktır.",
    "surfaceGrowth": "surfaceGrowth: yüz içi boyut büyümesi (uzunluk oranı, ≥ 1), yüzey grafı boyunca. Varsayılan: "
                     "Uzunluk büyüme oranı ile aynı; 'sınırsız' = off (sınır yok). Yalnız yerel yüzey istekleri "
                     "(local / eğrilik / gapCells / narrowFaceCells) varken etkilidir.",
    "gapCells": "gapCells N (0 = kapalı): yakınlık. Karşılıklı duvarlar arasındaki akışkan aralığı boyunca en az N hücre "
                "(h ≤ D / N). SINIR: şu an dar aralıklı vakalarda BL aralık payıyla (c = 0.5·L_b) kötü etkileşir; "
                "yüzey incelince c de küçülür, aralığı ≈ 2 × istenen BL kalınlığı olan geometrilerde iki BL üstü "
                "aralığı aşıp zorunlu hata verebilir. Bu çözülene kadar varsayılan değildir.",
    "gapPatches": "gapCells yalnız işaretli duvar yamalarına uygulanır (patches ...). Hiçbiri işaretli değilse tüm "
                  "duvarlar.",
    "gapAngle": "gapAngle (0–90°, varsayılan 45): iki duvarın akışkan normalleri bu açı içinde karşılıklıysa 'karşı "
                "duvar' sayılır.",
    "narrowFaceCells": "narrowFaceCells N (0 = kapalı): ilk geçiş üçgenlerinin kat ettiği dar CAD yüzlerinde genişlik "
                       "boyunca en az N hücre (h ≤ genişlik / N). Çok dar şeritlerde minSize ile sınırlı kalabilir.",
    "narrowFaceSpread": "narrowFaceSpread n (0 = kapalı, v28 davranışı): dar yüzün (pah, ince şerit) küçük boyutu yalnız "
                        "o yüzde ve kenar eğrilerinde kalır; komşu yüzlerde n hücre içinde çevre boyutuna döner "
                        "(büyüme oranı (h_çevre / h_şerit)^(1/n), yüz içi büyüme ile 1.3 arasında). Kapalıyken boyut "
                        "yüz içi büyüme oranıyla (1.2) geniş bir alana yayılır. Yalnız narrowFaceCells > 0 iken etkilidir. "
                        "Ölçüm (0.1 mm pah): hücre −%19, duvar üçgeni −%18, kalite benzer; swirler'da hücre −%7 "
                        "(Fluent kalibrasyonu nedeniyle varsayılan değil).",
    "featureEdges": "featureEdges cap | wall | union (varsayılan union, v29): dual ağın keskin kenar (özellik kenarı) kararı. cap (v28): BL "
                    "kapağının açısıyla; wall: özgün duvar yüzeyinde bir kez (BL üreticisiyle aynı kural); union (v29): "
                    "kapak kararı + duvarda keskin olan her kenar. Katman yelpazeleri kapağı keskin kenarda yuvarlatınca "
                    "(küçük pah, birbirine yakın iki keskin kenar) cap kararı kenarı yer yer kaybeder; duvar poligonu "
                    "kenarın üstünden kıvrılır, BL sütunları bükülür (checkMesh face-tet, PLANAR kesimleri). union bunu "
                    "önler; kapağın kaybetmediği geometrilerde (kutu, swirler) ağ cap ile bayt bayt aynıdır. Yalnız "
                    "BL-önce yöntemi ve katman varken etkilidir; yalnız hacim ağını etkiler.",
    "cadFeatures": "cadFeatures on|off (varsayılan açık, v33.2): iki üçgenin CAD yüzü farklıysa (yama ve açı ne derse "
                   "desin; teğet dikişler dahil, açı eşiği yok) kenar özellik kenarıdır; duvar çokgeni CAD yüz "
                   "sınırını aşmaz, her duvar yüzü tek CAD yüzüne ait kalır. Maliyet: duvar çokgeni yaklaşık +%3–6, "
                   "toplam hücre +%2–3, kalite aynı. Yüzü ağ boyutunun çok altında kalan iğne üçgenli dar uçlarda "
                   "kenar yalnız CAD sebebiyle özellik yapılmaz (iç sabit, kullanıcı parametresi değil). Kapalıyken "
                   "v33.1 davranışı (bayt bayt aynı). Kapak / duvar / katmansız her yöntemde geçerlidir; yalnız hacim "
                   "ağını etkiler. cfg'ye yalnız off iken yazılır.",
    "boiBelowMinSize": "boiBelowMinSize on|off (varsayılan kapalı; kapalıyken ağ önceki sürümle bayt bayt aynı): kutu "
                       "BOI ve gövde BOI (etki gövdesi) hedef boyutu minSize'ın altına inebilir. Alt sınır konuma "
                       "bağlı olur: BOI içinde BOI boyutu, çevresinde büyüme oranıyla minSize'a geri döner; BOI'lerden "
                       "uzakta alt sınır yine minSize'dır (eğrilik, dar yüz, gapCells orada minSize ile sınırlı kalır). "
                       "Kullanım: çok küçük CAD yüzleri / mikro kenarlar (ör. kuyruk ucu) çevresine küçük bir kutu BOI "
                       "koyup yalnız orada minSize'dan küçük hücre istemek. Kapalıyken minSize'dan küçük BOI boyutu "
                       "minSize'a yükseltilir.",
    "surfaceImprove": "surfaceImprove on|off (varsayılan kapalı): BL'den önce CAD'e kısıtlı yüzey düğümü düzenleme "
                      "(geri almalı; köşe düğümleri sabit). Yüzey üçgen kalitesini küçük ölçüde artırır; aşağı "
                      "akışta karışık küçük değişiklikler görüldü.",
    # tanı çıktıları (docs/tani_ciktilari.md): arayüz bu iki satırı yazmaz (arka uç varsayılanı geçerlidir); ağ
    # dosyalarını değiştirmezler (pmgui.rev_deps: hiçbir çıktıyı eskitmez)
    "diagSets": "diagSets auto|on|off (varsayılan auto): tanı çıktıları. constant/polyMesh/sets altına kötü hücre / "
                "yüz kümeleri (kotuHucreler, nonOrthoHucreler, carpikHucreler, gecersizHucreler, dusukOQHucreler, "
                "nonOrthoYuzler, carpikYuzler, gecersizYuzler) ve vaka klasörüne polymesher_tani.json (sayılar, küme "
                "başına sınırlayıcı kutu, en kötü 10 kayıt) yazılır. auto: yalnız sınır dışı hücre / yüz ya da "
                "ortogonal kalitesi 0,1 altında hücre varsa; on: JSON her zaman (boş küme dosyası yazılmaz); off: "
                "hiçbir şey. Ağı değiştirmez: points / faces / owner / neighbour / boundary aynı kalır. Yalnız "
                "OpenFOAM çıktısında çalışır. Ortam değişkeni PM_TANI=off|auto|on|alan bu anahtarı ezer.",
    "diagFields": "diagFields on|off (varsayılan kapalı): vaka klasörünün 0/ altına katmanNo (0 = çekirdek, 1..n = "
                  "duvardan itibaren katman), sutunNo (katman sütunu kimliği, çekirdekte -1) ve taniKodu (bit "
                  "toplamı: 1 non-ortogonal, 2 çarpık, 4 geçersiz, 8 ortogonal kalite < 0,1) alanları "
                  "(volScalarField, ASCII) yazılır; ParaView ve FoamStudio'da hücre dizisi olarak görünür. Ağı "
                  "değiştirmez. Ortam değişkeni PM_TANI=alan ikisini de açar.",
}


# ------------------------------------------------------------------------------------------------ normalising
def _num(v, default, lo=None, hi=None):
    try:
        x = float(v)
    except (TypeError, ValueError):
        return default
    if x != x or x in (float("inf"), float("-inf")):
        return default
    if lo is not None and x < lo:
        return default
    if hi is not None and x > hi:
        return default
    return x


def _choice(v, allowed, default):
    return v if v in allowed else default


def normalize_sizing(loaded):
    """Full sizing settings from a possibly old / partial dict: missing or invalid values -> defaults. The existing
    keys (minSize, maxSize, growth, curvAngle, faceSizeRatio) pass through; growth < 1 is repaired (backend error)."""
    out = {"minSize": 0.0, "maxSize": 0.0, "growth": GROWTH_DEFAULT, "curvAngle": 18.0, "faceSizing": "auto",
           "faceSizeRatio": 1.5}
    out.update({k: (list(v) if isinstance(v, list) else v) for k, v in SIZING_DEFAULTS.items()})
    out.update(dict(loaded or {}))
    out["growth"] = _num(out["growth"], GROWTH_DEFAULT, 1.0)
    out["faceSizing"] = _choice(out["faceSizing"], FACE_SIZINGS, "auto")
    out["surfaceCurvature"] = bool(out["surfaceCurvature"])
    out["surfaceGrowthMode"] = _choice(out["surfaceGrowthMode"], SURFACE_GROWTH_MODES, "default")
    out["surfaceGrowth"] = _num(out["surfaceGrowth"], GROWTH_DEFAULT, 1.0)
    out["gapCells"] = int(_num(out["gapCells"], 0, 0))
    out["gapPatches"] = [str(p) for p in (out.get("gapPatches") or [])]
    out["gapAngle"] = _num(out["gapAngle"], 45.0, 1e-9, 89.999999)
    out["narrowFaceCells"] = int(_num(out["narrowFaceCells"], 0, 0))
    out["narrowFaceSpread"] = int(_num(out["narrowFaceSpread"], 0, 0, 100))
    out["surfaceImprove"] = bool(out["surfaceImprove"])
    out["boiBelowMinSize"] = bool(out["boiBelowMinSize"])
    return out


def normalize_volume(loaded):
    out = dict(VOLUME_DEFAULTS)
    out.update(dict(loaded or {}))
    mv = _num(out["maxVolumeRatio"], 0.0, 0.0)
    out["maxVolumeRatio"] = mv if mv > 1 else 0.0  # (0, 1] is not a valid limit: treated as off
    out["sizeSources"] = _choice(out["sizeSources"], SIZE_SOURCES, "wall")
    out["sizeGrowth"] = _choice(out["sizeGrowth"], SIZE_GROWTHS, "envelope")
    out["sizeFieldMode"] = _choice(out["sizeFieldMode"], SIZE_MODES, "geometric")
    out["featureEdges"] = _choice(out["featureEdges"], FEATURE_EDGES, "union")
    out["meshFormat"] = _choice(out["meshFormat"], MESH_FORMATS, "binary")
    out["checkMeshLimits"] = bool(out["checkMeshLimits"])
    out["capThicknessRatio"] = _num(out["capThicknessRatio"], 3.0, 0.0)
    out["capGapCells"] = _num(out["capGapCells"], 2.0, 0.0)
    out["volumeSizeScale"] = _num(out["volumeSizeScale"], 1.0, 1e-9, 1.0)
    out["facePlanarTol"] = _num(out["facePlanarTol"], 0.05, 1e-12)
    for k in ("capStart", "cadFeatures", "planarFaces", "planarSplit", "planarStrict", "edgeMerge", "smallFace", "smoothTarget",
              "smoothPerturb"):
        out[k] = bool(out[k])
    return out


# ---------------------------------------------------------------------------------------------- applicability
def bl_first_active(layers, zones, has_periodics=False):
    """True when the BL-first generator runs (layers on, walls chosen, method first after the periodic fallback):
    the cap data (sizeSources cap, capStart) and featureEdges wall exist only then."""
    if not (layers or {}).get("enabled", True) or not zones:
        return False
    return bl_settings.effective_method(layers, has_periodics)[0] == "first"


def surface_effects(sizing):
    """{control: (enabled, reason)} of the surface options (reason explains a disabled control)."""
    s = normalize_sizing(sizing)
    local = s["faceSizing"] == "local"
    curv = s["surfaceCurvature"] or local
    request = local or curv or s["gapCells"] > 0 or s["narrowFaceCells"] > 0
    r = {k: (True, "") for k in ("faceSizing", "gapCells", "narrowFaceCells", "surfaceImprove", "boiBelowMinSize")}
    r["surfaceCurvature"] = (not local, "faceSizing local ile yerel eğrilik zaten açıktır.")
    r["surfaceGrowth"] = (request, "Yüzey boyut isteği yok: yüz içi büyüme yalnız faceSizing local, eğrilik, gapCells "
                                   "veya narrowFaceCells açıkken etkilidir.")
    gap = (s["gapCells"] > 0, "gapCells 0 (kapalı) iken kullanılmaz.")
    r["narrowFaceSpread"] = (s["narrowFaceCells"] > 0, "narrowFaceCells 0 (kapalı) iken sınırlanacak dar yüz isteği yoktur.")
    r["gapPatches"] = gap
    r["gapAngle"] = gap
    return r


def effects(sizing, volume, layers, zones, has_periodics=False):
    """{control: (enabled, reason)} of every option the backend may ignore in the current combination.
    Controls not listed are always effective."""
    s, v = normalize_sizing(sizing), normalize_volume(volume)
    r = surface_effects(s)
    bl = bl_first_active(layers, zones, has_periodics)
    no_bl = ("Yalnız BL-önce yöntemi ve katman varken etkilidir (katman kapalı, duvar seçilmedi, eski yöntem veya "
             "periyodik sınır).")
    r["featureEdges"] = (bl, no_bl)
    envelope = v["sizeGrowth"] == "envelope"
    auto_like = s["faceSizing"] in ("auto", "local")
    cap_ok = bl and (auto_like or not envelope)
    cap_why = no_bl if not bl else ("Envelope alanı yalnız faceSizing auto / local ile yenilenir; uniform / graded "
                                    "modunda etkisizdir (sizeGrowth graph / source ile çalışır).")
    r["capStart"] = (cap_ok, cap_why)
    cap_on = cap_ok and v["capStart"]
    r["capThicknessRatio"] = (cap_on, "Yalnız capStart açıkken kullanılır." if cap_ok else cap_why)
    r["capGapCells"] = r["capThicknessRatio"]
    if not cap_ok:
        r["sizeSources"] = (False, cap_why)
    elif not envelope:
        r["sizeSources"] = (False, "graph / source taşıyıcısı kapak kaynaklarını her zaman kullanır; sizeSources "
                                   "yalnız envelope ile anlamlıdır.")
    elif v["capStart"]:
        r["sizeSources"] = (False, "capStart açıkken kapak kaynakları kendiliğinden kullanılır (cap).")
    else:
        r["sizeSources"] = (True, "")
    r["sizeFieldMode"] = (not envelope, "Yalnız sizeGrowth graph / source ile etkilidir (envelope'ta mevcut alan "
                                        "olduğu gibi kullanılır).")
    p = v["planarFaces"]
    off = "Yüz düzleştirme (planarFaces) kapalı."
    r["facePlanarTol"] = (p, off)
    r["planarSplit"] = (p, off)
    r["planarStrict"] = (p and v["planarSplit"], off if not p else "planarSplit kapalıyken kesim yapılmaz; strict "
                                                                    "kesimlere ilişkindir.")
    return r


def check_surface(sizing, wall_names=None):
    """Turkish problem text that must block the surface run, or ""."""
    s = normalize_sizing(sizing)
    if s["gapCells"] > 0 and s["gapPatches"] and wall_names is not None:
        bad = [p for p in s["gapPatches"] if p not in wall_names]
        if bad and len(bad) == len(s["gapPatches"]):
            return ("gapCells için seçili yama(lar) artık yok veya duvar değil: " + ", ".join(bad) +
                    ". Yamaları yeniden işaretleyin veya hiçbirini işaretlemeyin (tüm duvarlar).")
    return ""


def check_volume(volume):
    v = dict(volume or {})
    mv = v.get("maxVolumeRatio", 0.0)
    try:
        mv = float(mv)
    except (TypeError, ValueError):
        return "Komşu hacim oranı sınırı sayı olmalı."
    if mv != 0 and not mv > 1:
        return "Komşu hacim oranı sınırı 1'den büyük olmalı (komşu hacim oranı ≥ 1'dir) veya kapalı bırakılmalı."
    sc = v.get("volumeSizeScale", 1.0)
    if not (0 < sc <= 1):
        return "Hacim boyut ölçeği (0, 1] aralığında olmalı."
    return ""


# -------------------------------------------------------------------------------------------------- cfg lines
def _onoff(b):
    return "on" if b else "off"


def surface_cfg_lines(sizing, wall_names=None):
    """cfg lines of the surface options (written for the surface run and the volume run). Nothing for defaults.
    wall_names: existing wall patch names (a gapCells patch list is cut to them)."""
    s = normalize_sizing(sizing)
    eff = surface_effects(s)
    out = []
    if s["surfaceCurvature"] and eff["surfaceCurvature"][0]:
        out.append("surfaceCurvature on")
    if eff["surfaceGrowth"][0] and s["surfaceGrowthMode"] == "value":
        out.append(f"surfaceGrowth {s['surfaceGrowth']:g}")
    elif eff["surfaceGrowth"][0] and s["surfaceGrowthMode"] == "off":
        out.append("surfaceGrowth off")
    if s["gapCells"] > 0:
        line = f"gapCells {s['gapCells']:d}"
        pats = [p for p in s["gapPatches"] if wall_names is None or p in wall_names]
        if pats:
            line += " patches " + " ".join(pats)
        out.append(line)
        if abs(s["gapAngle"] - 45.0) > 1e-12:
            out.append(f"gapAngle {s['gapAngle']:g}")
    if s["narrowFaceCells"] > 0:
        out.append(f"narrowFaceCells {s['narrowFaceCells']:d}")
        if s["narrowFaceSpread"] > 0:
            out.append(f"narrowFaceSpread {s['narrowFaceSpread']:d}")
    if s["surfaceImprove"]:
        out.append("surfaceImprove on")
    if s["boiBelowMinSize"]:
        out.append("boiBelowMinSize on")
    return out


def volume_cfg_lines(volume, sizing, layers, zones, has_periodics=False):
    """cfg lines of the volume options. Nothing for defaults; nothing for a control the backend would ignore."""
    v = normalize_volume(volume)
    eff = effects(sizing, v, layers, zones, has_periodics)
    out = []
    if v["maxVolumeRatio"] > 1:
        out.append(f"maxVolumeRatio {v['maxVolumeRatio']:g}")
    if not v["checkMeshLimits"]:      # on (default): checkMesh errors are quality limits of the volume mesh (v33.8)
        out.append("checkMeshLimits off")
    if v["sizeGrowth"] != "envelope":
        out.append(f"sizeGrowth {v['sizeGrowth']}")
    if eff["sizeFieldMode"][0] and v["sizeFieldMode"] == "field":
        out.append("sizeFieldMode field")
    if eff["sizeSources"][0] and v["sizeSources"] == "cap":
        out.append("sizeSources cap")
    if eff["capStart"][0] and v["capStart"]:
        out.append("capStart on")
        if abs(v["capThicknessRatio"] - 3.0) > 1e-12:
            out.append(f"capThicknessRatio {v['capThicknessRatio']:g}")
        if abs(v["capGapCells"] - 2.0) > 1e-12:
            out.append(f"capGapCells {v['capGapCells']:g}")
    if abs(v["volumeSizeScale"] - 1.0) > 1e-12:
        out.append(f"volumeSizeScale {v['volumeSizeScale']:g}")
    if eff["featureEdges"][0] and v["featureEdges"] != "union":
        out.append(f"featureEdges {v['featureEdges']}")
    if not v["cadFeatures"]:  # on is the default: no line (the cfg of an old project stays byte-identical)
        out.append("cadFeatures off")
    if not v["planarFaces"]:
        out.append("planarFaces off")
    else:
        if abs(v["facePlanarTol"] - 0.05) > 1e-12:
            out.append(f"facePlanarTol {v['facePlanarTol']:g}")
        if not v["planarSplit"]:
            out.append("planarSplit off")
        if eff["planarStrict"][0] and v["planarStrict"]:
            out.append("planarStrict on")
    for k in ("edgeMerge", "smallFace", "smoothTarget", "smoothPerturb"):
        if not v[k]:
            out.append(f"{k} off")
    if v["meshFormat"] == "ascii":
        out.append("meshFormat ascii")
    return out
