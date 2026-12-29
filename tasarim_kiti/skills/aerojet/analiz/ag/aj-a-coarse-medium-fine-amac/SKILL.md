---
name: aj-a-coarse-medium-fine-amac
description: "Coarse / medium / fine seviyeleri: Amaç. Yanma odası ağı için coarse, medium ve fine seviyelerini sayısal ölçütlerle (delik çapı başına hücre, swirler geçidi boyunca hücre, BL katmanı, büyüme oranları, toplam hücre aralığı) tanımlar ve bir cfg'yi seviyeler arasında tutarlı ölçekler."
---

# Coarse / medium / fine seviyeleri — Amaç

Mimari: aerojet · Grup: analiz / ag. Aynı konunun diğer parçaları: `aj-a-coarse-medium-fine-seviye-olcutleri`, `aj-a-coarse-medium-fine-olcekleme-kurali`, `aj-a-coarse-medium-fine-prosedur`, `aj-a-coarse-medium-fine-kontroller`, `aj-a-coarse-medium-fine-sik-yapilan-hatala`, `aj-a-coarse-medium-fine-ornek-r-1-3-medium`.

Üç ağ seviyesi aynı kuralla, yalnız çözünürlük değiştirilerek üretilir. Böylece ağ bağımsızlık çalışması
(`ag-bagimsizlik-calismasi`) anlamlı olur ve her seviyenin hangi iş için kullanılacağı bellidir.

### Girdiler
- Bölge tablosu ve ölçüler (`geometri-ve-bolge-tanima`), boyut kuralları (`bolgesel-boyut-atama`).
- BL stratejisi ve h1 (`sinir-tabakasi-ve-yplus`).
- Varsa doğrulanmış bir referans cfg (genellikle medium).
