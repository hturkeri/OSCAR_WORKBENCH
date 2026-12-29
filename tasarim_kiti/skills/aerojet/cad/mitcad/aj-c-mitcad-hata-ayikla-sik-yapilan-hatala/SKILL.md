---
name: aj-c-mitcad-hata-ayikla-sik-yapilan-hatala
description: "MitCad hata ayıklama: Sık yapılan hatalar. MitCad araç retlerini ve model hatalarını (uygulama kapalı, izinsiz klasör, açık iletişim kutusu, kaydedilmemiş değişiklik, başarısız özellik, kaybolan yüz adı, birim hatası, dosya zaten var) belirtiden nedene giderek teşhis eder ve güvenli kurtarma adımını"
---

# MitCad hata ayıklama — Sık yapılan hatalar

Mimari: aerojet · Grup: cad / mitcad. Aynı konunun diğer parçaları: `aj-c-mitcad-hata-ayikla-amac`, `aj-c-mitcad-hata-ayikla-once-durumu-oku-he`, `aj-c-mitcad-hata-ayikla-belirti-neden-cozu`, `aj-c-mitcad-hata-ayikla-kurtarma-sirasi-ba`, `aj-c-mitcad-hata-ayikla-ornek-ornektir`.

- Hatayı okumadan aynı komutu yinelemek.
- Başarısız özelliği bastırıp (suppress) ya da silip "düzeldi" demek: bastırılmış özellik tamamlanmış ayrıntı değildir.
- Hatanın üstüne yeni özellik yığmak, küçük ofsetlerle gizlemek.
- Reddi `overwrite` / `discard` ile zorlamak.
- Kullanıcının geri alma adımlarını geri almak.
- Araç "başarılı" döndü diye modeli doğru saymak (`timeline` okunmadan).
