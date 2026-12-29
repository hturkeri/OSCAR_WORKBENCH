---
name: or-t-delik-ve-jet-tasar-sektor-periyodikli
description: "Delik ve jet tasarımı: Sektör periyodikliği ve tam sayı delik <!-- kit-ek-2026-12 -->. Liner hava giriş deliklerinin boşaltma katsayısını, toplam alanını, sayısını, çapını, jet nüfuzunu ve karışım aralığını belirlemek ya da mevcut delik sıralarını değerlendirmek gerektiğinde kullan."
---

# Delik ve jet tasarımı — Sektör periyodikliği ve tam sayı delik <!-- kit-ek-2026-12 -->

Mimari: ortak · Grup: tasarim / delik. Aynı konunun diğer parçaları: `or-t-delik-ve-jet-tasar-amac`, `or-t-delik-ve-jet-tasar-girdiler-si`, `or-t-delik-ve-jet-tasar-adimlar`, `or-t-delik-ve-jet-tasar-hangi-sayi-hangi-a`, `or-t-delik-ve-jet-tasar-denetimler-tipik-d`, `or-t-delik-ve-jet-tasar-sik-yapilan-hatala`, `or-t-delik-ve-jet-tasar-fiziksel-yon-hatir`, `or-t-delik-ve-jet-tasar-ornek-girdiler-yer`.

- Her sıradaki delik sayısı enjektör (swirler) sayısının **katı** olmalıdır (8 swirler → 8, 16, 24, 32 …). Aksi halde
  sektörler birbirinin aynı olmaz; 45° sektör CFD'si geçersizleşir ve sıcak şerit dağılımı sektörden sektöre değişir.
- Hesaptan kesirli delik sayısı çıkarsa: önce tam sayıya, sonra enjektör sayısının katına yuvarla; ardından debiyi
  korumak için çapı (toplam etkin alan sabit kalacak şekilde) araçla yeniden hesapla ve köprü kuralını yeniden denetle.
- Çevresel kaydırma yalnız adımın (360/N) katı olmayan miktarda anlamlıdır; adımın tam katı kadar kaydırma geometriyi
  değiştirmez. Etkili en büyük kaydırma yarım adımdır.
- Bir önerinin (ör. çapı büyütmek) **iki yönlü** etkisini birlikte yaz: tek delikte nüfuz d·√J ile artar, ama toplam
  alan büyüyünce liner ΔP ve J düşer. Net etkiyi `sweep`/`tune` ile sayısallaştır; tek yönü yazıp karar verme.
