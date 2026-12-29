---
name: aj-k-yanma-verimi-co-nox-odunlesimi-nit
description: "Yanma verimi, CO ve UHC: NOx ödünleşimi (nitel; etiket `nox` — yeni etiket önerisi). Yanma verimi düşük ya da CO/UHC yüksek çıktığında nedenini (ikincil bölgede erken söndürme, kısa kalış süresi, fakir ya da aşırı zengin birincil bölge, duvar filmi, zayıf sprey) kanıtla ayırır ve düzeltme önerir; NO"
---

# Yanma verimi, CO ve UHC — NOx ödünleşimi (nitel; etiket `nox` — yeni etiket önerisi)

Mimari: aerojet · Grup: kok-neden / belirti. Aynı konunun diğer parçaları: `aj-k-yanma-verimi-co-belirti-tanimi`, `aj-k-yanma-verimi-co-kanit-tablosu`, `aj-k-yanma-verimi-co-fiziksel-mekanizma`, `aj-k-yanma-verimi-co-aday-tasarim-degis`, `aj-k-yanma-verimi-co-sik-akil-yurutme-h`, `aj-k-yanma-verimi-co-kisa-ornek-ogretic`.

- Bu CFD modelinde NOx **hesaplanamaz** (mekanizmada azot oksit yok). Sayı verme.
- Eğilim: ısıl NOx birincil bölge sıcaklığı (stokiyometriye yakın φ), kalış süresi ve basınçla artar.
  Vekil göstergeler: `aerojet_ister_analiz` → `T_pz_K`, `phi_pz`; CFD'de `h06` T_maks ve h12 kalış süresi.
- CO'yu düşüren hemen her değişiklik (daha sıcak, daha uzun) NOx eğilimini artırır; öneride bunu yaz.

### Doğrulama ölçüsü
`h09.yanma_verimi_%` ≥ 99, `h09.EI_CO_g_kg` düşmüş, `h09.yakıt_kapanması` 0.9–1.1;
bozulmaması gerekenler: `h09.PF`, `liner` → `maks_K`, `h06.karar`.
