---
name: aj-a-parametre-ve-tasar-yontem-delik-capi
description: "Parametreler ve tasarım noktaları: Yöntem (delik çapı taraması). Hücre parametrelerini Parametre Kümesi'ne açma, türetilmiş parametre ve tasarım noktaları tanımlama ve delik çapı taraması gibi parametre çalışmalarını Workbench'te koşturma."
---

# Parametreler ve tasarım noktaları — Yöntem (delik çapı taraması)

Mimari: aerojet · Grup: analiz / workbench. Aynı konunun diğer parçaları: `aj-a-parametre-ve-tasar-amac`, `aj-a-parametre-ve-tasar-kavramlar`, `aj-a-parametre-ve-tasar-araclar-workbench`, `aj-a-parametre-ve-tasar-doe-ve-dogrudan-op`, `aj-a-parametre-ve-tasar-denetimler`, `aj-a-parametre-ve-tasar-sik-hatalar`, `aj-a-parametre-ve-tasar-ornek`.

1. Hangi ölçü, hangi değerler, hangi çıktılar: öğrenciden al. Değerleri kendin seçme; 1D araç (`sweep` / `tune`)
   ya da öğrenci verir. Bir turda en çok 3 ölçü değişir.
2. `list_design_data(what="available_parameters", cell="A:geometry")` → açılabilir anahtarlar (anahtar, birim, değer).
3. Girdiyi aç: `parameters(op="expose", cell="A:geometry", key="<anahtar>", name="OL4_d", direction="input")`.
4. Çıktıları aç: sonuç / çözüm hücresinin `available_parameters` listesinden seç,
   `parameters(op="expose", cell="A:results", key="<anahtar>", direction="output")`.
5. Gerekirse türetilmiş parametre: `parameters(op="add_derived", name="oran", expression="P3/P2")`.
6. Noktaları ekle: `design_points(op="add", name="DP1", values={"P1": <değer>}, retain=true)` (her değer için).
7. `list_design_data(what="design_points")` ile tabloyu öğrenciye göster.
8. `plan_update(scope="design_points", design_points=["DP1","DP2"])` → kaç hücre, kaç koşu. ONAY al.
9. `update(scope="design_points", design_points=[...])` → `get_update_status(update_id, wait_sec=40)` döngüsü.
10. `list_design_data(what="design_points")` → çıktı sütunları ve nokta durumları (Güncel / Başarısız / Kesildi).
11. En iyi noktayı geçerli yapmak öğrencinin kararıdır: `design_points(op="set_current", name="DP2")` (girişleri
    DP0'a kopyalar, hücreler güncelleme ister).
