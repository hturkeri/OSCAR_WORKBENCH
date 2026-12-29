---
name: aj-a-canli-gui-izleme-sik-hatalar
description: "Canlı GUI izleme: Sık hatalar. Açık MiHAD Workbench penceresini izleme ve sürme; kullanıcının arayüzde yaptığı değişiklikleri olay olarak okuma, ekran görüntüsü alma, düğme, sağ tık menüsü ve iletişim kutularını kullanma."
---

# Canlı GUI izleme — Sık hatalar

Mimari: aerojet · Grup: analiz / workbench. Aynı konunun diğer parçaları: `aj-a-canli-gui-izleme-amac`, `aj-a-canli-gui-izleme-iki-yol`, `aj-a-canli-gui-izleme-yontem-kullaniciyi`, `aj-a-canli-gui-izleme-yontem-pencereyi-s`, `aj-a-canli-gui-izleme-onay-gerektiren`.

- Meşgul pencereye yazmak (`[busy]`): `job_wait` ile bekle.
- `wait_sec` üst sınırı 50 s: daha uzun beklemek için çağrıyı yinele.
- Ekran görüntüsünden sayı okumak: değerleri `settings_catalog` / `project_get` çıktısından al.
- Olay yokken "değişiklik yok" yerine tahmin yürütmek.
- `control_click` ile çıkış denemek: reddedilir.

### Örnek
```
gui_snapshot()                                   -> seq: 412, dirty: false
gui_watch(since_seq=412, wait_sec=20, types=["ayar","sema"])
  -> ozet: ["ayar D2.nprocs 6 -> 8"], next_seq: 415
```
Örnek özet: "D2 Çözüm hücresinde işlemci sayısını 6'dan 8'e çıkardınız; hücre güncelleme istiyor. Kaydedilmedi."
