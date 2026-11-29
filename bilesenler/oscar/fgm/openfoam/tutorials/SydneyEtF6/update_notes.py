"""Refresh the case preparation notes after the Marinov integration."""
from pathlib import Path
import json
HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[2];case=ROOT/'output/SydneyEtF6/axisymmetric2D'
p=HERE/'README.txt';s=p.read_text(encoding='utf-8')
s=s.replace('FGM tablosu henüz bağlı değildir; bu haliyle yanma solver\'ı çalıştırılmamalıdır.',
'''Marinov etanol FGM/PDF tablosu bağlandı. 20 SIMPLE iterasyonluk kısa
entegrasyon denemesinin durumu execution.json ve smoke_report.json içindedir.''')
s=s.replace('Geçici thermo ile HP denge T≈2241.12 K ve U≈12.1228 m/s hesaplandı.',
            'Bağlı FGM tablosundan T=2243.299 K ve U=12.133577 m/s hesaplandı.')
start=s.index('FGM TABLOSU VE ÇALIŞTIRMA');end=s.index('KAYNAKLAR',start)
s=s[:start]+'''FGM TABLOSU VE ÇALIŞTIRMA
LLNL Marinov (1999) etanol mekanizması: 57 tür, 383 reaksiyon.
Kaynak CHEMKIN, thermo ve transport dosyaları mechanism/ içinde saklandı.
convert.py yalnız parser uyumu, tür adları ve mekanizmada kullanılan thermo
kayıtlarını düzenler; hız katsayılarını değiştirmez. Orijinal üçüncü-cisim
reaksiyon çakışmaları Cantera uyarısı olarak korunur (provenance.json).

Tablo bu projenin fgm.py ve pdf_table.py kodlarıyla üretildi:
7 Z, 41 c, 7 entalpi koordinatı; PDF 23 Zmean, 4 segregation, 41 c, 7 eta.
Counterflow-premixed K=500 s^-1; 298 K, 101325 Pa; iki paralel işlem.
Önceki büyük mekanizmayla 180 s sınırına takılan çözüm, Marinov ile bağımsız
stokiyometrik testte 49.4 s sürdü. Tam üretimde en uzun dilim 34.625 s;
7/7 dilim çözüldü, timeout veya interpolasyonla doldurma yok.
600 s/dilim üst sınırı güvenlik payıdır; hızlanma yalnız süre artırımı değildir.
Tablo sıcaklık kapsamı 250–2743.3 K. Bu kaba tablo entegrasyon denemesidir;
Z/c/eta çözünürlüğü ve entalpi kapsamı için duyarlılık çalışması yapılmadı.
Element ve Z korunumu ihracat kontrolünden geçti; max |Z hata|=6.657e-9.

Wedge koordinatları 16 anlamlı basamakla yazılır. Lagrangian izleyicinin
wedge yüzeyinde durmasını önlemek için front/back'te localInteraction
elastik yansıma (e=1, mu=0) kullanılır; gaz sınırları wedge kalır. Bu yüzeyler
parsel kaybettirmez. Diğer fiziksel çıkış/duvarlarda escape kullanılır.
Bu sektör yaklaşımının damlacık istatistiklerine etkisi ayrıca sınanmalıdır.

Proje kökünde, sırayla:
  .venv\\Scripts\\python.exe openfoam/tutorials/SydneyEtF6/mechanism/convert.py
  .venv\\Scripts\\python.exe openfoam/tutorials/SydneyEtF6/build_tables.py
  .venv\\Scripts\\python.exe openfoam/tutorials/SydneyEtF6/prepare.py --resume --pdf output/SydneyEtF6/pdf-marinov
  .venv\\Scripts\\python.exe openfoam/tutorials/SydneyEtF6/run.py --solve --iterations 20
  .venv\\Scripts\\python.exe openfoam/tutorials/SydneyEtF6/verify.py
  .venv\\Scripts\\python.exe openfoam/tutorials/SydneyEtF6/report_smoke.py
prepare --resume mevcut case girdilerini yeniden yazar; sonuçları korumak
için çözümden sonra yeniden hazırlamayın. run.py başlangıçta 0'dan çalışır.
20 SIMPLE iterasyonu fiziksel 20 saniye anlamına gelmez.

''' + s[end:]
if 'https://combustion.llnl.gov/archived-mechanisms/ethanol' not in s:
    s+='https://combustion.llnl.gov/archived-mechanisms/ethanol\n'
p.write_text(s,encoding='utf-8');(case/'README.txt').write_text(s,encoding='utf-8')
status='Marinov ethanol 57 species / 383 reactions; coarse project-generated integration table'
prep=HERE/'prepare.py';t=prep.read_text(encoding='utf-8').replace('COARSE INTEGRATION TABLE; ethanol mechanism not validated here',status);prep.write_text(t,encoding='utf-8')
m=json.loads((case/'case_summary.json').read_text());m['table_status']=status
(case/'case_summary.json').write_text(json.dumps(m,indent=2))
