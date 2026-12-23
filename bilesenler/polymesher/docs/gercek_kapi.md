# Gerçek geometri kabul kapısı (`tests/gercek_kapi.py`)

`tests/mimesh_kapi.sh` 14 küçük vakada yalnız "geçerli ağ çıktı mı, onarım öncesi sınır altı hücre Gmsh'tekinden fazla mı"
diye bakar; 2026-12-22'de ölçülen gerçek kusurların hiçbirini yakalamaz (bütün kapak tohumlarının geri alınması ve
çekirdeğin iki kez örülmesi, katmanlı gerçek geometride kötü tetler, dakikalar süren AUTOREPAIR, hücre başına tepe bellek).
Bu kapı her koşunun logundan bir **ölçüt kaydı** çıkarır ve `tests/gercek_kapi.json` içindeki sınırlarla karşılaştırır.

## Çalıştırma

```bash
# polymesher kökünden; PM_PERF_VERI = temel.cfg + temel.step (Aerojet) bulunan dizin
PM_PERF_VERI=/veri tests/gercek_kapi.py --ikili ./polyMesher_occt                    # hızlı kademe
tests/gercek_kapi.py --ikili ./polyMesher_occt --kademe hizli,orta --json sonuc.json --log-dizin loglar
tests/gercek_kapi.py --ikili yeni --taban sonuc.json                                 # taban kaydına göre de denetle
tests/gercek_kapi.py --ikili ./polyMesher_occt --vaka kutu_80k --mesher mimesh       # tek vaka
tests/gercek_kapi.py --log pm.log                                                    # bir logun ölçüt kaydı (JSON)
python -m pytest -q tests/test_gercek_kapi.py                                        # ayrıştırıcı + sınır mantığı
```

Çıkış kodu: 0 = yeşil, 1 = ihlal ya da habersiz düzelen bilinen açık, 2 = kullanım hatası. Her koşu ayrı geçici dizinde,
`PM_MEM=1` ve vakanın iş parçacığı sayısıyla (varsayılan 4) yapılır; geometri dosyası kopyalanmaz, simgesel bağ verilir.
`PM_PERF_VERI` tanımlı değilse Aerojet vakaları `ATLANDI` satırıyla bildirilir (hata değildir; `--atlama-hata` ile hata olur).
Aerojet modeli depoda **yoktur ve depoya kopyalanmaz**; küçültülmüş varyantlar aynı `temel.cfg`'den cfg satırı
değiştirilerek türetilir (`ekle`).

## Kademeler

| Kademe | Vakalar | Not |
|---|---|---|
| `hizli` | `kutu_20k`, `kutu_80k`, `sektor` (iki çekirdek), `aerojet_kaba` (iki çekirdek, katmansız), `aerojet_kaba_bl` (mimesh, katmanlı) | Her değişiklikte. Süre: aşağıdaki ölçüm. |
| `orta` | `kutu_300k`, `keskin_kama` (mimesh), `aerojet_kaba_bl_gmsh`, `aerojet_orta_bl` (iki çekirdek) | Dakikalar; birleştirme öncesi. |
| `tam` | `aerojet` (iki çekirdek), `aerojet_bl` (mimesh) | Gerçek boyut; sürüm öncesi. Çok GB bellek ister: aynı makinede başka büyük koşu yokken. |

Kanat-gövde vakası (`kanat.cfg`, 15 katman) AUTOREPAIR düzeltilene kadar kapıda yoktur.

Varyantlar: `kutu_*` = `run/accept/kutu_silindir.cfg` + `minSize` / `maxSize` (20k: 0.5 / 1.2; 80k: 0.35 / 0.7; 300k:
0.25 / 0.5). `aerojet_kaba*` = `temel.cfg` + `minSize 1.0`, `maxSize 5`, `faceSize swirler 1.5`; `aerojet_orta_bl` =
`minSize 0.6`, `maxSize 4`, `faceSize swirler 0.9`; katmanlı olanlar `layers n 3 growth 1.2 transition 0.272 patches swirler wall`.

## Ölçüt kaydı (`log_olcut`)

