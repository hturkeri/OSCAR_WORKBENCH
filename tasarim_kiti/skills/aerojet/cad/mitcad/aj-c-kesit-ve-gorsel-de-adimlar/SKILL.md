---
name: aj-c-kesit-ve-gorsel-de-adimlar
description: "Kesit ve görsel denetim: Adımlar. Yanma odası modelini meridyen kesiti, swirler kesiti ve birkaç yönden görüntüyle (model_render, ui_camera, ui_screenshot) denetleyerek deliklerin cidarı kestiğini, akış hacminin tek parça olduğunu ve değişikliğin doğru yere uygulandığını gözle doğrular."
---

# Kesit ve görsel denetim — Adımlar

Mimari: aerojet · Grup: cad / mitcad. Aynı konunun diğer parçaları: `aj-c-kesit-ve-gorsel-de-amac`, `aj-c-kesit-ve-gorsel-de-denetim-listesi`, `aj-c-kesit-ve-gorsel-de-onay-gerektiren-ad`, `aj-c-kesit-ve-gorsel-de-sik-yapilan-hatala`, `aj-c-kesit-ve-gorsel-de-ornek-ornektir`.

1. `model_query {"query": {"query": "bodies"}}`: gövde uid'leri ve adları.
2. Genel bakış (başsız, tekrarlanabilir):
   `model_render {"views": ["iso", "front", "top", "right"], "size": [1024, 768]}`.
3. Meridyen kesiti (donanım): liner, swirler, örtü kesiti görünür.
   `model_render {"bodies": ["<FT>", "<SW>", "<SW_Shroud>", "<Ferrule>"], "section": {"origin": [0, 0, 0], "normal": [0, 0, 1]}, "view": "front", "projection": "orthographic"}`.
   Kesit, normalin baktığı tarafı atar; görünmüyorsa normali `[0, 0, -1]` yap ya da `view`'u `back` al.
4. Meridyen kesiti (akış hacmi): yalnız `CC` gövdesi, aynı `section`. Akış yolu difüzörden NGV'ye kesintisiz mi,
   delikler anülüsü alev tüpüne bağlıyor mu.
5. Faz kaydırılmış sıra XY düzleminde olmayabilir: kesit düzlemini sıranın açısına döndür (normal, X ekseni
   etrafında `_theta` kadar döndürülmüş) ya da sırayı vurgula:
   `model_render {"highlight": ["<OL3 Hole özelliği uid'si>"], "view": "iso"}`.
6. Değişen bölgeye yaklaş: `fit` ile kutu ver (`{"min": [x0, y0, z0], "max": [x1, y1, z1]}` mm) ya da
   `fit: ["<özellik/gövde kimliği>"]`.
7. Swirler: eksenine dik kesit (normal `[1, 0, 0]`, `origin` swirler ortasında; konumu sorgudan al) ve önden
   görünüş: kanat sayısı, kanatların göbek ve örtüye değmesi.
8. Renkle ayır (isteğe bağlı): `colors: {"<FT uid>": "#a52a2a", "<CC uid>": "#3060c0"}`.
9. Kullanıcının gördüğü pencere gerekiyorsa: `ui_camera {"frame": "shown"}` → `ui_screenshot`. Bunlar yalnız
   görünümü değiştirir, modeli değiştirmez.
10. Kritik boyutu ölç: `model_query {"query": {"query": "measure", "a": ..., "b": ...}}` ya da kayıtlı kesit
    analizi `model_query {"query": {"query": "section", ...}}` (alanlar için `model_reference`).
11. Bulguları yaz: her görüntü için neye bakıldı, ne görüldü, sonuç (uygun / uygun değil).

### Birimler
- `section.origin`, `fit` kutusu, kamera `eye`/`target`: mm.
- `view` içindeki `{"azimuth", "elevation"}` **derece**dir (bu araçta istisna). `ui_camera.fov` da derece.
- Görüntüden piksel sayarak mm çıkarma.
