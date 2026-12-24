# PolyMesher v33.7 (Review15–20)

17 Aralık 2026 tarihli yerel Windows derlemesi. Ana program, ana Workbench'in yerel ağ hücresi ve kalite denetimli başlatıcılar aynı `polyMesher.exe` dosyasını kullanır. Ana GUI'nin BOI ve periyodik yüz algılama kodu korunmuştur. Mevcut ağlar yeniden üretilene kadar değişmez.

## Çalışma biçimi

`reviewQuality on` varsayılandır. Aynı derlemenin ek kalite işlemlerini kapatmak için vaka ayarlarına `reviewQuality off` eklenebilir. Bu karşılaştırma yalnızca yeni aşamaları kapatır. Eski yürütülebilir dosya farklı bir derlemedir.

| Kaynak | İşlev |
|---|---|
| Review15 | Katman oluşturmadan önce yüzey bölme, yüz düzlemlerine izdüşüm, sütun takibi ve birleşim düzeltmesi |
| Review16 | İki tarafın geometrisini gözeterek ortak yüzü bölme |
| Review17 | İçbükey çekirdek hücrelerde komşuluk denetimli nokta hareketi |
| Review18 | Komşu hücreler için ortak tetrahedral ayrışma arama |
| Review19 | Düşük determinantı düzeltme ve dış çevreyi koruma |
| Review20 | Dört ölçütle hedef seçimi, gevşetme, yüz birleştirme ve yeniden bölme |

Ana kaynak `polyMesher.cpp` içindeki ilk kalite aşaması numaralandırmadan önce, son aşama ise OpenFOAM ve Fluent yazılmadan önce çalışır. `qualityCore` ve `qualityFinish` sonuçları `polyMesher_kayit.json` içindedir. `accepted` dahili kontrollerden geçen adayı, `clean` son düzeltmeye gerek kalmadığını belirtir. Uygun olmayan bir aday reddedilirse önceki ağ tutulur. Geçerlilik ve nihai kalite ayrı ayrı değerlendirilir.

Kalite arayüzü yeni motorun çıktısını bağımsız OpenFOAM v2106 ile kontrol eder. Eski ek Python onarımı yeni motorun çıktısına uygulanmaz. Özel bir motor seçimi, harici HPC kurulumu ve mevcut proje ayarları bu güncellemenin dışında kalır.

## Doğrulama

Sekiz standart çalıştırmanın her biri temel ve ayrıntılı `checkMesh -allGeometry -allTopology` denetimlerini geçti. Denetim öncesi ve sonrasındaki ağ özetleri eşleşti.

| Vaka | Hücre | Maks. non-orthogonality | Maks. skewness |
|---|---:|---:|---:|
| Kutu | 2.136 | 48,74° | 1,135 |
| Sık kutu | 4.754 | 50,28° | 1,198 |
| Kutu ASCII | 2.136 | 48,74° | 1,135 |
| Kutu MiMesh | 2.118 | 40,09° | 1,078 |
| Boru, 3 katman | 7.387 | 43,59° | 1,861 |
| Boru, 5 katman | 9.497 | 46,31° | 2,052 |
| Boru, 12 katman | 51.359 | 50,18° | 1,656 |
| T-boru, 3 katman | 10.533 | 61,07° | 2,346 |

Ana Workbench otomatik üretiminde kutu ve 3 katmanlı boru doğrulandı. Her iki GUI'den STEP üretimi sınandı. Kalite GUI'si ve komut satırı Gmsh kutu, MiMesh kutu ve boruda aynı SHA-256 değerlerini verdi. Fluent dosyalarının başlık sayıları üç vakada OpenFOAM sayılarıyla karşılaştırıldı. Fluent içinde çözüm çalıştırılmadı.

| İçbükey hücre sayısı | Önceki v33.6 | v33.7 kapalı | v33.7 açık |
|---|---:|---:|---:|
| Kutu | 137 | 101 | 0 |
| Boru, 3 katman | 421 | 380 | 0 |

İçbükey yüz uyarıları sürebilir. Örneğin boruda v33.6 ile 204, yeni sürümle 378 içbükey yüz raporlandı. T-boruda düzeltmeler 651 içbükey hücreyi sıfıra indirdi. Ayrı geçiş bölgesi örneğinde dört ölçütü birlikte ihlal eden hücreler 2.778'den 2.510'a indi.

**Ek periyodik vaka başarısız oldu.** Periyodik ve dondurulmuş arayüzlerde yeni iki aşama koruma amacıyla atlanır. Örnek sektörde açık ve kapalı sonuçların SHA-256 değerleri özdeştir. Her ikisinde de 1.170 içbükey hücre nedeniyle ayrıntılı denetim başarısız oldu. Bu vaka sekiz standart testin dışında tutuldu. Tam swirler ve 7,37 milyon hücreli referans ağ bu derlemede doğrulanmadı.

## Derleme ve tekrar test

Proje kökünden, mevcut GUI Python ortamıyla çalıştırın. `quality/build.ps1` MinGW, Gmsh ve OpenCASCADE başlıklarının konumlarını parametre olarak alır. `-Install` mevcut motoru yedekleyerek yeni derlemeyi kurar. Bu çalışmada değiştirilen dosyaların önceki kopyaları `_yedek_v33.6_20261217` altındadır.

```powershell
.\quality\build.ps1 -Install
.\run.bat --self-test
.\review15\Workbench_Kalite.cmd --self-test
python -B -X utf8 quality/test_native.py --installed
python -B -X utf8 quality/compare.py
python -B -X utf8 quality/test_gui.py
python -B -X utf8 quality/test_main_workbench.py
python -B -X utf8 quality/transition_test.py
```

Vaka günlükleri ve sayısal sonuçlar `quality/results` klasöründe saklanır. `comparison.json` ve `sector_comparison.json` karşılaştırma sonuçlarını içerir.
