# Tasarım Keşfi: `vekil-bo` (kısıtlı Bayesçi optimizasyon)

Pahalı değerlendirmeler için Doğrudan Optimizasyon yöntemi: bir CFD koşusu saatler sürdüğünde Nelder–Mead ya da tarama
kullanılamaz. `vekil-bo` her sonuçtan bir vekil model (Gaussian process) kurar ve sıradaki noktayı bu modelle seçer.
Kod: `workbench/core/surrogate.py` (GP, edinim, LHS; Qt'siz, numpy + scipy) ve `workbench/core/dx_bo.py` (döngü, ön
süzgeç). İzleme, kayıtlar, sürdürme ve keep davranışı diğer DX yöntemleriyle aynıdır (`docs/DX_IZLEME.md`).

## Ayarlar

```json
{"method": "vekil-bo", "objective": "MARGIN", "goal": "max",
 "variables": {"OL1_d": [1.1, 3.3], "OL1_x": [11.25, 27.7]},
 "steps": {"OL1_d": 0.1, "OL1_x": 0.05},
 "constraints": [{"pid": "OTDF", "op": "<=", "value": 0.25},
                 {"pid": "RTDF", "op": ">=", "value": 0.12}, {"pid": "RTDF", "op": "<=", "value": 0.16}],
 "initial": 54, "batch": 2, "seed": 1, "max_evals": null,
 "stall_rounds": 8, "stall_tol": 0.02,
 "prefilter": {"cmd": ["python", "-m", "aerojet", "opt-serve"], "cwd": "C:/.../aerojet"},
 "keep": "best", "insert_best": true}
```

| Anahtar | Anlamı |
|---|---|
| `variables` | Parametre adı ya da P-id → [alt, üst]. |
| `steps` | İmalat ızgarası: değerler adımın katlarına yuvarlanır (bütün DX yöntemlerinde geçerli). |
| `constraints` | `<=` / `>=`. İki taraflı sınır iki satırla verilir. İsterler hücresi varsa kısıtlara eklenir. |
| `initial` | Başlangıç taramasındaki uygun nokta sayısı (varsayılan 2·d + 2), maksimin LHS. |
| `batch` | Her turda önerilen aday sayısı (Kriging believer). Değerlendirme şimdilik sıralıdır (aşağıya bakın). |
| `seed` | Tohum. Aynı geçmiş ve aynı ayar aynı adayları verir; sürdürme bu sayede önbellekten gelir. |
| `max_evals` | Çözülen (CFD) nokta bütçesi. `null` = sınırsız. Ön süzgeçte elenenler sayılmaz. |
| `stall_rounds`, `stall_tol` | Uygun nokta varken art arda bu kadar turda en iyi skor bu oranda iyileşmezse durur (durum `done`). |
| `prefilter` | İsteğe bağlı dış süreç (aşağıya bakın). |

## Ön süzgeç protokolü

Süreç bir kez başlatılır ve satır başına bir JSON alıp verir:

- İstek: `{"id": 7, "values": {"OL1_d": 2.23, ...}}`
- Cevap: `{"id": 7, "feasible": true, "values": {"OL1_d": 2.2, ...}, "violations": []}`

`values` onarılmış noktadır (ızgara, kurallar). Geometri ve CFD her zaman bu noktayla yapılır. `feasible: false` olan
nokta ağlanmaz ve çözülmez; `<dx hücre dizini>/run/prefilter.jsonl` dosyasına ihlal edilen kural kimlikleriyle
yazılır. AeroJET için ön süzgeç `python -m aerojet opt-serve`'dür: imalat (DFM) kapısı, sert aero kriterleri ve
ΔP_L / φ_PZ korumalı onarım.

## Algoritma

1. Ön süzgeçten geçen `initial` adet maksimin LHS noktası. Elenen noktaların yerine yeni noktalar denenir.
2. Her tur:
   - Başarılı değerlendirmelerden amaç (goal = max ise işaret çevrilir) ve her kısıt için ayrı bir GP kurulur:
     Matern-5/2 ARD, hiperparametreler log-olabilirlik maksimizasyonuyla bulunur.
   - Edinim fonksiyonu: EI × Π P(kısıt sağlanır). Henüz uygun nokta yoksa yalnız Π P kullanılır.
   - Aday havuzu: rastgele noktalar, en iyi noktaların çevresi ve vektörel diferansiyel evrim.
   - En iyi adaylar sırayla ön süzgeçten geçirilir; daha önce değerlendirilmiş noktalar elenir.
3. Başarısız değerlendirmeler (ağ, çözücü) GP'ye girmez ve aynı nokta yeniden önerilmez.

Ölçek (26 değişken, 54 nokta): GP uydurma yaklaşık 35 s, öneri yaklaşık 8 s, AeroJET ön süzgeci nokta başına
yaklaşık 0.7 s.

## Bilinen sınır: paralel değerlendirme

`Updater.run_design_point` proje hücre durumlarının anlık görüntüsünü alıp geri yüklüyor ve paylaşılan
`_stage_cb`/`_req_last` alanlarını kullanıyor; bu yüzden iki DP aynı anda güvenle koşamıyor. `batch: 2` iki aday
önerir ama ikisi sırayla çözülür. Gerçek paralellik için DP başına ayrı çalışma kopyası (ya da iş parçacığı güvenli
Updater) gerekiyor; bu ayrı bir geliştirme kalemi.

## Testler

`python -m pytest -q tests/test_dx_vekil_bo.py`:
- LHS ve GP çekirdeği;
- EI ve sağlanma olasılığı;
- ızgaraya yuvarlama;
- kısıtlı Branin (ızgarada, determinizm);
- sahte motorlarla uçtan uca çalıştırma: kısıtlı optimum, ön süzgeçle elenenlerin hiç çözülmemesi, ızgara,
  sürdürmede bütün noktaların önbellekten gelmesi, sınırsız bütçede durgunlukla durma.
