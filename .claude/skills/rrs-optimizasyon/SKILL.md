---
name: rrs-optimizasyon
description: Swirler tasarım parametrelerini (kanat açıları, kanal yükseklikleri vb.) analitik model ya da CFD zinciriyle değerlendirerek Latin hiperküp + RBF vekil model + diferansiyel evrim ile optimize eder. Parametre değerleri ajan tarafından değil algoritma tarafından seçilir.
---

# Optimizasyon

## Problem dosyası

Örnek: `rrs_ajan/ornekler/optimizasyon_problem_ornek.json`.

```json
{
  "degiskenler": [{"ad": "prim_angle", "alt": 30, "ust": 60, "kaynak": "kullanici:..."}],
  "amac": {"metrik": "dp_req", "yon": "min"},
  "kisitlar": [{"metrik": "S_mw", "alt": 0.6, "ust": 2.0}, {"metrik": "req_all_ok", "alt": 1}],
  "degerlendirici": "analitik",
  "butce": 30, "baslangic_ornek": 10, "tohum": 1
}
```

- Değişken adları Swirler Designer parametreleridir (`bilesenler/swirler/swirler/params.py`).
- `alt` / `ust` verilmezse ParamSpec sınırları kullanılır (çok geniştir; çoğu aday geometrik olarak geçersiz olur).
  Aralığı kullanıcıya sor ya da ister / kural değerlerinden türet; aralık uçlarını kendin uydurma.
- Kısıt sınırları isterlerden alınmalı (örn. swirl bandı `S_min`/`S_max`).
- `degerlendirici: "cfd"` her aday için çiz → ağ → soğuk CFD → değerlendir zincirini çalıştırır; metrik adları
  `cfd_*`. Saatler sürebilir; önce analitik optimizasyonla aralığı daralt.

## Komut

```
cd rrs_ajan
python -m rrs optimize --calisma <c> --isterler isterler.json --problem problem.json
```

Çıktılar (`<c>/06_optimizasyon/`): `gecmis.json` (tüm adaylar), `en_iyi/tasarim.json`, `en_iyi/defter.json`
(kaynak `optimizasyon:`).

## Sonra

En iyi tasarımı doğrula ve zinciri onunla sürdür:

```
python -m rrs hesapla --calisma <c> --tasarim <c>/06_optimizasyon/en_iyi/tasarim.json
python -m rrs ciz --calisma <c>_opt --tasarim <c>/06_optimizasyon/en_iyi/tasarim.json
```

Uygun aday yoksa (`ihlal` > 0) kısıtları gevşetmeyi kendin önerme; ihlal edilen kısıtı ve en yakın adayın
değerini kullanıcıya göster.
