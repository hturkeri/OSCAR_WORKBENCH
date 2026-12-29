---
name: aj-a-hata-kodlari-ve-so-amac
description: "Hata kodları ve sorun giderme: Amaç. Workbench MCP araçlarının döndürdüğü hata kodlarını (busy, gui_modal, gui_timeout, locked, rule, not_found, conflict ve diğerleri) ve başarısız hücreleri tanılayıp güvenli biçimde giderme."
---

# Hata kodları ve sorun giderme — Amaç

Mimari: aerojet · Grup: analiz / workbench. Aynı konunun diğer parçaları: `aj-a-hata-kodlari-ve-so-hata-kodlari`, `aj-a-hata-kodlari-ve-so-tani-sirasi`, `aj-a-hata-kodlari-ve-so-hucre-durumuna-gor`, `aj-a-hata-kodlari-ve-so-sik-belirtiler`, `aj-a-hata-kodlari-ve-so-sik-hatalar`.

Hatayı körlemesine yeniden denemek yerine koduna göre doğru adımı atmak; veri kaybettiren işlemlere
başvurmadan çözmek.

### Ne zaman
- Bir araç Türkçe ileti + `[kod]` ile döndüğünde.
- Hücre `failed`, `attention`, `unfulfilled` ya da `interrupted` olduğunda.
- Güncelleme beklenenden farklı bittiğinde.
