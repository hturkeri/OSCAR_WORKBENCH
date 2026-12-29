"""ag_hazirla.py <tur> --onceki <tur> : yeni turun ağ klasörünü hazırlar. Ağ üretimini BAŞLATMAZ, var olan klasörün üzerine yazmaz.
    py -3.11 aerojet\\komut\\ag_hazirla.py 13 --onceki 12
turN/ag/geometry.step  : cc.step'in kopyası
turN/ag/mesh.cfg       : önceki turun ayarları; yüz numaraları yeni STEP'in yüz adlarından
turN/ag/boi_primary.step : birincil jet inceltme gövdeleri, yeni deliklerin yerinde
Kanat ve göbek ucu inceltme gövdeleri önceki turdan gelir; kanat ya da göbek ucu dışarıda kalırsa uyarır."""
import argparse, re, shutil
from ortak import dur, step, tur_klasoru, tur_no
import numpy as np
from cad_oku import *
from OCP.BRepPrimAPI import BRepPrimAPI_MakeCylinder
from OCP.STEPControl import STEPControl_AsIs, STEPControl_Writer
from OCP.gp import gp_Ax2
A = argparse.ArgumentParser(); A.add_argument('tur'); A.add_argument('--onceki', required=True); A = A.parse_args()
n, m = tur_no(A.tur), tur_no(A.onceki); Y = step(A.tur); O = tur_klasoru(n) / 'ag'; esk = tur_klasoru(m) / 'ag/mesh.cfg'
if not esk.is_file(): dur('önceki ağ ayarı yok: %s' % esk)
if (O / 'mesh.cfg').exists() or (O / 'foamCase').exists(): dur('%s zaten hazır; üzerine yazılmadı' % O)
S, AD = step_oku(Y); s = esk.read_text('utf-8'); adlar = re.findall(r'^patch (\w+) ', s, re.M)
eksik = [a for a in adlar if a not in AD]; fazla = [a for a in AD if a not in adlar and a != 'walls']
if eksik or fazla: dur('yüz adları önceki turla uyuşmuyor: eksik %s, fazla %s' % (eksik, fazla))
s = re.sub(r'^(patch (\w+) type \w+ faces ).*$', lambda q: q[1] + ' '.join(map(str, AD[q[2]])), s, flags=re.M)

# birincil jet gövdeleri: tur12i/boi12.py ile aynı ölçüler (delik çapı + 1,2 mm; delikten 13 mm içeri, 2,2 mm akış yönüne eğik)
D = delikler(S); x1 = min(k[1] for k in D); W = STEPControl_Writer(); say = 0
for (taraf, x, d), aci in D.items():
    if x > x1 + 1: continue
    R, y = (68., -1) if taraf == 'dış' else (27.8, 1)
    for t in aci:
        if abs(t) > 22: print('NOT: sektör kenarındaki delik (%.2f°) için gövde iki yarımdır, periyodik eşi de eklenir' % t)
        for t in ((t, -np.sign(t) * (45 - abs(t))) if abs(t) > 22 else (t,)):
            e = np.array([0, np.cos(np.radians(t)), np.sin(np.radians(t))]); p = R * e + [x + 1.2, 0, 0]; q = (R + y * 13.) * e + [x + 3.4, 0, 0]; v = q - p; h = float(np.linalg.norm(v))
            W.Transfer(BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(*map(float, p)), gp_Dir(*map(float, v / h))), d / 2 + .6, h).Shape(), STEPControl_AsIs); say += 1
O.mkdir(parents=True, exist_ok=True); b = O / 'boi_primary.step'
if int(W.Write(str(b))) != 1: dur('gövde dosyası yazılamadı: %s' % b)
s, k = re.subn(r'(?<=boiBody file ")[^"]*boi_primary\.step(?=")', b.as_posix(), s)
if k != 1: dur("önceki cfg'de boi_primary satırı bir tane değil (%d)" % k)
s = '# Tur %d: Tur %d ağ ayarları, yeni yüz numaraları, birincil jet gövdeleri x = %.2f mm (aerojet/komut/ag_hazirla.py)\n' % (n, m, x1) + re.sub(r'\A(#.*\n)+', '', s)
shutil.copyfile(Y, O / 'geometry.step'); (O / 'mesh.cfg').write_text(s, 'utf-8')
print('yazıldı:', O / 'mesh.cfg', '| birincil gövde %d, yüz grupları %s' % (say, {a: len(v) for a, v in AD.items()}))

def dis(F): return np.array([min(f[i] for f in F) for i in range(3)] + [max(f[i] for f in F) for i in range(3, 6)])
from pathlib import Path
Fz = yuzler(S)
for ad, F in (('boi_kanat', [kutu(Fz[i - 1]) for i in AD['wall_swirler_blade']]),):
    q = re.search(r'boiBody file "([^"]*%s\.step)"' % ad, s)
    if q and Path(q[1]).is_file():
        g, h = dis(F), dis([kutu(step_oku(q[1])[0])]); print('%s kutusu %s, kanat kutusu %s' % (ad, h.round(2), g.round(2)))
        if h[3] < g[3] - .01: print('UYARI: kanat firar kenarı inceltme gövdesinin dışında (gövde x %.2f, kanat x %.2f). Gövdeyi kaydırın.' % (h[3], g[3]))
print('Sıradaki: polymesher validate_cfg, sonra start_mesh_job (auto_tune=false). Göbek ucu ya da kanat yeri değiştiyse boi_gobek / boi_kanat gövdelerini de gözden geçirin.')
