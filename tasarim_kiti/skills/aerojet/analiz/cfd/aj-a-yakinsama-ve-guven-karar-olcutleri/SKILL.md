---
name: aj-a-yakinsama-ve-guven-karar-olcutleri
description: "Yakınsama ve güvenilirlik: Karar ölçütleri. Süren bir CFD koşusunu izlerken ya da bir kaydın sayılarını yorumlamadan önce çözümün oturup oturmadığına, kütle ve yakıt dengesinin kapanıp kapanmadığına ve sonucun kullanılabilir olup olmadığına karar vermek için kullan."
---

# Yakınsama ve güvenilirlik — Karar ölçütleri

Mimari: aerojet · Grup: analiz / cfd. Aynı konunun diğer parçaları: `aj-a-yakinsama-ve-guven-amac`, `aj-a-yakinsama-ve-guven-adimlar`, `aj-a-yakinsama-ve-guven-yaniltici-durumlar`, `aj-a-yakinsama-ve-guven-sik-hatalar`, `aj-a-yakinsama-ve-guven-ornek-ornek-sayila`.

Referans betiklerdeki eşikler (projenin seçimidir; `kurallar` aracında farklı değer varsa o geçerlidir):

| Denetim | Kaynak | Geçer |
|---|---|---|
| Giriş basıncının son 200 iterasyondaki oynaması | h13 | ≤ %2 |
| Kütle farkı (giriş + yakıt − çıkış) | h13 | ≤ %0,5 |
| Yakıt kapanması (çıkan/verilen) | h09, h16 | 1 ± %10 içinde |
| Çıkan ≈ buharlaşan yakıt | h16 | fark kalıcı değil |
| Ardışık iki kayıt | `karsilastir` | ilgilenilen büyüklük anlamlı değişmiyor |
| Periyodik yüz farkı | `cfd_kesitler` | küçük ve rastgele (sistematik değil) |

- **GÜVENİLİR:** hepsi geçer.
- **ÖN DEĞER:** kütle ve yakıt kapanıyor ama çözüm hâlâ değişiyor ya da salınıyor. Ortalama alınmış kayıt önerilir.
- **KULLANILMAZ:** kütle ya da yakıt dengesi kapanmıyor, kalıntı nan, ya da ateşleme/patch açıkken alınmış kayıt.
  Yakıt kapanmıyorsa aerodinamik büyüklükler (h01–h05) yine ön değer olarak verilebilir; Z, φ, T, OTDF, verim, emisyon ve
  liner sıcaklığı verilmez.
