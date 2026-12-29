# YAN-AI araç kataloğu

Bu dosya `olustur.py` ile koddan üretilir; elle düzenlemeyin. Her araç bir Python fonksiyonudur ve `mcp_sunucu.py` üzerinden opencode'a sunulur. Model sayıyı kendisi üretmez, bu fonksiyonları çağırır.

Kaynak sütunu fonksiyonun tanımlandığı dosya ve satırdır (`llm/` klasöründe). Bir aracın nasıl hesap yaptığını görmek için oraya bakın.

## Sunucu `yanma-hesap` (araclar.py), 15 araç

Kullanan ajanlar: hesap, tasarim. opencode'daki adlar `yanma-hesap_<araç>` biçimindedir.

### `aerojet_ister_analiz`

Mevcut AeroJET-CC-R02 geometrisini (değiştirilmiş) isterlere göre 1D değerlendirir: ΔP_L/P3, φ_pz, PF, metal sıcaklığı, başarısız kontroller. degisiklikler ör. {"m_air_kg_s": 0.45, "T4_K": 1100}; izinli: m_air_kg_s, P3_Pa, T3_K, T4_K, dP_liner_over_P3_target, dP34_over_P3.

Kaynak: `araclar.py:160`

| Parametre | Tür | Zorunlu | Açıklama |
|---|---|---|---|
| `degisiklikler` | object | hayır |  |

### `aerojet_revizyon`

Yeni isterlere göre delik çaplarını ayarlayıp yeni AeroJET revizyonu (.mitcad) yazar ve yeniden değerlendirir. Kasa, liner ve swirler değişmez. revizyon ör. 'R04'; var olan dosyanın üzerine yazmaz.

Kaynak: `araclar.py:169`

| Parametre | Tür | Zorunlu | Açıklama |
|---|---|---|---|
| `degisiklikler` | object | evet |  |
| `revizyon` | string | evet |  |

### `delik_siralari`

Modeldeki delik sıraları: x, θ (ilk deliğin motor ekseni etrafındaki açısı), çap, adet, adım.

Kaynak: `araclar.py:184`

| Parametre | Tür | Zorunlu | Açıklama |
|---|---|---|---|
| `model` | string | hayır | ör. 'R02' ya da .mitcad yolu |

### `delik_kaydir`

Liner delik sıralarını eksenel (x) ve/veya çevresel (θ) yönde kaydırıp yeni revizyon .mitcad yazar; çakışma ve cidar denetimi yapar, 1D analizle değerlendirir. hareketler ör. {"OL3": {"dx": 2, "dtheta_adim": 0.5}}; anahtarlar: x, dx (mm), theta, dtheta (derece), dtheta_adim (adım katı; 0.5 = delikler eskilerin arasına). Öğrenci onayından sonra çağır; var olan dosyanın üzerine yazmaz.

Kaynak: `araclar.py:196`

| Parametre | Tür | Zorunlu | Açıklama |
|---|---|---|---|
| `hareketler` | object | evet |  |
| `revizyon` | string | evet |  |
| `model` | string | hayır |  |

### `stokiyometrik_far`

CH_y yakıtın stokiyometrik yakıt/hava kütle oranı.

Kaynak: `araclar.py:36`

| Parametre | Tür | Zorunlu | Açıklama |
|---|---|---|---|
| `hc_orani` | number | hayır | H/C mol oranı (Jet-A 1.92) |

### `alev_sicakligi`

Jet-A için yakıt/hava oranı ve giriş sıcaklığından adyabatik ürün sıcaklığı (K). P3_Pa verilirse ayrışmalı denge sıcaklığı da döner.

Kaynak: `araclar.py:40`

| Parametre | Tür | Zorunlu | Açıklama |
|---|---|---|---|
| `FAR` | number | evet | yakıt/hava kütle oranı |
| `T3_K` | number | evet | hava giriş sıcaklığı, K |
| `verim` | number | hayır | yanma verimi (0-1), varsayılan 1 |
| `P3_Pa` | number | hayır | basınç, Pa (isteğe bağlı) |

### `far_hesapla`

Jet-A için istenen çıkış sıcaklığını (T4) veren toplam yakıt/hava oranı.

Kaynak: `araclar.py:49`

