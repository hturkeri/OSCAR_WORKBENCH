# PolyMesher 20 · sınır tabakası geçişlerinin yerel düzenlenmesi

16 Aralık 2026 · Tek referans ağ · 7.371.375 hücre

**1.681 hedef hücrenin 709'unda en az bir sorun giderildi (%42,2).** 972 hücre dört ölçütün tamamını hâlâ ihlal ediyor. Bu grupta dört ölçütü birden geçen hücre yok. Özellikle içbükeylik ve tetra ayrıştırması açık kaldığı için sonuç üretim kabulü almamış bir araştırma adayıdır. 19 ağı, ana ağ üreticisi ve Workbench korundu.

## Hedef hücreler

Hedef küme, 19 sürümündeki aynı hücre kimliklerinden oluşur. Bir hücrenin bu kümeye girmesi için düşük determinant ve içbükeylikle birlikte en az bir sorunlu iç tet yüzü ve en az 65° diklik sapması olan bir yüzü bulunması gerekir. Bunlar farklı yüzler olabilir.

| Hedef grupta ölçülen özellik | 19 | 20 | Azalma |
|---|---:|---:|---:|
| Dört eşik birlikte | 1.681 | 972 | 709 |
| En az 65° yüzle komşu hücre | 1.681 | 1.039 | 642 |
| Determinantı 0,001 altında olan hücre | 1.681 | 1.538 | 143 |
| Tet ayrıştırma sorunu olan iç yüzle komşu hücre | 1.681 | 1.679 | 2 |
| İçbükey hücre | 1.681 | 1.680 | 1 |
| En az 65° olan farklı komşu yüz | 2.873 | 1.216 | 1.657 |
| Sorunlu farklı iç tet yüzü | 2.488 | 2.439 | 49 |

Satırlar örtüşür. Hücre ve yüz sayımları ayrı tutuldu. 709 hücrenin 79'unda iki, 630'unda üç sorun devam ediyor. Açıdaki iyileşme toplam kazancın büyük bölümünü oluşturuyor.

## Uygulama ve korunan özellikler

- 56.476 hücre üzerinden geometri hesaplandı. 27.096 hücrede dört ölçüt ayrı ayrı kontrol edildi. 19'a göre daha önce geçerli olan bir hücrede bu dört ölçütten yeni bir ihlal bulunmadı. Bu kontrol yerel çalışma bölgesini kapsıyor.
- 274 yüz grubu yeniden bölündü veya birleştirildi. Bu işlemler doğrudan 122 hedef hücreye temas etti. 143 yüz eklendi, 152 yüz kaldırıldı. 9.692 iç nokta taşındı. Nokta yer değiştirmesi en çok 36,02 µm oldu. Hedeflerin 1.654'ünde yüz veya nokta değişti, 27'sinde mevcut durum korundu.
- Her düzenlenen yüz grubunun yönlü dış kenarları kontrol edildi. 35.860.796 özgün hücre çiftinin komşuluğu, fiziksel sınırlar ve ilk katman korundu. Katman numaraları değişmedi. Birleşik yüzlerin düzlemselliği ve iki tarafın hacimleri her adayda değerlendirildi.
- En büyük yerel hacim değişimleri −%16,82 ve +%17,99. Toplam hacim 0,001056625015 m³. İlk geri alma denemesinde dokuz yüz 70°'yi aştı. O aday elendi. Son uygulamada geri alma işlemi komşulardaki açı, çarpıklık ve ağırlık denetimleri geçilene kadar genişletildi.

## Tam ağ

