---
name: aj-k-yanma-verimi-co-kisa-ornek-ogretic
description: "Yanma verimi, CO ve UHC: Kısa örnek (öğretici; sayılar gerçek tur sonucu değildir). Yanma verimi düşük ya da CO/UHC yüksek çıktığında nedenini (ikincil bölgede erken söndürme, kısa kalış süresi, fakir ya da aşırı zengin birincil bölge, duvar filmi, zayıf sprey) kanıtla ayırır ve düzeltme önerir; NOx"
---

# Yanma verimi, CO ve UHC — Kısa örnek (öğretici; sayılar gerçek tur sonucu değildir)

Mimari: aerojet · Grup: kok-neden / belirti. Aynı konunun diğer parçaları: `aj-k-yanma-verimi-co-belirti-tanimi`, `aj-k-yanma-verimi-co-kanit-tablosu`, `aj-k-yanma-verimi-co-fiziksel-mekanizma`, `aj-k-yanma-verimi-co-aday-tasarim-degis`, `aj-k-yanma-verimi-co-nox-odunlesimi-nit`, `aj-k-yanma-verimi-co-sik-akil-yurutme-h`.

> `tani_ozeti("Ö-33")`: kapı geçti (`yakıt_kapanması` 1.02). `h09.yanma_verimi_%` 96.8, `EI_CO_g_kg` 118.
> `h01.ikincil_payı_%` 31 (önceki turda 23; `karsilastir`). `h07.fi_x0-30_kütle_ort` 1.1, `h06` alev birincil bölgede.
> `ozet("Ö-33","h12")`: birincil kalış süresi önceki turla aynı.
> Adaylar: (1) ikincil bölgeye fazla hava, CO donuyor — pay artışı + olağan PZ; (2) kalış süresi — değişmemiş, zayıf;
> (3) fakir PZ — φ 1.1, elendi.
> Kök neden: `co`. Öneri: ikincil sıra çapını küçült, farkı seyreltmeye ver (iki ölçü).
> Doğrulama: verim ≥ 99, EI_CO düşer; risk: PF ve liner `maks_K` izlenir, NOx eğilimi artar (hesaplanamaz).
