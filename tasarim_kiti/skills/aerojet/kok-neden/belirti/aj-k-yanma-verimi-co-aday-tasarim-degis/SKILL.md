---
name: aj-k-yanma-verimi-co-aday-tasarim-degis
description: "Yanma verimi, CO ve UHC: Aday tasarım değişiklikleri. Yanma verimi düşük ya da CO/UHC yüksek çıktığında nedenini (ikincil bölgede erken söndürme, kısa kalış süresi, fakir ya da aşırı zengin birincil bölge, duvar filmi, zayıf sprey) kanıtla ayırır ve düzeltme önerir; NOx eğilimini ödünleşim olarak iz"
---

# Yanma verimi, CO ve UHC — Aday tasarım değişiklikleri

Mimari: aerojet · Grup: kok-neden / belirti. Aynı konunun diğer parçaları: `aj-k-yanma-verimi-co-belirti-tanimi`, `aj-k-yanma-verimi-co-kanit-tablosu`, `aj-k-yanma-verimi-co-fiziksel-mekanizma`, `aj-k-yanma-verimi-co-nox-odunlesimi-nit`, `aj-k-yanma-verimi-co-sik-akil-yurutme-h`, `aj-k-yanma-verimi-co-kisa-ornek-ogretic`.

| Değişiklik | Beklenen yön | Yan etki / ödünleşim |
|---|---|---|
| İkincil delik payını azalt, seyreltmeye kaydır | ikincil bölge sıcak kalır, CO ↓ | PZ/ikincil sıcaklığı ↑ → NOx eğilimi ↑, liner sıcaklığı ↑ |
| İkincil sırayı aşağı akışa al (`delik_kaydir`, `dx` > 0) | CO için süre ↑ | seyreltme karışma boyu kısalır → OTDF ↑ |
| Swirler payını azalt (PZ fakirse) | PZ φ ↑, alev öne gelir | zengin tarafa kaçarsa is/CO; **yön: daha az swirler havası → daha zengin PZ** |
| Swirler payını artır (PZ aşırı zenginse) | PZ φ ↓, CO ↓ | LBO payı azalır; **yön: daha çok swirler havası → daha fakir PZ** |
| Birincil bölge hacmini/boyunu artır | kalış süresi ↑ | boy, ağırlık, soğutulacak alan ↑, NOx eğilimi ↑ |
| Duvar soğutma havasını azalt ya da efüzyona çevir | film içinde donma ↓ | metal sıcaklığı ↑ |
| Atomizasyonu iyileştir (enjektör, hava hızı) | buharlaşma ↑, UHC ↓ | enjektör basıncı; alev öne gelir, kubbe ısınır |

Büyüklük tahmini için: `hava_dagilimi(kayit, hedef_pz_hava=...)` → `tasarim` (birinci sıra alan/çap oranı, doğrusal
ilk tahmin) ve `aerojet_ister_analiz` → `phi_pz`, `verim`, `EI_CO`.
