"""Tk OpenFOAM case export panel; computation and IO stay off the UI thread."""
from dataclasses import fields
from pathlib import Path
import json
import queue
import threading
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from openfoam_case import CaseOptions, SOLVERS, export_case

LABELS={
 'region':'CHT akışkan bölgesi', 'mechanism':'Mekanizma (boşsa PDF metadata)',
 'pressure':'Tablo / case basıncı [Pa]', 'pressure_tolerance':'Bağıl basınç toleransı','enforce_pressure_tolerance':'Tablo basınç toleransı aşılırsa durdur',
 'sct':'Türbülans Schmidt sayısı', 'variance_dissipation':'Varyans sönüm katsayısı',
 'absorption':'Gaz absorpsiyon katsayısı [1/m]', 'emission':'Gaz emisyon katsayısı [1/m]',
 'liquid':'OpenFOAM sıvı / buhar türü adı', 'liquid_temperature':'Damlacık başlangıç sıcaklığı [K]',
 'emissivity':'Damlacık emissivity [0–1]', 'mass_flow':'Enjeksiyon debisi [kg/s]',
 'duration':'Enjeksiyon süresi [s]', 'diameter':'Damlacık çapı [m]', 'speed':'Enjeksiyon hızı [m/s]',
 'position':'Enjeksiyon konumu x y z [m]', 'direction':'Enjeksiyon yönü x y z', 'gravity':'Yerçekimi x y z [m/s²]',
 'radiation':'Gaz radyasyonu (P1)', 'parcel_radiation':'İki yönlü damlacık radyasyonu',
 'cloud_active':'Damlacık enjeksiyonu aktif', 'overwrite':'Mevcut üretilen dosyaların üzerine yaz',
 'backup':'Üzerine yazmadan önce yedekle'}

