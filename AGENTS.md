# OSCAR_WORKBENCH — ajan talimatları

Bu dosya hem Claude Code (CLAUDE.md üzerinden) hem OpenCode (doğrudan) tarafından okunur.
Depo belgeleri, commit mesajları ve arayüz metinleri Türkçedir; kullanıcıya Türkçe yanıt ver.

## Depo düzeni (kısa)

- `workbench/` — ana Qt uygulaması (proje şeması, motorlar). Testler: `python -m pytest -q tests`.
- `bilesenler/swirler` — Swirler Designer (radyal-radyal swirler parametrik model ve analitik hesap).
- `bilesenler/mitcad` — MitCad CAD (mitcad-cli JSON betikleri, adlı yüzeyler → STEP).
- `bilesenler/polymesher` — polyMesher ağ üretici.
- `bilesenler/oscar` — OSCAR / OpenFOAM çözücüleri, FGM ve FoamStudio (`GUI/foamstudio`).
- `rrs_ajan/` — radyal-radyal swirler tasarım ajanının Python araçları (`python -m rrs ...`).
- `.claude/skills/` — ajan skill'leri (Claude Code ve OpenCode ikisi de buradan okur).

## Radyal swirler tasarım ajanı

Kullanıcı swirler / döndürücü tasarımı, CFD değerlendirmesi ya da optimizasyonu istediğinde önce
`.claude/skills/rrs-swirler-tasarim/SKILL.md` dosyasını oku ve oradaki adımları izle. Skill aracın yoksa
dosyayı doğrudan oku; adlar: `rrs-swirler-tasarim`, `rrs-isterler`, `rrs-on-tasarim`, `rrs-mitcad-cizim`,
`rrs-ag`, `rrs-cfd`, `rrs-degerlendirme`, `rrs-optimizasyon`.

### Değişmez kurallar

1. **Sayı uydurma.** Her sayı isterler dosyasından, `rrs_ajan/rrs/veri/kurallar.json`'dan, bir
   `python -m rrs` komutunun JSON çıktısından, bir `defter.json` kaydından ya da çözücü / ağ günlüğünden gelir.
   "Tipik", "yaklaşık", "genelde" diye sayı yazma; hesap gerekiyorsa komutu çalıştır.
2. **Eksik bilgiyi sor.** İster eksikse `isterler-dogrula` çıktısındaki `eksik` listesini kullanıcıya sor.
3. **Parametre seçme.** Tasarım parametresini yalnızca kullanıcının verdiği değerle (`--set`) değiştir;
   arama gerekiyorsa `optimize` komutu seçer.
4. **Kuralları kendin değiştirme.** `kurallar.json` değerleri yalnızca kullanıcı onayıyla ve `kaynak` alanı
   güncellenerek değişir.
5. **Denetle.** Kullanıcıya sayı içeren özet vermeden önce metni dosyaya yaz ve
   `python -m rrs denetle --calisma <c> --metin <dosya>` çalıştır; `kaynaksiz` boş olmalı.
6. **Durum kodlarına uy.** Komut `durum: tamam` dışında dönerse (çıkış kodu 2) dur ve mesajı kullanıcıya aktar.

### Komutlar

`rrs_ajan/` klasöründen: `python -m rrs --help`. Her komut stdout'a JSON yazar.
Testler: `cd rrs_ajan && python -m pytest -q tests`.
