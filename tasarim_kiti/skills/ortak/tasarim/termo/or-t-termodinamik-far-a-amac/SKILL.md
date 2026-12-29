---
name: or-t-termodinamik-far-a-amac
description: "Termodinamik: FAR ve alev sıcaklığı: Amaç. Stokiyometrik yakıt/hava oranı, T4'ten toplam FAR, eşdeğerlik oranı ve adyabatik (ayrışmalı ya da ayrışmasız) alev sıcaklığı gerektiğinde kullan."
---

# Termodinamik: FAR ve alev sıcaklığı — Amaç

Mimari: ortak · Grup: tasarim / termo. Aynı konunun diğer parçaları: `or-t-termodinamik-far-a-girdiler-si`, `or-t-termodinamik-far-a-adimlar`, `or-t-termodinamik-far-a-hangi-sayi-hangi-a`, `or-t-termodinamik-far-a-denetimler`, `or-t-termodinamik-far-a-fiziksel-yon-hatir`, `or-t-termodinamik-far-a-ornek-girdiler-yer`.

> **Araç notu (kit):** Bu metinde geçen `python -m combustor <komut> ...` komutları ajan tarafından `yanma-hesap_combustor` aracıyla çalıştırılır: `{"komut": "run", "argumanlar": ["requirements/<ad>.json", "-o", "runs/<ad>"]}`. Araç yoksa ya da hata verirse formülü koda dökme; dur ve bildir.

Yanma odasının enerji dengesini kurmak: istenen çıkış sıcaklığı için gereken yakıt/hava oranı (FAR), eşdeğerlik
oranı (φ = FAR / FAR_st) ve bölgesel alev sıcaklıkları. Bu sayılar hava dağılımının, duvar sıcaklığının ve
emisyon tahminlerinin girdisidir.

### Altın kural
FAR, φ ve sıcaklıkların hepsi araçtan gelir. φ için bölme bile yapma; araç çıktısındaki `phi` / `phi_toplam`
alanını kullan.
