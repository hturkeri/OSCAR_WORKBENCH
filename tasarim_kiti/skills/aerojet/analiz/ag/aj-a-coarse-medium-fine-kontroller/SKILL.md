---
name: aj-a-coarse-medium-fine-kontroller
description: "Coarse / medium / fine seviyeleri: Kontroller. Yanma odası ağı için coarse, medium ve fine seviyelerini sayısal ölçütlerle (delik çapı başına hücre, swirler geçidi boyunca hücre, BL katmanı, büyüme oranları, toplam hücre aralığı) tanımlar ve bir cfg'yi seviyeler arasında tutarlı ölçekler."
---

# Coarse / medium / fine seviyeleri — Kontroller

Mimari: aerojet · Grup: analiz / ag. Aynı konunun diğer parçaları: `aj-a-coarse-medium-fine-amac`, `aj-a-coarse-medium-fine-seviye-olcutleri`, `aj-a-coarse-medium-fine-olcekleme-kurali`, `aj-a-coarse-medium-fine-prosedur`, `aj-a-coarse-medium-fine-sik-yapilan-hatala`, `aj-a-coarse-medium-fine-ornek-r-1-3-medium`.

- Hücre sayısı oranları 1.8-2.6 arasında mı (coarse→medium, medium→fine)? Değilse bir bölge `minSize`'a ya da
  `maxSize`'a takılmıştır.
- Üç seviyede yama adları, periyodik çift ve BL tanımı aynı mı?
- Fine'da `minSize` gerçekten düşürüldü mü? (Düşürülmezse delik boyutu `minSize`'a yükseltilir, incelme olmaz.)
- Coarse'ta delik çokgenleşiyor mu (N_delik < 5)? Öyleyse coarse yalnız kurulum denemesi olarak işaretlenir,
  bağımsızlık hesabına katılmaz.

### Onay gerektiren adımlar
- Her hacim ağı başlatma; özellikle fine (süre ve bellek). Kullanıcıya beklenen hücre aralığını ve bir önceki
  seviyenin süresini söyle.
- Seviye ölçütlerini (tablodaki N değerlerini) değiştirmek.
