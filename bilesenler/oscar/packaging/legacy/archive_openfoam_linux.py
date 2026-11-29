"""Archive project OpenFOAM sources without binaries, tables or run results."""
from pathlib import Path
import ast
import csv
import hashlib
import io
import os
import re
import zipfile
from datetime import datetime

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT/'exports'/('FGM_OpenFOAM_Linux_'+datetime.now().strftime('%Y%m%d_%H%M%S'))
OUT.mkdir(parents=True, exist_ok=False)
skip_dirs = {'platforms', 'lnInclude', '__pycache__', 'postProcessing', 'VTK', '.git'}
skip_ext = {'.rar','.zip','.pyc','.exe','.dll','.so','.o','.dep','.obj','.a',
            '.npz','.npy','.png','.jpg','.pdf','.log','.bak'}
source_ext = {'.C','.H','.c','.h','.cpp','.hpp','.py','.sh'}

def walk(folder):
    for base, dirs, names in os.walk(folder):
        dirs[:] = [d for d in dirs if d not in skip_dirs
                   and not d.startswith(('linux64','linux32','mingw','processor'))
                   and not (re.fullmatch(r'[0-9]+(?:\.[0-9]+)?(?:e[-+]?\d+)?', d) and d!='0')]
        for name in names:
            p = Path(base)/name
            if p.is_symlink() or name.startswith('log') or p.suffix.lower() in skip_ext:
                continue
            synthetic_ewt = 'realizableEnhancedWallTreatment' in p.parts and name=='fgmTable' and p.stat().st_size<1024**2
            if (name=='fgmTable' and not synthetic_ewt) or name in {'carrier_checks.txt','core'} or name.startswith('core.') or name.endswith('_results.json'):
                continue
            rel = p.relative_to(ROOT)
            if rel.parts[:2] == ('openfoam','tests'):
                if p.suffix not in source_ext and name not in {'files','options','Allrun','Allwmake'}:
                    continue
            yield p

files = set(walk(ROOT/'openfoam'))
files.update(walk(ROOT/'case_templates'))
# Preserve root helper imports of the table/case preparation tools.
pending = [p for p in files if p.suffix=='.py']
while pending:
    path = pending.pop()
    try:
        tree = ast.parse(path.read_text(encoding='utf-8-sig'))
    except (SyntaxError, UnicodeError):
        continue
    for node in ast.walk(tree):
        modules = ([node.module] if isinstance(node, ast.ImportFrom) else
                   [n.name for n in node.names] if isinstance(node, ast.Import) else [])
        for module in modules:
            helper = ROOT/((module or '').split('.')[0]+'.py')
            if helper.is_file() and helper not in files:
                files.add(helper)
                pending.append(helper)

records, payloads = [], {}
for p in sorted(files):
    rel = p.relative_to(ROOT).as_posix()
    data = p.read_bytes()
    shell = p.suffix=='.sh' or p.name.startswith(('Allrun','Allwmake','Allclean'))
    if shell:
        data = data.replace(b'\r\n',b'\n')
    payloads[rel] = (data, shell)
    records.append((rel,len(data),hashlib.sha256(data).hexdigest()))

listing = ['# FGM OpenFOAM Linux kaynak listesi', '',
           'Hedef: OpenCFD OpenFOAM v2106, Linux/WSL. Beş çözücü ve altı FGM kütüphanesi.', '',
           'Derlenmiş dosyalar, büyük FGM tabloları, arşivler, koşu zaman klasörleri ve loglar dahil değildir.',
           'Tutorial başlangıç girdileri, mekanizmalar, ağ girdileri ve gerekli ortak Python yardımcıları dahildir.',
           'Yeni realizable EWT testlerinin küçük sentetik tabloları çalıştırılabilir test girdisi olarak dahildir.',
           'Bazı eski yardımcı betikler Windows çalıştırıcısını kullanır; Windows binary/runtime paketi dahil değildir.',
           'Kaynak betikleri korunmuştur; tüm tutoriallar tabloları yeniden üretmeden doğrudan çalıştırılamaz.', '',
           '## Kod ve derleme dosyaları', '']