| Parametre | Tür | Zorunlu | Açıklama |
|---|---|---|---|
| `T4_K` | number | evet | çıkış sıcaklığı, K |
| `T3_K` | number | evet | giriş sıcaklığı, K |
| `verim` | number | hayır | yanma verimi, varsayılan 1 |

### `referans_alani`

Aerodinamik referans alanı: dP34/P3 = (R/2)(m sqrt(T3)/(A P3))^2 PLF.

Kaynak: `araclar.py:55`

| Parametre | Tür | Zorunlu | Açıklama |
|---|---|---|---|
| `m_hava_kg_s` | number | evet | hava debisi |
| `T3_K` | number | evet | K |
| `P3_Pa` | number | evet | Pa |
| `dP34_P3` | number | evet | toplam basınç kaybı oranı |
| `PLF` | number | evet | basınç kaybı faktörü |

### `theta_parametresi`

Lefebvre theta yükleme parametresi (SI birimler).

Kaynak: `araclar.py:60`

| Parametre | Tür | Zorunlu | Açıklama |
|---|---|---|---|
| `P3_Pa` | number | evet | Pa |
| `A_ref_m2` | number | evet | m2 |
| `D_ref_m` | number | evet | referans (kasa) halka yüksekliği, m — çap değil |
| `T3_K` | number | evet | K |
| `m_hava_kg_s` | number | evet | kg/s |
| `phi_pz` | number | evet | birincil bölge eşdeğerlik oranı (b korelasyonu 0.6-1.4 aralığında geçerli) |

### `hava_dagilimi`

Jet-A için bölgesel hava dağılımı (toplam hava kesirleri).

Kaynak: `araclar.py:66`

| Parametre | Tür | Zorunlu | Açıklama |
|---|---|---|---|
| `FAR` | number | evet | toplam yakıt/hava oranı |
| `phi_birincil` | number | evet | birincil bölge phi |
| `phi_ikincil` | number | evet | ikincil bölge sonu kümülatif phi |
| `f_sogutma` | number | evet | soğutma hava kesri |
| `kubbe_orani` | number | hayır | birincil havanın kubbe/swirler payı, varsayılan 0.5 |

### `swirler_boyutu`

Eksenel kanatlı swirler: etkin alan, dış/göbek çapı ve swirl sayısı.

Kaynak: `araclar.py:76`

| Parametre | Tür | Zorunlu | Açıklama |
|---|---|---|---|
| `m_swirler_kg_s` | number | evet | swirler başına debi |
| `P3_Pa` | number | evet | Pa |
| `T3_K` | number | evet | K |
| `dP_Pa` | number | evet | swirler basınç düşümü, Pa |
| `kanat_acisi_deg` | number | hayır | derece, varsayılan 45 |
| `gobek_orani` | number | hayır | göbek/dış çap oranı, varsayılan 0.5 |

### `delik_cd`

Liner deliği boşaltma katsayısı (Kaddah): K = 1 + dP_L/q_anulus, alfa = m_delik/m_anulus.

Kaynak: `araclar.py:85`

| Parametre | Tür | Zorunlu | Açıklama |
|---|---|---|---|
| `dPL_bolu_q_anulus` | number | evet | liner basınç düşümü / anülüs dinamik basıncı |
| `alfa` | number | evet | delik debisi / anülüs debisi |
| `dalmis` | boolean | hayır | dalmış (plunged) delik |

### `burkulma_basinci`

Dış basınç altında silindirik liner kritik burkulma basıncı (Windenburg-Trilling).

Kaynak: `araclar.py:96`

| Parametre | Tür | Zorunlu | Açıklama |
|---|---|---|---|
| `E_Pa` | number | evet | elastisite modülü |
| `nu` | number | evet | Poisson oranı |
| `t_m` | number | evet | cidar kalınlığı |
| `D_m` | number | evet | çap |
| `L_m` | number | evet | destekler arası boy |

### `pattern_factor`

Çıkış sıcaklık dağılımı faktörü PF = 1 - exp(-1/(A (L/D) (dP_L/q_ref))).

Kaynak: `araclar.py:101`

| Parametre | Tür | Zorunlu | Açıklama |
|---|---|---|---|
| `L_bolu_D` | number | evet | liner boy/yükseklik |
| `dPL_bolu_qref` | number | evet | liner basınç düşümü / referans dinamik basınç |
| `A` | number | hayır | korelasyon sabiti; varsayılan 0.07 (doğrulanmalı: Lefebvre annular için 0.05 verir) |

