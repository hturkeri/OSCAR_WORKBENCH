from pathlib import Path
import re,json
import release_summary,pack
D=Path(__file__).resolve().parent
def fmt(n,places=2):return f'{n:,.{places}f}'.translate(str.maketrans({'.':',',',':'.'}))
def count(n):return fmt(n,0)
def load(s):return json.loads((D/s).read_text(encoding='utf8'))
def build():
    data=release_summary.build()
    q=load('pipe5final/repair.json')
    assert q['deepSearchSkipped']
    a=q['report']
    b=load('pipe10/raw/summary.json')
    assert a['status']=='FAIL' and b['status']=='ERROR'
    def size(k):return count(a['sets'].get(k,{}).get('count',0))
    diag=(D/'pipe10/diag/geometry.log').read_text(encoding='latin1')
    lines='\n'.join(x.strip() for x in diag.splitlines() if x.strip().startswith('***') or 'Failed ' in x or 'Mesh OK.' in x)
    stopped=load('pipe10/diag/geometry.log.json')['stopped']
    geometry='Ek olarak yalnızca -allGeometry seçeneğiyle yapılan deneme de bellek sınırına ulaştı.' if stopped else 'OpenFOAM yalnızca -allGeometry seçeneğiyle 52,80 saniyede denetimi tamamladı ve 7,94 GiB tepe RAM kullandı. İki kalite denetimi başarısız oldu. OpenFOAM 108.527 içbükey hücre buldu ve lowQualityTetFaces kümesine 27.804 benzersiz yüz yazdı. Bu koşu tam topoloji denetimini içermiyor. Bu ağ üzerinde otomatik onarım çalıştırılmadı.\n\n'+chr(96)*3+'\n'+lines+'\n'+chr(96)*3
    intro=(D/'rapor_giris.md').read_text(encoding='utf8')
    text=intro+f"""

### STEP ile üretilen büyük polihedral ağlar

| Geometri | Hücre | Üretim | Motor tepe RAM | Ham standart | Ham ayrıntılı |
|---|---:|---:|---:|---|---|
| Kutu | 969.666 | 34,76 sn | 2,52 GiB | Geçti | 79.029 içbükey hücre |
| Boru, 100 katman | 4.786.275 | 114,78 sn | 6,08 GiB | Geçti | Üç denetim başarısız |
| Boru, 100 katman | 9.617.436 | 257,78 sn | 12,44 GiB | Geçti | Bellek sınırında kesildi |

- **969.666 hücre** için 29,95 saniyelik onarım sonrasında standart ve ayrıntılı denetim toplam 35,47 saniye sürdü. Sonuç iki denetimde de Mesh OK oldu.
- **4.786.275 hücre** için ham ağda OpenFOAM 72.387 içbükey hücre, lowQualityTetFaces kümesinde 23.346 benzersiz yüz ve determinant eşiğinin altında 1.192 hücre saptadı. İlk onarım denemesi tüm katman alt dizilerini tararken durduruldu. C++ sütun takibi ve derin arama sınırı eklenince yeniden çalıştırıldı. Son denemede {fmt(q['seconds'])} saniyelik onarım sonrası içbükey hücre sayısı {size('concaveCells')}, düşük kaliteli tetra yüz sayısı {size('lowQualityTetFaces')}, düşük determinantlı hücre sayısı {size('underdeterminedCells')} oldu. En küçük determinant {fmt(a['metrics']['minDeterminant'],8)} ölçüldü. Düşük determinantlı hücre sayısı artmış, en küçük determinant 0,00042067 değerinin altına inmiştir. Bu aday reddedildi.
- **9.617.436 hücre** için standart checkMesh 29,50 saniyede Mesh OK verdi. En yüksek açı 69,73°, maksimum skewness 1,987 oldu. Birleşik ayrıntılı kontrol 115,66 saniye sonra bellek korumasıyla kesildi. checkMesh işleminin tepe çalışma kümesi 13,83 GiB oldu. Motorun kendi ön denetimi 108.527 içbükey hücre ve tetra ayrıştırması sorunlu 27.804 yüz bildirdi. Bu sayılar OpenFOAM'dan alınmış bir onay değildir. Ağa kalite onayı verilmedi.

{geometry}

### Katman kalınlığı ve yüzey çözünürlüğü

Boru örneğinde 12 katman, 0,045 mm ilk yükseklik ve 1,09 büyüme oranı kullanıldı. Maksimum eleman boyutu 1,2 mm iken onarım sonrası 362 yüz tetra ayrıştırma denetimini geçemedi. Aynı geometri ve katman ayarlarında 0,7 mm üst sınır ile 51.359 hücre ve 6.380 katman sütunu oluştu. Her iki denetim geçti. Ayrı bir 40 normal yumuşatma geçişli denemede de 51.421 hücre ile başarı sağlandı. Bu deneyler boruya özeldir. Kullanıcı proje ayarlarına otomatik olarak uygulanmadı. Geçen profil run/boru12.cfg dosyasında bulunur.

## Dosyalar ve sınırlar

Dogrulama.csv temel sonuçları, ham ve onarılmış durumları, test sürelerini ve SHA-256 değerlerini içerir. Sonuç alınamayan ölçümler boş bırakılmıştır. NOTLAR.md başlatma, geri dönüş, derleme, çalışma kapsamı ve tekrarlanabilir test komutlarını açıklar. Paket içinde çalıştırma günlükleri bulunur. Bazı günlüklerdeki geçici dizinler yalnızca ilgili test sırasında mevcuttu.

Sıradaki teknik öncelik, derin katmanlarda düşük determinant ve yüz ayrıştırma sorunlarını katmanlar oluşturulmadan azaltmak ve büyük polihedral ağları daha geniş bellekli bir sistemde yeniden doğrulamaktır. Bu sürümün başarısı kontrol ağlarından bütün geometrilere genellenmemelidir.
"""
    (D/'PolyMesher_8_15_Raporu.md').write_text(text,encoding='utf8')
    print(geometry)
    pack.bundle()
if __name__=='__main__':build()
