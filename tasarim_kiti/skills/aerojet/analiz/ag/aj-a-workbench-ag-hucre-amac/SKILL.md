---
name: aj-a-workbench-ag-hucre-amac
description: "Workbench ağ hücresi: Amaç. polyMesher ağını MiHAD Workbench projesindeki Ağ (mesh) hücresi üzerinden kurar; cfg'yi hücre ayarına yazar, boyutları parametreleştirir, güncellemeyi başlatıp izler ve çıktı parametrelerini okur."
---

# Workbench ağ hücresi — Amaç

Mimari: aerojet · Grup: analiz / ag. Aynı konunun diğer parçaları: `aj-a-workbench-ag-hucre-araclar`, `aj-a-workbench-ag-hucre-hucre-ayarlari-ve`, `aj-a-workbench-ag-hucre-prosedur`, `aj-a-workbench-ag-hucre-kontroller`, `aj-a-workbench-ag-hucre-sik-yapilan-hatala`.

Ağ, Geometri → Ağ → Çözücü zincirinin bir halkası olarak tutulur: geometri değişince ağ "eski" olur, tasarım
noktaları (design point) ile seviye taraması yapılır, sonuç çözücü hücresine aktarılır. Boyut ve kalite kuralları
diğer mesher skill'leriyle aynıdır; burada yalnız Workbench üzerinden nasıl uygulanacağı anlatılır.

### Girdiler
- Proje dosyası (`.wbpj`) ya da açık MiHAD penceresi.
- Geometri hücresi (STEP kaynağı) ve seviye cfg metni (`coarse-medium-fine-seviyeleri`).