### `yanma_odasi_tasarla`

Annular yanma odasının uçtan uca 1D aero-termal + mekanik ön tasarımı (örnek turbofan zarfı, tasarım noktası değiştirilerek).

Kaynak: `araclar.py:106`

| Parametre | Tür | Zorunlu | Açıklama |
|---|---|---|---|
| `m_hava_kg_s` | number | evet | kg/s |
| `P3_Pa` | number | evet | Pa |
| `T3_K` | number | evet | K |
| `T4_K` | number | evet | K |
| `dP34_P3` | number | hayır | varsayılan 0.055 |
| `liner_malzemesi` | string | hayır | Haynes230, HastelloyX, ... (varsayılan Haynes230) |
| `sogutma` | string (effusion, film, none) | hayır | soğutma türü |

## Sunucu `yanma-cfd` (aerojet_araclar.py), 15 araç

Kullanan ajanlar: cfd, rca. opencode'daki adlar `yanma-cfd_<araç>` biçimindedir.

### `kayitlar`

Ölçülmüş ve ölçülmemiş CFD kayıtlarını listeler.

Kaynak: `aerojet_araclar.py:60`

Parametre almaz.

### `ozet`

Bir CFD kaydının ölçülmüş sayıları (h01 debi, h02 basınç kaybı, h03 swirl, h04 kubbe yapışması, h05 geri akış, h06 alev tutunma, h07 karışım, h08 sprey, h09 çıkış OTDF/RTDF/T4/verim, h10 jet nüfuzu, h11 simetri, h12 süreler, h13 ağ/yakınsama, h14 hava kaynağı, h15 duvar gazı, h16 yakıt dengesi, h17 liner sıcaklığı).

Kaynak: `aerojet_araclar.py:73`

| Parametre | Tür | Zorunlu | Açıklama |
|---|---|---|---|
| `kayit` | string | evet | ör. 'Tur 11 it1657' |
| `hesap` | string | hayır | isteğe bağlı tek grup, ör. 'h09' |

### `tani_ozeti`

Kök neden analizi için kaydın kısa özeti: her hesaptan anahtar büyüklükler, delik sıraları (pay, Cd, nüfuz/kanal), liner en yüksek sıcaklıkları.

Kaynak: `aerojet_araclar.py:102`

| Parametre | Tür | Zorunlu | Açıklama |
|---|---|---|---|
| `kayit` | string | evet |  |

### `karsilastir`

İki kaydı karşılaştırır; en çok değişen büyüklükler (B - A).

Kaynak: `aerojet_araclar.py:128`

| Parametre | Tür | Zorunlu | Açıklama |
|---|---|---|---|
| `kayit_a` | string | evet |  |
| `kayit_b` | string | evet |  |

### `liner`

Liner metal sıcaklığı: kubbe/dış/iç en yüksek ve ortalama, en sıcak nokta yeri, >1200 K alan, duyarlılık ve resim yolları.

Kaynak: `aerojet_araclar.py:147`

| Parametre | Tür | Zorunlu | Açıklama |
|---|---|---|---|
| `kayit` | string | evet |  |

### `gorseller`

Kayda ait resimlerin yolları (öğrenciye gösterilir).

Kaynak: `aerojet_araclar.py:163`

| Parametre | Tür | Zorunlu | Açıklama |
|---|---|---|---|
| `kayit` | string | evet |  |

### `kurallar`

Zorunlu tasarım kuralları ve çalışma hedefleri.

Kaynak: `aerojet_araclar.py:170`

Parametre almaz.

### `olc`

CFD kaydında h01-h17 hesaplarını çalıştırır (uzun sürer).

Kaynak: `aerojet_araclar.py:182`

| Parametre | Tür | Zorunlu | Açıklama |
|---|---|---|---|
| `kayit` | string | evet |  |
| `hesap` | string | hayır | ör. 'h09,h17'; boşsa hepsi |

### `ciz`

CFD sonucunun resmini üretir: kesit (hız/sıcaklık/φ), liner (metal sıcaklığı kesit/eğri/harita), liner_3b, tbc (kaplamalı-kaplamasız), liner_fark (kayit2 ile üst üste). Resim yollarını öğrenciye ver; yorumu dönen 'sayilar' ile yap.

