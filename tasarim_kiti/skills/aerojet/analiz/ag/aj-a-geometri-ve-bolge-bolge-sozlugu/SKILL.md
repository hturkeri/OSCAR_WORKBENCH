---
name: aj-a-geometri-ve-bolge-bolge-sozlugu
description: "Geometri ve bölge tanıma: Bölge sözlüğü. Yanma odası akış hacmi STEP dosyasındaki yüzleri ve gövdeleri polyMesher ile inceleyip akış bölgelerine (swirler, kubbe/birincil bölge, jet delikleri, soğutma, liner, anülüs, giriş/çıkış, periyodik) eşler ve cfg yamalarını (patch) üretir."
---

# Geometri ve bölge tanıma — Bölge sözlüğü

Mimari: aerojet · Grup: analiz / ag. Aynı konunun diğer parçaları: `aj-a-geometri-ve-bolge-amac`, `aj-a-geometri-ve-bolge-prosedur`, `aj-a-geometri-ve-bolge-cfg-karsiligi`, `aj-a-geometri-ve-bolge-kontroller`, `aj-a-geometri-ve-bolge-ag-istegi-geldigin`, `aj-a-geometri-ve-bolge-sik-yapilan-hatala`, `aj-a-geometri-ve-bolge-ornek-gercek-vaka`.

| Bölge | Akış özelliği | Geometride nasıl tanınır | Önerilen yama adı | Tür |
|---|---|---|---|---|
| Giriş (difüzör/anülüs girişi) | düzgün giriş akışı | eksene dik düzlem yüz, en küçük x | `inlet` | inlet |
| Çıkış (NGV öncesi) | sıcak, karışmış akış | eksene dik düzlem yüz, en büyük x | `outlet` | outlet |
| Periyodik yanlar | sektör kesiti | eksenden geçen iki düzlem; aralarındaki açı = sektör açısı | `periodic_1`, `periodic_2` | patch (ya da cyclic) |
| Swirler kanatları | ince geçit, yüksek kayma, dönme | çok sayıda küçük, eğri, tekrar eden yüz; kubbe ekseni çevresinde | `wall_swirler_blade` | wall |
| Swirler gövdesi / göbek / venturi | hızlanma, kayma tabakası | swirler eksenli silindir/koni yüzler | `wall_swirler_body` | wall |
| Kubbe ve birincil bölge | geri akış (CTRZ), alev tutunması | swirler çıkışındaki kubbe yüzü ve hemen aşağı akışı | `walls` içinde; hacmi BOI gövdesi | wall + BOI |
| Birincil / ikincil / dilüsyon delikleri | çapraz akışa jet, boğaz daralması | liner üzerinde küçük silindirik yüzler (delik cidarı), sıra sıra | `wall_jets` | wall |
| Soğutma yarıkları / efüzyon | ince film, yüksek en-boy | çok dar şerit yüzler, küçük delik dizileri | `wall_cooling` (varsa) | wall |
| Liner iç/dış cidarı | duvar ısı akısı | geniş dönel yüzler (koni/silindir) | `walls` | wall |
| Anülüs (iç/dış) ve kasa | delik besleme akışı | linerın dışındaki dönel yüzler | `walls` | wall |

Atanmayan her yüz `defaultPatch` yamasına (varsayılan `walls`) düşer; bu yüzden yalnız "özel" bölgeleri
adlandırmak yeterlidir.
