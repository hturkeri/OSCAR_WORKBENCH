---
name: aj-d-revizyon-kaydetme-amac
description: "Revizyon kaydetme ve STEP dışa aktarma: Amaç. Değiştirilmiş yanma odası modelini orijinalin üzerine yazmadan yeni revizyon .mitcad olarak kaydeder ve CFD akış hacmi (CC gövdesi) ile donanım gövdelerini adlandırılmış yüzlerle STEP olarak dışa aktarır; kullanıcı onayından sonra kullan."
---

# Revizyon kaydetme ve STEP dışa aktarma — Amaç

Mimari: aerojet · Grup: degisiklik / cad-degisiklik. Aynı konunun diğer parçaları: `aj-d-revizyon-kaydetme-adlandirma`, `aj-d-revizyon-kaydetme-adimlar`, `aj-d-revizyon-kaydetme-yuz-adlandirma-adl`, `aj-d-revizyon-kaydetme-sik-yapilan-hatala`, `aj-d-revizyon-kaydetme-ornek-ornektir`.

> **Araç notu (kit):** Bu metinde geçen `python -m combustor <komut> ...` komutları ajan tarafından `yanma-hesap_combustor` aracıyla çalıştırılır: `{"komut": "run", "argumanlar": ["requirements/<ad>.json", "-o", "runs/<ad>"]}`. Araç yoksa ya da hata verirse formülü koda dökme; dur ve bildir.

Doğrulanmış bir değişikliği kalıcı hale getirmek: yeni revizyon dosyası, CFD için akış sektörü STEP'i ve
yapısal/imalat için donanım STEP'i. Hiçbir orijinal dosyanın üzerine yazılmaz.

### Girdiler
- Hatasız (`timeline` temiz), kural ve kesit denetiminden geçmiş açık belge.
- Yeni revizyon numarası (kullanıcıdan ya da dizindeki en büyük numara + 1).
- Çıktı klasörü: MitCad'in izin verdiği klasörlerden biri (`document_list` → `folders`).