Kaynak: `aerojet_araclar.py:230`

| Parametre | Tür | Zorunlu | Açıklama |
|---|---|---|---|
| `kayit` | string | evet |  |
| `tur_resmi` | string (kesit, liner, liner_3b, tbc, liner_fark) | hayır |  |
| `kayit2` | string | hayır |  |

### `cad_kesit`

Turun z=0 CAD kesit resmini STEP'ten çizer (onceki verilirse üst üste); sac kopukluğu, kanat-cidar teması gibi geometri hatalarını göstermek için.

Kaynak: `aerojet_araclar.py:252`

| Parametre | Tür | Zorunlu | Açıklama |
|---|---|---|---|
| `tur` | string | evet | ör. '18' |
| `onceki` | string | hayır |  |

### `cfd_kesitler`

Herhangi bir CFD vakasından (geometri değişse de) kesit resimleri ve sayıları: çıkıştan girişe n eksenel kesit, iki periyodik yüzey ve farkları (periyodiklik denetimi), periyodik yüzeyler arası meridyen kesitleri, çıkış T4/OTDF. Ölçülmemiş yeni vakalar için vaka='MCFD-23' ya da klasör yolu.

Kaynak: `aerojet_araclar.py:287`

| Parametre | Tür | Zorunlu | Açıklama |
|---|---|---|---|
| `kayit` | string | hayır |  |
| `vaka` | string | hayır | ör. 'MCFD-23' ya da case yolu |
| `alanlar` | string | hayır | virgülle: T, Ux, Umag, p, Zmean, ...; varsayılan 'T,Ux,Zmean' |
| `n` | integer | hayır | eksenel kesit sayısı (8) |
| `aci` | integer | hayır | meridyen kesit sayısı (3) |

### `sicak_paket`

OTDF azaltma için kök neden: çıkıştaki sıcak gaz paketini flame tube içinde geriye izler; karışım eksikliği, seyreltme jeti nüfuzu, jetler arası boşluk, duvar boyunca sıcak gaz, geç yanma, paketi ıskalayan hava dilimleri. Geometri değişse de çalışır; yeni vaka için vaka='MCFD-23'.

Kaynak: `aerojet_araclar.py:308`

| Parametre | Tür | Zorunlu | Açıklama |
|---|---|---|---|
| `kayit` | string | hayır |  |
| `vaka` | string | hayır |  |

### `hava_dagilimi`

Geometriden bağımsız hava dağılımı: swirler/delik sırası/soğutma debileri ve payları, her sıranın birincil bölgeye (PZ) geri dönen payı, PZ ve diğer bölgelerdeki gazın kaynak yüzdeleri ve φ, swirl sayısı. Hedef verilirse (hedef_pz_hava %, hedef_swirl) ilk tasarım düzeltmesini hesaplar.

Kaynak: `aerojet_araclar.py:336`

| Parametre | Tür | Zorunlu | Açıklama |
|---|---|---|---|
| `kayit` | string | hayır |  |
| `vaka` | string | hayır |  |
| `hedef_pz_hava` | number | hayır |  |
| `hedef_swirl` | number | hayır |  |
| `pz_son` | number | hayır | PZ sonu x [mm]; boşsa ilk sıra |

### `kural_denetle`

Zorunlu kuralları turun STEP dosyasından ölçer.

Kaynak: `aerojet_araclar.py:376`

| Parametre | Tür | Zorunlu | Açıklama |
|---|---|---|---|
| `tur_no` | string | evet | ör. '13' |

### `yapisal`

Liner yapısal analizi (CalculiX), çok uzun sürer.

Kaynak: `aerojet_araclar.py:381`

| Parametre | Tür | Zorunlu | Açıklama |
|---|---|---|---|
| `kayit` | string | evet |  |
| `step_yolu` | string | evet |  |
| `ad` | string | evet |  |

## Sunucu `yanma-atolye` (atolye_araclar.py), 25 araç

Kullanan ajanlar: atolye. opencode'daki adlar `yanma-atolye_<araç>` biçimindedir.

### `tur_durum`

Turların aşaması (CAD/kural/ağ/koşu/ölçüm), koşan iş ve boş disk. Yalnız okur.

