"""hesaplar_yaz.py: her modülün başındaki tanım ve formülü HESAPLAR.md'ye toplar (formül ile kod ayrışmasın diye tek kaynak koddur)."""
import ast
from pathlib import Path
K = Path(__file__).resolve().parent
SON = '''
## Hesaplanabilir, ama burada henüz yok

| Hesap | Ne gerekiyor |
|---|---|
| Tur 3 | 1000. iterasyon kaydı yok, koşu 508. iterasyonda kalmış; öteki turlarla karşılaştırılamaz |
| Kanal içi ayrıntılı ters akış profili | `orijinal/tur7_11/kopma/kanal` betikleri var; h05 yalnız geri debiyi verir |
| Zaman ortalaması (salınan akış için) | Birkaç yüz iterasyon boyunca art arda kayıt. Tur 1–6 için eskileri `orijinal/swirler/olcum` içinde |
| Zayıf söndürme sınırı (LBO) | Yakıtı adım adım azaltan ek reaktif koşular |
| Eşit olmayan komşu swirler etkisi | İki sektörlü (90°) model |

## Bu modelle hesaplanamaz

| Hesap | Neden |
|---|---|
| NOx | Kullanılan kimyasal mekanizmada azot oksit yok |
| İs | İs modeli yok |
| Kesin kubbe ve liner metal sıcaklığı | Duvarlar adyabatik; katıyla birlikte ısı çözümü (CHT) gerekir. h17 korelasyonlarla tahmin verir, h15 yalnız duvara komşu gazı verir |
| Akustik, alev titreşimi | Çözüm zamandan bağımsız (RANS); LES ya da URANS gerekir |
| Damla parçalanması ve gerçek damla dağılımı | Sprey tek boy 30 mikron damla olarak veriliyor, parçalanma modeli kapalı |
'''
if __name__ == '__main__':
    L = ['# Hesaplar: tanım, formül, betik', '', 'Bu dosya `hesap/hesaplar_yaz.py` ile kodun başlıklarından üretilir. Ortak okuyucu: `hesap/aero_oku.py`.', '']
    for f in sorted(K.glob('h[0-9][0-9]_*.py')):
        b, *g = ast.get_docstring(ast.parse(f.read_text('utf-8'))).split('\n'); L += ['## %s · `hesap/%s`' % (f.stem[:3], f.name), '', b, '', '```text', *g, '```', ''] if g else ['## %s · `hesap/%s`' % (f.stem[:3], f.name), '', b, '']
    b = ast.get_docstring(ast.parse((K / 'tahminler.py').read_text('utf-8'))); L += ['## Tahminler · `hesap/tahminler.py`', '', '```text', b, '```']
    (K.parent / 'HESAPLAR.md').write_text('\n'.join(L) + '\n' + SON, 'utf-8')
