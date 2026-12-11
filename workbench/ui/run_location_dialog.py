"""Hücreye sağ tık ▸ Çalıştırma Konumu… (STAR-CCM+ "Run on" benzeri).

1) Bu bilgisayarda seri  2) Bu bilgisayarda N işlemciyle paralel  3) HPC kümesinde (SSH: IP, kullanıcı, parola / anahtar).
Hücreye yalnız `run_mode` ve `nprocs` yazılır; küme profili Workbench ayarlarında (settings.json, parolasız), parola
işletim sisteminin anahtar zincirinde ya da yalnız bu oturumun belleğinde tutulur.
"""
from __future__ import annotations

import os
import threading

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtWidgets import (QButtonGroup, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout,
                               QGroupBox, QHBoxLayout, QLabel, QLineEdit, QPlainTextEdit, QPushButton, QRadioButton,
                               QSpinBox, QTabWidget, QVBoxLayout, QWidget)

from workbench.core import hpc

KIND_TEXT = {"mesh": "polyMesher (ağ)", "solution": "OSCAR (çözüm)"}


class _Relay(QObject):
    done = Signal(bool, str)


class RunLocationDialog(QDialog):
    def __init__(self, kind: str, cell_settings: dict | None, settings, parent=None, title: str = ""):
        super().__init__(parent)
        self.kind = kind
        self.settings = settings
        self.setObjectName("runLocationDialog")
        self.setWindowTitle("Çalıştırma Konumu" + (f" — {title}" if title else ""))
        self.resize(620, 560)
        default_mode, default_n = ("parallel", 0) if kind == "mesh" else ("serial", 1)
        mode, n = hpc.run_location(cell_settings, None, default_mode=default_mode, default_n=default_n)
        n_raw = (cell_settings or {}).get("nprocs", default_n)
        try:
            n_cell = int(n_raw)
        except (TypeError, ValueError):
            n_cell = default_n
        prof = hpc.load_profile(settings)
        lay = QVBoxLayout(self)
        head = QLabel(f"<b>{KIND_TEXT.get(kind, kind)}</b> nerede çalışsın?")
        lay.addWidget(head)

        # ---- 1-2-3
        self.group = QButtonGroup(self)
        self.rb_serial = QRadioButton("1 — Bu bilgisayarda seri (1 işlemci)")
        self.rb_serial.setObjectName("rbSerial")
        self.rb_par = QRadioButton("2 — Bu bilgisayarda paralel")
        self.rb_par.setObjectName("rbParallel")
        self.rb_hpc = QRadioButton("3 — HPC kümesinde (SSH)")
        self.rb_hpc.setObjectName("rbHpc")
        for i, rb in enumerate((self.rb_serial, self.rb_par, self.rb_hpc)):
            self.group.addButton(rb, i)
        cores = os.cpu_count() or 1
        self.sp_local = QSpinBox()
        self.sp_local.setObjectName("spLocalProcs")
        self.sp_local.setRange(0 if kind == "mesh" else 2, 4096)
        if kind == "mesh":
            self.sp_local.setSpecialValueText("tüm çekirdekler")
        self.sp_local.setValue(n_cell if mode == "parallel" else (0 if kind == "mesh" else min(4, max(2, cores))))
        if kind != "mesh" and self.sp_local.value() < 2:
            self.sp_local.setValue(min(4, max(2, cores)))
        self.sp_hpc = QSpinBox()
        self.sp_hpc.setObjectName("spHpcProcs")
        self.sp_hpc.setRange(1, 100000)
        self.sp_hpc.setValue(max(1, n_cell) if mode == "hpc" else max(1, n_cell, 16))
        r1 = QHBoxLayout()
        r1.addWidget(self.rb_serial)
        r1.addStretch(1)
        r2 = QHBoxLayout()
        r2.addWidget(self.rb_par)
        r2.addWidget(self.sp_local)
        r2.addWidget(QLabel("işlemci" + (" (OpenMP iş parçacığı)" if kind == "mesh" else " (decomposePar + MPI)")
                            + f" — bu bilgisayar: {cores}"))
        r2.addStretch(1)
        r3 = QHBoxLayout()
        r3.addWidget(self.rb_hpc)
        r3.addWidget(self.sp_hpc)
        r3.addWidget(QLabel("işlemci"))
        r3.addStretch(1)
        for r in (r1, r2, r3):
            lay.addLayout(r)
        {"serial": self.rb_serial, "parallel": self.rb_par, "hpc": self.rb_hpc}[mode].setChecked(True)

        # ---- HPC profili
        self.box = QGroupBox("HPC bağlantısı (tüm hücreler için ortak)")
        self.box.setObjectName("hpcBox")
        tabs = QTabWidget()
        bl = QVBoxLayout(self.box)
        bl.addWidget(tabs)
        w1 = QWidget()
        f1 = QFormLayout(w1)
        self.ed_host = QLineEdit(prof.host)
        self.ed_host.setObjectName("edHost")
        self.ed_host.setPlaceholderText("ör. 10.0.0.5 ya da hpc.kurum.local")
        self.sp_port = QSpinBox()
        self.sp_port.setRange(1, 65535)
        self.sp_port.setValue(int(prof.port))
        hr = QHBoxLayout()
        hr.addWidget(self.ed_host, 1)
        hr.addWidget(QLabel("port"))
        hr.addWidget(self.sp_port)
        f1.addRow("Adres (IP)", hr)
        self.ed_user = QLineEdit(prof.user)
        self.ed_user.setObjectName("edUser")
        f1.addRow("Kullanıcı adı", self.ed_user)
        self.cb_auth = QComboBox()
        self.cb_auth.setObjectName("cbAuth")
        self.cb_auth.addItem("Parola", "password")
        self.cb_auth.addItem("SSH anahtarı", "key")
        self.cb_auth.setCurrentIndex(1 if prof.auth == "key" else 0)
        f1.addRow("Kimlik doğrulama", self.cb_auth)
        self.ed_pw = QLineEdit(hpc.get_password(prof.host, prof.user) or "" if prof.host else "")
        self.ed_pw.setObjectName("edPassword")
        self.ed_pw.setEchoMode(QLineEdit.Password)
        f1.addRow("Parola", self.ed_pw)
        kr = hpc.keyring_available()
        self.ck_remember = QCheckBox("Parolayı hatırla (Windows Kimlik Bilgisi Yöneticisi)" if kr else
                                     "Parolayı hatırla (anahtar zinciri yok: yalnız bu oturumda tutulur)")
        self.ck_remember.setObjectName("ckRemember")
        self.ck_remember.setChecked(kr)
        self.ck_remember.setEnabled(kr)
        f1.addRow("", self.ck_remember)
        kp = QHBoxLayout()
        self.ed_key = QLineEdit(prof.key_path)
        self.ed_key.setObjectName("edKey")
        self.ed_key.setPlaceholderText("boş: ~/.ssh/id_* ve ssh-agent")
        bk = QPushButton("…")
        bk.setFixedWidth(28)
        bk.clicked.connect(self._pick_key)
        kp.addWidget(self.ed_key, 1)
        kp.addWidget(bk)
        f1.addRow("Anahtar dosyası", kp)
        self.ed_root = QLineEdit(prof.remote_root)
        self.ed_root.setObjectName("edRemoteRoot")
        f1.addRow("Kümedeki çalışma kökü", self.ed_root)
        tabs.addTab(w1, "Bağlantı")

        w2 = QWidget()
        f2 = QFormLayout(w2)
        self.cb_sched = QComboBox()
        self.cb_sched.setObjectName("cbScheduler")
        for k in hpc.SCHEDULERS:
            self.cb_sched.addItem(hpc.SCHEDULER_TEXT[k], k)
        self.cb_sched.setCurrentIndex(max(0, list(hpc.SCHEDULERS).index(prof.scheduler)
                                          if prof.scheduler in hpc.SCHEDULERS else 0))
        f2.addRow("İş zamanlayıcı", self.cb_sched)
        self.ed_queue = QLineEdit(prof.queue)
        self.ed_queue.setPlaceholderText("boş: varsayılan")
        f2.addRow("Kuyruk / partition", self.ed_queue)
        self.ed_account = QLineEdit(prof.account)
        f2.addRow("Hesap (-A)", self.ed_account)
        self.ed_wall = QLineEdit(prof.walltime)
        f2.addRow("Süre sınırı (sa:dk:sn)", self.ed_wall)
        self.sp_nodes = QSpinBox()
        self.sp_nodes.setRange(1, 10000)
        self.sp_nodes.setValue(int(prof.nodes))
        f2.addRow("Düğüm sayısı", self.sp_nodes)
        self.ed_dir = QPlainTextEdit(prof.extra_directives)
        self.ed_dir.setPlaceholderText("#SBATCH --mem=0\n#SBATCH --exclusive")
        self.ed_dir.setMaximumHeight(60)
        f2.addRow("Ek yönergeler", self.ed_dir)
        tabs.addTab(w2, "Zamanlayıcı")

        w3 = QWidget()
        f3 = QFormLayout(w3)
        self.ed_env = QPlainTextEdit(prof.env_setup)
        self.ed_env.setObjectName("edEnvSetup")
        self.ed_env.setPlaceholderText("module load openmpi\nsource /opt/OpenFOAM-v2106/etc/bashrc")
        self.ed_env.setMaximumHeight(70)
        f3.addRow("Ortam hazırlığı", self.ed_env)
        self.ed_mpirun = QLineEdit(prof.mpirun)
        f3.addRow("MPI başlatıcı", self.ed_mpirun)
        self.ed_pm = QLineEdit(prof.polymesher)
        self.ed_pm.setObjectName("edRemotePolyMesher")
        self.ed_pm.setPlaceholderText("kümedeki polyMesher (Linux derlemesi) yolu")
        f3.addRow("polyMesher", self.ed_pm)
        self.ck_pm_mpi = QCheckBox("polyMesher MPI derlemesi (PM_MPI): N MPI süreci")
        self.ck_pm_mpi.setChecked(bool(prof.mesher_mpi))
        f3.addRow("", self.ck_pm_mpi)
        self.ed_foamver = QLineEdit(prof.foam_version)
        f3.addRow("OpenFOAM sürümü", self.ed_foamver)
        self.ck_keep = QCheckBox("Sonuç indirildikten sonra kümedeki dosyaları sakla")
        self.ck_keep.setChecked(bool(prof.keep_remote))
        f3.addRow("", self.ck_keep)
        tabs.addTab(w3, "Yazılım")
        lay.addWidget(self.box)

        tr = QHBoxLayout()
        self.bt_test = QPushButton("Bağlantıyı Sına")
        self.bt_test.setObjectName("btTest")
        self.bt_test.clicked.connect(self.test_connection)
        self.lbl_test = QLabel("")
        self.lbl_test.setObjectName("lblTest")
        self.lbl_test.setWordWrap(True)
        self.lbl_test.setTextInteractionFlags(Qt.TextSelectableByMouse)
        tr.addWidget(self.bt_test)
        tr.addWidget(self.lbl_test, 1)
        lay.addLayout(tr)
        note = QLabel("Parola proje dosyasına ve settings.json'a yazılmaz. Sunucu anahtarı ilk bağlantıda kaydedilir; "
                      "değişirse bağlantı reddedilir.")
        note.setWordWrap(True)
        note.setStyleSheet("color:#666;")
        lay.addWidget(note)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self._accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        self._relay = _Relay()
        self._relay.done.connect(self._test_done)
        self.group.idToggled.connect(lambda *_: self._sync())
        self.cb_auth.currentIndexChanged.connect(lambda *_: self._sync())
        self._sync()

    # ------------------------------------------------------------------
    def _pick_key(self):
        p, _ = QFileDialog.getOpenFileName(self, "SSH özel anahtarı", os.path.expanduser("~/.ssh"))
        if p:
            self.ed_key.setText(p)

    def _sync(self):
        on_hpc = self.rb_hpc.isChecked()
        self.box.setEnabled(on_hpc)
        self.bt_test.setEnabled(on_hpc)
        self.sp_local.setEnabled(self.rb_par.isChecked())
        self.sp_hpc.setEnabled(on_hpc)
        key = self.cb_auth.currentData() == "key"
        self.ed_key.setEnabled(key)
        self.ed_pw.setPlaceholderText("anahtar parolası (varsa)" if key else "")

    def mode(self) -> str:
        return "hpc" if self.rb_hpc.isChecked() else ("parallel" if self.rb_par.isChecked() else "serial")

    def profile(self) -> hpc.HpcProfile:
        old = hpc.load_profile(self.settings)
        d = old.to_dict()
        d.update(host=self.ed_host.text().strip(), port=self.sp_port.value(), user=self.ed_user.text().strip(),
                 auth=self.cb_auth.currentData(), key_path=self.ed_key.text().strip(),
                 remote_root=self.ed_root.text().strip() or "~/mtag_workbench", scheduler=self.cb_sched.currentData(),
                 queue=self.ed_queue.text().strip(), account=self.ed_account.text().strip(),
                 walltime=self.ed_wall.text().strip(), nodes=self.sp_nodes.value(),
                 extra_directives=self.ed_dir.toPlainText(), env_setup=self.ed_env.toPlainText(),
                 mpirun=self.ed_mpirun.text().strip() or "mpirun", polymesher=self.ed_pm.text().strip() or "polyMesher",
                 mesher_mpi=self.ck_pm_mpi.isChecked(), foam_version=self.ed_foamver.text().strip() or "v2106",
                 keep_remote=self.ck_keep.isChecked())
        return hpc.HpcProfile.from_dict(d)

    def cell_settings(self) -> dict:
        m = self.mode()
        n = 1 if m == "serial" else (self.sp_local.value() if m == "parallel" else self.sp_hpc.value())
        return {"run_mode": m, "nprocs": int(n)}

    def test_connection(self):
        prof = self.profile()
        errs = prof.validate()
        if errs:
            self.lbl_test.setText(" ".join(errs))
            return
        pw = self.ed_pw.text() or None
        self.bt_test.setEnabled(False)
        self.lbl_test.setText(f"{prof.label()} bağlanılıyor…")

        def work():
            from workbench.engines import remote
            try:
                info = remote.test_connection(prof, pw)
                self._relay.done.emit(True, info)
            except Exception as exc:  # noqa: BLE001
                self._relay.done.emit(False, str(exc))
        threading.Thread(target=work, daemon=True).start()

    def _test_done(self, ok: bool, text: str):
        self.bt_test.setEnabled(self.rb_hpc.isChecked())
        self.lbl_test.setText(("✓ Bağlantı başarılı\n" if ok else "✗ ") + text)
        self.lbl_test.setStyleSheet("color:#1a7f37;" if ok else "color:#b42318;")

    def _accept(self):
        if self.rb_hpc.isChecked():
            prof = self.profile()
            errs = prof.validate()
            if errs:
                self.lbl_test.setText(" ".join(errs))
                self.lbl_test.setStyleSheet("color:#b42318;")
                return
        self.accept()

    def apply(self) -> dict:
        """Profili ayarlara, parolayı anahtar zincirine / oturuma yazar; hücreye yazılacak ayarları döndürür."""
        if self.rb_hpc.isChecked() or self.ed_host.text().strip():
            prof = self.profile()
            hpc.save_profile(self.settings, prof)
            if prof.host and prof.user:
                hpc.set_password(prof.host, prof.user, self.ed_pw.text(), self.ck_remember.isChecked())
        return self.cell_settings()