Kaynak: `atolye_araclar.py:56`

| Parametre | Tür | Zorunlu | Açıklama |
|---|---|---|---|
| `tur` | string | hayır | tur numarası, ör. 18 |

### `tur_bekle`

Koşuda istenen iterasyonun kaydı yazılana kadar bekler (0 yazıldı, 3 koşu durdu, 4 süre doldu).

Kaynak: `atolye_araclar.py:60`

| Parametre | Tür | Zorunlu | Açıklama |
|---|---|---|---|
| `tur` | string | evet | tur numarası, ör. 18 |
| `iterasyon` | integer | evet |  |
| `dakika` | integer | hayır |  |

### `tur_kayit`

Ölçülecek kaydı turlar.json'a ekler; sonra olc ile ölç.

Kaynak: `atolye_araclar.py:65`

| Parametre | Tür | Zorunlu | Açıklama |
|---|---|---|---|
| `tur` | string | evet | tur numarası, ör. 18 |
| `iterasyon` | integer | hayır |  |

### `mitcad_belgeler`

MitCad'de açık belgeler ve izinli klasörler.

Kaynak: `atolye_araclar.py:78`

Parametre almaz.

### `mitcad_ac`

MitCad'de .mitcad modelini açar.

Kaynak: `atolye_araclar.py:82`

| Parametre | Tür | Zorunlu | Açıklama |
|---|---|---|---|
| `yol` | string | evet |  |

### `mitcad_parametreler`

Açık modelin yayınlanmış parametreleri (OL/IL delik çapları, SW_* swirler ölçüleri) ve değerleri.

Kaynak: `atolye_araclar.py:86`

Parametre almaz.

### `mitcad_parametre_ayarla`

Açık modelde parametreleri değiştirir, ör. {"OL4_d": "7.0 mm", "SW_Vane_angle": "40 deg"}. Bir turda en çok 3 ölçü. Yazan işlem: öğrenci onayından sonra çağır.

Kaynak: `atolye_araclar.py:90`

| Parametre | Tür | Zorunlu | Açıklama |
|---|---|---|---|
| `degisiklikler` | object | evet |  |

### `mitcad_kaydet`

Modeli yeni adla kaydeder (turN/turN.mitcad); önceki turun dosyasının üzerine yazma. Yazan işlem: öğrenci onayından sonra çağır.

Kaynak: `atolye_araclar.py:95`

| Parametre | Tür | Zorunlu | Açıklama |
|---|---|---|---|
| `yol` | string | evet |  |

### `mitcad_step_yaz`

Akış gövdesini STEP olarak yazar (turN/cc.step). Yazan işlem: öğrenci onayından sonra çağır.

Kaynak: `atolye_araclar.py:99`

| Parametre | Tür | Zorunlu | Açıklama |
|---|---|---|---|
| `yol` | string | evet |  |

### `ag_hazirla`

Ağ klasörünü önceki turun ayarlarıyla hazırlar (geometri, yüz numaraları, birincil jet inceltme gövdeleri). 'UYARI' çıkarsa sürdürme.

Kaynak: `atolye_araclar.py:69`

| Parametre | Tür | Zorunlu | Açıklama |
|---|---|---|---|
| `tur` | string | evet | tur numarası, ör. 18 |
| `onceki` | string | evet | tur numarası, ör. 18 |

### `ag_dogrula`

polyMesher mesh.cfg dosyasını doğrular.

Kaynak: `atolye_araclar.py:104`

| Parametre | Tür | Zorunlu | Açıklama |
|---|---|---|---|
| `cfg` | string | evet |  |

### `ag_baslat`

polyMesher ağ işini başlatır, job_id döner. Uzun sürer. Yazan işlem: öğrenci onayından sonra çağır.

Kaynak: `atolye_araclar.py:108`

| Parametre | Tür | Zorunlu | Açıklama |
|---|---|---|---|
| `cfg` | string | evet |  |

### `ag_bekle`

Ağ işini en çok 10 dk bekler; finished false ise yeniden çağır.

Kaynak: `atolye_araclar.py:112`

| Parametre | Tür | Zorunlu | Açıklama |
|---|---|---|---|
| `job_id` | string | evet |  |

### `ag_sonucu`

