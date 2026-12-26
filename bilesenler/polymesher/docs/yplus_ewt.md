# İlk hücre yüksekliği ve y+ (enhanced wall treatment)

Kaynak: `pmgui/yplus.py` (hesap, yalnız numpy), `pmgui/yplus_widgets.py` (pencere), MCP aracı `check_yplus`.
Ağ üretimi değişmez: hesap `layers ... firstHeight` değerini verir, `layerConstant` onu bütün duvarda tutar
(`bl_sabit_h1_n.md`).

## Kullanım

- **Arayüz:** Sınır tabakası paneli, "y+ hesabı ve denetimi…". İlk sayfa hız, boy ve gazdan `h1` ile katman sayısını
  hesaplar; ikinci sayfa bir OpenFOAM vakasını denetler. İki sayfa da sonucu katman ayarlarına yazabilir.
- **Komut satırı** (`bilesenler/polymesher` içinden):
  - `python -m pmgui.yplus oner --hiz 60 --boy 0.02 --sicaklik 470 --basinc 370000`
  - `python -m pmgui.yplus denetle <vaka> [--zaman T] [--yplus 1] [--nu NU] [--json]`
- **MCP:** `check_yplus(speed_m_s=…, length_m=…, …)` ya da `check_yplus(case_path=…)`.

## Tanımlar

- y+ duvar hücresinin **merkezine** aittir ve merkez `h1 / 2`'dedir: `y+ = u_tau (h1/2) / nu`, `h1 = 2 y+ nu / u_tau`.
- Duvar yasası çözücününkidir (`fgmEnhancedWallTreatment/ewtLaws.H`, Kader harmanı, kappa 0,41, E 9,8).
- Tahmin: kanalda Petukhov sürtünme katsayısı (Re < 2300: 64/Re), plakada Schlichting yerel `c_f` (Re < 5e5: Blasius);
  hava için ideal gaz ve Sutherland. Pürüzsüz duvar ve gelişmiş akış varsayar; jet çarpması ve swirler gibi yerlerde
  gerçek `u_tau` daha büyük olabilir. Tahminle başlayın, çözümle düzeltin.
- Katman sayısı: yığın `Re_y = y sqrt(k) / nu = 200`'e (iki katmanlı modelin sınırı) ulaşsın; log bölgesinde
  `k+ = 1/sqrt(C_mu)` ile bu y+ ≈ 110 eder. En az 10.

## Denetimin yaptığı

Her duvar yamasında alan ağırlıklı olarak: gerçek `h1` (hücre merkezinin yüze uzaklığının iki katı) ve sabitliği; çözüm
varsa çözücünün `yPlus` alanı; `Re_y < 200` içindeki hücre sayısı (duvardan dışarı yürünerek, `nu` duvar değeriyle);
hedef y+ için sonraki ağın `h1`'i (`u_tau / nu = y+ / y`; yama alanının %99'u hedefin altında kalır, tek `h1` için en
sıkı yama belirler). En yeni sonuç yalnız `processor*` klasörlerindeyse onlar okunur. Vakaya bir şey yazılmaz.

| durum | ölçüt | anlamı |
|---|---|---|
| çözümlü | y+ %95 ≤ 1 | duvar tabakası doğrudan çözülür |
| kabul edilebilir | y+ %95 ≤ 5 | ilk hücre viskoz alt tabakada |
| ara bölge | arada | EWT harman formülüne dayanır; duvar gerilmesi ve ısı akısı en az burada güvenilir |
| duvar fonksiyonu | alanın yarıdan çoğu y+ > 30 | EWT log yasası gibi davranır |

Kaynak: Fluent kuramı iki katmanlı modelin sınırını `Re_y* = 200`, çözümlü ağın ilk düğümünü y+ ≈ 1 verir
(ansyshelp "Wall Treatment for ε-based Models"). "y+ ≤ 5" viskoz alt tabakanın sınırıdır; "en az 10 hücre" yaygın
EWT ağ önerisidir, bu işte bir belgeden yeniden doğrulanmadı.

## Ölçüm: Aerojet Tur 13 (it. 4000, fgmEWTRealizableKEpsilon, h1 0,1 mm, 3 katman, 870 444 hücre)

| duvar | h1 medyan | y+ medyan | y+ %95 | `Re_y < 200` hücre (medyan) |
|---|---|---|---|---|
| wall_jets | 87 µm | 16 | 31 | 2 |
| wall_swirler_body | 100 µm | 16 | 34 | 2 |
| wall_swirler_blade | 100 µm | 21 | 28 | 2 |
| walls | 100 µm | 8,7 | 27 | 3 |

İlk hücre ara bölgede. y+ ≤ 1 için `h1` ≈ 2 µm, y+ ≤ 5 için ≈ 10 µm. Okumanın denetimi: `yPlus` ve `U`'dan geri
hesaplanan `nu`, havanın aynı sıcaklık ve basınçtaki değerinin medyanda 0,96-0,98 katı.

Aynı geometri ve boyutlarla (`mesher mimesh`) `h1` 10 µm, 8 katman:
`layers n 8 growth 1.3 firstHeight 0.01`, `layerConstant on lastRatio 0.272 maxGrowth 1.3`, `layerDetGuard off`,
`checkMeshLimits off`:

| | `sharpEdges drop` (varsayılan) | `sharpEdges keep` |
|---|---|---|
| hücre | 1 472 049 | 1 480 680 |
| 8 katmanın tamamı | yamaya göre yüzde 92-100 | hepsi (89 204) |
| `h1` medyan (%1-%99) | 9,99 µm (7,35-10) | 9,99 µm (7,38-10) |
| en büyük diklik dışılığı | 81,7° (16 yüz > 70°) | 69,99° (70° üstü yok) |
| sınır dışı / geçersiz hücre | 30 / 0 | 0 / 0 |

İki ağ da geçerlidir; ikisi de henüz çözücüde koşmadı, yani yeni y+ ölçülmedi. `wall_jets`'te `h1` medyanı 8,6 µm.
`keep` her geometride bu kadar iyi sonuç vermez: `keskin_kama` örneğinde ağ geçerli ama bazı hücreler kalite sınırının
dışında kaldı ve süre 0,4 s'den 266 s'ye çıktı.

`layerDetGuard` açık ve `lastRatio 0.4` ile (büyüme 1,75'e çıkar) aynı geometride MiMesh çekirdek sınırını kuramadı.
