---
name: or-t-liner-sogutma-ve-d-model-lefebvre-isi
description: "Liner soğutma ve duvar sıcaklığı: Model (Lefebvre ısı dengesi). Liner metal sıcaklığını ışınım ve taşınım dengesiyle hesaplamak, soğutma türünü (film, efüzyon, ısıl bariyer kaplama, soğutmasız) ve soğutma havası oranını belirlemek gerektiğinde kullan."
---

# Liner soğutma ve duvar sıcaklığı — Model (Lefebvre ısı dengesi)

Mimari: ortak · Grup: tasarim / sogutma. Aynı konunun diğer parçaları: `or-t-liner-sogutma-ve-d-amac`, `or-t-liner-sogutma-ve-d-girdiler-si`, `or-t-liner-sogutma-ve-d-adimlar`, `or-t-liner-sogutma-ve-d-karar-sirasi`, `or-t-liner-sogutma-ve-d-hangi-sayi-hangi-a`, `or-t-liner-sogutma-ve-d-denetimler-tipik-d`, `or-t-liner-sogutma-ve-d-sik-yapilan-hatala`, `or-t-liner-sogutma-ve-d-fiziksel-yon-hatir`, `or-t-liner-sogutma-ve-d-ornek-yer-tutucu-s`.

Her eksenel istasyonda, duvarın birim alanı için:

**R1 + C1 = K12 = R2 + C2**

| Terim | Anlamı |
|---|---|
| R1 | sıcak gazdan duvara ışınım (gaz yayıcılığı, parlaklık faktörü, alev sıcaklığı) |
| C1 | sıcak taraf taşınım (film varsa film sıcaklığına göre) |
| K12 | duvar içinden iletim (kaplama + metal) |
| R2 | duvardan kasaya ışınım |
| C2 | anülüs havasına taşınım |

Bağıntıların biçimleri ve sabitleri: `docs/yontemler.md` bölüm 4 ve `correlations.json`
(`radiation`, `film_cooling_slot`, `annulus_convection`). Film ve ışınım sabitleri **doğrulanmalı**;
efüzyon modeli basitleştirilmiştir ve **kalibre edilmelidir**.
