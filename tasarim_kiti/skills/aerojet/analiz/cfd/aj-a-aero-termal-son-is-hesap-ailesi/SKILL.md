---
name: aj-a-aero-termal-son-is-hesap-ailesi
description: "Aero-termal son işleme (h01–h17): Hesap ailesi. Bir CFD kaydından aero-termal büyüklükleri (h01–h17: debi dağılımı, basınç kaybı, Cd, swirl, geri akış, alev, karışım, sprey, çıkış, jet nüfuzu, simetri, süreler, yakınsama, hava kaynağı, duvar gazı, yakıt dengesi, liner) ölçmek, okumak ya da iki kaydı"
---

# Aero-termal son işleme (h01–h17) — Hesap ailesi

Mimari: aerojet · Grup: analiz / cfd. Aynı konunun diğer parçaları: `aj-a-aero-termal-son-is-amac`, `aj-a-aero-termal-son-is-adimlar`, `aj-a-aero-termal-son-is-sonucun-guvenilmez`, `aj-a-aero-termal-son-is-sik-hatalar`, `aj-a-aero-termal-son-is-fizik-hatirlatmasi`, `aj-a-aero-termal-son-is-ornek-ornek-sayila`.

| Hesap | Soru | Ana büyüklükler | Tanım notu |
|---|---|---|---|
| h01 debi dağılımı | Hava nereye gidiyor? | swirler/birincil/ikincil/seyreltme/son payı, sıra sıra debi, çap, Cd | Cd = ṁ / (A·√(2ρΔp)); Δp halka toplam basıncı − tüp statik basıncı |
| h02 basınç kaybı | Kayıp ne? | statik %, toplam %, liner % | toplam kayıp debi ağırlıklı toplam basınçtan |
| h03 swirl | Swirler ne kadar döndürüyor? | S (momentum), S (basınçlı), akış açısı, geometrik S | geometrik S kanat açısındandır, CFD'den değil |
| h04 kubbe yapışması | Swirler jeti kubbeyi izliyor mu? | yapışık yay %, akışın kubbeye yapışan payı % | iki ayrı tanım; hangisini verdiğini yaz |
| h05 geri akış | CRZ var mı, kanala giriyor mu? | eksende geri akış aralığı, geri akış hacmi %, kanala geri debi | kanala geri debi > 0 alev geri tepme tehlikesidir |
| h06 alev tutunma | Alev var mı, nerede? | karar, en yüksek T, dilimlerde sıcak hacim, alev merkezi x | karar tek kayda bakar |
| h07 karışım | PZ ne kadar zengin? | PZ φ, yanabilir pencere dışı hacim, kesit karışmamışlığı | h16 kapanmıyorsa φ olduğundan büyük |
| h08 sprey | Yakıt buharlaşıyor mu? | buharlaşan %, D32, parsel kaybı | çözücü günlüğünden |
| h09 çıkış | Türbine ne gidiyor? | T4, T_maks, PF/OTDF, profil katsayısı, Mach, EI_CO, verim, yakıt kapanması, güvenilir | `güvenilir` = false ise PF, EI_CO, verim kullanılmaz |
| h10 jet nüfuzu | Jetler ne kadar giriyor? | J, nüfuz (ölçülen ve Lefebvre tahmini), Holdeman C | C = (S/H)·√J |
| h11 simetri | Akış düzgün ve simetrik mi? | düzgünlük γ, dilim CoV, ayna farkı % | sıfır ayna farkı = tam simetrik |
| h12 süreler | Yanmaya zaman var mı? | kalış süresi, yükleme, ısı yoğunluğu, Damköhler | τ = bölgedeki kütle / debi |
| h13 ağ, yakınsama | Sayılara güvenilir mi? | hücre, y+, kütle farkı, basınç oynaması, oturmuş | her yorumdan önce |
| h14 hava kaynağı | Bu bölgedeki gaz hangi açıklıktan geldi? | x dilimlerinde kaynak yüzdeleri | toplam %100'e kapanmalı |
| h15 duvar gazı | Hangi yüzey sıcak gaz görüyor? | duvara komşu gaz sıcaklığı | METAL SICAKLIĞI DEĞİLDİR |
| h16 yakıt dengesi | Yakıt korunuyor mu? | verilen, buharlaşan, çıkan, çıkan/verilen, kapanıyor | reaktif yorumun ön koşulu |
| h17 liner sıcaklığı | Metal ne kadar ısınıyor? | kubbe/dış/iç en yüksek, ortalama, yeri, sıcak alan %, duyarlılık | korelasyonla tahmin; bkz. `liner-sicakligi-cht` |

Geometriden bağımsız eşlikçiler (sabit koordinat kullanmazlar; geometri değiştiğinde bunları seç):
`hava_dagilimi` (h01 + h14 + h03 karşılığı; PZ'ye geri dönen paylar, PZ φ, hedef verilirse ilk tasarım düzeltmesi),
`cfd_kesitler` (kesit sayıları ve periyodiklik), `sicak_paket` (OTDF kök nedeni).
