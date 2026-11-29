# Radial-Radial Swirler CAD

Gaz türbini yanma odası **swirl cup / radial-radial swirler** için literatür tabanlı ön boyutlandırma
ve **OpenCASCADE** ile parametrik katı modelleme yapan masaüstü uygulaması (PyQt5 + VTK).

```
 ön plaka ─┐   primer radyal kanatlar      sekonder radyal kanatlar
           │   ┌──────────┐ ayırıcı plaka ┌────────────┐ arka plaka
 nozul ──► ├───┤  N_p, α_p ├──────┬────────┤ N_s, α_s   ├─────┐
           │   └──────────┘      │venturi └────────────┘     │ kap ── flare (θ_f)
           └──── x = 0           └─ çan ağzı → boğaz (D_t) → diverjan (θ_d, L_d) → dudak
```

## Kurulum

Python 3.10–3.13 (64-bit). Windows 10/11, Linux.

```bat
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python app.py
```

veya Windows'ta `run_windows.bat` çift tıklayın (ilk çalıştırmada sanal ortamı kurar).

`cadquery-ocp` paketi OpenCASCADE'in Python bağlamalarını (OCP) pip ile kurar; ayrıca OCCT kurmanız
gerekmez. Kod OCP 7.9.3 ve 8.0.1 ile test edilmiştir (`swirler/occ_compat.py` sürüm farklarını gizler).

## Kullanım

| Bölüm | İşlev |
|---|---|
| **Literatür ön ayarı** | 5 hazır başlangıç: CFM56-tipi CR swirl cup, ODTÜ RR-812 benzeri, SNECMA patent aralığı, Wang D. vd. 2025, DLR model yanma odası (jetli) |
| **Parametre paneli** | 10 grup (son grup **İsterler**), ~110 parametre; her alanın üzerine gelince literatür değeri/aralığı görünür |
| **3B model** | Donanım, nozul, iç akış hacmi, CFD alanı; yarım kesit, kenarlar, standart görünümler |
| **Teknik resim** | Swirler gövdesinin 3 sayfalık A3 imalat resmi: kesitler, ölçüler, toleranslar, notlar, antet (aşağıya bakın) |
| **Meridyen kesit** | x–r profili, ölçü notları; anlık güncellenir (CAD beklemeden) |
| **Kanat kaskadı** | Aşağı akımdan bakışta primer/sekonder kanatlar ve akış yönü |
| **Yanma odası** | Yan kesit ve delik kesiti; liner, delikler, Y_max okları, J ve Holdeman C |
| **Literatür** | Derlenen parametre tablosu ve kaynak bağlantıları |
| **Sonuçlar / İsterler / Kontroller** | Alanlar, debiler, hava dağılımı, swirl sayıları, Re; isterler tablosu (değer / sınır / pay / ✓✗); geometrik hatalar ve tasarım uyarıları |

Dosya menüsü:
- **CAD dışa aktar** — STEP (isimli gövdeler, tek dosya: donanım, nozul, liner, akış hacimleri), IGES, STL, BREP
- **OpenFOAM yüzey paketi** — akış alanı yamalara ayrılmış STL (harici ağ üreticisi için): `inlet`, `outlet`, `wall_swirler`,
  `wall_plenum`, `wall_chamber`, `wall_nozzle` (plenum/oda kapalıysa `inlet_primary`, `inlet_secondary`);
  `README_openfoam.txt` içinde `locationInMesh`, sınır kutusu ve snappyHexMesh `regions` örneği
- **Teknik resmi dışa aktar** (Ctrl+P) — PDF (3 sayfa), DXF R12 (sayfa başına), SVG/PNG
- **Parametre kaydet/aç (.json)**, **tasarım raporu (.txt)**, ekran görüntüsü, 2B çizimler (.png/.pdf/.svg)

### Komut satırı (GUI'siz)

