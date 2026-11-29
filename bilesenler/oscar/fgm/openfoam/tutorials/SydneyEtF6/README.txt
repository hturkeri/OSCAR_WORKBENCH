SYDNEY EtF6 / EXPERIMENT B — 2D EKSENEL SİMETRİK FGM CASE
GÜNCEL TABLO: output/SydneyEtF6/pdf-marinov-zero-endpoints
S_C ve normalize c kaynağı adyabatik değerde sabit; heat-loss/gain ile değişmez.
Bu kural PDF yoğunluk dönüşümünden sonra da uygulanır. Tür dağılımı sabittir;
T, rho ve taşınım özellikleri entalpiyle değişir. c=0 ve c=1'de iki kaynak da
bütün Z/eta dilimlerinde sıfırdır; iç c düğümlerindeki kaynak korunur.
14 test ve tam tablo eta-değişmezliği kontrolü geçti (fixed_source_report.json).
Bu tabloyla CFD yeniden çalıştırılmadı; aşağıdaki eski 20-iterasyon sonucu
önceki tablo/solver sürümüne aittir ve mevcut strict-C kontrolünü doğrulamaz.
Yeniden üretim: build_tables.py --tag <yeni-etiket>; varsayılan eski klasörün
üzerine yazmaz. Yalnız tablo güncellemesi: bind_fixed_source.py --tag marinov-zero-endpoints.

26 Ekim 2026

ÇIKTI: output/SydneyEtF6/axisymmetric2D
Hedef: OpenCFD OpenFOAM v2412, simpleSprayFGMFOAM, steady k-epsilon RANS.

DURUM
Ağ oluşturuldu; checkMesh: Mesh OK. 15444 hücre, azimut yönünde tek hücre.
Geometri, başlangıç alanları, gaz sınır koşulları, 48 sprey enjeksiyon modeli,
referans deney CSV'leri ve örnekleme düzlemleri hazırdır.
Marinov etanol FGM/PDF tablosu bağlandı. 20 SIMPLE iterasyonluk kısa
entegrasyon denemesinin durumu execution.json ve smoke_report.json içindedir.
Bu bir hazırlanmış doğrulama vakasıdır; yakınsamış veya deneysel olarak
doğrulanmış CFD sonucu değildir.

VAKA SEÇİMİ
EtF6, tabulated-chemistry/FGM literatüründe kullanılmış, ağırlıklı premixed
yanma rejimi rapor edilmiş bir vakadır. B seti radyal hız ölçümlerini de içerir.
Sıvı çıkış debileri A:41.3 ve B:41.1 g/dak ile birbirine yakındır. B seçildi;
A/B ortalaması alınmadı. Alevin rapor edilen görünür uzunluğu 53 cm'dir;
bu uzunluk tek başına nicel FGM doğrulaması değildir.

ÖLÇÜLMÜŞ / KAYNAKTA RAPORLANMIŞ GİRDİLER
- Yakıt: etanol; taşıyıcı: hava.
- D=10.5 mm; ana boru et kalınlığı=0.5 mm.
- Pilot halka dış çapı=25 mm; dış dudak kalınlığı=0.2 mm.
- Coflow dış çapı=104 mm (resmî veri sayfası esas alındı; bazı yayınlar 103 mm).
- Pilot tutucu çıkışın 7 mm gerisinde; 72 delik:
  r=7,9,11 mm üzerinde 24'er adet, çapları 0.9,1.0,1.1 mm.
- Nebulizer çıkışın 215 mm gerisinde; daralma alan oranı 10:1.
- Rüzgâr tüneli kesiti 290x290 mm; brülör/coflow çıkışı tünelden 59 mm ileride.
- Nominal jet hızı=36 m/s; taşıyıcı hava=225 g/dak=0.00375 kg/s.
- Nebulizere verilen toplam etanol=45 g/dak=0.00075 kg/s.
- Çıkışta sıvı=41.1 g/dak=0.000685 kg/s.
- Çıkışta buhar=3.9 g/dak=0.000065 kg/s.
- Toplam gaz=228.9 g/dak=0.003815 kg/s.
- Jet gazında saf etanol bazında Z=3.9/228.9=0.01703800786.
- Coflow ve çevre akışı nominal hızı=4.5 m/s.
- Pilotun YANMAMIŞ stokiyometrik karışım hızı=1.5 m/s.
  Bu sayı sıcak pilot ürünlerinin hızı olarak doğrudan uygulanmadı.

