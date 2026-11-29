# T bağlantılı dairesel boru

- Ana boru x=-0.15…0.30 m, yan boru y=0…0.15 m, çaplar 0.02 m.
- Gerçek dairesel kesitli, tek bağlantılı 3B akış hacmi.
- `inlet`: x yönünde 10 m/s hava.
- `outletMain` ve `outletBranch`: 0 Pa gösterge basıncı.
- `walls`: kaymama. SST k-omega; simpleFoam; 500 iterasyon.

OSCAR CFD'de bu klasörü açıp Run Calculation kullanın; komut satırında `Allrun.ps1`.
Orta düzlemde ayrılma/geri dönüş bölgelerini ve iki çıkışın debi paylaşımını inceleyin.
Çıkışlar farklı uzunlukta olduğundan eşit debi dayatılmaz. Toplam çıkış kütlesel
 debisinin girişe yaklaşmasını yakınsama kontrolüne dahil edin.
