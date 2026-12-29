---
name: aj-a-sinir-tabakasi-ve-kabul-olcutleri
description: "Sınır tabakası ve y+: Kabul ölçütleri. Hedef y+ ve duvar modeline göre ilk hücre yüksekliğini check_yplus ile belirler, polyMesher layers satırını (katman sayısı, büyüme, firstHeight/transition, yamalar) ve periyodik eşlemeyi yazar, çözümden sonra y+'ı denetler."
---

# Sınır tabakası ve y+ — Kabul ölçütleri

Mimari: aerojet · Grup: analiz / ag. Aynı konunun diğer parçaları: `aj-a-sinir-tabakasi-ve-amac`, `aj-a-sinir-tabakasi-ve-girdiler`, `aj-a-sinir-tabakasi-ve-strateji-tablosu`, `aj-a-sinir-tabakasi-ve-layers-satiri`, `aj-a-sinir-tabakasi-ve-prosedur`, `aj-a-sinir-tabakasi-ve-sik-yapilan-hatala`, `aj-a-sinir-tabakasi-ve-ornek-gercek-olcum`.

| Ölçüt | Kabul | Raporla | Reddet |
|---|---|---|---|
| Tüm katmanları taşıyan duvar yüzü oranı (yama başına) | ≥ %95 | %85-95 | < %85 ya da bir yama tümüyle katmansız |
| y+ %95 (seçilen stratejiye göre) | hedef içinde | hedefin 2 katına kadar | daha kötü ya da strateji sınıfı değişmiş |
| h1 sabitliği (medyanın %1-%99 aralığı) | ±%30 içinde | daha geniş | - |
| BL büyüme oranı r | ≤ 1.2 (çözümlü: ≤ 1.3) | 1.3-1.5 | > 1.5 |
| Periyodik uyum | log "conformal" | - | "periodic patches not conformal" |

### Onay gerektiren adımlar
- Strateji değişikliği (ör. ara bölgeden çözümlü duvara): hücre sayısı yaklaşık 1.5-2 katına çıkar.
- Hacim ağını başlatmak.
- `layerDetGuard off`, `checkMeshLimits off` gibi denetim kapatan anahtarlar: yalnız kullanıcı onayıyla ve
  raporda belirtilerek.
