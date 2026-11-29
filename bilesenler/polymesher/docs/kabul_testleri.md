# Kabul testleri (BL → TET → POLY) — BL_SARTNAME bölüm 9 ve 19

Bileşenler:
* geometri + cfg üretici: `tools/kabul_geometrileri.py` → `run/accept/*.step`, `*.cfg`, manifest
  `run/accept/kabul_listesi.json` (yama → CAD yüzeyi yüklemleri, analitik hacim, ideal profil, aralık bilgisi,
  birim eşleri);
* çalıştırıcı: `tools/kabul_testi.py` (backend'i çalıştırır, sonucu backend'in iddialarından bağımsız denetler);
* bağımsız mesh denetimleri: `tools/mesh_denetim.py`; BL ölçümü: `tools/bl_olcum.py`
  (tanımlar `docs/bl_olcum_yontemi.md`);
* günlük aşama işaretçileri ve BL kaydı şeması: `docs/bl_kayit_semasi.md`;
* eski / yeni / referans tablosu: `tools/karsilastirma_tablosu.py ETIKET=sonuc.json ... --referans`.

```
python3 tools/kabul_testi.py --backend ./polyMesher --hepsi --varyant first --checkmesh --json yeni.json --md yeni.md
python3 tools/kabul_testi.py --backend ./polyMesher run/accept/swirler_ref3_ar.cfg --checkmesh --json sw.json
python3 tools/karsilastirma_tablosu.py eski=eski.json yeni=yeni.json --referans
```
Çıkış kodu: 0 bütün zorunlu denetimler geçti; 1 en az bir zorunlu denetim kaldı; 2 hiçbir test çalışmadı.
İş dizini `run/accept/_sonuc/<cfg>/` (`kabul.cfg`, `backend.log`, `case/`), commit edilmez.

## 1. Geometri seti (mm; `scale 0.001`)

Her test için üç cfg: `<test>.cfg` mevcut sözdizimi; `<test>_first.cfg` + `layerMethod first`;
`<test>_ar.cfg` `layers n 3 growth 1.2 aspectRatio 5.294117647058823 patches …` + `layerMethod first`.
Eski backend `layerMethod` / `aspectRatio` anahtarlarını tanımaz ("unknown keyword"): `_first`/`_ar`
dosyaları ayrı tutuldu. Yüz kimlikleri STEP'in Gmsh/OCC ile yeniden içe aktarılmasıyla, her CAD yüzü
üzerinde 17 örnek noktanın yama yüklemine uzaklığından bulunur ve `polyMesher --list` alanlarıyla çapraz
denetlenir (`--list` yoksa atlanır).

| test | geometri | BL | amaç (bölüm) |
|---|---|---|---|
| kutu_tek_duvar | kutu 40×20×20 | alt duvar, firstHeight 0.2, N3 r1.2 (T=0.728) | düz plaka ideal profil (14) |
| kutu_tek_duvar_tr | aynı | smooth-transition 0.272 | transition modu ayrı kural (3) |
| kutu_tum_duvar | aynı | 4 yan duvar, firstHeight 0.2 | içbükey 90° kenarlar, köşe |
| kutu_bl_yok | aynı | kapalı | BL kapalı çekirdek (9) |
| kutu_tek_duvar_cm | kutu 4×2×2 (cm sayısı), scale 0.01 | firstHeight 0.02 | birim eşdeğerliği (19) |
| boru, boru_bl_yok | silindir r5 L40 | boru duvarı, firstHeight 0.1 | eğri yüzeyde yol / normal ayrımı (11.3, 14) |
| kutu_silindir, _bl_yok | ürünün `kutu_silindir.step` | bütün duvarlar, transition 0.272 | ürün örneği, giriş/çıkış ayrımı |
| aralik_1x / 2x / 4x | 16×8×g, g = 1/2/4 × T_istenen | alt+üst, firstHeight 0.2 | dar aralık: iki tarafın sığması, sıkıştırma/sonlandırma (11.5, 18, 19) |
| kama_aralik | yakınsayan aralık 4T → 0.5T | alt+üst | sürekli daralan aralık |
| l_kanal, _bl_yok | L kanal 30×10 + 10×30, h10 | bütün duvarlar | içbükey ve dışbükey dönüş kenarları |
| basamak | geriye bakan basamak | bütün duvarlar | keskin dışbükey kenar (270°) |
| ince_plaka | kanal + 0.4 mm plaka (h6) | kanal + plaka | bıçak ucu, karşıt normaller (0.4 < 2T) |
| keskin_kama | 10° kama | iki eğik duvar | çok dar açı, karşıt normal / ayrık fan (16, 19) |
| swirler_ref3 / _n4 | ürünün swirler'ı (`../geometry.step`) | N3 transition 0.272 / ürün varsayılanı N4 | referansla karşılaştırma (manifest dışı) |
| swirler_ref3_ar | aynı | N3 r1.2 aspectRatio A_1 | referans profili, yeni sözdizimi |

