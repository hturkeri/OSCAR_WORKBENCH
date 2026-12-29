---
name: aj-d-revizyon-kaydetme-adimlar
description: "Revizyon kaydetme ve STEP dışa aktarma: Adımlar. Değiştirilmiş yanma odası modelini orijinalin üzerine yazmadan yeni revizyon .mitcad olarak kaydeder ve CFD akış hacmi (CC gövdesi) ile donanım gövdelerini adlandırılmış yüzlerle STEP olarak dışa aktarır; kullanıcı onayından sonra kullan."
---

# Revizyon kaydetme ve STEP dışa aktarma — Adımlar

Mimari: aerojet · Grup: degisiklik / cad-degisiklik. Aynı konunun diğer parçaları: `aj-d-revizyon-kaydetme-amac`, `aj-d-revizyon-kaydetme-adlandirma`, `aj-d-revizyon-kaydetme-yuz-adlandirma-adl`, `aj-d-revizyon-kaydetme-sik-yapilan-hatala`, `aj-d-revizyon-kaydetme-ornek-ornektir`.

1. Ön denetim (okur):
   - `document_list`: etkin belgenin `path` değeri ve izinli `folders`.
   - `ui_state`: `mode` `idle`, iletişim kutusu yok, komut paneli kapalı.
   - `model_query {"query": {"query": "timeline"}}`: `error` yok (hatalı özellik varken dışa aktarma reddedilir).
   - `model_query {"query": {"query": "bodies", "properties": true}}`: `CC` uid'sini al (R02'de `F62.b0`; her
     modelde sorgudan oku, ezbere yazma).
   - `model_query {"query": {"query": "named_faces"}}`: her adın `status` değeri `Ok` mu.
2. Hedef adların dizinde **var olmadığını** doğrula (dosya listesi ya da önceki `document_list`). Varsa yeni numara ver.
3. Kullanıcıya özet göster ve **onay al**: değişen parametreler (önce → sonra), hedef dosya adları, kural sonucu.
4. Kaydet: `document_save {"path": "models/AeroJET-CC-R04.mitcad"}` (ya da `mitcad_kaydet {"yol": ...}`).
   `overwrite` verme. Bu çağrıdan sonra açık belge artık yeni dosyadır; orijinal diskte değişmeden kalır.
5. Akış sektörü:
   `model_export {"path": "AeroJET-CC-R04_akis_sektor.step", "format": "step", "bodies": ["F62.b0"]}`.
6. Donanım:
   `model_export {"path": "AeroJET-CC-R04_donanim.step", "format": "step", "bodies": ["<FT uid>", "<SW uid>", "<SW_Shroud uid>", "<Ferrule uid>"]}`.
7. Sonuçları oku: yazılan dosya yolları, uyarılar. `document_list` ile belgenin yeni yola bağlandığını doğrula.
8. Raporla: dosya yolları, gövdeler, yüz adları, sonraki adım (ağ: polyMesher skill'i).

`mitcad_step_yaz {"yol": ...}` sarmalayıcısı yalnız yol gönderir; gövde seçmez. Sunucu `format` eksik diye
reddederse ya da yalnız `CC` gerekiyorsa `model_export`'u yukarıdaki gibi doğrudan çağır.