```bash
python tools/build_cli.py --preset 1 --out case1 --formats step,stl --openfoam --png
python tools/build_cli.py --params swirler.json --set sec_angle=65 --set sec_n=10 --out case2
python tools/build_cli.py --sweep sec_angle=45:70:5 --out tarama     # yalnız hesap, CSV
python tools/build_cli.py --preset 0 --drawing --material "Inconel 625" --out resim   # teknik resim PDF + DXF
python tools/build_cli.py --list-params
```

### İsterler

*İsterler* grubu tasarımın sağlaması gereken sınırları tutar (her biri ayrı "etkin" kutusuyla). İhlal geometrik hata
değil **uyarıdır**; CAD yine üretilir.

| İster | Anahtar (birim) | Varsayılan | Ölçülen |
|---|---|---|---|
| En büyük dış çap | `req_max_od` (mm) | ≤ 50 | `D_max` = 2·max(plaka, kap, flare dış yarıçapı) |
| En büyük eksenel uzunluk | `req_max_len` (mm) | ≤ 30 | `L_tot` = ön plaka ön yüzü → flare ucu |
| En küçük venturi boğaz çapı | `req_min_dt` (mm) | ≥ 10 | `D_t` = 2R_t |
| En küçük cidar kalınlığı | `req_min_wall` (mm) | ≥ 0.5 | `wall_min`: plakalar, venturi duvarı, kap, flare, kap–flare yuvarlatma eti, kanat t / kanallar arası et p·cos α − w(d), liner (dudak hariç) |
| En küçük geçit genişliği | `req_min_gap` (mm) | ≥ 1.0 | `gap_min` = min(primer, sekonder geçit genişliği) |
| Tasarım hava debisi ± tolerans | `req_mdot` (g/s), `req_mdot_tol` (%) | 21 ± %10 | `m_t` (çalışma koşullarındaki P3, T3, ΔP/P3'te) |
| En büyük basınç düşümü | `req_dp_max` (%) | ≤ 5 | `dp_req` = ΔP/P3·(ṁ_tasarım/ṁ)² (tasarım debisi için gereken) |
| Geometrik swirl sayısı aralığı | `req_swirl_min/max` | 0.6 – 2.0 | `S_mw` (kütle ağırlıklı) |
| Primer hava payı aralığı | `req_split_min/max` (%) | 20 – 60 | `split_p` |

Pay (`<ister>_margin`) değerin biriminde ve sağlanıyorsa ≥ 0'dır. İster içermeyen eski JSON dosyaları isterler
kapalı olarak açılır.

### MTAG Workbench

Araç Workbench'te "Swirler Designer" bileşenidir (sözleşme: Workbench `docs/SWIRLER_ENTEGRASYON.md`):

```bash
python tools/wb_bridge.py describe --out spec.json
python tools/wb_bridge.py init --preset 0 --out swirler.json
python tools/wb_bridge.py build --params swirler.json --set sec_angle=62 --out-dir dp0 [--no-cad]
python app.py --params swirler.json --wb-save swirler.json --wb-cell "Swirler Tasarımı"   # düzenleme kipi
```

`build` çıktıları: `params.json`, `swirler_cfd.step` (tek katı `fluid_cfd`, yüz adları OpenFOAM yamaları),
`swirler_hardware.step`, `results.json`. Çıkış kodu 0 / 2 (geometrik hata) / 1 (beklenmeyen hata). Düzenleme kipinde
"Workbench'e Kaydet" (Ctrl+S) dosyayı atomik yazar ve yanına `swirler.wb_stamp.json` damgasını bırakır.

Workbench İsterler hücresi bağlıysa araç `--wb-requirements isterler.json` (veya `SWIRLER_WB_REQUIREMENTS`) ile
açılır: dosyadaki `values` (`req_*`) uygulanır, İsterler grubu salt okunur olur ("Workbench'ten — <kaynak>"),
sonuç tablosuna ister kimliği sütunu eklenir. Kilitliyken ön ayar/JSON açma isterleri değiştirmez; "Workbench'e
Kaydet" meta'ya `requirements_locked: true` yazar. `describe` çıktısındaki `requirements` listesi her isterin
ölçüm/pay/sınır anahtarlarını tanımlar.

## Geometri kurgusu

Koordinat: **+x akış yönü**, x = 0 primer kanatların ön yüzü, birimler **mm / derece**.
Dönüş yönü +1 = yanma odasından bakıldığında saat yönü tersi (CCW).

```
ZARF      = 360° revolve(dış meridyen profil)
İÇ AKIŞ   = revolve(venturi içi + sekonder kanal + kap + flare profili)
            ∪ (primer halka − kanatlar)  ∪ (sekonder halka − kanatlar)       [kanat tipleri]
            ∪ (halka ∩ kanallar)                                              [kanal/delik tipleri]
DONANIM   = ZARF − İÇ AKIŞ        → kanatlar kalan malzeme olarak otomatik oluşur
CFD ALANI = (PLENUM − ZARF_kapalı) ∪ (İÇ AKIŞ − NOZUL) ∪ YANMA ODASI
```

Donanım ile akış hacmi birebir tamamlayıcıdır: `V_donanım + V_akış = V_zarf` her oluşturmada
kontrol edilir ve sonuç panelinde gösterilir.

Kanat tipleri: **düz** (sabit kalınlık), **kavisli** (giriş metal açısından çıkış açısına lineer açı
dağılımı, B-spline yüzeyler), **dikdörtgen kanal** (frezelenmiş slot), **dairesel delik**.
Venturi: çeyrek-elips çan ağzı (ayırıcı plakaya ve boğaza teğet) veya konik konverjan, düz boğaz,
konik diverjan, pahlı ince dudak. Flare: konik; kap ile flare arasındaki akış tarafı köşesi
`R_f` (Kap–flare geçiş yarıçapı) ile teğet yuvarlatılır (0 = keskin). Flare uzunluğu 0 ise aynı parametre çıkış
dudağının 90° köşesini yuvarlatır (Bay vd. GT2022'deki yuvarlatılmış flare). Teğet uzunluğu `R_f·tan(θ_f/2)`
kap ve koni uzunluklarına sığmalı; yuvarlatmadaki en ince et kalınlığı raporlanır (< 0.2 mm hata, < 0.5 mm uyarı).

### Hava girişi

- **Plaka kenar payı** (varsayılan 0): plakalar kanal giriş çapıyla aynı hizada biter.
- **Kanal girişleri aynı yükseklikte** (varsayılan açık): primer ve sekonder girişler ortak yarıçapta,
  `R = max(R_o,p, R_o,s)`. İki yöntem:
  *uzatma* — kısa kademenin kanat/kanalları ortak yarıçapa kadar uzar (çıkış R_i aynı kaldığından boğaz alanı,
  debi ve swirl sayısı değişmez; kanat örtüşme oranı artar);
  *kanatsız boşluk* — kanat halkası aynı kalır, önünde kanatsız radyal giriş halkası oluşur.
  Literatür ön ayarlarında yayındaki geometriye sadık kalmak için kapalıdır.

### Köşe yuvarlatmaları

Kesitteki keskin köşeler dört grupta, kullanıcının girdiği yarıçapla eksen etrafında döndürülmüş teğet
yuvarlatma alır (0 = keskin):

| Grup | Köşeler | Varsayılan |
|---|---|---|
| **R_A** hava girişi kenarları | giriş silindiri üzerindeki tüm kenarlar: ön plaka arka kenarı, ayırıcı plakanın iki kenarı, arka plaka ön kenarı (kanal ağızları) ile ön plaka ön dış kenarı ve arka plaka arka dış kenarı | 0 (keskin) |
| **R_B** iç akış köşeleri | ayırıcı plaka–venturi dış duvarı, venturi boğaz→diverjan (konik konverjanda giriş/boğaz), arka plaka iç dudağı (sekonder dönüşü), flare çıkış iç kenarı | 1.0 mm |
| **R_C** kap/flare dış kenarları | kap ve flare dış köşeleri, flare dış ucu | 0.5 mm |
| **R_D** venturi dudağı | dudak ve dış pah köşeleri (yakıt filmi kopma kenarı) | 0 (keskin) |

Kap–flare köşesi ayrı `R_f` parametresiyle yuvarlatılır; ferrule kenarları ve kanatların kendi kenarları
keskindir. Yuvarlatma bölgesi kesitte "köşe – iki teğet noktası – yay" ile sınırlıdır; malzeme kaldırılan
köşelerde akış hacmine eklenir (veya zarftan çıkarılır), içbükey köşelerde donanıma eklenir. Komşu kenar
uzunluğuna sığmayan yarıçap (ör. 1.5 mm ayırıcı plakada iki kenar en fazla ~0.68 mm) otomatik küçültülür ve
Kontroller panelinde bildirilir. Varsayılan olarak hava girişindeki kanal ve duvar kenarları keskindir;
R_A > 0 girilirse bu altı kenar birlikte yuvarlatılır. Delikli kanal tipinde ağızlar plaka kenarı değil 3B
delik kenarı olduğu için kanal ağzı kenarlarına R_A uygulanmaz.

### Enjektör yuvası

*Yakıt nozulu* grubunda: **açık** (ferrule deliği, nozul etrafında halka boşluk), **sıkı geçme** (delik =
nozul çapı) veya **tamamen kapalı** (delik ve nozul yok, ön plaka eksene kadar dolu; yakıtsız/izotermal
deneyler için). CFD alanında ferrule boşluğu her durumda akışa kapalıdır; kapalı modda `wall_nozzle` yaması
oluşmaz.

## Yanma odası jet delikleri

*Yanma odası jetleri* grubunda `Yanma odasına jet delikleri ekle` açıldığında oda duvarı ayrı bir
**liner** katısı olarak oluşturulur ve iki delik sırası (primer, seyreltme) tanımlanabilir:

| Parametre | Anlamı |
|---|---|
| N, d, x (kubbeden), φ₀, δ | delik sayısı, çapı, eksenel konumu, ilk deliğin açısı (dairesel oda), jet açısı (90° = dik, < 90° aşağı akıma eğik) |
| Kare oda | delikler yalnız duvar düzlemlerinde: her duvara N/4 adet, eşit aralıklı; köşelerde delik yoktur (en dıştaki deliğin kenarı ile yan duvar arasında en az bir delik yarıçapı / 1 mm) |
| Besleme modeli | **borucuk**: her delik liner dışına L_s uzar, ucu `inlet_jet1/2` yaması; **annulus**: plenum odayı saran gövdeye uzatılır, delikler annulus havasıyla beslenir (can topolojisi) |
| t_L, C_d, T_g | liner et kalınlığı, delik boşaltma katsayısı, J hesabı için çapraz akış gaz sıcaklığı |

Hesaplar (sonuç panelinde *Yanma odası jetleri* grubu ve *Yanma odası* sekmesinde):

| Büyüklük | Bağıntı | Kaynak |
|---|---|---|
| Delik debisi | `ṁ_j = C_d·N·πd²/4·√(2ρ3ΔP)` (swirler ile aynı ΔP) | — |
| Momentum akı oranı | `J = ρ3U_j²/(ρ_gU_g²)`, `U_g` = memba debisi / (ρ_g A_L) | Holdeman vd. 1996 |
| Penetrasyon | `Y_max = 1.15·d_j·√J·sin δ`, `d_j = d·√C_d` | Norster; Lefebvre & Ballal |
| Holdeman (can) | `C = π√(2J)/n`, optimum ≈ 2.5 → `n_opt` | Holdeman vd. 1996 |
| Holdeman (kare, karşılıklı) | `C = (S/H)√J`, optimum ≈ 1.25 (tek taraflı 2.5'in yarısı) | Holdeman vd. 2005 |
| Hava dağılımı | swirler / sıra 1 / sıra 2 | — |

C optimumun 2 katından büyükse aşırı, yarısından küçükse yetersiz penetrasyon uyarısı verilir. Kontroller:
deliklerin çakışması, kare odada köşeye yakınlık, kubbeye/çıkışa yakınlık, sıraların eksenel çakışması, kare odada N'nin 4'ün katı olması,
annulus gövde aralığı ve eğik borucukların plenuma uzanması.

Ek yamalar: `inlet_jet1`, `inlet_jet2` (borucuk), `wall_jet` (delik/borucuk çeperi), `wall_liner`
(annulus tarafı liner ve kubbe). Annulus modunda gövde çeperi ve çıkıştaki gövde halkası `wall_plenum`'dur.

Ön ayar **DLR basınçlı model yanma odası benzeri** (Geigle vd. 2015): 8/12 kanallı radial-radial brülör,
68×68×120 mm oda, her duvar ortasında bir adet olmak üzere 4 × Ø5 mm ikincil hava, h = 80 mm. Yayında hava akışları ayrı
plenumlardan debi kontrolüyle beslendiği için araçtaki ortak-ΔP debi tahmini yayındaki oranları vermez;
CFD'de yamalara yayındaki debiler verilmelidir.

## Teknik resim

*Teknik resim* sekmesi swirler gövdesinin (donanım) imalat resmini OpenCASCADE modelinden üretir. Görünüşler kesin
B-rep'ten gizli çizgi kaldırma (HLR) ile çıkarılır; kesit yüzleri 45° taranır. Model her yeniden oluşturulduğunda resim
eskir ve sekme açıkken arka planda yeniden üretilir (~5–10 s).

| Sayfa | İçerik |
|---|---|
| 1 | **Kesit A–A** (eksenden boyuna kesit): eksenel ölçüler, çaplar, geçmeler, geometrik toleranslar, B–B/C–C kesit düzlemleri; **Detay D** (venturi boğazı, diverjan, dudak; 10:1 veya 20:1) |
| 2 | **Kesit B–B / C–C**: primer ve sekonder kanat ortasından eksene dik kesit, aşağı akımdan bakış; α, t, boğaz genişliği w (veya kanal w / delik Ø), Ø2R_i, kanat bölümü |
| 3 | İzometrik yarım kesit (bilgi), **kritik ölçüler ve toleranslar** tablosu (nominal, tolerans, gerekçe, kontrol yöntemi), notlar, ISO 2768 genel tolerans tablosu |

Seçenekler (sekmenin üstünde, bir sonraki açılışta hatırlanır): malzeme (Hastelloy X, Inconel 625, Haynes 188,
AISI 316L), imalat yöntemi (talaşlı + tel erozyon / L-PBF + son işlem), genel tolerans sınıfı (ISO 2768-mK / -fK),
resim no, revizyon, çizen, kurum. Kütle donanım hacminden ve malzeme yoğunluğundan hesaplanır.

Referanslar: **A** ön plaka yüzü, **B** kap dış çapı ekseni. Tolerans planı (kaynak: `swirler/drawing.py`,
`tolerance_plan`):

| Özellik | Tolerans | Neden |
|---|---|---|
| Kanal yüksekliği b, kanal boğazı w, kanat kalınlığı t | ±0,03 | etkin alan A·C_d ve kademe debi payı; w %100 pim mastarla |
| Kanat açısı α / kanat bölümü | ±0°30' / ±0°15' | swirl sayısı, çevresel düzgünlük |
| Kanat iç ucu Ø2R_i | ±0,05 | moment kolu |
| Venturi boğazı ØD_t | ±0,02, ◎Ø0,03 B | boğaz hızı, yakıt filmi simetrisi |
| Venturi çıkışı ØD_ve, dudak konumu | ±0,05 | kopma dudağı |
| θ_d, θ_f | ±0°30' | ayrılma, çıkış konisi |
| Flare çıkışı ØD_fe | ±0,1, ↗0,1 B | çıkış simetrisi |
| Ferrule (nozul yuvası) | H8, ◎Ø0,05 B | nozul–venturi hizası |
| Kap dış çapı (B) | h7 | montaj ekseni |
| Ön yüz A | ▱0,02, ⊥0,03 B; plaka yüzleri ∥0,02 A | sızdırmazlık, kanal yüksekliği düzgünlüğü |

Notlarda ayrıca: yüzey pürüzlülüğü (genel Ra 3,2; kanallar Ra 1,6; venturi ve ferrule Ra 0,8), keskin kalacak
kenarlar (kanat iç uçları, venturi dudağı; ISO 13715 ±0,02), köşe yuvarlatma değerleri, akış kontrolü
(ΣC_d·A ±%3, primer debi payı ±1,5 puan), %100 floresan penetrant, işaretleme. Değerler ön boyutlandırma için önerilen
başlangıç değerleridir; imalatçı ve kalite birimiyle birlikte kesinleştirilmelidir.

## Hacim ağı

Uygulama hacim ağı üretmez; ağ üretici (cfMesh-OCC, snappyHexMesh/cfMesh vaka yazıcısı) ayrı bir proje
olarak `Downloads\cfMeshOCC` klasörüne taşındı. Uygulama akış hacmini ağ üreticisine geometri olarak verir:
*CAD dışa aktar* ile CFD alanı (STEP/BREP, isimli gövde) ya da *OpenFOAM yüzey paketi* ile yamalara ayrılmış STL.

## Hesap bağıntıları (ön boyutlandırma)

| Büyüklük | Bağıntı |
|---|---|
| Boğaz alanı | düz/kavisli: `A = N·b·(p·cosα − t)`, `p = 2πR_i/N`; kanal: `N·b·w`; delik: `N·πd²/4` |
| Kademe debisi | `ṁ = C_d·A·√(2ρΔP)`; karşılaştırma: Lefebvre `ṁ = √(2ρΔP/(K_sw(secθ/A_sw)² − 1/A_L²))`, `K_sw` = 1.30 düz / 1.15 eğri |
| Geometrik swirl | `S = A_e·R_i·sinα / (A_boğaz·R_e)` — açısal momentum korunumu, düzgün eksenel hız |
| Eşdeğer form | düz kanatta `S = A_e·tanα / (2π·b·R_e·(1−ψ))`, `ψ = N·t/(2πR_i cosα)` (Beér–Chigier; Sheen vd. blokajı) |
| Toplam swirl | kütle ağırlıklı `S = Σ|S_i|ṁ_i/ṁ` (Halpin; Kıyıcı 2022) ve işaretli net açısal momentum `S_net` |

Primer S venturi boğazında ve çıkışında, sekonder S venturi dudağı ile kap arasındaki halkada
değerlendirilir. Geometrik S düzgün hız profili varsayar; ölçülen/CFD integral swirl sayıları
genellikle daha düşüktür.

Kontroller: kanat çakışması, kanalların iç yarıçapta birleşmesi, venturi–kap boşluğu, venturi
boğazının primer akışı kısıtlaması, plenum/oda boyutları; bilgi düzeyinde SNECMA açı aralıkları,
venturi `L_d/D_t = 0.3–0.4`, kanat örtüşme oranı, `S < 0.6` CTRZ uyarısı.

## Literatürden derlenen parametreler

| Parametre | Değer / aralık | Kaynak |
|---|---|---|
| Kanat/kanal sayısı | primer 8; sekonder 10/12/16 | Gencer vd. 2021; Kıyıcı 2022; Wang vd. 2007 (8 jet / 10 kanat) |
| Kanat açısı (radyale göre) | primer 55–65°, sekonder 60–70° | SNECMA US6035645 |
| Kanat açısı | iç 25–40°, dış 30–45° | Wang D. vd. 2025 |
| Swirl sayıları | S_p ≈ 0.65, S_s ≈ 1.4, toplam 1.2 | Kıyıcı 2022; Bay 2023 |
| CRZ eşiği | S ≳ 0.6 | Litvinov vd. 2020 |
| Hava dağılımı (primer) | %28 / %40 / %60 | Kıyıcı 2022 / Wang D. 2025 / IISc 2025 |
| Debi oranı | ṁ_p/ṁ_s = 1.1–1.2, hız oranı < 1.3 | SNECMA US6035645 |
| Alan oranı A_s/A_p | ≈ 5 | Fu vd. (Kıyıcı 2022'de) |
| Venturi | L_d = (0.3–0.4)·D_t; ayrılmasız diverjan | SNECMA; GE US11226101 |
| Venturi boğaz/çıkış | Ø16 / Ø30 mm, S = 0.83 | Liu vd. 2025 |
| Flare yarım-açısı | 45°, 60° (CFM56); 27.5°, 45° pah; 30.9–40.9° | Wang 1995 / Bay vd. GT2022 / Estefanos vd. |
| Ölçek | D_0 = 27 mm, U_0 = 30 m/s, ΔP/P = %4 | Wang vd. 2007 |
| Ölçek | D_h = 28–30 mm, ṁ = 12.9 g/s, Re = 35 000 | Gencer vd. 2021; Bay 2023 |
| Açı ↔ kayıp | PLF 3.3 (30°), 8.8 (45°), 25.7 (60°) | Sharma vd. 2019 |

Ön ayarlar bu hedefleri sağlayacak şekilde **yeniden kurgulanmış** yaklaşık geometrilerdir; yayınlarda
tam imalat ölçüleri verilmediği için orijinal donanımın kopyası değildir. Tam kaynak listesi uygulamanın
*Literatür* sekmesindedir.

## Proje yapısı

```
app.py                    GUI giriş noktası
swirler/params.py         parametre tanımları (etiket, birim, aralık, literatür ipucu), JSON
swirler/design.py         istasyonlar, meridyen profiller, kanat kesitleri, hesaplar, kontroller (OCC'siz)
swirler/geometry.py       OpenCASCADE katı model, boolean işlemleri, yama sınıflandırma, üçgenleme
swirler/export.py         STEP (XCAF isimli), IGES, STL, BREP, OpenFOAM paketi
swirler/drawing.py        teknik resim: HLR görünüşler, kesitler, ölçüler, tolerans planı, notlar; PDF/DXF/SVG
swirler/jets.py           yanma odası jet delikleri: geometri, J, Y_max, Holdeman C, kontroller
swirler/presets.py        literatür ön ayarları
swirler/literature.py     literatür tablosu ve kaynaklar
swirler/occ_compat.py     OCP 7.x / 8.x uyumluluk katmanı
gui/                      PyQt5 pencere, VTK görüntüleyici, 2B çizimler, paneller
tools/build_cli.py        komut satırı üretim ve parametre taraması
tools/wb_bridge.py        MTAG Workbench köprüsü (describe / build / init)
tests/test_requirements.py, test_wb_bridge.py, test_wb_gui.py   isterler, köprü, Workbench kipi
tests/test_core.py        16 çekirdek testi (geçerli katı, hacim tutarlılığı, Pappus, STEP gidiş-dönüş …)
tests/test_drawing.py     teknik resim testleri (ISO tabloları, kesit yönü, tüm ön ayarlar ve kanat tipleri, dışa aktarım)
```

C++'a taşıma: `geometry.py` doğrudan OCCT sınıflarını kullanır (`BRepPrimAPI_MakeRevol`,
`BRepAlgoAPI_Fuse/Cut/Common`, `GeomAPI_Interpolate`, `GC_MakeArcOfEllipse`, `STEPCAFControl_Writer`);
aynı adlarla C++ OCCT'ye birebir aktarılabilir. `design.py` saf Python/numpy'dır.

## Sınırlamalar

- Hesaplar sıkıştırılamaz ön boyutlandırmadır (ΔP/P küçük); C_d kullanıcı girdisidir.
- Swirl sayıları geometrik/ideal; CFD veya PIV ile doğrulanmalıdır.
- Venturi dış yüzeyi silindiriktir (dudakta pah); flare koniktir. Köşe yuvarlatmaları kesitteki
  (eksenel simetrik) kenarlara uygulanır; kanat/kanal ve delik kenarları gibi 3B kenarlar keskindir.
- Yakıt nozulu basit silindirik uçtur; atomizör iç geometrisi modellenmez.
