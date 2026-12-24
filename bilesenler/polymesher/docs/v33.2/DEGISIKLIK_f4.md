# DEGISIKLIK_f4 — feature çizgisi ihlal ölçüm aracının sertleştirilmesi (F4)

Dal `feat/f4` (main tabanlı). Mesher kaynak koduna dokunulmadı; yalnız araç, test ve belge.

## Dosyalar
* `tools/feat_ihlal.py` (yeni): ölçüm aracı + CLI. Prototip `/home/claude/feat/arac/feat_ihlal.py` yerine geçer.
* `tools/feat_goster.py` (yeni): bir merkez çevresinde poligon + CAD eğrisi + ihlal PNG (prototip `goster.py` portu).
* `tests/test_feat_ihlal.py` (yeni): 28 test, 0.6 s, sentetik CAD + poligon fikstürleri (gerçek ağ gerekmez).
* `docs/poly_denetim.md` §19: yöntem, sınıflar, doğrulanmış sayılar, sınırlar.

## Neyi düzeltti (prototip → yeni)
| Prototip | Yeni |
|---|---|
| CAD sabit 2.0 birimle inceltilir, en yakın üçgen **ağırlık merkezi** KD-ağacı (k=12): ölçek bağımlı, yanlış yüze atama (swirler 230 sahte keskin) | **Kesin** nokta–üçgen uzaklığı, ilkel başına yarıçaplı sertifikalı arama (`KesinEnYakin`); sonuç inceltme / üçgen boyutu / k seçiminden bağımsız |
| İnce ölçümde 13.5 M üçgen, ~4.5 GB | Üçgen sayısı sabit (+ arama için bellek sınırlı parçalama, `max_parca` 1.5 M); gen5 0.9 GB tepe |
| Tüm köşeler sorgulanır | Yalnız CAD eğrisine yakın (merkez–eğri ≤ R + tol) poligonların köşeleri; benzersiz noktalar bir kez; yön süzgeci yalnız ters bakanlarda yeniden |
| Mutlak toleranslar (0.01, 1e-4 weld, 0.25 örnek aralığı, 0.05 kaydırma) | Hepsi yerel h'ye ya da model kutusuna göre |
| Sınıf: keskin / yumuşak / teğet / dar | + `igne` (kayıttaki `igne_noktalari` ≤ 2 h), `olcum_belirsiz` (θ ≥ featureAngle ve yelpaze sapması < θ/4), `komsu_degil`; eş düzlemli çift `aci = 0.0` (eskiden `None`); `dar` bilgi bayrağı olarak kaldı |
| Tek ölçüt | **İkinci bağımsız ölçüt** (CAD yüz ataması yok): `cizgi_icinden`, `bukulme`, `duzlemsellik` |
| – | `--kapi`, `--asama`, `--egri-nokta`, `--kayit`, `--hmax`, `--belirsiz-oran`, otomatik ölçek (kayıt birimi / kutu oranı), binary + ASCII polyMesh, scipy yoksa numpy ızgarası |

## Doğrulama (aynı makine, 2 çekirdek)
Bkz. `/home/claude/feat/notlar/F4_HAZIR.md` (komutlar + tüm sayılar). Özet:
* swirler v33.1: **2203** (keskin 0; plan 2203 ± %2 ✓); `sw_0` / `sw_g`: **0**.
* gen5 kullanıcı ağı: yumuşak + teğet **5346** (plan 5345 ± %2 ✓); `g5_0`: **0** (`olcum_belirsiz` 0); `g5_g`: 17 yumuşak (plan 17).
* `run/accept` 11 vaka: **0**. `cad_dikis`: 139 / 0 / 139 (plan T10 ile aynı).
* CAD inceltme / `--hmax` (1.5 … 40) / üçgenleri ×4 bölme: sayılar **birebir aynı** (kriter ± %1).
* gen5: ~6 s, 0.9 GB tepe (hedef < 60 s, < 1.5 GB); CAD ×4 (320 k üçgen): 12 s, 1.0 GB.

## Bilinen / karar bekleyen
* `olcum_belirsiz` θ/4 süzgeci gen5 kullanıcı ağında 41–42° çiftlerinde 50 poligonu (sapma 0–8°, PLANAR düzlemsel) ayırır; 170°
  için haklı, 41–42° için bu poligonlar gerçek olabilir. Varsayılan plan metnine uygun (0.25); `--belirsiz-oran 0` ile keskin = 75.
  Planlayıcı karar versin (öneri: süzgeci yalnız θ ≥ 90° için uygula).
* `igne_noktalari` kaydı F2'den gelecek (CAD birimi varsayıldı); şimdiki kayıtlarda yok → `igne` sınıfı boş.
* Eğri açısı CAD tessellation'ına bağlı (uzun tek parçalı kenarlarda iki örnek); sınır çiftlerinde yumuşak/teğet ayrımı kayabilir.
* kutu_tum_duvar / kutu_tek_duvar kabul vakaları: CAD (`kutu.step`) deney dizininde yok, ölçülmedi.
