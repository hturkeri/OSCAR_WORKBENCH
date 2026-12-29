# Aerojet yanma odası: tasarım turları

Bu klasörden başlatılan oturum, 45° sektör yanma odasının tasarım turlarını yürütür: kural denetimi → CAD ve kesit → ağ → soğuk akış → reaktif akış → ölçüm → değerlendirme → sonraki tur önerisi. Komutlar `.claude/skills/` içindedir; ana komut `/tasarla`. Yanıtlar Türkçe, tam cümle, sayılar birimiyle.

## Zorunlu kurallar (hasret'in kararları; sayılar `komut/kurallar.json`)

1. Kubbe sacı 1 mm.
2. Birincil deliklerin kubbeye eksenel uzaklığı ≥ 0,5 × kubbe yüksekliği. Kubbe yüksekliği 38 mm iken sıcak kubbe yüzünden 19 mm, yani delik x ≥ 22,8 mm.
3. Eğik kubbe köşe duvarı motor eksenine en çok 45°.
4. Swirler göbeği r = 4,6 mm, düz ve basit; enjektör yeri değişmez. Swirler alanı yalnız uçtan büyür.
5. Katmanlı imalat: eksen dik, kubbe altta, swirler kubbeyle tek parça, bilezik yok. Malzeme bilinmiyor.
6. Çözücü yalnız MiHAD Corrected. Reaktif koşu önceki sonuçtan uyarlanan alanla başlamaz, normal Initialize ile başlar. Patch hiçbir hücreyi düşürmez.
7. Çalışma şartı (tam halka): 0,68 kg/s hava, 14 g/s yakıt, 470 K hava, 350 K yakıt, 370 000 Pa. Sektör bunun sekizde biridir.

Bu kurallara uymayan tasarım ağa ve çözüme gitmez. Kuralı ancak hasret değiştirir.

## Hedefler (Claude'un seçimi, zorunlu değil)

Swirler payı %22–27, soğukta statik kayıp < %5, göbek boyunca ters akış uçtan en çok 1 mm içeri. Tutmazsa söyle, turu kendiliğinden iptal etme. Kubbeye yapışma oranı yalnız raporlanır.

## Çalışma kuralları

- Var olan tur klasörünün, CAD dosyasının ya da CFD hücresinin üzerine yazma; her tur yeni klasör ve yeni hücredir. Dosya silme; yer açmak gerekiyorsa önce sor.
- Çözücü koduna, `casewriter.py`'ye ve `bilesenler\` altına dokunma.
- Aynı anda tek ağır iş: ağ, çözücü ya da CAD üretimi. Başlatmadan önce `tur.py durum` ile koşu olup olmadığına bak; varsa sor. Süren koşuyu istenmeden durdurma.
- Diskte 10 GB'tan az yer varsa koşu başlatmadan sor.
- Her sayı bir betik çıktısından gelsin; hangi dosyadan geldiğini yaz. Ölçmediğini "ölçülmedi" diye söyle.
- Yeni betik `hesap\` ya da `komut\` içine girer, `BENI_OKU.md`'ye bir satır eklenir.

## Python (ANSYS_WORKBENCH klasöründeki yollar; bu klasörden `..\` ile)

- STEP okuyanlar (`kural_denetle.py`, `kesit.py`, `ag_hazirla.py`): `py -3.11 komut\<betik>`; `cadquery-ocp` 7.9 ister, 8 çalışmaz.
- Ötekiler (`tur.py`, `vaka.py`, `sekil.py`, `hesap\*`): `..\.venv\Scripts\python.exe <betik>`.

## Bilinen tuzaklar

- **Yakıt dengesi:** MiHAD her vakada `div(phi,Zmean/Zvar/C/ha)` için `bounded` yazar. Spreyli koşularda bu ayar fazladan yakıt üretiyor (Tur 11: 1,67 g/s buharlaştı, 2,52 g/s çıktı). `vaka.py bounded N` bu sözcüğü kaldırır. **Düzeltme 24.12.2026 itibarıyla hiçbir koşuda sınanmadı**; ilk reaktif kayıtta h16 yakıt dengesine bakmadan φ ve sıcaklıktan sonuç çıkarma. Çözüm hücresi her başlayışta (devam ettirmede de) ayarı geri yazar.
- MiHAD yalnız son iki kaydı tutar, kayıt 100 iterasyonda birdir. it. 500 kaydı ancak it. 700 yazılana kadar durur.
- CAD için `C:\dev\src\086\mitcad\build\dev\mitcad-cli.exe` gerekir; `bilesenler` içindeki sürüm yüz adlarını düşürür. Çizim betiği bunu denetler.
- Swirler uç yarıçapını MitCad penceresinden değil, `turN_yap.py` ile değiştir; soğuk koninin köşesi betikte hesaplanır.
- Tek sektörlü periyodik model bütün sektörleri aynı davranmaya zorlar; komşu swirlerler arasındaki değişimli desenleri göstermez.
