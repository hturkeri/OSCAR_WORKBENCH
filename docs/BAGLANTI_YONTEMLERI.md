# MiHAD Workbench: Bağlantı Yöntemleri

Bu belge proje şemasında sistemleri ve hücreleri birbirine bağlamanın on beş yöntemini anlatır. Önce terimler:

- **Sistem**: Araç Kutusu'ndaki bir şablondan (ör. Akış Analizi (MiHAD CFD)) oluşturulan blok. Sistemler oluşturulma sırasıyla A, B, C... diye harflenir.
- **Hücre**: Sistemin bir satırı (Geometri, Ağ, Kurulum, Çözüm, Sonuçlar, Dış Veri, Parametreler). Hücre adresi harf ve sıra numarasıyla yazılır (ör. A3 = A sisteminin Kurulum hücresi).
- **Bağlantı**: İki hücre arasındaki ilişki. Dört türü vardır: paylaşım, veri aktarımı, parametre bağı ve tasarım keşfi bağı.

## 1. Şemada bağlantılar nasıl görünür

| Bağ | Şemadaki görünüm | Anlamı |
|---|---|---|
| Paylaşım | İki hücre arasında kare uçlu düz çizgi | İki sistem aynı hücreyi kullanır. Hücre tek bir sistemde sahiplenilir, diğer sistem onu paylaşır. |
| Veri aktarımı | Kaynak tarafında yuvarlak uç, hedef tarafında ok | Kaynak hücrenin çıktısı hedef hücrenin girdisi olur. |
| Tasarım keşfi | Parametre Kümesi çubuğundan DOE / Optimizasyon hücresine yuvarlak uçlu ok | Parametre Kümesi'ndeki değerler tasarım keşfi hücresine verilir. |
| Parametre | Sistemin "Parametreler" satırından Parametre Kümesi çubuğuna çizgi | Hücrenin açığa çıkmış parametreleri Parametre Kümesi'nde görünür. Sistem tarafındaki ok girdi parametresi, çubuk tarafındaki ok çıktı parametresi olduğunu gösterir. |

![Şema: paylaşım, veri aktarımı, parametre ve tasarım keşfi bağlantıları](shots/02_sema.png)

## 2. Hücre tipleri arasındaki kurallar

Veri aktarımı ve tasarım keşfi bağları aşağıdaki tabloya göre kurulur. Tablo, kaynak hücrenin çıktısının hangi hedef hücre tiplerine akabileceğini gösterir.

| Kaynak hücre | Bağlanabileceği hedef hücreler | Not |
|---|---|---|
| Geometri | Geometri, Ağ | Geometriden geometriye bağlama türetilmiş model için kullanılır. |
| Dış Veri | Geometri, Ağ, Kurulum | Motor dosya türünü kabul ediyorsa bağlanır (bkz. Yöntem 9). |
| Ağ | Ağ, Kurulum | Ağ zinciri ve çözücü kurulumu. |
| Kurulum | Kurulum, Çözüm | Kurulum hücresi birden çok kaynak alabilir. |
| Çözüm | Çözüm, Sonuçlar | Çözüm → Çözüm bağı önceki çözümü başlangıç koşulu olarak kullanır (alanlar yeni ağa aktarılır; Çözüm hücresi ayarı `init_source`, bkz. KULLANIM §5b). Bağ olmadan da hücre yeniden güncellenince kendi önceki sonucundan başlar. |
| Sonuçlar | Sonuçlar | İki sonuç hücresini karşılaştırmak için kullanılır. |
| Parametre Kümesi | DOE, Optimizasyon | Yalnız tasarım keşfi bağı kurulur (bkz. Yöntem 11). |

Paylaşım için ek kurallar:

- Yalnız aynı tipteki hücreler paylaşılır: Geometri, Ağ, Kurulum ve Çözüm.
- Dış Veri, Parametreler ve tasarım keşfi hücreleri paylaşılamaz.
- Hedef şablonda kaynağın tipi bulunmalı ve paylaşımdan sonra yeni sistemin en az bir kendi hücresi kalmalıdır. Bu yüzden Sonuçlar hücresi, Akış Analizi şablonunun son hücresi olduğu için paylaşılamaz.
- Başka bir sistemle zaten paylaşılan hücreye yeniden paylaşım yapılamaz.

