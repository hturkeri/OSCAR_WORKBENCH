---
name: aj-a-ag-hata-ayiklama-v-amac
description: "Ağ hata ayıklama ve iyileştirme: Amaç. Başarısız ya da kalite sınırı dışı polyMesher ağında kök nedeni iş logu, tanı bloğu ve debug raporundan bulur, ilgili cfg anahtarını cfg_key_reference ile seçip en çok 1-3 değişiklikle düzeltir ve önceki koşuyla karşılaştırır."
---

# Ağ hata ayıklama ve iyileştirme — Amaç

Mimari: aerojet · Grup: analiz / ag. Aynı konunun diğer parçaları: `aj-a-ag-hata-ayiklama-v-belirti-neden-ilk`, `aj-a-ag-hata-ayiklama-v-prosedur`, `aj-a-ag-hata-ayiklama-v-kontroller`, `aj-a-ag-hata-ayiklama-v-onay-gerektiren-ad`, `aj-a-ag-hata-ayiklama-v-sik-yapilan-hatala`, `aj-a-ag-hata-ayiklama-v-ornek-gercek-vaka`.

"Ağ olmadı" durumunu sistematik çözmek: önce kanıt (hata satırı, başarısız aşama, kötü hücrelerin yeri), sonra
tek hipotez, sonra küçük değişiklik, sonra ölçüm. Rastgele anahtar denemek yasak.

### Girdiler
- Başarısız ya da "raporla/reddet" sınıfındaki işin `job_id`'si, cfg yolu, bölge tablosu.
- `ag-kalite-kabul` raporu (hangi ölçüt, kaç hücre, nerede).

### Aşamalar (log `[STAGE]` satırları)
Yüzey (CAD → yüzey ağı) → REGIONS → BL (katmanlar) → TET (çekirdek) → POLY (tet → çokyüzlü) → BLJOIN →
POLYQUALITY → PLANAR → CHECK → WRITE. Hatanın hangi aşamada olduğu, hangi anahtar grubuna bakılacağını söyler.
