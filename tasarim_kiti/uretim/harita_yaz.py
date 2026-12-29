"""taksonomi.json + ajanlar.py -> SKILL_HARITASI.md (mimari / grup / alt grup / mikro skill ve hangi ajanın gördüğü)."""
import json
import sys
from collections import defaultdict
from pathlib import Path

KIT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(KIT))
from ajanlar import ajanlar  # noqa: E402

T = json.loads((KIT / "taksonomi.json").read_text(encoding="utf-8"))
A = ajanlar()
sahip = defaultdict(list)
for ad, a in A.items():
    for s in a["skill"]:
        sahip[s].append(ad)
g = defaultdict(list)
for k in T:
    g[(k["mimari"], k["grup"], k["altgrup"])].append(k)
s = ["# Skill haritası (otomatik: uretim/harita_yaz.py)", "",
     f"{len(T)} mikro skill, {sum(k['kelime'] for k in T)} kelime. Kimlik öneki: or- ortak, aj- AeroJET, tf- turbofan, "
     "ts- turboşaft; ikinci harf grup (t tasarım, a analiz, c CAD, d değişiklik, k kök neden, y yöntem).", "",
     "| Mimari | Grup / alt grup | Mikro skill | Kelime | Gören ajanlar |", "|---|---|---|---|---|"]
for (m, gr, alt), ks in sorted(g.items()):
    for k in ks:
        s.append(f"| {m} | {gr} / {alt} | `{k['id']}` | {k['kelime']} | {', '.join(sahip.get(k['id'], [])) or '-'} |")
(KIT / "SKILL_HARITASI.md").write_text("\n".join(s) + "\n", encoding="utf-8")
print(len(T))