Motor kuralları ayrıca uygulanır. Ağ hücresi .pcad dosyasını doğrudan kabul etmez; .pcad dosyası önce Geometri hücresine bağlanır.

---

## 3. Yöntemler

### Yöntem 1. Boş alana sürükle-bırak veya çift tık: bağımsız sistem

**Ne işe yarar.** Başka bir sisteme bağlı olmayan yeni bir analiz, geometri veya ağ sistemi başlatır.

**Arayüzde nasıl yapılır.**

1. Sol taraftaki **Araç Kutusu**'nda şablonu bulun. Üstteki **Ara…** kutusuyla süzebilirsiniz.
2. Şablonu **Proje Şeması**'ndaki boş bir alana sürükleyip bırakın.
3. Alternatif: Şablona çift tıklayın. Sistem, mevcut sistemlerin en sağına yerleşir. Parametre Kümesi çubuğu açıksa Tasarım Keşfi şablonları bu çubuğun altına yerleşir.
4. Alternatif: Şemada boş alana sağ tıklayın, **Sistem Ekle ▸** grubunu ve şablonu seçin.

**Şemada nasıl görünür.** Bağlantı çizgisi olmayan yeni bir sistem bloğu çıkar. Harfi otomatik verilir.

**Geçerli hücre tipleri.** Her şablon için geçerlidir.

![Araç Kutusu ve ana pencere](shots/01_ana_pencere.png)

### Yöntem 2. Paylaşım: sistemi bir hücrenin üzerine bırakmak

**Ne işe yarar.** Yeni bir sistemin, mevcut bir sistemin Geometri, Ağ, Kurulum veya Çözüm hücresini aynı hücre olarak kullanmasını sağlar. Örneğin aynı geometri ve ağ üzerinde farklı çözücü ayarlarıyla ikinci bir analiz kurulur. Paylaşılan hücre bir kez hesaplanır.

**Arayüzde nasıl yapılır.**

1. Araç Kutusu'ndan şablonu sürükleyin. Sürükleme sırasında şemada bırakma hedefleri belirir.
2. Paylaşılabilen hücrelerin üzerinde kırmızı çerçeveli **Paylaş** kutuları görünür. Üzerine gelindiğinde kutu yeşile döner. Hücrenin sağında **Veri aktar** kutuları da vardır.
3. Paylaş kutusunun üzerine gelin. İpucu "F2'yi A2 ile paylaş" gibi yazar: yeni sistemin 2. hücresi, A sisteminin 2. hücresiyle paylaşılacaktır.
4. Fareyi bırakın.

Yeni sistem, paylaşılan hücreye kadar olan hücreleri paylaşır ve kendi sonraki hücrelerini oluşturur. Paylaşılan hücrenin çalışma dizini sahip sistemin dizinidir.

**Şemada nasıl görünür.** İki sistemin ilgili satırları arasında iki ucu kare olan düz çizgi çıkar.

**Geçerli hücre tipleri.** Geometri, Ağ, Kurulum ve Çözüm. Ekran görüntüsünde Akış Analizi şablonunun Geometri, Ağ, Kurulum ve Çözüm satırları **Paylaş** kutusu alır; Sonuçlar ve Dış Veri yalnız **Veri aktar** kutusu alır.

![Paylaş kutuları ve ipucu](shots/03_birakma_hedefi_paylas.png)

### Yöntem 3. Veri aktarımı: sistemi "Veri aktar" kutusuna bırakmak

**Ne işe yarar.** Yeni sistem, kaynak hücrenin çıktısını girdi olarak alır. Örneğin bir çözüm sonucunu yeni bir sonuç görüntüleme sistemine beslemek için kullanılır. Yeni sistemde kaynağın üstündeki hücreler oluşturulmaz; alıcı hücre sistemin ilk hücresi olur.

**Arayüzde nasıl yapılır.**

1. Araç Kutusu'ndan şablonu sürükleyin.
2. Bırakma hedefleri belirince hücrenin **sağındaki** **Veri aktar** kutusunun üzerine gelin. İpucu "A4'ten F5'e veri aktar" gibi yazar.
3. Fareyi bırakın.

