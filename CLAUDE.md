@AGENTS.md

# Workbench projesinde Codex'e görev gönderme

Kullanıcı Codex'e iş vermeni istediğinde proje kökünden Bash aracıyla aşağıdaki komutu çalıştır. Görevi, ilgili dosyaları ve beklenen sonucu standart girdiye yaz. Tırnaklı heredoc Türkçe metni ve kod örneklerini kabuk yorumlamasından korur.

```bash
powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File kurulum/ask_codex.ps1 <<'CODEX_TASK'
README.md dosyasını incele ve Workbench uygulamasının giriş noktasını bildir.
CODEX_TASK
```

İnceleme için varsayılan kip salt okunurdur. Kullanıcının istediği kod değişikliklerini devrederken komuta `-Write` ekle. Codex çalışırken aynı dosyaları düzenleme. Her çağrı ayrı oturum açar. Takip görevinde önceki bulguları aktar. Süreç tamamlandığında çıkış kodunu kontrol et, sonucu oku ve değişiklik istendiyse etkilenen dosyaları ve test sonuçlarını doğrula.
