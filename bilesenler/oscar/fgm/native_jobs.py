"""Qt process queue: native executables, durable logs and explicit failure states."""
from pathlib import Path
from datetime import datetime
import json
import subprocess
from PySide6.QtCore import QObject, QProcess, QProcessEnvironment, Signal, QTimer

class JobQueue(QObject):
    output=Signal(str)
    changed=Signal()
    finished=Signal(bool)
    def __init__(self,root,runtime,parent=None):
        super().__init__(parent);self.root=Path(root);self.root.mkdir(parents=True,exist_ok=True)
        self.runtime=runtime;self.pending=[];self.current=None;self.proc=None;self.cancelled=False
        self.history=[]
        p=self.root/'history.json'
        if p.exists():
            try:self.history=json.loads(p.read_text(encoding='utf-8'))
            except (ValueError,OSError):pass
        for x in self.history:
            if x['state'] in ('Çalışıyor','Sırada'):x['state']='Kesintiye uğradı'
    def save(self):
        from windows_runtime import write_atomic
        write_atomic(self.root/'history.json',json.dumps(self.history,ensure_ascii=False,indent=2))
        self.changed.emit()
    def submit(self,title,commands,cwd):
        if not commands:raise ValueError('Boş işlem listesi')
        stamp=datetime.now().strftime('%Y%m%d-%H%M%S-%f')
        job=dict(title=title,commands=commands,cwd=str(cwd),state='Sırada',log=str(self.root/(stamp+'.log')),step=0)
        self.history.append(job);self.pending.append(job);self.save()
        if self.current is None:self.next_job()
    def next_job(self):
        # A completion timer may run after a new submission has already started.
        # Never let that stale timer clear the active job or launch it twice.
        if self.current is not None:return
        if not self.pending:self.current=None;self.changed.emit();return
        self.current=self.pending.pop(0);self.current['state']='Çalışıyor';self.cancelled=False;self.save();self.launch()
    def launch(self):
        j=self.current
        if j['step']>=len(j['commands']):self.complete(True);return
        command=j['commands'][j['step']]
        self.append('\n>>> '+subprocess.list2cmdline(command)+'\n')
        self.proc=QProcess(self);env=QProcessEnvironment()
        for k,v in self.runtime.environment().items():env.insert(k,v)
        env.insert('PYTHONUTF8','1');env.insert('PYTHONUNBUFFERED','1')
        self.proc.setProcessEnvironment(env);self.proc.setWorkingDirectory(j['cwd'])
        self.proc.setProcessChannelMode(QProcess.MergedChannels)
        self.proc.readyReadStandardOutput.connect(self.read)
        self.proc.finished.connect(self.exited)
        self.proc.errorOccurred.connect(self.error)
        self.proc.start(command[0],command[1:])
    def append(self,text):
        if self.current:
            with open(self.current['log'],'a',encoding='utf-8') as f:f.write(text)
        self.output.emit(text)
    def read(self):self.append(bytes(self.proc.readAllStandardOutput()).decode('utf-8',errors='replace'))
    def error(self,error):
        if error==QProcess.FailedToStart:
            self.append('Başlatılamadı: '+self.proc.errorString());self.complete(False)
    def exited(self,code,status):
        self.read()
        if not self.current:return
        if code!=0 or status!=QProcess.NormalExit or self.cancelled:self.complete(False);return
        self.current['step']+=1;self.save();QTimer.singleShot(0,self.launch)
    def complete(self,ok):
        self.current['state']='Tamamlandı' if ok else ('İptal edildi' if self.cancelled else 'Hata')
        self.save();self.finished.emit(ok);self.current=None;QTimer.singleShot(0,self.next_job)
    def cancel(self):
        if self.proc and self.proc.state()!=QProcess.NotRunning:
            self.cancelled=True
            pid=self.proc.processId()
            subprocess.run(['taskkill','/PID',str(pid),'/T','/F'],capture_output=True,
                           creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0),timeout=20)
    def stop_after_write(self):
        from windows_runtime import SOLVERS
        if not self.current:raise ValueError('Çalışan iş yok')
        command=self.current['commands'][self.current['step']]
        if not any(Path(x).stem in SOLVERS for x in command):raise ValueError('Bu iş solver aşamasında değil')
        self.runtime.dictionary(self.current['cwd'],'system/controlDict','stopAt','writeNow')
        self.append('\nSonuç yazıp durma isteği gönderildi.\n')
    def clear_pending(self):
        for j in self.pending:j['state']='İptal edildi'
        self.pending.clear();self.save()
