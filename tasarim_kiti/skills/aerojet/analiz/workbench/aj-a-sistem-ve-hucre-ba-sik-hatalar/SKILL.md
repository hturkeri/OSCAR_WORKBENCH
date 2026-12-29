---
name: aj-a-sistem-ve-hucre-ba-sik-hatalar
description: "Sistem ekleme ve hücre bağlama: Sık hatalar. MiHAD Workbench şemasına sistem ekleme, hücreleri paylaşım, veri aktarımı ya da dx bağıyla bağlama ve hücre ayarlarını yazma."
---

# Sistem ekleme ve hücre bağlama — Sık hatalar

Mimari: aerojet · Grup: analiz / workbench. Aynı konunun diğer parçaları: `aj-a-sistem-ve-hucre-ba-amac`, `aj-a-sistem-ve-hucre-ba-bag-kurallari-kayn`, `aj-a-sistem-ve-hucre-ba-yontem`, `aj-a-sistem-ve-hucre-ba-hucre-ayarlari-bel`, `aj-a-sistem-ve-hucre-ba-onay-gerektiren`.

- Aynı sistemin iki hücresini bağlamak (`rule`: aynı sistem içinde bağlantı kurulamaz).
- Tek kaynaklı hücreye ikinci kaynak bağlamak: önce eski bağı kaldır.
- Farklı tipte hücreleri paylaşmaya çalışmak: aktarım kullan.
- `set_cell_settings` içindeki dosya yolu denetlenmez: yolun var olduğunu ve doğru tur klasörünü gösterdiğini
  kendin doğrula.
- Geri alınamayan dosya kipinde deneme yapmak: önce `apply_operations(dry_run=true)`.

### Örnek
```
add_system(template_id="external_data", title="Tur 18 ağ")
  -> sistem C eklendi
set_cell_settings(cell="C1", settings={"foam_case": "C:/.../aerojet/tur18/ag/foamCase"})
add_system(template_id="mihad_corrected", title="Tur 18 MiHAD", transfer_from="C1")
  -> sistem D: D1 Kurulum, D2 Çözüm, D3 Sonuçlar
set_cell_settings(cell="D:solution", settings={"run_mode": "parallel", "nprocs": 6, "init_source": "none"})
```
