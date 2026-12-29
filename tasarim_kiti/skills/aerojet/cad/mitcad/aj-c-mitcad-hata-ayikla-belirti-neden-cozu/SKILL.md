---
name: aj-c-mitcad-hata-ayikla-belirti-neden-cozu
description: "MitCad hata ayıklama: Belirti → neden → çözüm. MitCad araç retlerini ve model hatalarını (uygulama kapalı, izinsiz klasör, açık iletişim kutusu, kaydedilmemiş değişiklik, başarısız özellik, kaybolan yüz adı, birim hatası, dosya zaten var) belirtiden nedene giderek teşhis eder ve güvenli kurtarma adı"
---

# MitCad hata ayıklama — Belirti → neden → çözüm

Mimari: aerojet · Grup: cad / mitcad. Aynı konunun diğer parçaları: `aj-c-mitcad-hata-ayikla-amac`, `aj-c-mitcad-hata-ayikla-once-durumu-oku-he`, `aj-c-mitcad-hata-ayikla-kurtarma-sirasi-ba`, `aj-c-mitcad-hata-ayikla-sik-yapilan-hatala`, `aj-c-mitcad-hata-ayikla-ornek-ornektir`.

| Belirti | Olası neden | Çözüm |
|---|---|---|
| "MitCad is not running" | Uygulama kapalı | Kullanıcıdan MitCad'i açmasını iste; sen başlatma |
| Yol reddi (`path`…), `..` reddi | İzinli klasör dışında | `document_list` → `folders` içinden yol ver; izin ayarını kullanıcı yapar |
| `document_open` reddi | Kaydedilmemiş değişiklik var | Kullanıcıya sor: önce yeni revizyon olarak kaydet ya da `discard` onayı |
| Düzenleme reddi, `dialog` dolu | Uygulamada iletişim kutusu açık | Kullanıcıdan kutuyu yanıtlamasını iste; dosya silerek aşma |
| Komut bekliyor / reddedildi, `mode` `sketch` ya da `command` | Sketch ya da komut paneli açık | Kullanıcı bitirsin; sonra yinele |
| `busy`, `retry_after_ms` | Model hesaplıyor | Belirtilen süre kadar bekle, yinele |
| "read-only" | Belge salt okunur | Değiştirme; kullanıcıya bildir, kopya üzerinde çalış |
| Dosya zaten var | Aynı revizyon adı | **Yeni revizyon numarası**; `overwrite` değil |
| `model_export` reddi | Hatalı özellik var ya da panel açık | Önce `timeline` hatasını gider |
| `isError`, `failed_features` | Parametre değişimi bir özelliği düşürdü | Aşağıdaki kurtarma |
| `Fillet1: the body has no edge …` | Dolgu kenarı kayboldu (kanat sayısı/açısı değişti) | `undo`, daha küçük adım; gerekirse dolguyu kullanıcı yeniden tanımlar |
| "found as" uyarısı | Başvuru başka adla bulundu | Bulunan başvuruyu incele; doğruysa `auto_fix` (onayla) |
| `named_faces` `Partial` / `Lost` / `Empty` | Yeniden hesapta yüz kayboldu | `name_faces` ile yeniden adlandır (onayla) |
| Swirler/kanat anlamsız döndü, delik devasa | Açıya çıplak sayı (radyan) ya da birimsiz ifade | `undo`; `"40 deg"`, `"6.2 mm"` yaz |
| Delik görünmüyor | Desen bastırılmış, delik çizgisi cidarı kesmiyor ya da faz düzlemi farklı | `timeline` (`suppressed`), kesiti doğru açıda al |
| `KeyError: MitCad dosyasında olmayan parametre` | Çevrimdışı araçta yanlış ad | `mitcad-info` ile adları oku |
| `KeyError: delik sırası yok` | Sıra yayınlanmamış (üçlü eksik) | `_x`, `_d`, `_N` yayınla |
| `mitcad_io` profil okuyamıyor, saçma yarıçap | Ters akışlı ya da sözleşme dışı model | Desteklenmiyor: kullanıcıya bildir |
| `mitcad_step_yaz` hata verdi | Sarmalayıcı `format`/`bodies` göndermiyor | `model_export`'u `format: "step"`, `bodies` ile doğrudan çağır |
