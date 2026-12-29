---
name: aj-a-canli-gui-izleme-yontem-kullaniciyi
description: "Canlı GUI izleme: Yöntem (kullanıcıyı izleme). Açık MiHAD Workbench penceresini izleme ve sürme; kullanıcının arayüzde yaptığı değişiklikleri olay olarak okuma, ekran görüntüsü alma, düğme, sağ tık menüsü ve iletişim kutularını kullanma."
---

# Canlı GUI izleme — Yöntem (kullanıcıyı izleme)

Mimari: aerojet · Grup: analiz / workbench. Aynı konunun diğer parçaları: `aj-a-canli-gui-izleme-amac`, `aj-a-canli-gui-izleme-iki-yol`, `aj-a-canli-gui-izleme-yontem-pencereyi-s`, `aj-a-canli-gui-izleme-onay-gerektiren`, `aj-a-canli-gui-izleme-sik-hatalar`.

1. `gui_sessions()` → açık pencereler ve `pid`. Yoksa öğrenciden MiHAD'i açmasını iste ya da `open_workbench`.
2. `gui_snapshot(pid=...)` → proje, kirli, meşgul, sekme, seçim, açık iletişim kutusu, hücre durumları, `ayarlar`,
   parametreler, `mesajlar_son`, `seq`.
3. `gui_watch(pid=..., since_seq=<seq>, wait_sec=20, types=["ayar","sema","hucre_durumu"])` → `events`, `ozet`,
   `next_seq`, `gui_open`.
4. `next_seq`'i sakla ve sonraki çağrıya ver. `gui_open=false` ise pencere kapanmıştır, döngüyü bitir.
5. Değişiklikleri kısa özetle: hangi hücre, hangi ayar, eski → yeni değer; kurallara aykırı olanı belirt.