Alıcı hücre, şablonda kaynağın bağlanabileceği ilk hücredir. Kaynağın tipinden farklı tip tercih edilir. Örneğin Ağ hücresinden Kurulum şablonuna aktarılırsa yeni sistem Kurulum hücresiyle başlar.

**Şemada nasıl görünür.** Kaynak satırının sağından hedef satırın soluna dirsekli bir çizgi çekilir. Kaynak tarafında yuvarlak uç, hedef tarafında ok bulunur.

**Geçerli hücre tipleri.** Kaynağın çıktısının akabildiği hücre tipleri (tablo 2) ve motorun kabul ettiği veri.

**Paylaş ile arasındaki fark.** Aynı tipteki hücreye bırakılırsa **Paylaş** kutusu kullanılır. Bir sonraki tipe bırakılırsa **Veri aktar** kutusu kullanılır. Hangi kutuya bıraktığınız bağ türünü belirler.

![Veri aktar kutuları ve ipucu](shots/04_birakma_hedefi_aktar.png)

### Yöntem 4. Hücreden hücreye sürükleme

**Ne işe yarar.** Var olan iki sistem arasında bağlantıyı hızlıca kurar. İki sonuç hücresi arasında karşılaştırma için de kullanılır.

**Arayüzde nasıl yapılır.**

1. Kaynak hücrenin satırında farenin sol tuşuna basın ve sürükleyin. Satırın herhangi bir yeri kullanılabilir.
2. Geçerli hedef hücreler yeşille vurgulanır. İmleç bir hedefin üzerindeyken durum çubuğu bağlanabilirliği ya da reddetme nedenini yazar.
3. Fareyi hedefte bırakın. Bağ türü kendiliğinden seçilir:
   - Aynı tipteki Geometri, Ağ veya Kurulum hücreleri için önce paylaşım denenir.
   - Diğer hücreler için önce veri aktarımı denenir.
4. Vazgeçmek için **Esc** tuşuna basın.

**Şemada nasıl görünür.** Sürükleme sırasında kesikli bir çizgi görünür. Bağ oluştuktan sonra paylaşımsa kare uçlu, veri aktarımıysa yuvarlak uçlu çizgi olur.

**Geçerli hücre tipleri.** Tablo 2. Ekran görüntüsünde Sonuçlar hücresinden başka bir sistemin Sonuçlar hücresine bağ örneği görülür.

![Sonuçlar arasında sürükleme](shots/05_hucreden_hucreye.png)

### Yöntem 5. Sağ tık: Yeni Sisteme Veri Aktar ve Yeniden Veri Al

**Ne işe yarar.** Bir hücreden doğrudan yeni bir sistem kurar. Bu menü, sürükleme yapmadan zincir oluşturmanın kısa yoludur.

**Arayüzde nasıl yapılır.**

- **Yeni Sisteme Veri Aktar ▸** şablon: Seçili hücreden akabilen yeni bir sistem oluşturur. Hedefte uygun alıcı hücre varsa veri aktarımı, yoksa paylaşım kurulur.
- **Yeniden Veri Al ▸** şablon: Yeni sistemin, seçili hücreye veri verebilen son hücresini bağlar. Yön ters çevrilmiş olur.

Menüde yalnız uygun şablonlar listelenir. Uygun şablon yoksa alt menü devre dışı görünür.

**Şemada nasıl görünür.** Oluşan bağ, Yöntem 2 veya 3'teki gibi görünür.

**Geçerli hücre tipleri.** Tablo 2.

![Hücre sağ tık menüsü](shots/10_hucre_sag_tik.png)

![Yeni Sisteme Veri Aktar alt menüsü](shots/11_yeni_sisteme_veri_aktar.png)

### Yöntem 6. Sistemi çoğalt (Çoğalt)

**Ne işe yarar.** Bir analizin varyantını oluşturmak için sistemi kopyalar. Kopya bağımsızdır, ama paylaşılan üst hücreleri paylaşılmaya devam eder.

**Arayüzde nasıl yapılır.** Sistem başlığına sağ tıklayın, **Çoğalt** seçin.

