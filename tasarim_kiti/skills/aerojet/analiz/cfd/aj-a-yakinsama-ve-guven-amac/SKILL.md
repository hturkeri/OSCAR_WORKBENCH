---
name: aj-a-yakinsama-ve-guven-amac
description: "Yakınsama ve güvenilirlik: Amaç. Süren bir CFD koşusunu izlerken ya da bir kaydın sayılarını yorumlamadan önce çözümün oturup oturmadığına, kütle ve yakıt dengesinin kapanıp kapanmadığına ve sonucun kullanılabilir olup olmadığına karar vermek için kullan."
---

# Yakınsama ve güvenilirlik — Amaç

Mimari: aerojet · Grup: analiz / cfd. Aynı konunun diğer parçaları: `aj-a-yakinsama-ve-guven-adimlar`, `aj-a-yakinsama-ve-guven-karar-olcutleri`, `aj-a-yakinsama-ve-guven-yaniltici-durumlar`, `aj-a-yakinsama-ve-guven-sik-hatalar`, `aj-a-yakinsama-ve-guven-ornek-ornek-sayila`.

Her yorumdan önce tek soruya yanıt vermek: bu kaydın sayıları kullanılabilir mi? Yanıt üç değerden biridir:
**GÜVENİLİR**, **ÖN DEĞER** (eğilim için kullanılır, ister kararı verilmez) ya da **KULLANILMAZ**.

### Girdiler
- Süren koşu (MiHAD CFD penceresi ya da Workbench Çözüm hücresi) ya da ölçülmüş kayıt adı (`kayitlar`).
- Koşunun türü: soğuk mu, reaktif mi; ateşleme/patch hangi iterasyonda kapanıyor; ortalama alınıyor mu.