Ağ sonucu: karar, hücre sayısı, non-ortho, skewness, sınır tabakası.

Kaynak: `atolye_araclar.py:116`

| Parametre | Tür | Zorunlu | Açıklama |
|---|---|---|---|
| `job_id` | string | evet |  |

### `ag_gunlugu`

Ağ işinin günlüğü; filtre 'errors' ya da 'stages'.

Kaynak: `atolye_araclar.py:133`

| Parametre | Tür | Zorunlu | Açıklama |
|---|---|---|---|
| `job_id` | string | evet |  |
| `filtre` | string | hayır |  |

### `kural_denetle`

Zorunlu CAD kurallarını turun STEP dosyasından ölçer (kubbe 1.0 mm, birincil uzaklık oranı ≥ 0.5, köşe ≤ 45°, göbek 4.6 mm). 0 dönmezse ağa geçme.

Kaynak: `atolye_araclar.py:174`

| Parametre | Tür | Zorunlu | Açıklama |
|---|---|---|---|
| `tur` | string | evet | tur numarası, ör. 18 |

### `olc`

Kaydı h01-h17 hesaplarıyla ölçer (önce tur_kayit). Sonra tani_ozeti/ozet ile incelenir.

Kaynak: `atolye_araclar.py:179`

| Parametre | Tür | Zorunlu | Açıklama |
|---|---|---|---|
| `kayit` | string | evet | ör. 'Tur 18 it500' |

### `proje_ozeti`

MiHAD Workbench proje şeması: son sistemler, hücre durumları.

Kaynak: `atolye_araclar.py:138`

Parametre almaz.

### `sistem_ekle`

Şemaya sistem ekler: 'external_data' (ağ) ya da 'mihad_corrected' (çözücü; aktar_from = ağ hücresi). Başlık 'Tur N' ile başlamalı. Yazan işlem: öğrenci onayından sonra çağır.

Kaynak: `atolye_araclar.py:148`

| Parametre | Tür | Zorunlu | Açıklama |
|---|---|---|---|
| `sablon` | string | evet |  |
| `baslik` | string | evet |  |
| `aktar_from` | string | hayır |  |

### `hucre_ayarla`

Hücre ayarlarını yazar, ör. çözüm hücresine {"run_mode": "parallel", "nprocs": 6, "init_source": "none", "iterations": 3000}. Yazan işlem: öğrenci onayından sonra çağır.

Kaynak: `atolye_araclar.py:155`

| Parametre | Tür | Zorunlu | Açıklama |
|---|---|---|---|
| `hucre` | string | evet |  |
| `ayarlar` | object | evet |  |

### `proje_kaydet`

MiHAD projesini kaydeder. Yazan işlem: öğrenci onayından sonra çağır.

Kaynak: `atolye_araclar.py:159`

Parametre almaz.

### `vaka`

Çözücü vakası betiği: 'hazirla' (önceki turun ayarları + FGM tablosu; onceki gerekli), 'kontrol' (0 dönmeli), 'bounded' (it. 500'den önce).

Kaynak: `atolye_araclar.py:73`

| Parametre | Tür | Zorunlu | Açıklama |
|---|---|---|---|
| `islem` | string | evet |  |
| `tur` | string | evet | tur numarası, ör. 18 |
| `onceki` | string | hayır | tur numarası, ör. 18 |

### `guncelle`

Bir hücreyi günceller (ağ, kurulum ya da çözüm; çözüm = koşuyu başlatır), update_id döner. Yazan işlem: öğrenci onayından sonra çağır.

Kaynak: `atolye_araclar.py:163`

| Parametre | Tür | Zorunlu | Açıklama |
|---|---|---|---|
| `hucre` | string | evet |  |

### `guncelleme_durumu`

Güncellemeyi 40 s bekler; finished true olana dek yinele.

Kaynak: `atolye_araclar.py:167`

| Parametre | Tür | Zorunlu | Açıklama |
|---|---|---|---|
| `update_id` | string | evet |  |

### `guncelleme_durdur`

Koşuyu nazikçe durdurur (yazar ve durur). Yalnız öğrenci isterse.

Kaynak: `atolye_araclar.py:184`

| Parametre | Tür | Zorunlu | Açıklama |
|---|---|---|---|
| `update_id` | string | evet |  |
