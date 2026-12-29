---
name: aj-c-parametre-okuma-ve-adimlar
description: "Parametre okuma ve adlandırma: Adımlar. MitCad yanma odası modelinin yayınlanmış parametrelerini (OL*/IL*, FT_*, SW_*, Dome_*, Diff_*, NGV_*) doğru birimle okur, adlandırma sözleşmesini uygular ve yeni parametre yayınlarken adı/birimi/açıklamayı kurala bağlar."
---

# Parametre okuma ve adlandırma — Adımlar

Mimari: aerojet · Grup: cad / mitcad. Aynı konunun diğer parçaları: `aj-c-parametre-okuma-ve-amac`, `aj-c-parametre-okuma-ve-ad-sozlesmesi`, `aj-c-parametre-okuma-ve-birimler`, `aj-c-parametre-okuma-ve-denetimler`, `aj-c-parametre-okuma-ve-sik-yapilan-hatala`, `aj-c-parametre-okuma-ve-ornek-ornektir`.

1. `model_query {"query": {"query": "parameters"}}` (ya da `mitcad_parametreler`).
2. Her parametre için şunları oku: `name`, `text` (birimli değer), `unit`, `kind` (`user` / `model` /
   `reference`), `published`, `comment`, `dependencies`.
3. Yalnız `published: true` olanları tabloya al; öneke göre grupla (delikler, FT, Dome, SW, zarf).
4. Bir parametrenin neyi sürdüğünü görmek için: `model_query {"query": {"query": "parameter_uses", "name": "<ad>"}}`
   (alanları önce `model_reference {"query": "parameter_uses"}` ile doğrula).
5. Çevrimdışı karşılaştırma: `python -m combustor mitcad-info <yol>` — aynı adlar, mm ve derece.
6. Yeni parametre gerekiyorsa (ör. yeni sıra `OL8`): önce `model_reference {"command": "add_parameter"}` ile
   alanları oku; sonra **kullanıcı onayıyla** `model_command` ile ekle ve `published: true` yap. Üçlü tam olmalı:
   `_x`, `_d`, `_N` (biri eksikse `mitcad_io.hole_rows` sırayı görmez).
7. Eklemeden sonra `parameters` sorgusunu yeniden çalıştırıp adın, birimin ve `published` bayrağının doğru
   olduğunu doğrula.

> **Araç notu (kit):** Bu metinde geçen `python -m combustor <komut> ...` komutları ajan tarafından `yanma-hesap_combustor` aracıyla çalıştırılır: `{"komut": "run", "argumanlar": ["requirements/<ad>.json", "-o", "runs/<ad>"]}`. Araç yoksa ya da hata verirse formülü koda dökme; dur ve bildir.
