---
name: rrs-isterler
description: Radyal swirler projesi için aero, mekanik, imalat ve yanma odası isterlerini kullanıcıdan toplar, isterler JSON dosyasını yazar ve doğrular. Eksik değerleri tahmin etmez, kullanıcıya sorar.
---

# İsterler (gereksinimler)

İsterler dosyası tasarımın tek kullanıcı kaynağıdır. Buradaki her sayı defterde `ister:` kaynağıyla görünür.

## Şema

Alanların tam listesi, birimleri ve hangi aşamada zorunlu oldukları kodda tanımlıdır:

```
cd rrs_ajan
python -c "import json; from rrs import isterler; print(json.dumps(isterler.SEMA, indent=1, ensure_ascii=False))"
```

Örnek dosya: `rrs_ajan/ornekler/isterler_ornek.json` (yalnızca biçim örneğidir; değerleri gerçek proje için
kullanıcı onaylamadan kullanma).

Aşamalar:
- `on_tasarim`: çalışma koşulları (P3, T3), ΔP/P3 sınırı ve tasarım hedefi, debi ve toleransı, swirl sayısı
  bandı, primer payı bandı, zarf (D_max, L_max), venturi boğazı alt sınırı, dönüş yönü, imalat yöntemi
  (`eklemeli` / `talasli`), malzeme, başlangıç ön ayarı, kanat tipleri ve sayıları.
- `cfd`: ek olarak liner (D, L) ve plenum (D, L) ölçüleri.
- `reaktif`: ek olarak yakıt türü, yakıt formülü, eşdeğerlik oranı φ, mekanizma.

## Akış

1. Kullanıcının verdiği değerlerle bir `isterler.json` yaz. Verilmeyen alanı **boş bırak**, doldurma.
2. Doğrula:
   ```
   python -m rrs isterler-dogrula --isterler isterler.json --asama on_tasarim
   ```
3. Çıktıdaki `eksik` ve `hatalar` listelerini kullanıcıya sor / bildir. `gecerli: true` olana kadar sonraki
   adıma geçme. CFD öncesi `--asama cfd`, reaktif öncesi `--asama reaktif` ile tekrar doğrula.
4. Kullanıcı bir değeri "sen seç" derse: yine sayı seçme. Ya `kurallar.json` içindeki ilgili kuralın değerini
   (kural kimliğiyle) öner, ya da değişkeni `rrs-optimizasyon` ile aranacak bir aralık olarak tanımla — ve
   aralığın uçlarını kullanıcıya onaylat.

Sıvı yakıt (sprey) reaktif analizi bu sürümde desteklenmez (`cfd-kur` `NotImplementedError` döner);
`yakit_tur: "onkarisik"` (gaz yakıt, ön karışımlı) desteklenir.