AUTOREPAIR boru hattını kendi içinde yeniden koşturabilir (logda aşama satırları ikinci kez görünür). "İlk geçiş"
ölçütleri onarım öncesini, "son ağ" ölçütleri logun sonunu anlatır.

| Ölçüt | Kaynak satır | Anlam |
|---|---|---|
| `sonuc`, `gecerli`, `sinirlar_tamam` | `RESULT:` | `tam` / `sinir_asimi` / `gecersiz` / `hata` (RESULT yok) / `zaman_asimi` |
| `hata`, `hata_asama` | `[STAGE] X fail`, `error:` | ilk hata |
| `hucre`, `nokta`, `yuz`, `tet` | `points .. faces .. cells`, `[MIMESH] 3B`, `N nodes, M tets` | son ağ; `tet` ilk örgü |
| `cekirdek_orgu`, `cekirdek_orgu_toplam`, `mimesh_3b` | `[CAPTRANS] tohum cekirdek_orgusu=`, `[STAGE] TET`, `[MIMESH] 3B` | tam çekirdek tet örgüsü sayısı: ilk geçiş / onarımın iç koşuları dahil / başarılı MiMesh 3B satırı |
| `tohum_plan`, `tohum_uygulanan`, `tohum_kayip_orani`, `tohum_geri_alindi`, `tohum_neden`, `tohum_sifir_hacim`, `tohumlu_kotu_tet` | `[CAPTRANS] tohum dugum / aday_denetimi / sonuc` | kapak tohumları (ilk geçiş) |
| `tetq_min`, `tetq_esik_alti` | `[TETQ]` | tet kalitesi (ilk geçiş) |
| `sinir_alti_hucre` | `[STAGE] POLYQUALITY end` | onarım öncesi sınır altı hücre (ilk geçiş) |
| `oq_min`, `oq_010`, `oq_020`, `oq_025` | `orthogonal quality (polyhedral...)` | son ağ |
| `sinir_disi_hucre`, `nonortho_yuz`, `skew_yuz`, `nonortho_max`, `skew_max` | son kalite raporu | son ağ |
| `bl_duvar_yuzu`, `bl_tam`, `bl_gecis`, `bl_katmansiz`, `bl_tam_orani` | `layers on <yama>:` | duvar yüzü sınır tabakası kapsamı, yamaların toplamı |
| `asama.<AD>`, `asama_cpu.<AD>`, `asama_onarim_ici.<AD>`, `onarim` | `[STAGE] <AD> end <s> ... cpu_s=` | aşama duvar / CPU süresi; onarımın iç koşusu ayrı; `yerel_onarim=` değeri |
| `bellek.<AD>` | `[MEM] stage=` | aşama sonu [RSS, tepe] MB (ilk geçiş) |
| `tepe_rss_mb`, `kb_hucre`, `duvar_s`, `cpu_s`, `us_hucre` | `wait4` (`ru_maxrss`, kullanıcı + sistem süresi) | sürecin tepe RSS'i, KB / hücre, süreler |

Yüklü (paylaşımlı) makinede duvar süresi birkaç kat oynar; süre sınırları bu yüzden **CPU süresi** üzerindendir
(`cpu_s`, `asama_cpu.AUTOREPAIR`).

## Sınırlar (`tests/gercek_kapi.json`)

Sınırlar sırayla birleşir: `varsayilan` → vakanın `sablon` listesi (ör. `katmanli`) → vakanın kendi `sinir` bölümü; aynı
ölçütte sonraki öncekini ezer, `null` sınırı kaldırır. Her bölümde `"*"` (iki çekirdek), `"mimesh"`, `"gmsh"`.

