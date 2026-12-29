---
name: aj-d-delik-sirasi-degis-ornek-ornektir
description: "Delik sırası değişikliği: Örnek (örnektir). Liner delik sıralarının (OL*/IL* birincil, ikincil, seyreltme, soğutma) çapını, adedini, eksenel (x) ve çevresel (θ) konumunu MitCad'de ya da çevrimdışı araçlarla güvenle değiştirir, çakışma ve cidar kesimini denetler."
---

# Delik sırası değişikliği — Örnek (örnektir)

Mimari: aerojet · Grup: degisiklik / cad-degisiklik. Aynı konunun diğer parçaları: `aj-d-delik-sirasi-degis-amac`, `aj-d-delik-sirasi-degis-hangi-yol`, `aj-d-delik-sirasi-degis-adimlar-canli-mitc`, `aj-d-delik-sirasi-degis-adimlar-cevrimdisi`, `aj-d-delik-sirasi-degis-denetimler`, `aj-d-delik-sirasi-degis-sik-yapilan-hatala`.

İstek: "OL4 seyreltme deliklerini 5.8 mm'den 6.2 mm'ye çıkar, R04 olarak hazırla."
```
1. mitcad_parametreler            → OL4_d = "5.8 mm", OL4_N = "16", OL4_x = "57 mm"
2. Kullanıcıya: "OL4_d 5.8 → 6.2 mm; adet ve konum aynı. Onaylıyor musun?"   → evet
3. mitcad_parametre_ayarla {"degisiklikler": {"OL4_d": "6.2 mm"}}
4. model_query timeline           → OL4 Hole ok, OL4 Pattern ok, Combine1–4 ok
5. cad-imalat-kurallari           → köprü ve büküm mesafesi sonuçlarını raporla
6. Onayla: mitcad_kaydet → models/AeroJET-CC-R04.mitcad (R02'ye dokunulmaz)
```
