---
name: aj-a-sistem-ve-hucre-ba-onay-gerektiren
description: "Sistem ekleme ve hücre bağlama: Onay gerektiren. MiHAD Workbench şemasına sistem ekleme, hücreleri paylaşım, veri aktarımı ya da dx bağıyla bağlama ve hücre ayarlarını yazma."
---

# Sistem ekleme ve hücre bağlama — Onay gerektiren

Mimari: aerojet · Grup: analiz / workbench. Aynı konunun diğer parçaları: `aj-a-sistem-ve-hucre-ba-amac`, `aj-a-sistem-ve-hucre-ba-bag-kurallari-kayn`, `aj-a-sistem-ve-hucre-ba-yontem`, `aj-a-sistem-ve-hucre-ba-hucre-ayarlari-bel`, `aj-a-sistem-ve-hucre-ba-sik-hatalar`.

- `delete_system(system)`: paylaşılmayan hücreler ve parametreler silinir, harfler kayar.
- `reset_cell(cell)`: ayarlar, çıktılar ve dp0 klasörü (çözüm, `onceki_sonuc/`) silinir.
- `replace_cell_source`, `disconnect`: yapıyı bozar.
- `set_cell_settings(replace=true)`: bütün ayarları siler ve yenisini yazar.
- Eklemeler ve ayar birleştirme canlı kipte Ctrl+Z ile geri alınır; yine de ne ekleyeceğini önce söyle.

### Denetimler
- Yanıttaki `relettered` ve yeni sistemin harfi / `sid`'i.
- `describe_project` ile bağın kurulduğunu ve hedef hücrenin `unfulfilled` olmadığını gör.
- `validate_project()` hata vermiyor mu?
- Sistem başlığı tur adını taşıyor mu (`Tur N ...`)?
