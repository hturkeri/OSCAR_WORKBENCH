"""Compact project header and on-demand project information."""
from pathlib import Path
from PySide6.QtCore import Qt,QUrl,QPoint
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QFrame,QLabel,QPushButton,QVBoxLayout,QHBoxLayout

class ProjectInfoCard(QFrame):
    def __init__(self,w):
        super().__init__(w,Qt.Popup);self.w=w
        self.setObjectName('projectInfoCard');self.setWindowTitle('Proje bilgisi')
        self.setStyleSheet('QFrame#projectInfoCard {background:white;border:1px solid #b8c9c3;border-radius:10px;} QLabel {background:transparent;border:0;}')
        v=QVBoxLayout(self);v.setContentsMargins(22,18,22,20);v.setSpacing(12)
        row=QHBoxLayout();heading=QLabel('Proje bilgisi');heading.setStyleSheet('font-size:19px;font-weight:700;color:#173c3c;');row.addWidget(heading);row.addStretch()
        close=QPushButton('Kapat');close.clicked.connect(self.hide);row.addWidget(close);v.addLayout(row)
        self.name=QLabel();self.name.setWordWrap(True);v.addWidget(self.name)
        label=QLabel('PROJE KLASÖRÜ');label.setStyleSheet('font-size:11px;font-weight:600;color:#657b77;');v.addWidget(label)
        self.path=QLabel();self.path.setWordWrap(True);self.path.setTextInteractionFlags(Qt.TextSelectableByMouse);self.path.setStyleSheet('font-size:13px;font-weight:400;color:#435a5c;');v.addWidget(self.path)
        self.mechanism=QLabel();self.mechanism.setWordWrap(True);v.addWidget(self.mechanism)
        for label in (self.name,self.path,self.mechanism):label.setTextFormat(Qt.PlainText)
        self.open_button=QPushButton('Proje klasörünü aç');self.open_button.clicked.connect(self.open_folder);v.addWidget(self.open_button)
        self.message=QLabel();self.message.setWordWrap(True);v.addWidget(self.message);self.message.hide()

    def refresh(self):
        w=self.w;self.name.setText(w.project_name or 'Proje seçilmedi')
        self.path.setText(str(w.project_path.parent) if w.project_path else 'Önce proje oluşturun veya açın.')
        m=w.fgm_model
        if w.project_path and w.mechanism_page.selected and m.gas is not None:
            self.mechanism.setText(f'Mekanizma: {Path(m.loaded_mechanism).name} · {m.gas.n_species} tür')
        else:self.mechanism.setText('Mekanizma henüz yüklenmedi.')
        self.open_button.setEnabled(bool(w.project_path))

    def show_below(self,button):
        self.message.hide();self.refresh()
        screen=button.screen().availableGeometry();self.setFixedWidth(min(430,screen.width()-24));self.adjustSize()
        p=button.mapToGlobal(QPoint(button.width()-self.width(),button.height()+8))
        p.setX(max(screen.left()+8,min(p.x(),screen.right()-self.width()-8)))
        p.setY(max(screen.top()+8,min(p.y(),screen.bottom()-self.height()-8)))
        self.move(p);self.show();self.raise_();self.setFocus()

    def keyPressEvent(self,event):
        if event.key()==Qt.Key_Escape:self.hide();event.accept()
        else:super().keyPressEvent(event)

    def open_folder(self):
        folder=self.w.project_path.parent if self.w.project_path else None
        if folder and folder.is_dir() and QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder.resolve()))):
            self.hide();return
        self.message.setText('Proje klasörü bulunamadı veya açılamadı.');self.message.show();self.adjustSize()

def install_project_info(w):
    w.atelier.rail_project.hide()
    for label in w.findChildren(QLabel):
        if label.objectName()=='railCaption':label.hide()
        if label.objectName()=='atelierBrand':label.hide()
    w.project_label.hide()
    w.atelier.crumb.setTextFormat(Qt.PlainText)
    w.atelier.crumb.setStyleSheet('font-size:14px;font-weight:600;color:#435a5c;padding:8px 0;')
    w.project_info=ProjectInfoCard(w);w.project_info_button=QPushButton('Proje bilgisi')
    w.project_info_button.setStyleSheet('QPushButton {background:transparent;border:1px solid #b2c0bb;border-radius:16px;padding:7px 16px;color:#435a5c;font-size:13px;font-weight:600;} QPushButton:hover {background:#e5efea;}')
    w.project_info_button.clicked.connect(lambda:w.project_info.show_below(w.project_info_button))
    w.atelier.header_layout.insertWidget(w.atelier.header_layout.count()-1,w.project_info_button)

def sync_project_info(w):
    if not hasattr(w,'project_info'):return
    w.project_label.hide();w.atelier.crumb.clear();w.atelier.crumb.hide()
    w.project_info_button.setVisible(bool(w.project_path))
    if w.project_info.isVisible():w.project_info.refresh()
