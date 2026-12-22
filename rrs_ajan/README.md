# rrs_ajan — Radyal-radyal swirler tasarım ajanı

Aero isterlerinden başlayıp ön tasarım → MitCad katı modeli ve akış hacmi → polyMesher ağı →
tek sektör can yanma odası CFD (önce soğuk, sonra FGM ile reaktif) → değerlendirme → optimizasyon zincirini
yürüten Python araçları. Ajan (Claude Code ya da OpenCode + yerel Qwen) yalnızca bu araçları çağırır ve
sonuçlarını yorumlar; **hiçbir sayıyı kendisi üretmez**.

- Skill'ler: depo kökünde `.claude/skills/rrs-*` (ana akış: `rrs-swirler-tasarim`).
- Ajan kuralları: depo kökünde `AGENTS.md` (Claude Code bunu `CLAUDE.md` üzerinden okur).

## Kurulum

```
pip install numpy scipy pytest
cd rrs_ajan
python -m rrs araclar
```

Dış araçlar (yoksa ilgili adım `..._yok` durumu döner):

| Araç | Ortam değişkeni | Kullanıldığı adım |
|------|-----------------|-------------------|
| mitcad-cli | `RRS_MITCAD_CLI` / `MTAGWB_MITCAD_CLI` | `ciz` |
| polyMesher | `RRS_POLYMESHER` / `MTAGWB_POLYMESHER` | `ag` |
| OpenFOAM / MiHAD Corrected | `RRS_FOAM_ROOT` | `cfd-calistir` |

## Hızlı başlangıç

```
python -m rrs isterler-dogrula --isterler ornekler/isterler_ornek.json
python -m rrs akis --isterler ornekler/isterler_ornek.json --calisma calisma/ornek --adimlar on_tasarim,ciz,ag,cfd_soguk
python -m rrs rapor --calisma calisma/ornek
```

## Kaynak defteri

Her adım bir `defter.json` yazar. Her kayıt `ad`, `deger`, `birim`, `kaynak` taşır; kaynak türleri:
`ister`, `kullanici`, `kural`, `literatur`, `hesap`, `cozucu`, `cfd`, `ag`, `kalibrasyon`, `optimizasyon`,
`varsayilan`. `python -m rrs denetle --calisma <c> --metin ozet.md` bir metindeki her sayının bu defterlerden
birinde bulunduğunu denetler (ters tırnak içindeki kod, küçük sıra numaraları ve yıllar hariç).

## Kurallar

`rrs/veri/kurallar.json`: aero (AE), mekanik (ME), eklemeli imalat (IM-EK), talaşlı imalat (IM-TL),
ağ (AG), CFD (CFD) ve ön tasarım (OT) kuralları. Her kuralın kaynağı ve doğrulama durumu vardır;
`"dogrulama": "dogrulanmali"` olanlar başlangıç değerleridir ve şirket / tedarikçi standardıyla doğrulanmalıdır.

## OpenCode + yerel model (kapalı ağ)

`opencode.ornek.jsonc` dosyasını depo köküne `opencode.jsonc` olarak kopyalayın, `baseURL` ve `modelID`'yi
yerel sunucunuza göre değiştirin. OpenCode skill'leri `.claude/skills/`, `.opencode/skills/` ve
`.agents/skills/` klasörlerinden; proje kurallarını `AGENTS.md`'den okur (https://opencode.ai/docs/skills,
https://opencode.ai/docs/providers). Yerel modelde araç çağırma (`capabilities.tools`) açık olmalıdır.
Skill'ler düz Markdown ve komut satırı olduğu için özel bir araç protokolü gerekmez.

## Sınırlar (v0.1)

- MitCad betikleri gerçek OCCT çekirdeğiyle henüz bulutta çalıştırılmadı; sahte çekirdekte düz / eğri / yarık
  kanatlar hatasız, delik tipi kanadın dairesel çoğaltması doğrulanamadı.
- Sıvı yakıt spreyli reaktif analiz yok (yalnız gaz yakıt, ön karışımlı FGM).
- FGM tablosu FoamStudio'da üretilmeli (`cfd-kur --mod reaktif --fgm-tablosu <klasör>`).

## Test

```
cd rrs_ajan && python -m pytest -q tests
```