## 2. Denetimler ve toleranslar

Durum: GEÇTİ / KALDI / N-A / BİLGİ; "zorunlu değil" işaretli KALDI çıkış kodunu etkilemez.

| denetim | beklenen | tolerans | gerekçe |
|---|---|---|---|
| calistirma | rc 0, polyMesh yazılmış | — | başarısız aşamadan sonra sonuç tamamlanmış sayılmaz (9) |
| islem_sirasi | `[STAGE] BL end` < `[STAGE] TET begin`; BL kapalı: `BL skip`; `fail` yok | — | bölüm 1, 9. İşaretçi yoksa N-A ve eski numaralı başlıklardan gözlenen sıra yazılır |
| topoloji_validate_mesh | `validate_mesh(topology=True)` hatasız | 0 | kapalı kabuk, indis aralığı, patch kapsamı |
| yuz_yonu_tutarli | her hücrede (yüzler hücreden dışarı yönlendirilince) her kenar bir kez ileri bir kez geri | 0 | tutarlı yüz yönü (9) |
| yinelenen_sahipsiz | yinelenen yüz 0, sahipsiz hücre 0, owner≠neighbour | 0 | iç yüz iki hücre, dış yüz tek hücre (9) |
| hacim_pozitif | yelpaze üçgenlemeli hacim sonlu ve > 0 | 0 | (9) |
| hacim_toplam_sinir | ΣV_c = sınır yüzeyinin çevrelediği hacim | 1e-9 bağıl | topolojik özdeşlik; tutmuyorsa kabuk/yön hatası |
| hacim_cad | ΣV_c = analitik CAD hacmi × scale³ | düzlemsel 1e-6; eğri max(5e-3, (maxSize/R)²/6) | düğümler CAD'e izdüşürülür → düzlemsel yüzde kesin; eğri yüzde çokgen kiriş açığı ≈ θ²/6, θ = h/R |
| yama_etiketleri | cfg'deki her yama var, tipi doğru (inlet/outlet→patch), yüz > 0 | — | etiketler korunmalı (9) |
| yama_cad_yuzeyi | her yama yüzünün tüm düğümleri yamanın CAD yüzeylerinden birinde | 1e-6 × köşegen | duvar/giriş/çıkış karışmamalı (9) |
| bl[y]_N, _profil | istenen vs gerçekleşen N histogramı, d_i, oran, T (yol / normal / uç-uca), durma nedenleri | BİLGİ | bölüm 9 "ayrı raporlansın" |
| bl[y]_izdusum_pozitif | tanınan yüzlerde bütün t_i > 0 | 0 | referansta sağlanıyor; bölüm 14 ek denetimlerle birlikte |
| bl[y]_tanınan_oran | düz/eğri duvar: ilk N hücresi tanınan yüz oranı | ≥ 0.90 | köşe bantları dışında bütün düz duvar katmanlı olmalı |
| bl[y]_h1_ideal, _buyume_ideal, _T_ideal | firstHeight modunda düz/eğri duvar: d1 = h1, oran = r, T = h1(r^N−1)/(r−1) | d1, T: 5 % bağıl; oran: 0.03 mutlak | ideal profil (3, 11.1); medyanlar köşe sapmalarına dayanıklı |
| bl[y]_buyume | transition / aspectRatio: oran medyanları r | 0.03 mutlak | h1 yerel L_b'ye bağlı → yalnız büyüme denetlenir (h1, BL kaydındaki h_istenen ile) |
| aralik_sigma | maks BL üstü(A) + maks BL üstü(B) ≤ g ve iki tarafın ortak hücresi yok; kama: her x diliminde yerel aralık | ≤ 1 | iki tarafın birlikte sığması (19) |
| aralik_sikistirma | gerçekleşen N, T medyanı / T_istenen | BİLGİ | 1x'te daha az katman / ince BL beklenir, çökme değil |
| bl_cekirdek_ortusme | BL üst arayüzünün iki yanında (kapak merkezi ± 0.25 adım) ve katman içinde ≤ 3000 örnek nokta: genelleştirilmiş sarım sayısı ile her nokta tam 1 hücrede, kesirli/çift yok | 0 kötü nokta | toplam hacim yerel çakışmayı kanıtlamaz (9); çift sayılan hacim / boşluk / bükülme yerel olarak yakalanır |
| bl_kaydi_sutun_karsilastirmasi | `[BLRECORD]` kaydı okunur, sütunlar eşlenir | — | başlangıç/son kalınlık-yön (14, 19); kayıt yoksa N-A |
| tet_kalite_raporu / poly_kalite_raporu | günlükte `[TETQ]` / `[POLYQ]` | zorunlu değil | tet ve poly kalite ayrı (4, 9) |
| orthogonal_quality | `pmgui.quality` Fluent OQ: < 0.1 hücre 0 | zorunlu değil | referans: min 0.2011593, 0 hücre |
| checkMesh | seçeneksiz `Mesh OK.` | — | OpenFOAM v1912 |
| checkMesh_allGeometry | `-allGeometry -allTopology` özeti | BİLGİ | concave cells vb. bilgi amaçlı |
| tekrarlanabilirlik_kaydi | `[RECORD]` veya `case/polyMesher_kayit.json`; anahtarlar girdi, cfg, birim, ayarlar, yontemler, asamalar, sonuc | — | bölüm 9 |
| birim_esdegerligi | `_cm` testi ile eşi: hücre sayısı, hacim (m³), d1 ve T (mm) | hücre 2 %, hacim 1e-6, BL 2 % | bölüm 19 (uzunluk birimi değişince eşdeğer sonuç) |