- `sinir`: mutlak; kural `{"en_fazla": x}`, `{"en_az": x}`, `{"esit": değer}`.
- `oran`: `mimesh / gmsh` (ör. `hucre` 0.75–1.25, `kb_hucre` ≤ 1.25, `cpu_s` ≤ 2).
- `fark`: `mimesh − gmsh` (ör. `sinir_alti_hucre`, `tetq_esik_alti`, `oq_010` ≤ 0: MiMesh Gmsh'ten kötü olmasın).
- `taban_tolerans` + `--taban`: önceki `--json` çıktısına göre; `{"bagil": r, "mutlak": a, "yon": "ust" | "alt" | "iki"}`
  (`ust`: büyümesi kötü, `alt`: küçülmesi kötü). İyileşme ihlal değildir.
- Ağ üretilemeyen koşuda yalnız `gecerli`, `zaman_asimi`, `cekirdek` denetlenir (tek ihlal satırı).

### Bilinen açıklar

Bugün ölçülen ve henüz düzeltilmemiş kusurlar vakanın `bilinen_acik` listesine yazılır
(`{"cekirdek", "tur": sinir | oran | fark, "olcut", "not"}`):

- sınır ihlal ediliyorsa satır `BILINEN ACIK` altında listelenir, kapı **yeşil** kalır;
- ihlal ortadan kalkarsa `DUZELDI` listelenir ve kapı **kırmızı** olur: girdi silinmeli (böylece kusur sessizce geri
  gelemez). Yalnız bildirim için `--duzeleni-kabul`;
- listede olmayan her ihlal ve karşılığı olmayan (yanlış yazılmış) `bilinen_acik` girdisi kırmızıdır.

Bugünkü bilinen açıklar (ana dal, `/tmp/pm/pm_yeni`, 2026-12-22):

| Vaka | Çekirdek | Açık | Ölçülen |
|---|---|---|---|
| `kutu_80k`, `kutu_300k` | mimesh | sıfır hacimli tohum teti: bütün kapak tohumları geri alınıyor, çekirdek iki kez örülüyor | `tohum 0/7750`, `cekirdek_orgu_toplam 2` (Gmsh: 7659/7659, 1) |
| `aerojet_kaba` | mimesh | katmansız gerçek geometride kötü tet ve düşük ortogonal kalite | `tetq_esik_alti` 18 (Gmsh 8), `oq_010` 4 (Gmsh 0) |
| `aerojet_kaba_bl` | mimesh | v36: ağ artık geçerli (yerel onarım aşama 2b, `yerel_onarim_periyodik.md`: periyodik hücre kuralının tuttuğu geçersiz yüz düzeliyor) ama sınırların içinde değil; kalan sınır dışı hücrelerin hepsi duvar köşelerindeki çok ince katman hücresi. 1. geçiş sınır dışı hücreyle bittiği için birleşim inceltme geçişi de kuruluyor | `sinir_disi_hucre` 22, `oq_010` 50, `tetq_esik_alti` 71, `sinir_alti_hucre` 478, `cekirdek_orgu_toplam` 5, `asama_cpu.AUTOREPAIR` 201 s |
| `keskin_kama` | mimesh | 2 588 hücreli ağda AUTOREPAIR 122,9 s, sonuç `geri_alindi` | `asama_cpu.AUTOREPAIR` 121,6 s |
| `aerojet_orta_bl` | mimesh | tohumlar geri alınıyor (`tet-uretici-hatasi`), çekirdek 4 kez örülüyor, kötü tet 25 (Gmsh 0), onarım öncesi sınır altı 98 (Gmsh 0), `oq_010` 189 (Gmsh 16), 2 duvar yüzü katmansız, AUTOREPAIR 85,1 s, toplam 442 s (Gmsh 79 s), 3,97 KB/hücre (Gmsh 2,66) | |
| `aerojet_bl` (tam) | mimesh | görev tanımındaki ölçümler: `esik_alti=11`, `cells below 0.10: 73`, AUTOREPAIR 62 s, 2,3 KB/hücre (hedef < 1,5) | bu kademe bu çalışmada koşturulmadı |

## Hızlı kademe: ana dalda ölçüm (2026-12-22)

`PM_PERF_VERI=/tmp/pm/veri tests/gercek_kapi.py --ikili /tmp/pm/pm_yeni` (ana dalın ikilisi, 4 çekirdek, boş makine):
5 vaka, 9 koşu, **95 s** duvar süresi (CPU 162 s), çıkış kodu 0. Aynı kademe makine başka iki ajanın derleme ve
koşularıyla yüklüyken 235 s sürdü; sınırlar bu yüzden CPU süresi üzerindendir.

```
vaka               cekirdek sonuc          hucre orgu       tohum tetq_min tetq< s_alti  oq_min oq<.1 katmansiz onarim_s  sure_s tepe_MB KB/hucre durum  
kutu_20k           mimesh tam            21359    1   2411/2411   0.1450     0      0  0.2042     0         0      0.0     3.8     105     5.04 GECTI  
kutu_20k           gmsh   tam            22470    1   2411/2411   0.3001     0      0  0.2005     0         0      0.0     4.4     114     5.18 GECTI  
kutu_80k           mimesh tam            77883    2      0/7750   0.2704     0      0  0.2146     0         0      0.1    11.8     270     3.56 BILINEN
kutu_80k           gmsh   tam            83736    1   7659/7659   0.2935     0      0  0.2015     0         0      0.1    10.3     280     3.42 GECTI  
sektor             mimesh tam             9166    1     970/970   0.1477     0      0  0.2014     0         0      0.0     2.1      72     8.08 GECTI  
sektor             gmsh   tam             9227    1     987/987   0.2403     0      0  0.2020     0         0      0.0     2.5      81     8.96 GECTI  
aerojet_kaba       mimesh tam            46422    1           -   0.0420    18      0  0.0630     4         -      0.0    12.8     201     4.44 BILINEN
aerojet_kaba       gmsh   tam            46714    1           -   0.0363     8      0  0.1228     0         -      0.0    33.5     246     5.39 GECTI  
aerojet_kaba_bl    mimesh hata               -    0     ?/18657        -     -      -       -     -         -        -    13.4     160        - BILINEN

5 vaka, 95 s

BILINEN ACIK (beklenen ihlal): 8
  kutu_80k/mimesh sinir:cekirdek_orgu_toplam  2 != 1  [ayni kusur: cekirdek iki kez orguleniyor]
  kutu_80k/mimesh sinir:tohum_geri_alindi  1 != 0  [sifir-hacimli tohum teti: butun kapak tohumlari geri aliniyor]
  kutu_80k/mimesh sinir:tohum_kayip_orani  1 > 0.02  [ayni kusur: uygulanan tohum 0]
  aerojet_kaba/mimesh sinir:oq_010  4 > 0  [son agda ortogonal kalite < 0.10 hucre: MiMesh 4, Gmsh 0]
  aerojet_kaba/mimesh sinir:tetq_esik_alti  18 > 12  [gercek geometride kotu tet (sekil < 0.1): MiMesh 18, Gmsh 8]
  aerojet_kaba/mimesh fark:oq_010  4 > 0  [ayni kusur]
  aerojet_kaba/mimesh fark:tetq_esik_alti  10 > 0  [ayni kusur: Gmsh cekirdeginden fazla kotu tet]
  aerojet_kaba_bl/mimesh sinir:gecerli  False != True  [MiMesh tet: sinir kurtarilamadi (TET fail); Gmsh cekirdegi ayni girdide gecerli ag veriyor]

KAPI: YESIL
```

Sütunlar: `orgu` = `cekirdek_orgu_toplam`; `tohum` = uygulanan / planlanan; `tetq<` = `tetq_esik_alti`; `s_alti` =
`sinir_alti_hucre`; `oq<.1` = `oq_010`; `katmansiz` = `bl_katmansiz`; `onarim_s` = `asama.AUTOREPAIR`; `sure_s` = duvar
süresi; `tepe_MB` = `ru_maxrss`.

## Yeni vaka / sınır ekleme

1. Vakayı `vakalar` listesine ekleyin (`ad`, `kademe`, `cfg`, `ekle`, `mesher`, isteğe bağlı `sablon`, `is`, `zaman_asimi_s`).
2. `--vaka <ad> --json x.json` ile koşturun; tabloya ve ihlal listesine bakın.
3. Gerçek kusur olan ihlalleri `bilinen_acik`'a notuyla yazın; geometriye özgü olanlar için vakaya kendi `sinir`'ını verin.
4. `python -m pytest -q tests/test_gercek_kapi.py` (spec tutarlılığı da denetlenir).
