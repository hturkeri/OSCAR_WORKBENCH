---
name: aj-d-revizyon-kaydetme-sik-yapilan-hatala
description: "Revizyon kaydetme ve STEP dışa aktarma: Sık yapılan hatalar. Değiştirilmiş yanma odası modelini orijinalin üzerine yazmadan yeni revizyon .mitcad olarak kaydeder ve CFD akış hacmi (CC gövdesi) ile donanım gövdelerini adlandırılmış yüzlerle STEP olarak dışa aktarır; kullanıcı onayından sonra kullan."
---

# Revizyon kaydetme ve STEP dışa aktarma — Sık yapılan hatalar

Mimari: aerojet · Grup: degisiklik / cad-degisiklik. Aynı konunun diğer parçaları: `aj-d-revizyon-kaydetme-amac`, `aj-d-revizyon-kaydetme-adlandirma`, `aj-d-revizyon-kaydetme-adimlar`, `aj-d-revizyon-kaydetme-yuz-adlandirma-adl`, `aj-d-revizyon-kaydetme-ornek-ornektir`.

- Yolsuz kaydetmek ya da orijinal yolu vermek.
- "Dosya var" reddini `overwrite: true` ile aşmak. Doğrusu: yeni revizyon numarası.
- `bodies` vermeden dışa aktarıp bütün görünen gövdeleri (liner + akış hacmi üst üste) STEP'e yazmak.
- Hatalı özellik varken dışa aktarmaya çalışmak.
- İzinli klasör dışına yazmaya çalışmak.
- Kaydettikten sonra belgenin artık yeni dosya olduğunu unutmak.
