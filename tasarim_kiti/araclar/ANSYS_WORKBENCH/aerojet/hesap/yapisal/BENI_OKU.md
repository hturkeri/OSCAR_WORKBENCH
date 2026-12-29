# Liner yapısal analizi

45° sektör, dönel periyodik. Dış liner, iç liner ve kubbe tek parça metal (1 mm); swirler kanatları ve göbeği yok, swirler boynu x = −5,3 mm'de kesildi. Çözücü CalculiX 2.21, ikinci derece prizma (C3D15). Çalıştırma: `kos.py` başındaki açıklama.

| Konu | Ne kullanıldı | Kaynak |
|---|---|---|
| Sıcaklık | h17'nin metal, bağ kaplaması ve YSZ sıcaklıkları, kalınlık boyunca | `../h17_liner_sicakligi.py` (korelasyon, ölçümle doğrulanmadı) |
| Basınç | CFD'nin iki yüzdeki basıncı | vaka |
| Metal (varsayım: Hastelloy X) | E, genleşme: Haynes veri sayfası; akma 293/923/1088 K'de 316/197/180 MPa (LPBF, çözelti ısıl işlemli), 1255/1366 K'de 88/43 MPa (dövme sac) | haynesintl.com HASTELLOY X; PMC11123334 |
| Pekleşme | doğrusal, kinematik, 2 GPa | varsayım |
| YSZ | 25 GPa (yeni), 75 GPa (1316 °C'de 100 saat), genleşme 9e-6 | NTRS 20040058073; NTRS 19890004250 |
| Bağ kaplaması NiCrAlY | E 206 -> 20 GPa, genleşme 11 -> 18e-6, elastik | NTRS 19890004250 |
| Gerilmesiz sıcaklık | metal 293 K, kaplama 700 K (püskürtmede altlık ~425 °C) | NTRS 19800014824 |
| Soyulma sınırı | ~50 J/m² (kip I), ~300 J/m² (kip II, dolaylı) | Xue, Evans, Hutchinson 2009; Shinozaki ve Clyne |

Bağlantı durumları: `serbest` (yalnız boyun eksende tutulu, arka uçlar serbest), `arka` (iki linerin arka ucu x = 86 mm'de 470 K'deki soğuk yapıya rijit bağlı), `iki` (boyun da eksende tutulu).
Adımlar: oda (kaplamalıda artık gerilme) → çalışma sıcaklığı + basınç → oda → (dongu=1 ise) bir çevrim daha.
Soyulma enerjisi: YSZ'nin çalışma sıcaklığında tamamen gevşediği, sonra soğuduğu kabulüyle G = ½ h σ:ε; üst sınırdır.
Hesapta yok: sürünme, düşük çevrim yorulması, titreşim, imalat artık gerilmesi, kaplamanın kademeli hasarı.

Sınamalar (coz.py ayarları "Tduz", "elastik"): düzgün ısınan serbest parçada gerilme ~1e-8 MPa; rijit tutulu iç liner ucunda eğilme gerilmesi silindir kabuk kuramından %1–6 farklı.

## Isıl burkulma

`burkulma.py ag.npz alan.pkl <ad> <kaplama 0/1> <serbest|arka|iki>`: 360° tam model, doğrusal özdeğer (K φ = −λ Kσ φ). Çarpan λ, ısıl gerinim ile basıncın birlikte kaç katında elastik burkulma olacağını verir; λ < 1 çalışma sıcaklığına varmadan burkulma demektir. 45° sektörle hesaplanmaz, çünkü en düşük şekillerin çoğu sekiz sektöre eşit bölünmez.
CalculiX'in *BUCKLE adımı sıcaklık yükü almadığı için özdeğer burada çözülür (aynı eleman; PARDISO + ARPACK; `pip install pypardiso`). Kaplamalı model yaklaşık 9,5 GB bellek ister, aynı anda ikinci iş koşturmayın.
`{"kusur":["<özdeğer işi>",şekil,genlik mm]}`: o şekilde başlangıç kusuruyla akmalı, büyük yer değiştirmeli CalculiX ısınması; `burkulma_kusur.py` kusurun kaç katına çıktığını okur. `burkulma_sekil.py` şekilleri çizer.
λ'da akma yoktur; basıncın yüzeyle dönmesi, sürünme ve zamanla değişen ısınma hesaba katılmadı.
Sınamalar: iki ucu tutulu silindir (R 28,5, L 80, t 1 mm) klasik çözümden %5 düşük; Tur 14 kaplamasız tutulu durumda ağ sıklaşınca λ 7,70 yerine 7,68.
