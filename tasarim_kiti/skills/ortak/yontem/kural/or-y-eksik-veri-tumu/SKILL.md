---
name: or-y-eksik-veri-tumu
description: "Eksik veri: önce sor, sonra hesapla: Tümü. Hesaptan önce isteğin zorunlu girdilerini denetle; eksik ya da belirsizse o girdiye bağlı sayıyı üretme, sor; bağımsız kısımları yine çöz."
---

# Eksik veri: önce sor, sonra hesapla — Tümü

Mimari: ortak · Grup: yontem / kural. Aynı konunun diğer parçaları: .

Hesaba başlamadan önce isteğin türüne göre zorunlu girdileri denetle. Biri eksikse **sayı üretme**: eksikleri
madde madde listele, her birinin neden gerektiğini bir cümleyle söyle; o girdiye bağlı sayıyı verme. Önce istekte ve verilen bağlam/ister dosyalarında ara: orada yazan bilgi eksik değildir. Eksik girdi yalnız kendisine bağlı sayıyı engeller; eldeki veriyle araçtan bulunabilen sonuçları güven derecesi ve belirsizliğiyle yine ver. "Tipik değer", "sınıf verisi",
"varsayım" yazıp A_ref, boy, çap, sıcaklık, debi gibi sonuç vermek bu kuralın ihlalidir. Öğrenci açıkça
"varsayımla tahmin et" derse varsayımları `_varsayimlar`'a yaz, sonucu "duyarlılık amaçlı, doğrulanmalı" diye etiketle.

| İstek türü | Zorunlu girdiler |
|---|---|
| Sıfırdan boyutlandırma | P3, T3, hava debisi, yakıt tipi ve FAR/T4, izin verilen ΔP3-4/P3, zarf (yarıçaplar, boy), tasarım dışı noktalar |
| Araçla sentez (`ters_akis_tasarla`, `yanma_odasi_tasarla`, `aerojet_ister_analiz`) | Yalnız aracın zorunlu argümanları: hava debisi, P3, T3, T4, ΔP3-4/P3 (AeroJET'te değişen ister). Yakıt (Jet-A), zarf ölçeklemesi, H_t/R_c oranları, hava dağılımı, delik çap/sayı/Cd ve soğutma payı aracın **çıktısı ya da kendi varsayımıdır**: bunları sorma, araç çıktısındaki `varsayimlar` listesini rapora yaz |
| Yalnız güç + T4 verilmiş (ör. shp, itki) | Yukarıdakiler; güçten hava debisi/P3/T3 türetilmez (çevrim verisi gerekir) |
| İrtifa / yeniden ateşleme | Yel değirmeni (windmilling) P3, T3, debi; yakıt sıcaklığı; atomizör ve o debideki SMD; PZ hacmi ve hava payı; ateşleyici enerjisi/konumu. ISA ortamı araçla hesaplanabilir, oda girişi hesaplanamaz |
| LBO / sönme teşhisi | Sönmenin olduğu nokta (P3, T3, debi, FAR, geçici rejim izi), hedef LBO FAR, PZ hava payı/hacmi, swirl sayısı, atomizör tipi ve SMD, yakıt kontrol sisteminin yavaşlama programı |
| Geometri değişikliği ("öne al", "büyüt") | Hangi sıralar, yön (akış yönü mü kubbeye mi), referans koordinat, çapta mı alanda mı, amaç |
| Ağ üretimi | Seviye ve hedef hücre sayısı, duvar yaklaşımı (y+≈1 / duvar fonksiyonu) ve türbülans modeli, çalışma noktası, CHT katı bölgesi gerekir mi, küçük delikler çözülecek mi |

Mimari seçimi gibi veri gerektirmeyen kısımları yanıtla; sayısal kısmı girdiler gelince hangi araç zinciriyle
(ister dosyası → `analyze`/`run`) yapacağını söyle.
