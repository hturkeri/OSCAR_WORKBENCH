"""ortak.py: tur komutlarının ortak yolları ve yardımcıları. Hiçbir şey yazmaz."""
import json, re, shutil, signal, sys, time
from pathlib import Path
sys.dont_write_bytecode = True
if hasattr(signal, 'SIGPIPE'): signal.signal(signal.SIGPIPE, signal.SIG_DFL)
sys.stdout.reconfigure(encoding='utf-8', errors='replace')
BU = Path(__file__).resolve().parent; AERO = BU.parent; KOK = AERO.parent
TURLAR = KOK / 'calisma_mcp/swirler_dudak_yuvarlatma'; DP = KOK / 'proje_files/dp0'; PROJE = KOK / 'proje.wbpj'
KURAL = json.loads((BU / 'kurallar.json').read_text('utf-8')); DT = KURAL['kosu']['dt']


def dur(mesaj, kod=2):
    print('DURDU: ' + mesaj); sys.exit(kod)

def tur_no(s):
    m = re.fullmatch(r'(?:tur[ _]?)?(\d+)', str(s).strip(), re.I)
    return int(m[1]) if m else dur('tur numarası anlaşılmadı: %r (örnek: 13)' % s)

def tur_klasoru(n):
    return TURLAR / KURAL['tur_klasoru_istisna'].get(str(n), 'tur%d' % n)

def step(s):
    """Tur numarası ya da STEP yolu -> STEP yolu."""
    y = Path(s) if str(s).lower().endswith(('.step', '.stp')) else tur_klasoru(tur_no(s)) / 'cc.step'
    return y if y.is_file() else dur('STEP dosyası yok: %s' % y)

def model_oku(d):
    try: return json.loads((d / 'setup/case/foamstudio.json').read_text('utf-8'))
    except (OSError, ValueError): return None

def mcfd(n):
    """Tur n'in CFD klasörleri (setup başlığı 'Tur n' ile başlayan MCFD-*), numara sırasıyla."""
    L = []
    for d in DP.glob('MCFD*'):
        m = model_oku(d)
        if m and re.match(r'Tur %d\b' % n, m.get('title') or ''): L.append(d)
    return sorted(L, key=lambda d: int((re.search(r'-(\d+)$', d.name) or [0, 0])[1]))

def vaka(n):
    L = mcfd(n)
    return L[-1] if L else dur('Tur %d için CFD hücresi bulunamadı (başlığı "Tur %d" ile başlayan MCFD-* yok)' % (n, n))

def kayitlar(case):
    """Bütün işlemci klasörlerinde eksiksiz bulunan zamanlar (>0): [(iterasyon, ad)]."""
    P = [p for p in case.glob('processor[0-9]*') if p.is_dir()]; Z = None
    for p in P:
        z = {q.name for q in p.iterdir() if re.fullmatch(r'[\d.]+(e-?\d+)?', q.name) and float(q.name) > 0 and (q / 'phi').exists() and (q / 'U').exists()}
        Z = z if Z is None else Z & z
    return sorted((round(float(z) / DT), z) for z in Z or ())

def gunluk(case):
    y = case / 'log.simpleSprayFGMFOAM'
    return y if y.is_file() else None

def son_iterasyon(case):
    y = gunluk(case)
    if not y: return None
    with open(y, 'rb') as f:
        f.seek(0, 2); f.seek(max(0, f.tell() - 200000)); t = f.read().decode('latin1')
    m = re.findall(r'^Time = (\S+)', t, re.M)
    return round(float(m[-1]) / DT) if m else 0

def kosu(case):
    """(durum, günlüğün yaşı s). 'çalışıyor' ancak günlük son 5 dakikada büyüdüyse yazılır."""
    try: d = json.loads((case / 'wb_kosu.json').read_text('utf-8')).get('durum')
    except (OSError, ValueError): d = None
    y = gunluk(case); yas = time.time() - y.stat().st_mtime if y else None
    if d in ('calisiyor', 'hazirlaniyor'): d = 'çalışıyor' if yas is not None and yas < 300 else 'belirsiz (günlük %s)' % ('yok' if yas is None else '%.0f dk eski' % (yas / 60))
    return d or 'başlamadı', yas

def bos_gb(): return shutil.disk_usage(KOK).free / 1e9
