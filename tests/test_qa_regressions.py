"""QA turunda bulunan hataların regresyon testleri."""
from __future__ import annotations

import locale
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from workbench.core.project import Project  # noqa: E402
from workbench.engines import base  # noqa: E402


def test_decode_line_utf8_and_cp1254(monkeypatch):
    assert base.decode_line("Hata: şğüöçİ\r\n".encode("utf-8")) == "Hata: şğüöçİ"
    monkeypatch.setattr(locale, "getpreferredencoding", lambda *_a, **_k: "cp1254")
    assert base.decode_line("Dosya bulunamadı: şğüöçİ\n".encode("cp1254")) == "Dosya bulunamadı: şğüöçİ"
    # UTF-8 yerelli (Linux) + UTF-8 olmayan bayt: Türkçe Windows aracı varsay (cp1254), '?' yığını değil
    monkeypatch.setattr(locale, "getpreferredencoding", lambda *_a, **_k: "UTF-8")
    assert base.decode_line("ağ üretildi".encode("cp1254")) == "ağ üretildi"


def test_run_process_decodes_cp1254_output():
    lines = []
    rc = base.run_process([sys.executable, "-c",
                           "import sys;sys.stdout.buffer.write('ağ şeması\\n'.encode('cp1254'))"],
                          log=lines.append, echo=False)
    assert rc == 0 and lines == ["ağ şeması"]


def test_run_process_cancel_does_not_hang_on_inherited_pipe(monkeypatch):
    """Süreç öldürülse de bir torun borunun yazma ucunu tutuyorsa (Windows'ta kopuk süreç) okuma sonsuza dek beklemez."""
    monkeypatch.setattr(base, "KILL_PIPE_GRACE", 0.6)
    code = ("import subprocess,sys,time\n"
            "subprocess.Popen([sys.executable,'-c','import time;time.sleep(8)'],start_new_session=True)\n"
            "time.sleep(60)\n")
    ev = threading.Event()
    threading.Timer(0.5, ev.set).start()
    t0 = time.monotonic()
    rc = base.run_process([sys.executable, "-c", code], cancel=ev, echo=False)
    assert rc == base.RC_CANCELLED
    assert time.monotonic() - t0 < 6.0


def test_relativizer_handles_forward_slash_and_drive_case():
    f = Project._relativizer(Path("C:\\Users\\Ayşe Yılmaz\\proje_files"))
    assert f("C:\\Users\\Ayşe Yılmaz\\proje_files\\dp0\\FFF\\mesh\\a.step") == "@files/dp0/FFF/mesh/a.step"
    assert f("C:/Users/Ayşe Yılmaz/proje_files/user_files/b.step") == "@files/user_files/b.step"   # Qt iletişim kutusu
    assert f("c:\\users\\ayşe yılmaz\\proje_files\\dp0\\x") == "@files/dp0/x"
    assert f("C:\\Users\\Ayşe Yılmaz\\proje_files") == "@files"
    # önek eşleşmesi dizin sınırında olmalı; başka sürücü/dizin dokunulmaz
    assert f("C:\\Users\\Ayşe Yılmaz\\proje_files2\\x") == "C:\\Users\\Ayşe Yılmaz\\proje_files2\\x"
    assert f("D:\\veri\\a.step") == "D:\\veri\\a.step"
    assert f("serbest metin") == "serbest metin"


def test_batch_survives_cp1254_console_with_arrow_in_message(tmp_path):
    """-B kipi: Türkçe Windows konsolunda (cp1254) '→' içeren hata iletisi yazdırılınca çökmemeli."""
    import os
    import subprocess
    script = tmp_path / "ok.py"
    script.write_text(
        "s = wb.add_system('fluid_flow')\n"
        "g = wb.add_system('geometry')\n"
        "try:\n"
        "    wb.connect(s.cells[4], g.cells[0], 'transfer')\n"
        "except Exception as e:\n"
        "    print('HATA:', e)\n"
        "print('devam')\n", encoding="utf-8")
    env = dict(os.environ, MTAGWB_FAKE_ENGINES="1", PYTHONIOENCODING="cp1254", QT_QPA_PLATFORM="offscreen")
    root = Path(__file__).resolve().parents[1]
    r = subprocess.run([sys.executable, str(root / "run_workbench.py"), "-B", "-R", str(script)],
                       capture_output=True, env=env, timeout=120)
    assert r.returncode == 0, r.stdout.decode("cp1254", "replace") + r.stderr.decode("cp1254", "replace")
    assert b"devam" in r.stdout