**Şemada nasıl görünür.** Yeni bir sistem bloğu çıkar. Başlığı **Kopya - <özgün başlık>** olur. Kopyanın kendi hücreleri, özgün sistemin ayarlarıyla oluşturulur ve güncellenmesi gerekir. Dışarıdan gelen veri aktarımları da kopyalanır.

**Geçerli hücre tipleri.** Sistemin tüm hücreleri için geçerlidir.

### Yöntem 7. Parametre bağlantısı

**Ne işe yarar.** Bir hücrenin girdi ve çıktı parametrelerini Parametre Kümesi'nde toplar. Böylece değerler tasarım noktalarında ve türetilmiş ifadelerde kullanılabilir.

**Arayüzde nasıl yapılır.**

1. Hücreye sağ tıklayın, **Parametreleri Yönet…** seçin.
2. Açılan listede açmak istediğiniz parametrelerin **Aç** kutusunu işaretleyin. Ad sütunu düzenlenebilir.
3. **Uygula**'ya basın. Parametreler P1, P2... olarak numaralanır.
4. Parametre Kümesi'ni **Görünüm ▸ Parametre Kümesi** ya da şeritteki **Parametre Kümesi** düğmesiyle açın.
5. Türetilmiş bir parametre için **Türetilmiş Parametre Ekle…** düğmesini kullanın. İfade, P-numaralarını ve `+ - * / ** ( )`, `sqrt`, `sin`, `cos`, `exp`, `log`, `pi` gibi işleçleri kullanabilir (ör. `P1/P2`).
6. Parametreyi kaldırmak için Parametre Kümesi'nde satırı seçip **Parametreyi Kaldır**'a basın.

Girdi parametresinin değeri Parametre Kümesi'nde değiştirilir. Bu değişiklik geçerli tasarım noktası DP0'ı etkiler.

**Şemada nasıl görünür.** Sistemin "Parametreler" satırından Parametre Kümesi çubuğuna bir çizgi çıkar. Sistem tarafındaki ok, sistemin girdi parametresi olduğunu; çubuk tarafındaki ok, çıktı parametresi olduğunu gösterir.

**Geçerli hücre tipleri.** Motorun parametre bildirdiği tüm hücreler. Motor parametre bildirmemişse listede "yok" yazar.

![Parametre Kümesi ve tasarım noktaları tablosu](shots/06_parametreler_dp.png)

### Yöntem 8. Tasarım noktaları tablosu

**Ne işe yarar.** Aynı şemayı farklı parametre değerleriyle birden çok kez çalıştırır. DP0 geçerli tasarım noktasıdır. DP1, DP2... ek noktalardır.

**Arayüzde nasıl yapılır.**

1. Parametre Kümesi sekmesini açın.
2. **Tasarım Noktaları Tablosu** bölümünde:
   - **Ekle**: Yeni bir nokta ekler.
   - **Çoğalt** / **Sil**: Seçili noktayı kopyalar veya siler.
   - **Geçerli Yap**: Seçili noktanın girdi değerlerini DP0'a kopyalayarak onu geçerli yapar.
   - **Veriyi sakla** kutusu: İşaretli noktanın hesap dosyaları silinmez.
3. Girdi değerlerini P sütunlarında düzenleyin.
4. **Seçili DP'leri Güncelle** ya da **Tümünü Güncelle** düğmesine basın. Tüm noktalar için **Araçlar ▸ Tüm Tasarım Noktalarını Güncelle** de kullanılabilir.
5. Güncelleme bitince çıktı sütunları (ör. P5 Basınç düşümü) dolar.

Bir yapısal değişiklik ya da ayar değişikliği tüm noktaları **Güncellenmeli** durumuna getirir. Parametre değeri değişikliği yalnız DP0'ı etkiler.

**Şemada nasıl görünür.** Tasarım noktaları şemada ayrı bir blok değildir. Sonuçları Parametre Kümesi tablosunda izlenir.

**Geçerli hücre tipleri.** Parametre Kümesi'ne bağlı tüm hücreler.

### Yöntem 9. Dış Veri ve dosya içe aktarma

**Ne işe yarar.** Hazır bir geometri ya da ağ dosyasını, sisteme üst hücre olarak bağlar. Böylece analiz dosyadan başlar.