2D HESAP GEOMETRİSİ
Koordinatlar: x eksenel, r=sqrt(y²+z²), orta düzlem z=0.
Tam açı 5 derece; front/back wedge, azimutta 1 hücre. Düzlemsel empty case
değildir. Axis üzerindeki bloklar collapse edilmiştir; defaultFaces boş/0 yüz.
Uzunluk=75D=787.5 mm; dış yarıçap=10.5D=110.25 mm.
Giriş yamaları ve yarıçap aralıkları:
jet      0—5.25 mm
innerLip 5.25—5.75 mm (duvar)
pilot    5.75—12.50 mm
outerLip 12.50—12.70 mm (duvar)
coflow   12.70—52.00 mm
ambient  52.00—110.25 mm
outlet: x=787.5 mm; outer: r=110.25 mm, açık basınç sınırları.
Gerçek 72 pilot deliği, nebulizer ve upstream plenum çözülmez.
Kare rüzgâr tüneli, açık eksenel simetrik çevre akışıyla temsil edilir.

UYGULANAN SINIR KOŞULLARI VE KABULLER
1. Basınç 101325 Pa; jet gazı/sıvı/coflow başlangıç sıcaklığı 298 K kabulüdür.
   İndirilen çalışma tablosu sıcaklıkları sayısal olarak vermediği için
   bunlar ölçülmüş kesin değerler olarak sunulmaz; duyarlılık çalışması gerekir.
2. Gaz giriş profili B setinin 0–10 um damlacık hızlarından alınır (gaz vekili).
   ±r ölçümleri simetrikleştirilir. RMS kareleri ortalanır. U profilinin şekli
   korunup gaz debisi 228.9 g/dak olacak biçimde ölçeklenir. Mevcut thermo ile
   alan ortalaması 37.1515 m/s, profil çarpanı 0.991979'dur. 36 m/s nominaldir.
   Jetin ortalama radyal giriş hızı 0 kabul edilir; ölçülen değerler saklanır.
3. k=0.5*(u_rms²+2*v_rms²); azimut RMS=radyal RMS varsayımı.
   epsilon=Cmu^(3/4)*k^(3/2)/ell; Cmu=.09, ell=.07D=.735 mm kabulüdür.
   Pilot/coflow/ambient için %1 türbülans şiddeti ve 1 mm ölçek kabul edilmiştir.
4. Pilot deneyde C2H2/H2/hava ile çalışır. İki-akımlı etanol/hava FGM tablosuna
   uyması için burada stokiyometrik ETANOL/HAVA yanmış ürün vekili seçildi.
   Bu, gerçek pilot bileşiminin birebir yeniden üretimi değildir.
   Bağlı FGM tablosundan T=2243.299 K ve U=12.133577 m/s hesaplandı.
   U_sıcak=1.5*rho_yanmamış/rho_sıcak. Pilot ısı kayıpları modellenmedi.
   FGM bağlandığında pilot C,ha,T ve rho, tablonun Zst,c=1,eta=0 durumundan
   yeniden oluşturulur. Bu nedenle pilot sıcaklığı tablonun sonucudur.
5. Duvar dudakları noSlip, adyabatik. Radyasyon kapalıdır.
   Yerçekimi damlacık kuvveti için (-9.81,0,0) m/s²; gas momentum solver'ının
   kaldırma kuvveti kapsamı ayrıca kontrol edilmelidir.
6. Ölçümde 'xd=0' dosya adı en yakın x/D=0.3 düzlemi olarak yorumlanır;
   bu yorum kaynak veri sayfasında açıkça belirtilmiştir. Gaz profili x=0'a
   taşınırken 3.15 mm gelişme ihmal edilir. Damlacıklar x=3.15001 mm'de eklenir.
7. Saf etanol/hava mixture fraction; C=Y_CO2+Y_H2O+Y_CO (normalize edilmemiş).
   ha mutlak entalpidir. Giriş Zvar=0 bir kabuldür. T, FGM thermo için
   calculated alanıdır; 298 K karşılığı ha girişte taşınır.

SPREY GİRDİLERİ
B setinin en yakın düzleminden 8 radyal halka, 5 ölçülmüş çap sınıfı ve
50 um üstü artık sınıf = 48 enjeksiyon. Halka ağırlıkları ölçülen hacimsel
akıdan alanla bütünleştirilir; toplamı 41.1 g/dak'a normalize edilir.
Her sınıfta ölçülen D32 temsili tek çap olarak kullanılır. Bu ayrık yaklaşım,
tam ölçülmüş joint diameter/velocity PDF'si değildir. >50 um sınıfının D32'si
all-size ve sınıfların N*D30³, N*D20² momentlerinin farkından elde edilir;
bu sınıfta hız all-size ortalamasıdır. Sınıf içi dalgalanmalar örneklenmez.
Ölçülen koşullu ortalama eksenel/radyal damlacık hızları kullanılır.
Radyal hız ±r simetrileştirmesinde işaretiyle dönüştürülür; merkez diskinde 0.
Basınçlı nozul konisi uydurulmaz; coneInjection sıfır açılı nokta kaynakları
olarak kullanılır. Nebulizer ve primary breakup girişten önce kalır.
RanzMarshall + BirdCorrection; liquidEvaporation; sphereDrag.
Breakup, çarpışma ve stochastic dispersion kapalı başlangıç kabulleridir.
RANS damlacık dağılımı karşılaştırması için dispersion duyarlılığı gerekir.
Sabit parcel sayısı: model başına 16, toplam 768/steady takip çevrimi.
5° dilimde sıvı debisi 9.513888889e-6 kg/s; tam daire debisiyle karıştırmayın.
Sıvı 45 g/dak YAPILMAZ: buharlaşmış 3.9 g/dak gaz girişinde zaten bulunur.

