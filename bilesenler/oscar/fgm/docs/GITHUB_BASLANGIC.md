# GitHub ilk kullanım rehberi

## Ne hazırlandı?

Bu proje, `fgm-studio` adlı **özel (private)** depoya kaynak kod olarak yüklenir.
Özel depoyu siz ve erişim verdiğiniz kişiler görebilir. Depoyu herkese açmak,
depo ayarlarında ayrıca yaptığınız bir işlemdir.

- **Repository / repo / depo:** Projenin GitHub'daki klasörü ve değişiklik geçmişi.
- **Git:** Dosyaların değişiklik geçmişini bilgisayarda tutan araç.
- **Commit:** Açıklaması olan bir kayıt noktası. Örneğin “Realizable EWT eklendi”.
- **Push:** Bilgisayardaki commit'leri GitHub'a gönderme.
- **Pull:** GitHub'daki yeni commit'leri bilgisayara alma.
- **Branch:** Ana sürümü bozmadan değişiklik geliştirmek için ayrı çalışma dalı.
- **main:** Bu deponun başlangıçtaki ana dalı.

## GitHub sayfasında nereden başlayacaksınız?

1. **Code** bölümünde dosyaları açabilirsiniz. README ilk açıklama sayfasıdır.
2. **Commits** bağlantısı kayıt geçmişini gösterir; dosya değişikliklerini karşılaştırır.
3. Yeşil **Code → Download ZIP**, o andaki kaynak dosyalarını indirir. ZIP,
   Git geçmişini içermez; düzenli geliştirme için `git clone` tercih edilir.
4. **Issues**, hata ve geliştirme notlarını tutmak içindir.
5. **Settings → Collaborators**, erişim vereceğiniz kişileri yönetir.

## Bilgisayardaki iki klasör

Orijinal geliştirme klasörü değiştirilmeden korunmuştur. İlk GitHub sürümü,
onun içindeki `github/fgm-studio` adlı temiz kaynak kopyasından hazırlanmıştır.
Bu iki klasör **otomatik eşitlenmez**. Asıl klasörde yapılan sonraki değişiklikler
kendiliğinden GitHub'a gitmez. Güncellemeleri temiz Git klasörüne aktarmak veya
bundan sonra doğrudan Git klasöründe geliştirmek gerekir.

GitHub'daki **Code → HTTPS** adresini kullanarak başka bilgisayarda:

```bash
git clone <GitHub-depo-adresi>
cd fgm-studio
```

## Yeni bir değişikliği kaydetme

Git deposunun bulunduğu klasörde:

```bash
git status
git diff
git add <degistirdiginiz-dosya>
git commit -m "Yaptigim degisikligin kisa aciklamasi"
git push
```

`git status` hangi dosyaların değiştiğini; `git diff` satır farklarını gösterir.
İlk aşamada `git add .` yerine ilgili dosyaları seçmek, istemeden sonuç veya
başka dosya eklemeyi önler. `.gitignore`, büyük çıktıları ve yerel ortamı dışarıda tutar.

Birden fazla bilgisayarda çalışıyorsanız, değiştirmeye başlamadan önce:

```bash
git pull --ff-only
```

Hata verirse zorla üzerine yazmayın; farkları birlikte inceleyin.

## Neler yüklenmedi?

Sanal ortam, OpenFOAM binary/runtime, setup EXE'leri, büyük FGM tabloları,
hesaplama sonuçları, kişisel proje klasörleri ve eski ZIP/RAR arşivleri.
GitHub kaynak geçmişi içindir; büyük çıktıların tamamının yedeği değildir.

Giriş Git Credential Manager ile yapılır. Parola veya erişim anahtarını kaynak
kod içine, commit mesajına veya sohbet mesajına yazmayın.