**Arayüzde nasıl yapılır.**

1. Araç Kutusu'nda **Bileşen Sistemleri ▸ Dış Veri**'yi şemaya sürükleyin.
2. Dış Veri hücresine çift tıklayın. Açılan menüden seçin:
   - **Dosya seç (STEP / .pcad / .msh)…**
   - **polyMesh / OpenFOAM vaka dizini seç…**
3. Dış Veri hücresinden Geometri, Ağ veya Kurulum hücresine veri aktarın (Yöntem 3 veya 4).
4. Mevcut bir Geometri, Ağ veya Kurulum hücresinin kaynağını değiştirmek için hücreye sağ tıklayın ve **Değiştir ▸ Dış Veri** seçin. Hücrenin üst hücreleri sistemden çıkarılır.

Dosya türü ve kabul eden hücre:

| Dosya | Çıktı anahtarı | Kabul eden hücre |
|---|---|---|
| .step, .stp | step | Geometri, Ağ |
| .pcad | pcad | Geometri |
| .msh | fluent_msh | Ağ, Kurulum |
| polyMesh veya OpenFOAM vaka dizini | foam_case | Ağ, Kurulum |

Vaka dizini varsayılan olarak kopyalanır.

**Şemada nasıl görünür.** Dış Veri bloğu tek hücreli bir sistemdir. Dış Veri'den çıkan çizgi kaynak tarafında yuvarlak uçla başlar ve hedefte okla biter.

**Geçerli hücre tipleri.** Geometri, Ağ, Kurulum.

![Dış Veri sistemi bir Ağ sistemine bağlı](shots/02_sema.png)

### Yöntem 10. Dallanma ve çoklu kaynak

**Ne işe yarar.** Bir kaynaktan birden çok analiz beslemek (dallanma), ya da bir hücreye birden çok kaynak bağlamak (ör. iki sonucu karşılaştırmak).

**Arayüzde nasıl yapılır.**

