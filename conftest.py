"""Kök pytest yapılandırması.

Ayrık hücre işleri (workbench.core.celljobs, CANLI_IZLEME_PLAN §3.6) mevcut testlerde kapalıdır: motorlar süreç
içinde çalışır. Ayrık kipi sınayan testler `monkeypatch.setenv("MTAGWB_DETACH", "1")` ile açıkça açar.
"""
import os

os.environ.setdefault("MTAGWB_DETACH", "0")
