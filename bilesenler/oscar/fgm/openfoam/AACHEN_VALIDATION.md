# sprayFGMFoam / Aachen bomb doğrulama kaydı

22 Ekim 2026; OpenCFD OpenFOAM v2412, WSL Ubuntu 24.04. Test edilen solver
sabit ağlı, geçici PIMPLE `sprayFGMFoam`; ortak sprey kütüphanesi
`libfgmLagrangian.so` artık kararlı ve geçici izleme modlarını destekliyor.

| Kontrol | Sonuç |
|---|---|
| Solver ve ortak kütüphaneler | Derlendi |
| Mevcut SIMPLE sprey kontrollü kaynak testi | Geçti |
| Özgün 168100 hücreli Aachen ağı | Mesh OK |
| 3630 hücreli entegrasyon ağı | Mesh OK |
| Cantera mekanizma dönüşümü | 5 tür, 1 reaksiyon; mertebeler C7H16=0.25, O2=1.5 |
| Taşıma verisi eklenirken korunması gereken kimya/entalpi | 12 termokimyasal durumda aynı |
| Laminer manifold | 7/7 Z noktasında counterflow çözümü |
| Seri geçici enjeksiyon | 100 µs, 40 zaman adımı, 40 bulut ilerletmesi |
| İki MPI işlemcisi + reconstructPar | 25 µs, 10 zaman adımı |
| Yazılmış gaz ve parcel alanlarından yeniden başlatma | 100 → 125 µs, 10 ek adım |
| Bağımsız SciPy tablo sorgusu | T, rho ve normalize koordinatlar geçti |
| Gaz/parcel kütle bilançosu ve kaynak ağırlıkları | Seri, paralel ve yeniden başlatmada geçti |

## Seri 100 µs sonuçları

- Enjekte edilen kütle: 4.10937124649×10⁻⁷ kg.
- Bulutta kalan sıvı: 3.37166286213×10⁻⁷ kg.
- Buharlaşan kütle: 7.3770838436×10⁻⁸ kg.
- Gaz kütle artışı: 7.37708384925×10⁻⁸ kg.
- Gaz kütle bilançosu farkı: 5.65×10⁻¹⁷ kg.
- Hücre sıcaklıkları: 592.670–800.0005 K.
- Hücre basınçları: 4.93915–5.01768 MPa.
- Maksimum entalpi tablo artığı: 4.75×10⁻⁸ J/kg.
- Maksimum fiziksel C tablo artığı: 1.54×10⁻¹³.
- Maksimum tür toplamı hatası: 9.29×10⁻¹³.

Paralel 25 µs testinde gaz kütle bilançosu farkı 4.34×10⁻¹⁵ kg;
yeniden başlatılmış 125 µs sonucunda 1.26×10⁻¹⁶ kg oldu. Her koşuda
enjekte edilen kütle, kalan sıvı ve buharlaşan kütle toplamıyla uyuştu.
Karşılaştırmalar son yazılan zamana aittir; bütün zaman geçmişinin maksimumları
olarak okunmamalıdır. Basınç kaynaklı sınırlama testlerde aşılmadı.

`check_aachen.py` gerçek yazılmış alanları okur; normalizasyon için 128 hücreyi,
T/rho için tüm hücreleri bağımsız SciPy interpolasyonuyla karşılaştırır.
Kütle bilançosu bütün kapalı hacim üzerinden hesaplanır. Bulutun PIMPLE dış
düzelticilerinde yanlışlıkla tekrar ilerletilmediği ayrıca sayılarak doğrulanır.

## Dosyalar ve yeniden kontrol

- `log.transientSprayBuild`
- `tests/log.aachenSmoke`, `tests/log.aachenParallel`, `tests/log.aachenRestart`
- `tests/aachen_results.json`, `tests/aachen_parallel_results.json`, `tests/aachen_restart_results.json`
- `tests/aachen_mechanism_results.json`
- `tutorials/aachenBombFGM/log.checkMesh`

Proje kökünden örnek kontrol:

```powershell
.venv\Scripts\python.exe openfoam/tests/check_aachen.py openfoam/tests/aachenBombSmoke openfoam/tests/log.aachenSmoke openfoam/tests/aachen_results.json
```

## Sınırlar

Teslim edilen tutorial özgün 168100 hücreli ağı ve 10 ms bitiş ayarını korur;
bu ağda tam 10 ms çözüm çalıştırılıp doğrulanmadı. CFD entegrasyon testleri
3630 hücreli ayrı kopyalarda yapıldı. Tutuşma gecikmesi, tam sprey yanması,
penetrasyon ve deneysel karşılaştırma bu kaydın kapsamı dışındadır.
Tek basınçlı FGM tablosu, basıncın 5 MPa'dan ±%5 uzaklaşmasını reddeder.
Güçlü yanmayla bu aralığın dışına çıkılması daha geniş bir basınç tablosu
gerektirebilir; yalnız kontrol eşiğinin gevşetilmesi fiziksel doğrulama değildir.
