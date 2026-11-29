"""Centered project entry actions, using the original project callbacks."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QWidget,QLabel,QVBoxLayout,QHBoxLayout

def install_project_page(w):
    old=w.tabs.widget(0);w.tabs.removeWidget(old);old.setParent(w.backend);old.hide()
    page=QWidget();layout=QVBoxLayout(page);layout.setContentsMargins(35,35,35,35)
    layout.addStretch(2)
    title=QLabel('Çalışmanıza başlayın');title.setAlignment(Qt.AlignCenter)
    title.setStyleSheet('font-size:32px;font-weight:700;color:#172d30;');layout.addWidget(title)
    sub=QLabel('Yeni bir FGM projesi oluşturun veya kayıtlı çalışmanıza devam edin.')
    sub.setAlignment(Qt.AlignCenter);sub.setWordWrap(True)
    sub.setStyleSheet('font-size:16px;font-weight:400;color:#435a5c;padding:12px 0 30px;');layout.addWidget(sub)
    row=QHBoxLayout();row.setSpacing(24);row.addStretch()
    for i,(label,description) in enumerate((('Proje Oluştur','Proje adını ve kayıt klasörünü belirleyin.'),('Proje Aç','Kayıtlı .fgmproj dosyanızı seçin.'))):
        card=QWidget();card.setFixedWidth(340);cv=QVBoxLayout(card);cv.setContentsMargins(0,0,0,0)
        b=w.project_actions[i];b.setText(label);b.setFixedSize(340,116)
        colors='#075b64;background:#075b64;color:white;' if i==0 else '#819b99;background:white;color:#173c3c;'
        b.setStyleSheet('QPushButton {font-size:24px;font-weight:600;border-radius:10px;border:2px solid '+colors+'}'
            +'QPushButton:hover {background:'+('#064c54' if i==0 else '#e5efea')+';}'
            +'QPushButton:focus {border:3px solid #3e9e99;}')
        cv.addWidget(b);b.show()
        desc=QLabel(description);desc.setAlignment(Qt.AlignCenter);desc.setWordWrap(True)
        desc.setStyleSheet('font-size:14px;font-weight:400;color:#435a5c;padding-top:12px;');cv.addWidget(desc)
        row.addWidget(card)
    row.addStretch();layout.addLayout(row)
    hint=QLabel('Proje açıldığında mekanizma ve kayıtlı ayarlar otomatik yüklenir.')
    hint.setAlignment(Qt.AlignCenter);hint.setWordWrap(True)
    hint.setStyleSheet('font-size:13px;font-weight:400;color:#526864;padding-top:32px;');layout.addWidget(hint)
    layout.addStretch(3);w.tabs.insertWidget(0,page);w.project_home=page

def sync_project_page(w):
    if not hasattr(w,'project_home'):return
    home=w.steps.currentRow()==0
    w.title.setVisible(not home);w.project_label.setVisible(not home)
    w.project_actions[2].setVisible(not home)
    w.back_button.setVisible(not home);w.next_button.setVisible(not home and w.steps.currentRow()!=1)
    w.atelier.log_toggle.setVisible(not home)
    if home:w.atelier.log_toggle.setChecked(False)
    w.notice.setVisible(not home or w.notice.text() not in ('Hazır.','Proje kaydedildi.'))
