---
name: yanma-cad-mitcad
description: Yanma odası geometrisini MitCad'de (MCP sunucusu mitcad) açma, parametre güncelleme, akış sektörü (CC gövdesi) ve donanım STEP dışa aktarma, adlandırılmış yüzler. mitcad_plan.json'u uygulamak veya tune çıktısı .mitcad revizyonunu doğrulamak için kullan.
---
# MitCad ile geometri

MCP araçları: `mitcad__document_list`, `document_open`, `document_new`, `model_query`, `model_command`, `model_reference`, `model_render`, `model_export`, `document_save`, `ui_screenshot`.
MitCad çalışmıyorsa ("MitCad is not running") kullanıcıdan uygulamayı açmasını iste. Dosya açma/kaydetme yalnız MitCad'in izin verdiği klasörlerde (document_list → folders).

## Mevcut model (AeroJET)
1. `document_open` ile `.mitcad` revizyonunu aç; `model_query` ile hatalı özellik olmadığını, yayınlanmış parametrelerin beklenen değerde olduğunu doğrula.
2. Gövdeler: `FT` (liner), `SW`/`SW_Shroud`/`Ferrule` (swirler), `ANN` (akış hacmi), `CC` = ANN − (FT, SW...) → CFD akış alanı (45° sektör).
3. `model_export` format=step, bodies=[CC gövdesi] → `<rev>_akis_sektor.step`; yapısal için FT ve kasa ayrı.
4. Yama adları: `inlet` (difüzör çıkışı), `outlet` (NGV), `periodic_a/b`, `wall_*`. Adlar birbirinin alt dizesi olmamalı (polyMesher eşleşmesi alt dize).
5. `model_render`/`ui_screenshot` ile görsel kontrol; değişiklikten sonra `document_save` (yeni ad, revizyon).

## Sentez modu
`runs/<ad>/mitcad_plan.json` adımlarını uygula: sketch (XY, x→X, r→Y, mm) → revolve (X ekseni) → delik pipe + circular_pattern. Önce `model_reference {"guide":"principles"}` ve `{"feature":"revolve"}` oku; parametreleri AeroJET sözleşmesindeki adlarla yayınla ki `analyze` aynı modeli okuyabilsin.
