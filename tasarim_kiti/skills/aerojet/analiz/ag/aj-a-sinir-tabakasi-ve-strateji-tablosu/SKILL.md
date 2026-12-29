---
name: aj-a-sinir-tabakasi-ve-strateji-tablosu
description: "Sınır tabakası ve y+: Strateji tablosu. Hedef y+ ve duvar modeline göre ilk hücre yüksekliğini check_yplus ile belirler, polyMesher layers satırını (katman sayısı, büyüme, firstHeight/transition, yamalar) ve periyodik eşlemeyi yazar, çözümden sonra y+'ı denetler."
---

# Sınır tabakası ve y+ — Strateji tablosu

Mimari: aerojet · Grup: analiz / ag. Aynı konunun diğer parçaları: `aj-a-sinir-tabakasi-ve-amac`, `aj-a-sinir-tabakasi-ve-girdiler`, `aj-a-sinir-tabakasi-ve-layers-satiri`, `aj-a-sinir-tabakasi-ve-prosedur`, `aj-a-sinir-tabakasi-ve-kabul-olcutleri`, `aj-a-sinir-tabakasi-ve-sik-yapilan-hatala`, `aj-a-sinir-tabakasi-ve-ornek-gercek-olcum`.

| Strateji | y+ hedefi | Katman | Ne zaman |
|---|---|---|---|
| Çözümlü duvar | %95 ≤ 1 | ≥ 10 katman, yığın Re_y = 200'e ulaşmalı | duvar sıcaklığı / ısı akısı asıl çıktıysa |
| Kabul edilebilir | %95 ≤ 5 | 8-10 katman | viskoz alt tabaka içinde, maliyet orta |
| Ara bölge (EWT harmanı) | 5-30 | 3-5 katman | hızlı tarama; duvar gerilmesi ve ısı akısı en az burada güvenilir |
| Duvar fonksiyonu | alanın çoğu > 30 | 2-3 katman | kaba ön koşu, yalnız basınç kaybı / akış dağılımı |

Tek bir ağda bölgeden bölgeye strateji değiştirme: `layerConstant on` h1'i ve katman sayısını bütün duvarlarda
sabit tutar; en sıkı yama h1'i belirler.
