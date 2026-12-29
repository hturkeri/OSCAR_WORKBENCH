---
name: aj-a-yakinsama-ve-guven-ornek-ornek-sayila
description: "Yakınsama ve güvenilirlik: Örnek (ÖRNEK: sayılar uydurmadır). Süren bir CFD koşusunu izlerken ya da bir kaydın sayılarını yorumlamadan önce çözümün oturup oturmadığına, kütle ve yakıt dengesinin kapanıp kapanmadığına ve sonucun kullanılabilir olup olmadığına karar vermek için kullan."
---

# Yakınsama ve güvenilirlik — Örnek (ÖRNEK: sayılar uydurmadır)

Mimari: aerojet · Grup: analiz / cfd. Aynı konunun diğer parçaları: `aj-a-yakinsama-ve-guven-amac`, `aj-a-yakinsama-ve-guven-adimlar`, `aj-a-yakinsama-ve-guven-karar-olcutleri`, `aj-a-yakinsama-ve-guven-yaniltici-durumlar`, `aj-a-yakinsama-ve-guven-sik-hatalar`.

`ozet("Tur 20 it1700", "h13")` → basınç oynaması %0,8, kütle farkı %0,2, oturmuş: true.
`ozet(..., "h16")` → çıkan/verilen 1,03, kapanıyor: true.
`karsilastir("Tur 20 it1300", "Tur 20 it1700")` → T4 farkı 4 K, OTDF 0,31 → 0,36.
Karar: "ÖN DEĞER. Kütle ve yakıt kapanıyor, basınç oturmuş; ancak OTDF iki kayıt arasında hâlâ değişiyor. OTDF için
iterasyon ortalamalı kayıt öneririm; debi payları ve basınç kaybı güvenle kullanılabilir."
