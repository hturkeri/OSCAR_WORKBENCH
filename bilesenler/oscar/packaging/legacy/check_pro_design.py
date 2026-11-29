"""Render the proposed interface and exercise its local preview interactions."""
from pathlib import Path
import json,sys
from PySide6.QtCore import QTimer,QUrl
from PySide6.QtWidgets import QApplication
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWebEngineCore import QWebEnginePage
SOURCE=Path('C:/Users/hasret/.codex/visualizations/2026/10/19/01a1554e-ae82-7ff1-a908-c31ccef25885/fgm-studio-professional.html')
OUT=Path(__file__).resolve().parents[1]/'output/professional-gui-design';OUT.mkdir(exist_ok=True)
errors=[];results=[]
class Page(QWebEnginePage):
    def javaScriptConsoleMessage(self,level,message,line,source):
        if level==QWebEnginePage.ErrorMessageLevel:errors.append(message)
        print(message,flush=True)
app=QApplication([]);view=QWebEngineView();view.setPage(Page(view));view.resize(1024,1250)
html='<html style="color-scheme:light"><head><meta charset="utf-8"><style>body{margin:0;} [hidden]{display:none!important}</style></head><body>'+SOURCE.read_text(encoding='utf-8')+'</body></html>'
view.setHtml(html,QUrl('about:blank'));view.show()
def js(script,callback):view.page().runJavaScript('JSON.stringify('+script+')',lambda raw:callback(json.loads(raw)))
def finish():
    (OUT/'checks.json').write_text(json.dumps({'checks':results,'console_errors':errors},indent=2))
    app.exit(1 if errors or not all(r['pass'] for r in results) else 0)
def mobile():
    js("({name:'mobile layout',pass:document.documentElement.scrollWidth<=window.innerWidth, width:window.innerWidth,scroll:document.documentElement.scrollWidth})",lambda r:(results.append(r),view.grab().save(str(OUT/'mobile.png')),finish()))
def focused():
    js("(()=>{const sections=document.querySelectorAll('[data-variant]'); sections[0].hidden=true;sections[1].hidden=false;return {name:'focused layout',pass:!!sections[1].querySelector('.navigator .inspector')}})()",lambda r:(results.append(r),QTimer.singleShot(400,capture_focused)))
def capture_focused():
    view.grab().save(str(OUT/'scene-focused.png'));view.resize(375,1600);QTimer.singleShot(450,mobile)
def flame():
    js("(()=>{const w=document.querySelector('.wb');w.querySelector('[data-work=fgm]').click();const f=w.querySelector('[data-input=fuelT]');f.value=400;f.dispatchEvent(new Event('input',{bubbles:true}));return {name:'FGM and automatic minimum T',pass:!w.querySelector('[data-props=fgm]').hidden&&w.querySelector('[data-input=minT]').value==='291'}})()",lambda r:(results.append(r),QTimer.singleShot(400,capture_flame)))
def capture_flame():view.grab().save(str(OUT/'fgm-workspace.png'));focused()
def field():
    js("(()=>{const w=document.querySelector('.wb');const f=w.querySelector('[data-input=field]');f.value='eta';f.dispatchEvent(new Event('change',{bubbles:true}));return {name:'field changes',pass:w.querySelector('[data-label=min]').textContent==='−1'&&w.querySelector('[data-label=caption]').textContent.includes('eta')}})()",lambda r:(results.append(r),flame()))
def initial():
    view.grab().save(str(OUT/'ribbon-workspace.png'))
    js("({name:'desktop layout',pass:document.documentElement.scrollWidth<=window.innerWidth&&document.querySelectorAll('.wb').length===2,width:window.innerWidth,scroll:document.documentElement.scrollWidth})",lambda r:(results.append(r),field()))
view.loadFinished.connect(lambda ok:QTimer.singleShot(800,initial) if ok else app.exit(2))
QTimer.singleShot(20000,lambda:app.exit(3))
raise SystemExit(app.exec())