- Dallanma: Aynı kaynak hücreden her hedef için ayrı bağlantı kurun (Yöntem 3 veya 4'ü tekrarlayın).
- Çoklu kaynak: Kurulum ve Sonuçlar hücreleri birden çok kaynak kabul eder. Örneğin iki Çözüm sonucunu bir Sonuçlar hücresine bağlayarak karşılaştırın.
- Diğer hücreler tek kaynaklıdır. Bir hücrenin sistemdeki bir önceki hücresi de (örtük bağ) bir kaynak sayılır. Dolayısıyla tek kaynaklı bir hücreye ikinci bir kaynak bağlanamaz.

**Şemada nasıl görünür.** Her bağlantı ayrı bir çizgidir.

**Geçerli hücre tipleri.** Tablo 2 ve kaynak sayısı kuralları.

![Sonuçlar hücreleri arasında karşılaştırma](shots/05_hucreden_hucreye.png)

### Yöntem 11. Tasarım keşfi bağlantısı (DOE, Doğrudan Optimizasyon)

**Ne işe yarar.** Deney tasarımı (DOE) ya da doğrudan optimizasyon çalıştırarak Parametre Kümesi'ndeki girdi değerlerini sistematik olarak değiştirir.

**Arayüzde nasıl yapılır.**

1. Araç Kutusu'nda **Tasarım Keşfi ▸ Deney Tasarımı (DOE)** ya da **Doğrudan Optimizasyon**'u şemaya sürükleyin ya da çift tıklayın.
2. Parametre Kümesi'nden bu hücreye **dx** bağı otomatik kurulur.
3. Hücreye çift tıklayın. Açılan sekmede:
   - DOE için: girdi aralıkları, yöntem (Tam faktöriyel, Latin hiperküp, Merkez-kompozit), örnek sayısı ve tohum ayarlanır. **Ayarları Uygula**, **Noktaları Üret** ya da **DOE'yi Güncelle** düğmeleriyle devam edilir.
   - Optimizasyon için: amaç parametresi, hedef (en küçükle / en büyükle), yöntem, değerlendirme sayısı ve tasarım değişkenleri ayarlanır. **Çalıştır** ve **Durdur** düğmeleri vardır.

Tasarım keşfi hücreleri Proje Güncelle ile çalışmaz. DOE veya Optimizasyon hücresi kendi düğmesiyle ayrıca çalıştırılır.

**Şemada nasıl görünür.** Parametre Kümesi çubuğunun altından DOE veya Optimizasyon hücresinin sol kenarına inen yuvarlak uçlu ok.

**Geçerli hücre tipleri.** Yalnız Parametre Kümesi'nden DOE ve Optimizasyon hücresine.

![DOE ayarları ve noktalar](shots/07_doe.png)

![Doğrudan optimizasyon ayarları](shots/08_optimizasyon.png)

![Parametre Kümesi'ne bağlı DOE ve Optimizasyon](shots/09_sema_dx.png)

### Yöntem 12. Silme, değiştirme, sıfırlama ve yeniden adlandırma

**Ne işe yarar.** Yanlış ya da artık gerekmeyen bağı, sistemi veya hücre ayarlarını düzeltir.

**Arayüzde nasıl yapılır.**

- **Bağlantıyı silmek**: Hücreye sağ tıklayın ve **Bağlantıyı Sil** seçin. Hücrenin birden çok bağlantısı varsa alt menüden birini seçersiniz. Bağlantı çizgisine tıklayıp **Delete** de kullanılabilir.
- **Paylaşımı silmek**: Paylaşılan hücreye sağ tıklayıp **Bağlantıyı Sil** seçin. Paylaşan sistem, paylaşılan hücreler yerine ayarları kopyalanmış kendi hücrelerini alır.
- **Sistemi silmek**: Sistem başlığına sağ tıklayıp **Sil** seçin, ya da sistemi seçip **Delete** tuşuna basın. Onay istenir. Silinen sistemin paylaşılan hücreleri, onları paylaşan ilk sisteme geçer. Paylaşılmayan hücreler ve parametreler silinir. Sistemler yeniden harflenir.
- **Sıfırlamak**: Hücreye sağ tıklayın ve **Sıfırla** seçin. Hücrenin ayarları ve çıktıları silinir, parametreleri korunur.
- **Yeniden adlandırmak**: Sistem başlığına sağ tıklayın ve **Yeniden Adlandır** seçin, ya da başlığa çift tıklayın.

![Hücre menüsünde Sıfırla, Bağlantıyı Sil ve Değiştir](shots/10_hucre_sag_tik.png)

### Yöntem 13. Güncelleme ve yenileme

**Ne işe yarar.** Değişen girdilerin sonuçlarını yeniden hesaplar ya da yalnız veri aktarımını yapar.

**Arayüzde nasıl yapılır.**

| İşlem | Nerede | Ne yapar |
|---|---|---|
| Güncelle | Hücre sağ tık menüsü | Önce üst hücreleri, sonra seçili hücreyi hesaplar. |
| Yenile | Hücre sağ tık menüsü | Yalnız veri aktarımı yapar; hesap yapmaz. |
| Sistemi Güncelle | Sistem başlığı sağ tık menüsü | Sistemin güncel olmayan hücrelerini hesaplar. |
| Proje Güncelle (F5) | Araçlar menüsü, şerit (Proje sekmesi), boş alan sağ tık | Güncel olmayan tüm hücreleri hesaplar. Tasarım keşfi hücreleri bu işlemde çalışmaz. |
| Projeyi Yenile (F6) | Araçlar menüsü, şerit (Proje sekmesi) | Üst verisi değişen hücrelere veri aktarır. |
| Tüm Tasarım Noktalarını Güncelle | Araçlar menüsü, şerit (Proje sekmesi), Parametre Kümesi | Tasarım noktalarını hesaplar. |
| Durdur | Araçlar menüsü, şerit (Proje sekmesi), İlerleme paneli | Çalışan hücreyi "Kesildi" yapar. Kalan hücreler değişmez. |

Güncelleme sürerken şema değiştirilemez. Önce durdurun.

![Ana araç çubuğu ve İlerleme paneli](shots/01_ana_pencere.png)

### Yöntem 14. Betik ve günlük

**Ne işe yarar.** Şemadaki her işlem bir Python satırı olarak günlüğe yazılır. Bu günlük, aynı işlemleri başsız (batch) olarak yeniden çalıştırmak için kullanılır.

**Arayüzde nasıl yapılır.**

- **Araçlar ▸ Günlüğü Kaydet…**: Günlüğü bir `.py` dosyasına kaydeder.
- Proje kaydedildiğinde günlük `<proje>_files/journal.py` olarak da yazılır.
- **Araçlar ▸ Betik Çalıştır…**: Bir betiği arayüz içinde çalıştırır.
- Komut satırında: `python run_workbench.py -B -R betik.py proje.wbpj`

Günlük satırı örneği:

```python
sysB = wb.add_system('mesh', pos=(300, 0), transfer_from='A2')
```

Betik ad alanında `wb` (proje), `updater`, `update_project()`, `update_cell(uid)`, `update_system(sid)`, `refresh_project()`, `update_design_points(names)`, `set_parameter(pid, value)`, `save(path)`, `archive(path)`, `run_doe(uid)`, `run_optimization(uid)` bulunur.

**Şemada nasıl görünür.** Günlük şemada bir şey göstermez.

### Yöntem 15. Arşivleme

**Ne işe yarar.** Projeyi, `_files` klasörüyle birlikte tek bir dosyada taşır.

**Arayüzde nasıl yapılır.**

- **Dosya ▸ Arşivle…**: Projeyi `.wbpz` dosyası olarak kaydeder. Proje önceden kaydedilmiş olmalıdır.
- **Dosya ▸ Arşivden Aç…**: Arşivi bir hedef klasöre açar.
- Komut satırında `python run_workbench.py proje.wbpz` yazıldığında arşiv, dosyanın yanındaki `proje` klasörüne açılır.

`.wbpz` dosyası, `.wbpj` dosyası ile `_files` klasörünün zip hâlidir.

---

## 4. Hangi yöntemi ne zaman kullanmalı?

| Yapmak istediğiniz | Yöntem |
|---|---|
| Bağımsız yeni bir analiz başlatmak | 1 |
| Aynı geometri ve ağı iki analizde ortak kullanmak | 2 (Paylaşım) |
| Bir sistemin çıktısını farklı tipte yeni bir sisteme beslemek | 3 (Veri aktarımı) |
| İki mevcut sistemi hızlıca bağlamak | 4 |
| Bir hücreden doğrudan yeni sistem kurmak | 5 |
| Bir analizin varyantını kopyalamak | 6 |
| Hücre parametrelerini tasarım noktalarında değiştirmek | 7, 8 |
| Hazır bir STEP, .pcad, .msh dosyası ya da vaka dizinini kullanmak | 9 |
| Bir kaynaktan birden çok analiz beslemek, ya da iki sonucu karşılaştırmak | 10 |
| Parametre taraması (DOE) ya da optimizasyon yapmak | 11 |
| Bir bağlantıyı, sistemi ya da hücre ayarlarını kaldırmak veya değiştirmek | 12 |
| Güncel olmayan hücreleri hesaplamak, yalnız veri aktarmak | 13 |
| İşlemleri betik olarak tekrar çalıştırmak | 14 |
| Projeyi tek dosya olarak taşımak | 15 |

## 5. Bağlantı kurulamadığında

Sürükleme sırasında durum çubuğu nedeni yazar. Sık karşılaşılan nedenler:

- **"Aynı sistem içinde bağlantı kurulamaz"**: Bir sistemin hücresini aynı sistemin başka hücresine bağlayamazsınız. Sıralama zaten sistemin içinde tanımlıdır.
- **"Döngü oluşur"**: Hedef hücre, kaynağın kendi girdi zincirinde yer alır. Bağlanırsa döngü oluşur.
- **"Hedef hücre tek kaynaklıdır ve zaten bağlı"**: Hedefe ikinci bir kaynak bağlanamaz. Önce mevcut bağı silin (Yöntem 12).
- **"Hedef motor bu veriyi kabul etmiyor"**: Örneğin .pcad dosyasını Ağ hücresine bağlamak. Dosyayı önce Geometri hücresine bağlayın.
- **"Paylaşım yalnız aynı tipteki hücreler arasında"**: Paylaşım için kaynak ve hedef aynı tipte olmalıdır. Veri aktarımı deneyin.