REFERANS VERİLERİ
reference/raw_Experiment_B: seçilen vakanın değiştirilmemiş ölçümleri.
reference/gas_profiles_B.csv: gaz vekili ortalama/RMS hızlar.
reference/spray_profiles_B.csv: damlacık hızları, akı, D10/D20/D30/D32, N.
reference/injection_rings.csv: türetilen halka/sınıf enjeksiyon girdileri.
reference/applied_jet_profile.csv: ağ yüzlerine uygulanan profil.
Hedef düzlemler: x/D=0.3,5,10,15,20,25,30. Yalnız 0.3 giriş için kullanıldı.
İndirilen sayısal dosyalarda tam sıcaklık veya tür konsantrasyonu profilleri
yoktur. Hız/akı/çap uyumu tek başına FGM kimyası doğrulaması sayılmaz.
LIF ZIP'leri önceki indirmede bozuk bulunduğundan bu case'e dahil edilmedi.
2D RANS, 3D LES alev kırışıklığı ve lokal sönme istatistiklerini çözmez.

FGM TABLOSU VE ÇALIŞTIRMA
LLNL Marinov (1999) etanol mekanizması: 57 tür, 383 reaksiyon.
Kaynak CHEMKIN, thermo ve transport dosyaları mechanism/ içinde saklandı.
convert.py yalnız parser uyumu, tür adları ve mekanizmada kullanılan thermo
kayıtlarını düzenler; hız katsayılarını değiştirmez. Orijinal üçüncü-cisim
reaksiyon çakışmaları Cantera uyarısı olarak korunur (provenance.json).

Tablo bu projenin fgm.py ve pdf_table.py kodlarıyla üretildi:
7 Z, 41 c, 7 entalpi koordinatı; PDF 23 Zmean, 4 segregation, 41 c, 7 eta.
Counterflow-premixed K=500 s^-1; 298 K, 101325 Pa; iki paralel işlem.
Önceki büyük mekanizmayla 180 s sınırına takılan çözüm, Marinov ile bağımsız
stokiyometrik testte 49.4 s sürdü. Tam üretimde en uzun dilim 34.625 s;
7/7 dilim çözüldü, timeout veya interpolasyonla doldurma yok.
600 s/dilim üst sınırı güvenlik payıdır; hızlanma yalnız süre artırımı değildir.
Tablo sıcaklık kapsamı 250–2743.3 K. Bu kaba tablo entegrasyon denemesidir;
Z/c/eta çözünürlüğü ve entalpi kapsamı için duyarlılık çalışması yapılmadı.
Element ve Z korunumu ihracat kontrolünden geçti; max |Z hata|=6.657e-9.

Wedge koordinatları 16 anlamlı basamakla yazılır. Lagrangian izleyicinin
wedge yüzeyinde durmasını önlemek için front/back'te localInteraction
elastik yansıma (e=1, mu=0) kullanılır; gaz sınırları wedge kalır. Bu yüzeyler
parsel kaybettirmez. Diğer fiziksel çıkış/duvarlarda escape kullanılır.
Bu sektör yaklaşımının damlacık istatistiklerine etkisi ayrıca sınanmalıdır.

Proje kökünde, sırayla:
  .venv\Scripts\python.exe openfoam/tutorials/SydneyEtF6/mechanism/convert.py
  .venv\Scripts\python.exe openfoam/tutorials/SydneyEtF6/build_tables.py
  .venv\Scripts\python.exe openfoam/tutorials/SydneyEtF6/prepare.py --resume --pdf output/SydneyEtF6/pdf-marinov
  .venv\Scripts\python.exe openfoam/tutorials/SydneyEtF6/run.py --solve --iterations 20
  .venv\Scripts\python.exe openfoam/tutorials/SydneyEtF6/verify.py
  .venv\Scripts\python.exe openfoam/tutorials/SydneyEtF6/report_smoke.py
prepare --resume mevcut case girdilerini yeniden yazar; sonuçları korumak
için çözümden sonra yeniden hazırlamayın. run.py başlangıçta 0'dan çalışır.
20 SIMPLE iterasyonu fiziksel 20 saniye anlamına gelmez.

KAYNAKLAR
https://web.aeromech.usyd.edu.au/thermofluids/sprays_gounder/spray_flames.php
https://doi.org/10.1016/j.combustflame.2012.07.014
https://doi.org/10.1007/s10494-020-00149-7
https://combustion.llnl.gov/archived-mechanisms/ethanol
