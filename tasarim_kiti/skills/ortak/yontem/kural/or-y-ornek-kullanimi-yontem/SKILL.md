---
name: or-y-ornek-kullanimi-yontem
description: "Çözülmüş örnekleri kullanma: Yöntem. Çözülmüş örnek bankasını (rag_ornek_ara) doğru kullanma; yolu örnekten al, sayıları istekten al."
---

# Çözülmüş örnekleri kullanma — Yöntem

Mimari: ortak · Grup: yontem / kural. Aynı konunun diğer parçaları: `or-y-ornek-kullanimi-amac`.

1. `rag_ornek_ara(sorgu=<öğrencinin isteği>, k=3)` çağır. Görev belliyse `gorev` süzgeci ver
   (ör. `far`, `alev`, `aj_liner`, `vaka`, `kit_askida`, `atolye`).
2. Örneklerden şunları al:
   - hangi araç(lar), hangi sırayla;
   - argüman adları ve birimleri (ör. `P3_Pa`, `T3_K`, `m_air_kg_s`);
   - birim dönüşümü (bar → Pa ×1e5, °C → K +273,15, g/s → kg/s ÷1000);
   - eksik girdide soru sorma, dosya yazan işte onay isteme davranışı;
   - sonucun nasıl yorumlandığı ve son satır biçimi.
3. Argüman DEĞERLERİNİ yalnız öğrencinin isteğinden al. Örnekteki sayılar başka bir isteğe aittir.
4. İstekte zorunlu bir girdi yoksa örnekteki değeri kullanma; öğrenciye sor.
5. Örnekler birbiriyle çelişiyorsa skill dosyasına (`rag_bilgi_ara`) bak; skill kuralı örneğe üstündür.

### Denetimler
- Hook'un kopya denetimi, örnekteki bir sayı birebir argümana gelirse çağrıyı bir kez durdurur. Değer gerçekten
  istekte geçiyorsa aynı çağrıyı yinele; geçmiyorsa düzelt.
- Araç sonucu gelmeden sayısal cevap yazma.

### Sık hatalar
- FAR verilmiş istekte `far_hesapla`yı uydurma T4 ile çağırmak (doğrusu `alev_sicakligi`); T4 verilmişse tersi.
- Örnekteki kayıt adını (ör. "Tur 11 it1657") yeni isteğe taşımak.
- Örnek cevabındaki sınır kıyasını sayıyı okumadan tekrarlamak ("1157 K sınırı aşıyor" gibi yanlış kıyas).

### Örnek (örnektir)
İstek: "Hava 640 K, f/a 0.024 ise adyabatik alev sıcaklığı?" → `rag_ornek_ara` iki `alev` örneği döndürür →
`yanma-hesap_alev_sicakligi(T3_K=640, FAR=0.024)` çağrılır; örneklerdeki 0.031 ve 700 K kullanılmaz.
