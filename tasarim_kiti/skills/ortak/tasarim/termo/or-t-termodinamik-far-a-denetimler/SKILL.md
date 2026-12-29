---
name: or-t-termodinamik-far-a-denetimler
description: "Termodinamik: FAR ve alev sıcaklığı: Denetimler. Stokiyometrik yakıt/hava oranı, T4'ten toplam FAR, eşdeğerlik oranı ve adyabatik (ayrışmalı ya da ayrışmasız) alev sıcaklığı gerektiğinde kullan."
---

# Termodinamik: FAR ve alev sıcaklığı — Denetimler

Mimari: ortak · Grup: tasarim / termo. Aynı konunun diğer parçaları: `or-t-termodinamik-far-a-amac`, `or-t-termodinamik-far-a-girdiler-si`, `or-t-termodinamik-far-a-adimlar`, `or-t-termodinamik-far-a-hangi-sayi-hangi-a`, `or-t-termodinamik-far-a-fiziksel-yon-hatir`, `or-t-termodinamik-far-a-ornek-girdiler-yer`.

- φ_toplam tipik olarak 0,2–0,45 aralığındadır (**doğrulanmalı**, motora göre değişir). 1'e yakınsa T4 ya da T3
  hatalıdır.
- `far_hesapla` çıktısını `alev_sicakligi`'na geri verince `T_ayrismasiz_K` ≈ T4 olmalı (sağlama).
- Stokiyometrik denge sıcaklığı kerosen/hava, 300 K, 1 bar için yaklaşık 2275 K'dir (kod doğrulama değeri).
- Paket yalnız standart kütüphaneyle çalışır; Cantera varsa karşılaştırma için kullanılabilir.

### Sık yapılan hatalar
- AFR ile FAR'ı karıştırmak.
- Birincil bölge sıcaklığını ayrışmasız değerle almak (yüzlerce kelvin fazla çıkabilir).
- Tasarım noktası FAR'ını rölantide de kullanmak.
- Yakıt Jet-A değilken Jet-A araçlarını kullanmak: `alev_sicakligi` ve `far_hesapla` Jet-A'ya sabittir.
