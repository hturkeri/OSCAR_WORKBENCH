---
name: ag
description: Kuralları geçmiş Aerojet turunun ağını önceki turun ayarlarıyla polyMesher'da üretir ve kalitesini denetler.
argument-hint: "<tur no>"
disable-model-invocation: true
---
# /ag

Tur: $ARGUMENTS

1. `py -3.11 komut\kural_denetle.py N` 0 dönmüyorsa dur. `tur.py durum` ile başka ağır iş olmadığına bak.
2. `py -3.11 komut\ag_hazirla.py N --onceki M`: geometriyi kopyalar, yüz numaralarını STEP adlarından yazar, birincil jet inceltme gövdelerini yeni delik yerine koyar. "UYARI" çıkarsa inceltme gövdesini düzeltmeden sürdürme. Göbek ucu, kanat yeri ya da çan başlangıcı değiştiyse `boi_gobek` ve `boi_kanat` gövdelerini de gözden geçir (örnek: `tur12i\boi12.py`).
3. polymesher MCP: `validate_cfg`, sonra `start_mesh_job(cfg_path=…\turN\ag\mesh.cfg, auto_tune=false)`. Bitene kadar `wait_job`, sonra `get_mesh_result`.
4. Kabul: non-orthogonality sınırı 70. 70–80 arasındaki yüzleri sayısı ve yeriyle raporla, 80 üstü olursa ağı kabul etme. Skewness ≤ 4. "MESH INVALID" ise önce `tail_job_log(filter="errors")`, sonra `check_mesh_quality`.
5. Hücre sayısını önceki turla karşılaştır (Tur 11: 736 034, Tur 12: 867 960) ve sonucu `plan.md` dosyasına yaz.

Aynı ayarla yapılan turlar karşılaştırılabilir kalır; ağ ayarını değiştirirsen nedenini `plan.md`'ye yaz.
