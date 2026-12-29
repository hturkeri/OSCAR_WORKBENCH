---
name: aj-a-ag-kalite-kabul-kabul-tablosu
description: "Ağ kalite kabul: Kabul tablosu. Biten polyMesher ağını karar, non-ortogonallik, çarpıklık, ortogonal kalite, sınır tabakası kapsamı, periyodik uyum, checkMesh ve y+ ölçütlerine göre kabul / raporla / reddet olarak sınıflandırır ve kanıtıyla raporlar."
---

# Ağ kalite kabul — Kabul tablosu

Mimari: aerojet · Grup: analiz / ag. Aynı konunun diğer parçaları: `aj-a-ag-kalite-kabul-amac`, `aj-a-ag-kalite-kabul-prosedur`, `aj-a-ag-kalite-kabul-rapor-bicimi`, `aj-a-ag-kalite-kabul-kontroller`, `aj-a-ag-kalite-kabul-sik-yapilan-hatala`, `aj-a-ag-kalite-kabul-ornek-gercek-kosu`.

| Ölçüt | Kabul | Raporla (kullanıcı kararı) | Reddet |
|---|---|---|---|
| polyMesher kararı (`verdict`) | `valid` | `valid_limits_exceeded` | `invalid`, `failed` |
| En büyük non-ortogonallik (derece) | ≤ 70 | 70-80 (yüz sayısı ve yeri ile) | > 80 |
| En büyük çarpıklık (skewness) | ≤ 4 | - | > 4 |
| Negatif hacim / geçersiz hücre | 0 | - | > 0 |
| Ortogonal kalite < 0.1 hücre oranı | < %0.1 | %0.1-1 (yeri ile) | > %1 ya da alev/jet bölgesinde yoğun |
| Tüm katmanlı duvar yüzü oranı (yama başına) | ≥ %95 | %85-95 | < %85 |
| Periyodik uyum | "conformal" | - | "periodic patches not conformal" |
| checkMesh (`mesh_ok`) | true | yalnız uyarı (*) | hata (***) |
| Hücre sayısı | seviye aralığında | aralığın %20 dışında | 2 kat dışında (boyut kuralı uygulanmamış) |
| y+ (çözümden sonra) | strateji hedefinde | hedefin 2 katına kadar | strateji sınıfı değişmiş |

70-80° bandı: çözücü non-ortogonal düzeltme ile çalışır; hücrelerin yeri önemlidir. Jet boğazında, swirler
çıkışında ya da alev bölgesindeyse düzeltilmeden kabul etme; anülüs köşesinde birkaç hücreyse raporla ve devam et.
