---
name: aj-a-yakinsama-ve-guven-yaniltici-durumlar
description: "Yakınsama ve güvenilirlik: Yanıltıcı durumlar. Süren bir CFD koşusunu izlerken ya da bir kaydın sayılarını yorumlamadan önce çözümün oturup oturmadığına, kütle ve yakıt dengesinin kapanıp kapanmadığına ve sonucun kullanılabilir olup olmadığına karar vermek için kullan."
---

# Yakınsama ve güvenilirlik — Yanıltıcı durumlar

Mimari: aerojet · Grup: analiz / cfd. Aynı konunun diğer parçaları: `aj-a-yakinsama-ve-guven-amac`, `aj-a-yakinsama-ve-guven-adimlar`, `aj-a-yakinsama-ve-guven-karar-olcutleri`, `aj-a-yakinsama-ve-guven-sik-hatalar`, `aj-a-yakinsama-ve-guven-ornek-ornek-sayila`.

- Kalıntılar düşük ama izlenen büyüklükler (giriş basıncı, T4) hâlâ kayıyor: kalıntı tek başına yakınsama kanıtı değildir.
- Kalıntılar bir düzeyde takılıp salınıyor: kararlı çözücü, doğası gereği zamana bağlı bir akışı (ör. salınan swirler
  jeti) çözmeye çalışıyordur. Tek kayıt yerine iterasyon ortalaması kullan ve bunu sonuca yaz.
- Sprey yeni başlamış: yakıt birikiyor, çıkan < verilen olması beklenir; birkaç kalış süresi sonra yeniden bak.
- Kütle kapanıyor, yakıt kapanmıyor: sorun karışım oranı denklemindedir, ağda değil.
- Farklı çözücü sürümlerinden iki kayıt: `karsilastir` uyarı verir; fark yalnız tasarımdan gelmeyebilir.
- Duvar y+ değeri seçilen duvar yaklaşımının aralığı dışında: duvar kayması, ısı geçişi ve h17 etkilenir.
- Ağ bağımsızlığı gösterilmemiş: kaba/orta/ince ağ karşılaştırması yoksa sonuçlar "tek ağ" diye sunulur.