for rel, _, _ in records:
    p=Path(rel)
    if p.suffix in source_ext or p.name in {'files','options','Allrun','Allwmake','Allclean'}:
        listing.append('- `'+rel+'`')
listing += ['', 'Tüm paket dosyaları ve SHA-256 değerleri: DOSYA_MANIFEST.csv.',
            f'Toplam kaynak/girdi dosyası: {len(records)}.', '']
listing_text='\n'.join(listing)
stream=io.StringIO(newline='')
writer=csv.writer(stream);writer.writerow(['path','bytes','sha256']);writer.writerows(records)
readme='''FGM OpenFOAM Linux kaynak paketi

OpenCFD OpenFOAM v2106 gerektirir (OpenFOAM Foundation ile aynı API değildir).
Arşivi açtıktan sonra paket kökünde:

  source /usr/lib/openfoam/openfoam2106/etc/bashrc
  bash openfoam/Allwmake
  source openfoam/env.sh

Allwmake sistem kurulumunu değiştirmez; proje içine derler. Hibrit spray için
kurulu OpenFOAM'un src/lagrangian/intermediate kaynakları da bulunmalıdır.
Uyumluluk kütüphanesi Linux geçici klasöründe hazırlanır. Ayrıntılar:
openfoam/HYBRID_SPRAY.md ve openfoam/README.md.

Python tablo/case araçları için isteğe bağlı sanal ortam:
  python3 -m venv .venv
  . .venv/bin/activate
  pip install -r requirements-linux-tools.txt

Bu kaynak arşividir; OpenFOAM kurulumu, büyük yanma tabloları ve hesaplama
sonuçları içermez. Realizable EWT testlerinin küçük sentetik tabloları dahildir.
Bazı tutorial betikleri eski yerel çıktı yollarına veya
Windows çalıştırıcısına başvurur; Linux'ta üretilmiş case'i ilgili solver ile
çalıştırın. Shell betiklerinin satır sonları arşivde LF olarak düzenlenmiştir.
Orijinal çalışma dosyalarına dokunulmamıştır.

KOD_LISTESI.md: kaynak kod listesi.
DOSYA_MANIFEST.csv: tüm kaynak/girdi dosyaları ve arşiv içeriklerinin SHA-256'sı.
Lisans: openfoam/COPYING ve dosya başlıkları.
'''
extras={'KOD_LISTESI.md':listing_text.encode(), 'DOSYA_MANIFEST.csv':stream.getvalue().encode(),
        'PAKET_BILGISI.txt':readme.encode(),
        'requirements-linux-tools.txt':b'cantera>=3.1,<4\nnumpy>=1.26,<3\nscipy>=1.12,<2\nmatplotlib>=3.8,<4\n'}
archive=OUT/'FGM_OpenFOAM_Linux.zip'
with zipfile.ZipFile(archive,'w',compression=zipfile.ZIP_DEFLATED,compresslevel=9) as z:
    for name,(data,shell) in payloads.items():
        info=zipfile.ZipInfo('FGM_OpenFOAM_Linux/'+name)
        info.create_system=3
        info.external_attr=((0o100755 if shell else 0o100644)<<16)
        info.compress_type=zipfile.ZIP_DEFLATED
        z.writestr(info,data)
    for name,data in extras.items():
        z.writestr('FGM_OpenFOAM_Linux/'+name,data)
with zipfile.ZipFile(archive) as z:
    assert z.testzip() is None
    for name,_,digest in records:
        assert hashlib.sha256(z.read('FGM_OpenFOAM_Linux/'+name)).hexdigest()==digest, name
for name,data in extras.items():
    (OUT/name).write_bytes(data)
(OUT/'ARSIV_SHA256.txt').write_text(hashlib.sha256(archive.read_bytes()).hexdigest()+'  '+archive.name+'\n')
print(archive)
print(f'{len(records)} files; {archive.stat().st_size/1024**2:.2f} MiB; CRC and all SHA-256 checks passed')