## 3. Mevcut backend ile temel çizgi (`polyMesher_ref`, mevcut sözdizimi)

`tools/kabul_testi.py --backend polyMesher_ref --hepsi --checkmesh`: 18 test, 411 denetim; 252 GEÇTİ,
**18 zorunlu KALDI (hepsi `tekrarlanabilirlik_kaydi`: kayıt yok)**, 3 zorunlu olmayan KALDI (OQ < 0.1:
aralik_1x 1 hücre min 0.062, aralik_2x 1 hücre min 0.079, keskin_kama 160 hücre min 0.024), 50 N-A
(işlem sırası işaretçisi yok — eski başlıklara göre BL [6] tet [4]'ten SONRA; BL kaydı yok; [POLYQ] yok),
88 BİLGİ. checkMesh seçeneksiz 18/18 `Mesh OK.`; sarım sayısı çakışma denetimi BL açık 14/14 testte temiz; birim
eşdeğerliği GEÇTİ (hücre 3012/2988, d1 ve T aynı). `_first` / `_ar` cfg'leri eski backend'de
`unknown keyword 'layerMethod'` ile reddedilir (beklenen). Swirler (`swirler_ref3`, `swirler_n4`):
zorunlu KALDI = kayıt yok + `bl[swirler_wall]_izdusum_pozitif` (65 / 62 hareket ≤ 0). Ayrıntılı tablo:
`docs/bl_olcum_yontemi.md` §3.

Gözlem (eski backend, dar aralık): `layerGapFactor 0.3` nedeniyle 1x ve 2x aralıkta 3 katman korunup
kalınlık ölçeklenir (T 0.218 / 0.437 mm, istenen 0.728); 4x'te tam profil. Sonlandırma (N azaltma) yok.

## 4. Yeni backend'den beklenenler (agentB1)

* `[STAGE]` satırları (`docs/bl_kayit_semasi.md` §2) — yoksa işlem sırası N-A kalır, GEÇTİ olamaz.
* `case/polyMesher_kayit.json` (veya `[RECORD] <yol>`) ve `case/bl_kayit.json` (veya `[BLRECORD] <yol>`).
* `layerMethod first` ve `aspectRatio` anahtarları.

## 5. Sınırlamalar

* Çakışma denetimi örneklemedir (≤ 3000 nokta, BL üst arayüzü çevresi); bütün hacmi taramaz. Arayüz çokgen
  uyumu (iki tarafta aynı yüz geometrisi) BL kaydı olmadan doğrudan denetlenemez; conforming polyMesh'te
  yön tutarlılığı + kapalılık + pozitif hacim + örnekleme ile dolaylı denetlenir.
* Manifest dışı cfg'lerde (swirler) yama-CAD yüklemi ve analitik hacim yok; CAD hacmi günlükteki
  `CAD volume` satırından alınır (tolerans 5e-3).
* Tanınan oran / ideal profil eşikleri (0.90, %5, 0.03) mühendislik tercihidir (sahibin kabul listesinde
  sayı yok); gerekçeleri yukarıda. Resim üretilmedi.
