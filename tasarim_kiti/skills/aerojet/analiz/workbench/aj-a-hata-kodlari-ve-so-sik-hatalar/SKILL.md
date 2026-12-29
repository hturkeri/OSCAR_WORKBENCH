---
name: aj-a-hata-kodlari-ve-so-sik-hatalar
description: "Hata kodları ve sorun giderme: Sık hatalar. Workbench MCP araçlarının döndürdüğü hata kodlarını (busy, gui_modal, gui_timeout, locked, rule, not_found, conflict ve diğerleri) ve başarısız hücreleri tanılayıp güvenli biçimde giderme."
---

# Hata kodları ve sorun giderme — Sık hatalar

Mimari: aerojet · Grup: analiz / workbench. Aynı konunun diğer parçaları: `aj-a-hata-kodlari-ve-so-amac`, `aj-a-hata-kodlari-ve-so-hata-kodlari`, `aj-a-hata-kodlari-ve-so-tani-sirasi`, `aj-a-hata-kodlari-ve-so-hucre-durumuna-gor`, `aj-a-hata-kodlari-ve-so-sik-belirtiler`.

- `busy` / `locked` alınca döngüde hemen yeniden denemek.
- Her soruna `reset_cell` ya da sistemi silip yeniden kurmak.
- `rule` hatasını emekli şablonla ya da farklı bağ türüyle "aşmaya" çalışmak.
- Hata iletisini özetlerken kodu ve gerekçeyi atmak.
- Logu okumadan fiziksel neden uydurmak.

### Örnek
```
add_system(template_id="oscar", transfer_from="C1")
  -> hata: "... emekli şablon; yerine mihad_corrected kullanın [rule]"
list_templates()   -> oscar: retired=true, replaced_by="mihad_corrected"
add_system(template_id="mihad_corrected", transfer_from="C1")
```
Örnek rapor: "`oscar` şablonu emekli olduğu için reddedildi (`rule`). Yerine `mihad_corrected` eklendi; başka
değişiklik yapılmadı."
