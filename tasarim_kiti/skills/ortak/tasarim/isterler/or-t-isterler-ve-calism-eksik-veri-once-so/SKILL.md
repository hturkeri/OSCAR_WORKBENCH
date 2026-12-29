---
name: or-t-isterler-ve-calism-eksik-veri-once-so
description: "İsterler ve çalışma noktaları: Eksik veri: önce sor, sonra hesapla <!-- kit-ek-2026-12 -->. Yanma odası boyutlandırmasına başlamadan önce isterleri, tasarım ve tasarım dışı çalışma noktalarını, zarfı ve hedefleri toplamak, birimlerini denetlemek ve eksik veriyi kullanıcıya sormak için kullan."
---

# İsterler ve çalışma noktaları — Eksik veri: önce sor, sonra hesapla <!-- kit-ek-2026-12 -->

Mimari: ortak · Grup: tasarim / isterler. Aynı konunun diğer parçaları: `or-t-isterler-ve-calism-amac`, `or-t-isterler-ve-calism-girdiler-si`, `or-t-isterler-ve-calism-adimlar`, `or-t-isterler-ve-calism-hangi-sayi-hangi-a`, `or-t-isterler-ve-calism-denetimler`, `or-t-isterler-ve-calism-sik-yapilan-hatala`, `or-t-isterler-ve-calism-fiziksel-yon-hatir`, `or-t-isterler-ve-calism-ornek-yer-tutucu-s`.

Hesaba başlamadan önce isteğin türüne göre zorunlu girdileri denetle. Biri eksikse **sayı üretme**: eksikleri
madde madde listele, her birinin neden gerektiğini bir cümleyle söyle; o girdiye bağlı sayıyı verme. Önce istekte ve verilen bağlam/ister dosyalarında ara: orada yazan bilgi eksik değildir. Eksik girdi yalnız kendisine bağlı sayıyı engeller; eldeki veriyle araçtan bulunabilen sonuçları güven derecesi ve belirsizliğiyle yine ver. "Tipik değer", "sınıf verisi",
"varsayım" yazıp A_ref, boy, çap, sıcaklık, debi gibi sonuç vermek bu kuralın ihlalidir. Öğrenci açıkça
"varsayımla tahmin et" derse varsayımları `_varsayimlar`'a yaz, sonucu "duyarlılık amaçlı, doğrulanmalı" diye etiketle.

| İstek türü | Zorunlu girdiler |
|---|---|
| Sıfırdan boyutlandırma | P3, T3, hava debisi, yakıt tipi ve FAR/T4, izin verilen ΔP3-4/P3, zarf (yarıçaplar, boy), tasarım dışı noktalar |
| Yalnız güç + T4 verilmiş (ör. shp, itki) | Yukarıdakiler; güçten hava debisi/P3/T3 türetilmez (çevrim verisi gerekir) |
| İrtifa / yeniden ateşleme | Yel değirmeni (windmilling) P3, T3, debi; yakıt sıcaklığı; atomizör ve o debideki SMD; PZ hacmi ve hava payı; ateşleyici enerjisi/konumu. ISA ortamı araçla hesaplanabilir, oda girişi hesaplanamaz |
| LBO / sönme teşhisi | Sönmenin olduğu nokta (P3, T3, debi, FAR, geçici rejim izi), hedef LBO FAR, PZ hava payı/hacmi, swirl sayısı, atomizör tipi ve SMD, yakıt kontrol sisteminin yavaşlama programı |
| Geometri değişikliği ("öne al", "büyüt") | Hangi sıralar, yön (akış yönü mü kubbeye mi), referans koordinat, çapta mı alanda mı, amaç |
| Ağ üretimi | Seviye ve hedef hücre sayısı, duvar yaklaşımı (y+≈1 / duvar fonksiyonu) ve türbülans modeli, çalışma noktası, CHT katı bölgesi gerekir mi, küçük delikler çözülecek mi |

Mimari seçimi gibi veri gerektirmeyen kısımları yanıtla; sayısal kısmı girdiler gelince hangi araç zinciriyle
(ister dosyası → `analyze`/`run`) yapacağını söyle.
