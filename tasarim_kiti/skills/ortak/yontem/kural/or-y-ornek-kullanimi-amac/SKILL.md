---
name: or-y-ornek-kullanimi-amac
description: "Çözülmüş örnekleri kullanma: Amaç. Çözülmüş örnek bankasını (rag_ornek_ara) doğru kullanma; yolu örnekten al, sayıları istekten al."
---

# Çözülmüş örnekleri kullanma — Amaç

Mimari: ortak · Grup: yontem / kural. Aynı konunun diğer parçaları: `or-y-ornek-kullanimi-yontem`.

Model ince ayarla eğitilmediğinde (temel Qwen) uzmanlığı her istekte, benzer çözülmüş örneklerden alır.
Örnek bankası YAN-AI'nin 10 katlık eğitim setidir (hesap, AeroJET CFD inceleme, RCA vakaları, atölye akışları,
kit istekleri, kavram soruları). Bu, eğitimin yerine geçen "dinamik az-örnekli" yöntemdir.

### Ne zaman
Her yeni istekte, araç çağırmadan önce bir kez. İstek değişirse yeniden.