| Ölçüm | 19 | 20 |
|---|---:|---:|
| Yüz sayısı | 36.728.184 | 36.728.175 |
| Aynı hücre çifti arasındaki ek yüz | 599.537 | 599.528 |
| En az 65° iç yüz, yerel hesap | 53.982 | 48.782 |
| En yüksek diklik sapması | 69,99689° | 69,99687° |
| En yüksek çarpıklık | 3,49795 | 3,49795 |
| Düşük determinantlı hücre | 2.548 | 2.400 |
| İçbükey hücre | 302.759 | 302.707 |
| İçbükey yüz | 196.215 | 196.194 |
| Zayıf tet yüzü, yerel hesap | 35.747 | 35.670 |
| Düşük ağırlıklı yüz | 221 | 221 |
| Düzlemselliği düşük yüz | 7.906 | 7.899 |

Yerel tam ağ taramasında tek bağlantılı bölge, sıfır negatif hacim, sıfır negatif yüz piramidi ve sıfır ters yönlü bağlantı bulundu. En küçük hacim 9,10×10⁻¹⁹ m³. 70° üstü yüz yok. Projedeki 65° hedefi hâlâ açık. Global açı sayısı başlangıç değerine değişen bölgenin farkı eklenerek hesaplandı.

## OpenFOAM v2106 ile doğrulama

Tam ağ için ilk checkMesh -allGeometry çalıştırması, upperTriangularFace kümesini yazdıktan sonra ilerleme göstermedi ve durduruldu. OpenFOAM topoloji kontrolünün tamamlandığı doğrulanamadı. Ayrı checkMesh -noTopology -allGeometry çalıştırması sona erdi. Geometri denetiminde beş kontrol başarısız oldu.

| OpenFOAM kümesi | 19 | 20 |
|---|---:|---:|
| lowQualityTetFaces | 35.757 | 35.680 |
| underdeterminedCells | 2.548 | 2.400 |
| concaveCells | 302.759 | 302.707 |
| lowWeightFaces | 221 | 221 |
| lowVolRatioFaces | 13 | 13 |

OpenFOAM'ın 61.804 tet hata kaydı 35.680 benzersiz yüze karşılık geliyor. Yerel algoritma 10 yüz daha az saydı. Karar için OpenFOAM kümesi esas alındı. 1.681 hedef hücrede tet yüzü komşuluğu, içbükeylik ve düşük determinant sınıflandırmaları OpenFOAM ile birebir eşleşti. 65° eşiği yerel olarak hesaplandı. OpenFOAM ortalama diklik sapmasını 12,97904°, maksimumu 69,99687° ölçtü.

**İki olumsuz değişiklik** görüldü. shortEdges kümesindeki nokta sayısı 1.539'dan 1.542'ye, birden çok yüzle bağlanan komşu çift sayısı 221.103'ten 221.121'e çıktı. Birden çok yüzle bağlanan çift sayısı ile ilk yüzü aşan ek yüz sayısı ayrı ölçülerdir.

Bu çalışmada 20 ağıyla simpleFoam akış testi yapılmadı. 19'un akış sonuçları bu ağa aktarılmadı. Disk alanı nedeniyle tam ağın geçici doğrulama kopyası temizlendi. Sıkıştırılan 74 ara veri dosyasının asıl saklama biçimi geri yüklendi ve SHA-256 özetleri doğrulandı.

## Tekrarlanabilirlik ve kalan iş

Altı birim testi geçti. Teslim paketindeki yama, temiz 19 ağını kullanarak 20 ağını bellekte yeniden oluşturdu. Sonuç OpenFOAM'ın okuduğu dosyaların sıkıştırma öncesi içeriğiyle eşleşti. Beş ağ dosyasının bileşik SHA-256 özeti aşağıdadır.

`6f91a7436d2252f0127a759bba2204498e859745e5ce11c93f74a0cc80aae715`

Kalan 972 hücrenin 640'ı 18–20. katmanlarda. Öncelikli inceleme bu üç katmanda iki taraftaki kapak yüzlerinin birlikte yeniden kurulmasıdır. Kimlik listesi için targets.csv içinde mask20 değeri 15 olan satırlar kullanılabilir. Paketteki layers.csv katman dağılımını ve interfaces.csv değiştirilen yüz gruplarını verir.