class CasePanel(ttk.Frame):
    def __init__(self,parent,pdf_folder):
        super().__init__(parent,padding=12)
        self.busy=False;self.events=queue.Queue();self.vars={};self.widgets={}
        self.source=pdf_folder;self.case=tk.StringVar()
        ttk.Label(self,text='OpenFOAM case hazırlama — v2106',font=('Segoe UI',15,'bold')).pack(anchor='w')
        ttk.Label(self,text='PDF verileri ve sözlükler constant içine yazılır. Mesh, 0 ve system dosyaları için gereken değişiklikler raporlanır.',wraplength=1000).pack(anchor='w',pady=5)
        content=ttk.Panedwindow(self,orient='horizontal');content.pack(fill='both',expand=True)
        left=ttk.Frame(content);right=ttk.Frame(content);content.add(left,weight=3);content.add(right,weight=2)
        canvas=tk.Canvas(left,highlightthickness=0);scroll=ttk.Scrollbar(left,orient='vertical',command=canvas.yview)
        scroll.pack(side='right',fill='y');canvas.pack(side='left',fill='both',expand=True)
        canvas.configure(yscrollcommand=scroll.set)
        form=ttk.Frame(canvas);window=canvas.create_window(0,0,window=form,anchor='nw')
        form.bind('<Configure>',lambda e:canvas.configure(scrollregion=canvas.bbox('all')))
        canvas.bind('<Configure>',lambda e:canvas.itemconfigure(window,width=e.width))
        form.columnconfigure(1,weight=1)
        for row,(label,var,callback) in enumerate([
            ('PDF tablo klasörü',self.source,self.choose_source),('OpenFOAM case klasörü',self.case,self.choose_case)]):
            ttk.Label(form,text=label).grid(row=row,column=0,sticky='w',pady=4)
            ttk.Entry(form,textvariable=var).grid(row=row,column=1,sticky='ew')
            ttk.Button(form,text='Seç…',command=callback).grid(row=row,column=2)
        ttk.Button(form,text='PDF basıncını oku',command=self.load_pressure).grid(row=2,column=1,sticky='w')
        for row,f in enumerate(fields(CaseOptions),3):
            var=tk.BooleanVar(value=f.default) if f.type is bool else tk.StringVar(value=str(f.default))
            self.vars[f.name]=var
            if f.type is bool:
                w=ttk.Checkbutton(form,text=LABELS[f.name],variable=var,command=self.update_controls)
                w.grid(row=row,column=0,columnspan=3,sticky='w',pady=4)
            else:
                ttk.Label(form,text={'solver':'Solver','turbulence':'Türbülans modeli'}.get(f.name,LABELS.get(f.name,f.name))).grid(row=row,column=0,sticky='w',pady=4)
                if f.name in ('solver','turbulence'):
                    w=ttk.Combobox(form,textvariable=var,state='readonly',values=SOLVERS if f.name=='solver' else ('laminar','kEpsilon','fgmEWTKEpsilon'))
                    w.bind('<<ComboboxSelected>>',lambda e:self.update_controls())
                else:w=ttk.Entry(form,textvariable=var)
                w.grid(row=row,column=1,columnspan=1 if f.name=='mechanism' else 2,sticky='ew')
                if f.name=='mechanism':ttk.Button(form,text='Seç…',command=self.choose_mechanism).grid(row=row,column=2)
            self.widgets[f.name]=w
        ttk.Label(right,text='Doğrulama / dosya planı / gerekli case ayarları').pack(anchor='w')
        self.output=tk.Text(right,wrap='word',width=48,state='disabled');self.output.pack(fill='both',expand=True)
        bar=ttk.Frame(self);bar.pack(fill='x',pady=8)
        self.preview=ttk.Button(bar,text='Doğrula ve dosya planını göster',command=lambda:self.run(True));self.preview.pack(side='left',padx=4)
        self.export=ttk.Button(bar,text='Case dosyalarını oluştur',command=lambda:self.run(False));self.export.pack(side='left',padx=4)
        self.status=tk.StringVar(value='Hazır');ttk.Label(bar,textvariable=self.status).pack(side='left',padx=10)
        self.update_controls();self.after(100,self.poll)

    def choose_source(self):
        p=filedialog.askdirectory(title='Tamamlanmış PDF tablo klasörü')
        if p:self.source.set(p);self.load_pressure()

    def choose_case(self):
        p=filedialog.askdirectory(title='OpenFOAM case klasörü (yeni klasör de seçebilirsiniz)')
        if p:self.case.set(p)

    def choose_mechanism(self):
        p=filedialog.askopenfilename(filetypes=[('Cantera mekanizması','*.yaml *.yml')])
        if p:self.vars['mechanism'].set(p)

    def load_pressure(self):
        try:
            meta=json.loads((Path(self.source.get())/'metadata.json').read_text(encoding='utf-8'))
            self.vars['pressure'].set(str(meta['source_metadata']['config']['pressure']))
        except Exception as e:messagebox.showerror('PDF metadata',str(e))

    def update_controls(self):
        solver=self.vars['solver'].get();spray='Spray' in solver or solver=='sprayFGMFoam';cht=solver.startswith('cht')
        if not cht:self.vars['region'].set('')
        if not spray:self.vars['cloud_active'].set(False)
        if solver=='reactingFGMFoam':self.vars['radiation'].set(False)
        parcel=spray and self.vars['cloud_active'].get() and self.vars['radiation'].get()
        if not parcel:self.vars['parcel_radiation'].set(False)
        enabled={'region':cht,'radiation':solver!='reactingFGMFoam','parcel_radiation':parcel,
                 'cloud_active':spray,'liquid':spray,'absorption':self.vars['radiation'].get(),'emission':self.vars['radiation'].get()}
        for key in ('liquid_temperature','mass_flow','duration','diameter','speed','position','direction'):
            enabled[key]=spray and self.vars['cloud_active'].get()
        enabled['emissivity']=self.vars['parcel_radiation'].get()
        for key,on in enabled.items():self.widgets[key].configure(state='normal' if on else 'disabled')

    def options(self):
        return CaseOptions(**{f.name:f.type(self.vars[f.name].get()) for f in fields(CaseOptions)})

    def run(self,preview):
        if self.busy:return
        if getattr(self.winfo_toplevel(),'process',None) is not None:
            messagebox.showinfo('Üretim devam ediyor','Tablo üretimi tamamlandıktan sonra case hazırlamayı başlatın.')
            return
        try:
            if not self.case.get().strip():raise ValueError('Case klasörünü seçin')
            options=self.options();source=self.source.get();case=self.case.get()
        except Exception as e:messagebox.showerror('Case ayarları',str(e));return
        self.busy=True;self.preview.configure(state='disabled');self.export.configure(state='disabled');self.status.set('Tablo doğrulanıyor…')
        def work():
            try:self.events.put((True,export_case(source,case,options,dry_run=preview),preview))
            except Exception as e:self.events.put((False,str(e),preview))
        threading.Thread(target=work,daemon=False).start()

    def poll(self):
        try:
            ok,result,preview=self.events.get_nowait()
        except queue.Empty:pass
        else:
            self.busy=False;self.preview.configure(state='normal');self.export.configure(state='normal')
            self.status.set(('Doğrulandı; henüz yazılmadı' if preview else 'Dosyalar oluşturuldu') if ok else 'İşlem başarısız')
            self.output.configure(state='normal');self.output.delete('1.0','end')
            self.output.insert('end',json.dumps(result,indent=2,ensure_ascii=False) if ok else result);self.output.configure(state='disabled')
        self.after(100,self.poll)
