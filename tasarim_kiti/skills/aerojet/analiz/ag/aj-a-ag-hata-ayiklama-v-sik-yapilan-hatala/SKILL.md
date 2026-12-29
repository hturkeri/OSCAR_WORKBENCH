---
name: aj-a-ag-hata-ayiklama-v-sik-yapilan-hatala
description: "Ağ hata ayıklama ve iyileştirme: Sık yapılan hatalar. Başarısız ya da kalite sınırı dışı polyMesher ağında kök nedeni iş logu, tanı bloğu ve debug raporundan bulur, ilgili cfg anahtarını cfg_key_reference ile seçip en çok 1-3 değişiklikle düzeltir ve önceki koşuyla karşılaştırır."
---

# Ağ hata ayıklama ve iyileştirme — Sık yapılan hatalar

Mimari: aerojet · Grup: analiz / ag. Aynı konunun diğer parçaları: `aj-a-ag-hata-ayiklama-v-amac`, `aj-a-ag-hata-ayiklama-v-belirti-neden-ilk`, `aj-a-ag-hata-ayiklama-v-prosedur`, `aj-a-ag-hata-ayiklama-v-kontroller`, `aj-a-ag-hata-ayiklama-v-onay-gerektiren-ad`, `aj-a-ag-hata-ayiklama-v-ornek-gercek-vaka`.

- Hata satırını okumadan `auto_tune` açmak: otomatik ayar BL, periyodik ya da geometri hatasını çözemez.
- Aynı anda 5-6 anahtar değiştirmek: neyin işe yaradığı anlaşılmaz.
- Sorunu sınırı yükselterek "çözmek" (`maxNonOrtho 85`): ağ düzelmez, yalnız rapor susar.
- Kötü hücrelerin yerine bakmadan bütün ağı inceltmek.
- Yüzey ağını geçersiz kılan değişiklik yapıp `surface_reuse="load"` ile eski yüzeyi yüklemeye çalışmak.
- `wait_job` yerine kısa aralıklarla `get_job` sorgulamak.
