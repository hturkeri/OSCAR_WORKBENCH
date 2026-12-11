"""Three workspaces with a horizontal FGM workflow; shares existing page routing."""
from PySide6.QtCore import Qt,QSize,QRectF
from PySide6.QtWidgets import QListWidget,QTabBar,QStyledItemDelegate,QStyle
from PySide6.QtGui import QIcon,QColor,QPen,QPainter,QFont

STATE_ROLE=Qt.UserRole+1

class WorkspaceCards(QStyledItemDelegate):
    """Always-visible state cards; selection is a separate outline."""
    def sizeHint(self,option,index):return QSize(140,76)
    def paint(self,painter,option,index):
        state=index.data(STATE_ROLE) or 'not_started'
        fill,text={'not_started':('#344548','#dbe5e3'),
            'in_progress':('#66502b','#fff0ce'),
            'completed':('#254f46','#dcf4e8')}[state]
        painter.save();painter.setRenderHint(QPainter.Antialiasing)
        box=QRectF(option.rect).adjusted(2,4,-2,-4)
        selected=bool(option.state & QStyle.State_Selected)
        painter.setBrush(QColor(fill));painter.setPen(QPen(QColor('#d1e8df' if selected else fill),2 if selected else 1))
        painter.drawRoundedRect(box,6,6)
        icon=index.data(Qt.DecorationRole)
        if isinstance(icon,QIcon):icon.paint(painter,int(box.left()+12),int(box.center().y()-8),16,16)
        font=option.font;font.setPixelSize(15);font.setWeight(QFont.DemiBold);painter.setFont(font);painter.setPen(QColor(text))
        painter.drawText(box.adjusted(36,0,-8,0),Qt.AlignVCenter|Qt.AlignLeft,index.data(Qt.DisplayRole))
        painter.restore()

FGM_PAGES=(1,2,3,4,6)
FGM_TITLES=('Mekanizma','Sınır şartları','Laminar Flame','PDF tablosu','Grafikler')
ROUTE=(0,*FGM_PAGES,5)

def install_navigation(w):
    old=w.steps;rail=old.parentWidget().layout();slot=rail.indexOf(old)
    rail.removeWidget(old);old.setParent(w.backend);old.hide()
    w.workspace_nav=QListWidget();w.workspace_nav.addItems(['Start','FGM','OpenFOAM'])
    w.workspace_nav.setItemDelegate(WorkspaceCards(w.workspace_nav));w.workspace_started=set()
    w.workspace_nav.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    w.workspace_nav.setFixedWidth(194);rail.insertWidget(slot,w.workspace_nav,1)
    w.fgm_tabs=QTabBar();w.fgm_tabs.setExpanding(False);w.fgm_tabs.setDrawBase(True)
    for title in FGM_TITLES:w.fgm_tabs.addTab(title)
    body=w.tabs.parentWidget().layout();body.insertWidget(body.indexOf(w.tabs),w.fgm_tabs)
    w.last_fgm_page=1
    def workspace_changed(index):
        if index>=0:old.setCurrentRow((0,w.last_fgm_page,5)[index])
    w.workspace_nav.currentRowChanged.connect(workspace_changed)
    w.fgm_tabs.currentChanged.connect(lambda i:old.setCurrentRow(FGM_PAGES[i]) if i>=0 else None)
    sync_navigation(w)

def sync_navigation(w):
    if not hasattr(w,'workspace_nav'):return
    project_key=str(w.project_path)
    if getattr(w,'workspace_project_key',None)!=project_key:
        w.workspace_started=set();w.workspace_project_key=project_key
    index=w.steps.currentRow();is_fgm=index in FGM_PAGES
    if is_fgm:w.last_fgm_page=index
    w.workspace_nav.blockSignals(True);w.workspace_nav.setCurrentRow(1 if is_fgm else (2 if index==5 else 0));w.workspace_nav.blockSignals(False)
    w.fgm_tabs.blockSignals(True)
    if is_fgm:w.fgm_tabs.setCurrentIndex(FGM_PAGES.index(index))
    w.fgm_tabs.blockSignals(False);w.fgm_tabs.setVisible(is_fgm)
    for i in (1,2):
        item=w.workspace_nav.item(i);item.setFlags(item.flags() | Qt.ItemIsEnabled if w.project_path else item.flags() & ~Qt.ItemIsEnabled)
    for i,page in enumerate(FGM_PAGES):
        item=w.steps.item(page);w.fgm_tabs.setTabIcon(i,item.icon());w.fgm_tabs.setTabToolTip(i,item.toolTip())
    for nav,page in ((0,0),(2,5)):
        w.workspace_nav.item(nav).setIcon(w.steps.item(page).icon())
    active=next((p for p in FGM_PAGES if w.steps.item(p).data(Qt.UserRole)=='▶'),None)
    complete=all(w.steps.item(p).data(Qt.UserRole)=='✓' for p in FGM_PAGES)
    w.workspace_nav.item(1).setIcon(w.steps.item(active if active is not None else 1).icon() if active is not None or complete else QIcon())
    group=1 if is_fgm else (2 if index==5 else 0)
    if w.project_path:w.workspace_started.add(group)
    done=[bool(w.project_path),complete,w.steps.item(5).data(Qt.UserRole)=='✓']
    progress=[False,active is not None or any(w.steps.item(p).data(Qt.UserRole)=='✓' for p in FGM_PAGES),w.steps.item(5).data(Qt.UserRole)=='▶']
    for i in range(3):
        running=(i==1 and active is not None) or (i==2 and w.steps.item(5).data(Qt.UserRole)=='▶')
        state='in_progress' if running else ('completed' if done[i] else ('in_progress' if progress[i] or i in w.workspace_started else 'not_started'))
        item=w.workspace_nav.item(i);item.setData(STATE_ROLE,state)
        item.setToolTip({'completed':'Tamamlandı','in_progress':'Çalışmaya başlandı / devam ediyor','not_started':'Henüz başlanmadı'}[state])
    title=FGM_TITLES[FGM_PAGES.index(index)] if is_fgm else ('OpenFOAM' if index==5 else 'Start')
    w.title.setText(title+'.');w.atelier.crumb.setText('FGM / '+title if is_fgm else title)
    from generator_project_page import sync_project_page
    sync_project_page(w)
    from generator_project_info import sync_project_info
    sync_project_info(w)

def navigate_relative(w,direction):
    current=w.steps.currentRow();pos=ROUTE.index(current) if current in ROUTE else 0
    w.steps.setCurrentRow(ROUTE[max(0,min(len(ROUTE)-1,pos+direction))])
