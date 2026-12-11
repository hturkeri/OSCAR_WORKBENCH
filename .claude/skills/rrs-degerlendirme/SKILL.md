---
name: rrs-degerlendirme
description: Tamamlanmış soğuk ya da reaktif CFD vakasından debi, kütle dengesizliği, basınç kaybı, etkin C_d, swirl sayısı, merkez geri dönüş bölgesi ve sıcaklık dağılımını hesaplayıp isterlerle karşılaştırır; gerekirse tasarımı CFD C_d'siyle kalibre eder.
---

# CFD sonuç değerlendirmesi

## Komut

```
cd rrs_ajan
python -m rrs degerlendir --calisma <c> --isterler isterler.json --vaka <c>/04_cfd_soguk
```

Çıktı: `<vaka>/degerlendirme/sonuc.json` ve `defter.json` (kaynak `cfd:`).

Hesaplananlar:
- `rrs_mdot`, `rrs_p` raporlarının son `CFD-05` iterasyon ortalaması → debi, kütle dengesizliği (`CFD-06`),
  ΔP ve ΔP/P3, etkin C_d.
- Kesit düzlemlerinden swirl sayısı (eksenel momentumla tanjansiyel momentum akısı oranı).
- Eksen yakını çizgide negatif eksenel hız → CRZ var mı, başlangıç/bitiş konumu.
- Reaktif: çıkış ortalama sıcaklığı, en yüksek sıcaklık, pattern factor.

## Yorumlama

- Her ister için `ok` alanı. Hepsi `true` ise reaktif adıma ya da rapora geç.
- ΔP ya da debi analitik tahminden sapıyorsa: kalibrasyon.
  ```
  python -m rrs kalibre --calisma <c> --sonuc <vaka>/degerlendirme/sonuc.json --cikti <c>/01b_kalibre/tasarim.json
  python -m rrs hesapla --calisma <c> --tasarim <c>/01b_kalibre/tasarim.json
  ```
  `kalibre`, CFD'den ölçülen etkin C_d'yi iki kademenin C_d'sine yazar (varsayım çıktıda yazılıdır);
  `hesapla` bu C_d ile analitik ΔP ve debiyi yeniden hesaplar. Ardından optimizasyon bu tasarımdan başlatılabilir.
- Swirl sayısı ya da CRZ uygun değilse `rrs-optimizasyon` ile açı / kanal yüksekliği araması tanımla.
- Yakınsama (`CFD-06` kütle dengesizliği) sağlanmadıysa sonuçları "yakınsamamış" diye işaretle; sayıları kesin
  sonuç gibi sunma.
