---
name: aj-k-basinc-kaybi-sik-akil-yurutme-h
description: "Basınç kaybı: yüksek ya da düşük: Sık akıl yürütme hataları. Yanma odası basınç kaybı hedefin üstünde ya da liner basınç düşümü gereğinden düşük çıktığında kaybın nerede oluştuğunu (toplam etkin alan, düşük C_d'li sıra, swirler, yanma kaynaklı kayıp) ayırır ve alan değişikliğini kayıp–nüfuz ödünleşi"
---

# Basınç kaybı: yüksek ya da düşük — Sık akıl yürütme hataları

Mimari: aerojet · Grup: kok-neden / belirti. Aynı konunun diğer parçaları: `aj-k-basinc-kaybi-belirti-tanimi`, `aj-k-basinc-kaybi-kanit-tablosu`, `aj-k-basinc-kaybi-fiziksel-mekanizma`, `aj-k-basinc-kaybi-aday-tasarim-degis`, `aj-k-basinc-kaybi-kisa-ornek-ogretic`.

- Kaybı doğrusal ölçeklemek (alan %10 artınca kayıp %10 düşer sanmak; ilişki karedir). Sayıyı araçtan al.
- Kaybı düşürürken nüfuzu ve OTDF'yi izlememek.
- Statik ve toplam kaybı, soğuk ve reaktif kaybı birbirine karıştırmak.
- Kaybın yerini ayırmadan delik büyütmek (kayıp liner dışındaysa işe yaramaz, yalnız nüfuzu bozar).
- Tek sırayı büyütünce payların değişmeyeceğini sanmak.
- Düşük kaybı "iyi" diye geçmek; `kayip_dusuk` OTDF'nin gizli nedenidir.
