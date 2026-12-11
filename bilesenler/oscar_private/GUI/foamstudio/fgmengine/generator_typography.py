"""Shared typography and explicit scalable control arrows for the generator."""
from pathlib import Path

ASSETS=Path(__file__).resolve().parent/'gui_assets'
STYLE='''
QWidget {font-size:15px;color:#132d32;}
QLabel {font-weight:600;}
QLabel#atelierTitle {font-size:29px;font-weight:700;}
QLabel#sectionTitle {font-size:16px;font-weight:700;}
QLabel#atelierCrumb,QLabel#atelierNotice {font-weight:500;}
QListWidget {font-weight:600;}
QTabBar::tab {font-size:15px;font-weight:600;}
QTabBar::tab:selected {font-weight:700;}
QPushButton {font-size:15px;font-weight:600;}
QLineEdit,QComboBox,QSpinBox,QDoubleSpinBox {font-size:15px;font-weight:600;border:1px solid #8a9e9e;min-height:23px;}
QCheckBox,QRadioButton,QGroupBox,QHeaderView::section {font-weight:600;}
QSpinBox,QDoubleSpinBox {padding-right:43px;}
QSpinBox::up-button,QDoubleSpinBox::up-button {subcontrol-origin:border;subcontrol-position:top right;width:34px;background:#e3ece9;border-left:1px solid #8a9e9e;border-bottom:1px solid #aebfba;border-top-right-radius:5px;}
QSpinBox::down-button,QDoubleSpinBox::down-button {subcontrol-origin:border;subcontrol-position:bottom right;width:34px;background:#e3ece9;border-left:1px solid #8a9e9e;border-bottom-right-radius:5px;}
QSpinBox::up-button:hover,QSpinBox::down-button:hover,QDoubleSpinBox::up-button:hover,QDoubleSpinBox::down-button:hover {background:#c2ded5;}
QSpinBox::up-button:pressed,QSpinBox::down-button:pressed,QDoubleSpinBox::up-button:pressed,QDoubleSpinBox::down-button:pressed {background:#a9cec3;}
QSpinBox::up-arrow,QDoubleSpinBox::up-arrow {image:url("@UP@");width:16px;height:12px;}
QSpinBox::down-arrow,QDoubleSpinBox::down-arrow {image:url("@DOWN@");width:16px;height:12px;}
QSpinBox::up-arrow:disabled,QSpinBox::up-arrow:off,QDoubleSpinBox::up-arrow:disabled,QDoubleSpinBox::up-arrow:off {image:url("@UP_DISABLED@");}
QSpinBox::down-arrow:disabled,QSpinBox::down-arrow:off,QDoubleSpinBox::down-arrow:disabled,QDoubleSpinBox::down-arrow:off {image:url("@DOWN_DISABLED@");}
QComboBox {padding-right:42px;}
QComboBox::drop-down {subcontrol-origin:border;subcontrol-position:top right;width:34px;border-left:1px solid #8a9e9e;background:#e3ece9;border-top-right-radius:5px;border-bottom-right-radius:5px;}
QComboBox::drop-down:hover {background:#c2ded5;}
QComboBox::down-arrow {image:url("@DOWN@");width:16px;height:12px;}
QComboBox::down-arrow:disabled {image:url("@DOWN_DISABLED@");}
QLineEdit:disabled,QSpinBox:disabled,QDoubleSpinBox:disabled,QComboBox:disabled {color:#526864;background:#eef2ed;}
QLineEdit:focus,QComboBox:focus,QSpinBox:focus,QDoubleSpinBox:focus {border:2px solid #08636c;}
'''
for token,file in [('UP','chevron-up'),('DOWN','chevron-down'),('UP_DISABLED','chevron-up-disabled'),('DOWN_DISABLED','chevron-down-disabled')]:
    STYLE=STYLE.replace('@'+token+'@',(ASSETS/(file+'.svg')).as_posix())
