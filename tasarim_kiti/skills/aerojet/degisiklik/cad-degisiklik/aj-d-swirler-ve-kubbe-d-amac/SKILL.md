---
name: aj-d-swirler-ve-kubbe-d-amac
description: "Swirler ve kubbe değişikliği: Amaç. Swirler kanat açısı/sayısı, göbek ve uç yarıçapı, örtü (shroud) ölçüleri ile kubbe ve alev tüpü ana ölçülerini (Dome_*, FT_l, FT_r_*) MitCad'de tek tek değiştirir, kanat/dolgu özelliklerinin ve akış hacminin bozulmadığını doğrular."
---

# Swirler ve kubbe değişikliği — Amaç

Mimari: aerojet · Grup: degisiklik / cad-degisiklik. Aynı konunun diğer parçaları: `aj-d-swirler-ve-kubbe-d-parametreler-r02`, `aj-d-swirler-ve-kubbe-d-adimlar`, `aj-d-swirler-ve-kubbe-d-denetimler`, `aj-d-swirler-ve-kubbe-d-sik-yapilan-hatala`, `aj-d-swirler-ve-kubbe-d-ornek-ornektir`.

> **Araç notu (kit):** Bu metinde geçen `python -m combustor <komut> ...` komutları ajan tarafından `yanma-hesap_combustor` aracıyla çalıştırılır: `{"komut": "run", "argumanlar": ["requirements/<ad>.json", "-o", "runs/<ad>"]}`. Araç yoksa ya da hata verirse formülü koda dökme; dur ve bildir.

Swirler ve kubbe/liner ana ölçülerini güvenle değiştirmek. Bu parametreler delik çaplarından daha risklidir:
kanat kesimleri, dolgular (fillet), dairesel çoğaltmalar ve `CC` akış hacmini üreten `Combine*` kesimleri
bunlara bağlıdır; küçük bir değişiklik bir kenarı yok edip özelliği düşürebilir.

### Girdiler
- Kaynak revizyon, hedef revizyon adı.
- Değişecek parametre(ler) ve gerekçe (swirl sayısı, etkin alan, geri akış bölgesi, kubbe sıcaklığı gibi bir
  analiz bulgusu).
- `mitcad-model-tanima` özeti.
