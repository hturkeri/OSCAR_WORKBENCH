---
name: aj-a-sistem-ve-hucre-ba-yontem
description: "Sistem ekleme ve hücre bağlama: Yöntem. MiHAD Workbench şemasına sistem ekleme, hücreleri paylaşım, veri aktarımı ya da dx bağıyla bağlama ve hücre ayarlarını yazma."
---

# Sistem ekleme ve hücre bağlama — Yöntem

Mimari: aerojet · Grup: analiz / workbench. Aynı konunun diğer parçaları: `aj-a-sistem-ve-hucre-ba-amac`, `aj-a-sistem-ve-hucre-ba-bag-kurallari-kayn`, `aj-a-sistem-ve-hucre-ba-hucre-ayarlari-bel`, `aj-a-sistem-ve-hucre-ba-onay-gerektiren`, `aj-a-sistem-ve-hucre-ba-sik-hatalar`.

1. Şemayı oku: `describe_project(detail="brief")`; şablonlar: `list_templates()`.
2. Sistem ekle (workbench):
   `add_system(template_id, title=None, pos=None, share_from=None, transfer_from=None, feed_to=None)`
   - `transfer_from="C1"`: yeni sistemin ilk hücresi C1'den veri alır.
   - `share_from="A:mesh"`: yeni sistem A'nın ağını (ve üstündekileri) paylaşır.
   - `feed_to="B1"`: yeni sistem B1'e veri verir (ör. `requirements`, `swirler_designer`).
3. Var olan iki hücreyi bağla:
   - `connection_options(cell="A2")` → `as_source` listesi, `kinds`, `auto`. Engellenenleri gerekçesiyle görmek
     için `include_blocked=true`. Bir şablonun nereye bırakılabileceği: `connection_options(template_id="results")`.
   - `connect_cells(src="A2", dst="B1", kind="auto")` (`auto` | `transfer` | `share` | `dx`).
   - Parametre Kümesi → DOE: `connect_cells(src="PARAMS", dst="C1", kind="dx")` (DX şablonu eklenince kendiliğinden kurulur).
4. Kök hücreye girdi ver: `set_cell_settings(cell, settings={...}, replace=false)`.
   Kök anahtarlar (`list_templates` → `cell_types.*.root_keys`): `file`, `path`, `step`, `mitcad`, `pcad`,
   `source_file`, `fluent_msh`, `foam_case`. Hangi anahtarın eksik olduğunu `validate_project` ipucu söyler.
5. Hücre kaynağını dosyayla değiştir (ONAY):
   `replace_cell_source(cell="A:geometry", template_id="external_data", settings={"file": "<yol>.step"})`.
   Hücrenin üst hücreleri sistemden çıkar.
6. Diğer işlemler: `modify_system(system, title=..., pos=[x, y])`, `duplicate_system(system, title=...)`,
   `auto_layout(systems=None)`, `disconnect(link="L3")` ya da `disconnect(src=..., dst=..., kind=...)`.
7. Sarmalayıcılar: `sistem_ekle(sablon, baslik, aktar_from)`, `hucre_ayarla(hucre, ayarlar)`.
