"""Tk desktop interface. Solver runs in a separate cancellable process."""
import json
import math
import os
import signal
from pathlib import Path
import queue
import subprocess
import sys
import threading
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from fgm import Config
from parallel_utils import worker_count
from plotting import PlotPanel, EquilibriumPanel
from case_panel import CasePanel


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Laminer Alev / FGM")
        self.geometry("1100x900")
        self.process = None
        self.messages = queue.Queue()
        self.variables = {}
        self.manual_minimum = tk.BooleanVar(value=False)
        self.tabs = ttk.Notebook(self)
        self.tabs.pack(fill='both', expand=True)
        panel = ttk.Frame(self.tabs, padding=16)
        self.tabs.add(panel, text='Üretim ve ayarlar')
        ttk.Label(panel, text="Laminer alevlerden FGM üretimi", font=("Segoe UI", 17, "bold")).grid(row=0, column=0, columnspan=3, sticky="w", pady=8)
        labels = ["Mekanizma", "Yakıt", "Oksitleyici", "Yakıt giriş sıcaklığı [K]", "Oksitleyici giriş sıcaklığı [K]", "Basınç [Pa]", "Z nokta sayısı (0, Zst, 1 dahil)", "Zst çevresinde sıklaşma kuvveti [1–6]", "Alev çözümü süre sınırı [s]", "c noktası sayısı", "Başlangıç alan genişliği [m]", "İlerleme değişkeni ağırlıkları", "Ağ eğim toleransı", "Ağ eğrilik toleransı"]
        labels.extend(["Defekt nokta sayısı (−1…+1, sıfır ve uçlar dahil)", "Minimum sıcaklık [K]", "Isı kazancı sıcaklık artışı ΔT [K]"])
        labels.extend(["Alev tipi", "Counterflow K [1/s]", "Kullanılacak CPU İşlemci Sayısı"])
        for row, ((key, value), label) in enumerate(zip(vars(Config()).items(), labels), 1):
            ttk.Label(panel, text=label).grid(row=row, column=0, sticky="w", pady=3)
            self.variables[key] = tk.StringVar(value=','.join(map(str,value)) if isinstance(value,list) else str(value))
            widget = (ttk.Combobox(panel, textvariable=self.variables[key], values=("free", "counterflow-premixed", "strained-premixed", "diffusion"), state="readonly")
                      if key == "flame_type" else ttk.Entry(panel, textvariable=self.variables[key]))
            widget.grid(row=row, column=1, columnspan=1 if key in ('mechanism', 'minimum_temperature') else 2, sticky="ew")
            if key == 'mechanism':
                ttk.Button(panel, text='Dosya seç…', command=self.choose_mechanism).grid(row=row, column=2, padx=5)
            elif key == 'minimum_temperature':
                self.minimum_entry = widget
                ttk.Checkbutton(panel, text='Manuel minimum sıcaklık', variable=self.manual_minimum,
                                command=self.update_minimum).grid(row=row, column=2, padx=5)
        for key in ('fuel_temperature', 'oxidizer_temperature'):
            self.variables[key].trace_add('write', self.update_minimum)
        self.update_minimum()
        self.folder = tk.StringVar(value=str(Path("output/fgm_v2").resolve()))
        ttk.Label(panel, text="Manifold klasörü (üretim / PDF girdisi)").grid(row=21, column=0, sticky="w")
        ttk.Entry(panel, textvariable=self.folder).grid(row=21, column=1, sticky="ew")
        ttk.Button(panel, text="Seç", command=self.choose).grid(row=21, column=2)
        self.pdf_folder = tk.StringVar(value=str(Path('output/pdf_table').resolve()))
        self.mean_count = tk.StringVar(value='51')
        self.segregations = tk.StringVar(value='0,0.01,0.05,0.1,0.25,0.5,0.9,1')
        for row,label,var in [(22,'PDF tablo çıktı klasörü',self.pdf_folder),
                              (23,'Temel Z noktası sayısı (+ alev düğümleri)',self.mean_count),
                              (24,'Normalize Z varyansları [0,1]',self.segregations)]:
            ttk.Label(panel,text=label).grid(row=row,column=0,sticky='w',pady=3)
            ttk.Entry(panel,textvariable=var).grid(row=row,column=1,columnspan=2,sticky='ew')
        ttk.Label(panel,text='PDF = olasılık yoğunluğu: beta(Z) × delta(c) × delta(η). Genel OpenFOAM formatı.',
                  foreground='#155e75').grid(row=25,column=0,columnspan=3,sticky='w',pady=8)
        bar = ttk.Frame(panel)
        bar.grid(row=26, column=0, columnspan=3, pady=12)
        self.buttons = []
        self.overwrite = tk.BooleanVar(value=False)
        ttk.Checkbutton(bar, text='Üzerine yaz', variable=self.overwrite).pack(side='left', padx=5)
        for text, command in [("FGM üret", self.generate), ("β–δ–δ tablo üret", self.pdf),
                              ('Ayar yükle',self.load_config),('Ayar kaydet',self.save_config)]:
            button = ttk.Button(bar, text=text, command=command)
            button.pack(side="left", padx=5)
            self.buttons.append(button)
        ttk.Button(bar, text="Durdur", command=self.stop).pack(side="left", padx=5)
        self.log = tk.Text(panel, height=12, wrap="word", state="disabled")
        self.log.grid(row=27, column=0, columnspan=3, sticky="nsew")
        panel.columnconfigure(1, weight=1)
        panel.rowconfigure(27, weight=1)
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.laminar_plot = PlotPanel(self.tabs, self.folder, 'manifold.npz')
        self.pdf_plot = PlotPanel(self.tabs, self.pdf_folder, 'table.npz')
        self.tabs.add(self.laminar_plot, text='Laminer manifold grafikleri')
        self.tabs.add(self.pdf_plot, text='PDF tablosu grafikleri')
        self.equilibrium_plot = EquilibriumPanel(self.tabs,self.folder)
        self.tabs.add(self.equilibrium_plot,text='Adyabatik denge kontrolü')
        self.case_panel = CasePanel(self.tabs, self.pdf_folder)
        self.tabs.add(self.case_panel, text='OpenFOAM case hazırlama')
        self.after(100, self.poll)

    def choose(self):
        path = filedialog.askdirectory()
        if path:
            self.folder.set(path)

    def choose_mechanism(self):
        current = Path(self.variables['mechanism'].get()).expanduser()
        path = filedialog.askopenfilename(title='Cantera mekanizma dosyasını seç',
            initialdir=str(current.parent.resolve()) if current.is_file() else None,
            filetypes=[('Cantera YAML mekanizması', '*.yaml *.yml'), ('Tüm dosyalar', '*.*')])
        if path:
            self.variables['mechanism'].set(str(Path(path).resolve()))

    def update_minimum(self, *_):
        manual = self.manual_minimum.get()
        self.minimum_entry.configure(state='normal' if manual else 'readonly')
        if not manual:
            try:
                temperatures = [float(self.variables[key].get())
                                for key in ('fuel_temperature', 'oxidizer_temperature')]
                value = f'{min(temperatures):g}' if all(map(math.isfinite, temperatures)) else ''
            except ValueError:
                value = ''
            self.variables['minimum_temperature'].set(value)

    def config_values(self):
        defaults = Config()
        values = {key: type(getattr(defaults,key))(var.get()) for key,var in self.variables.items()
                  if key != 'minimum_temperature'}
        # Keep the existing JSON/API convention: zero means automatic minimum.
        values['minimum_temperature'] = (float(self.variables['minimum_temperature'].get())
                                         if self.manual_minimum.get() else 0.0)
        if self.manual_minimum.get() and values['minimum_temperature'] <= 0:
            raise ValueError('Manuel minimum sıcaklık pozitif bir Kelvin değeri olmalı')
        Config(**values).validate()
        return values

    def load_config(self):
        path = filedialog.askopenfilename(filetypes=[('JSON','*.json')])
        if path:
            try:
                cfg = Config.from_dict(json.loads(Path(path).read_text(encoding='utf-8-sig')))
                cfg.validate()
                self.manual_minimum.set(cfg.minimum_temperature != 0)
                for key,value in vars(cfg).items():
                    self.variables[key].set(','.join(map(str,value)) if isinstance(value,list) else str(value))
                self.update_minimum()
            except Exception as exc:
                messagebox.showerror('Ayar hatası',str(exc))

    def save_config(self):
        try:
            values = self.config_values()
            path = filedialog.asksaveasfilename(defaultextension='.json',filetypes=[('JSON','*.json')])
            if path:
                Path(path).write_text(json.dumps(values,indent=2),encoding='utf-8')
        except Exception as exc:
            messagebox.showerror('Ayar hatası',str(exc))

    def generate(self):
        try:
            values = self.config_values()
            config = Config(**values)
            config.validate()
            folder = Path(self.folder.get()).resolve()
            folder.mkdir(parents=True, exist_ok=True)
            if (folder / "metadata.json").exists() and not self.overwrite.get():
                raise ValueError("Bu klasörde bir manifold var. Yeni bir çıktı klasörü seçin.")
            path = folder / "config.json"
            path.write_text(json.dumps(values, indent=2), encoding="utf-8")
            self.start("fgm.py", ["--config", str(path), "--output", str(folder)] +
                       (['--overwrite'] if self.overwrite.get() else []))
        except Exception as exc:
            messagebox.showerror("Ayar hatası", str(exc))

    def pdf(self):
        try:
            max_cpu = int(self.variables["max_cpu"].get())
            worker_count(max_cpu, 1)
            count = int(self.mean_count.get())
            if count < 2:
                raise ValueError('Z nokta sayısı en az 2 olmalı')
            if not (Path(self.folder.get())/'metadata.json').exists():
                raise ValueError('Önce tamamlanmış bir manifold klasörü seçin')
            self.start('pdf_table.py',[self.folder.get(),'--output',self.pdf_folder.get(),
                '--max-cpu',str(max_cpu),'--mean-count',str(count),'--segregations',self.segregations.get()] +
                (['--overwrite'] if self.overwrite.get() else []))
        except Exception as exc:
            messagebox.showerror('PDF ayar hatası',str(exc))

    def start(self, script, args):
        if self.case_panel.busy:
            messagebox.showinfo('Case hazırlanıyor', 'Case aktarımı tamamlandıktan sonra üretimi başlatın.')
            return
        if self.process is not None:
            return
        try:
            command = ([str(Path(sys.executable).with_name('FGMWorker.exe')), script, *args]
                       if getattr(sys, 'frozen', False) else
                       [sys.executable, '-u', str(Path(__file__).with_name(script)), *args])
            self.process = subprocess.Popen(command,
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace",
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                start_new_session=(os.name != "nt"))
        except OSError as exc:
            messagebox.showerror("Başlatma hatası", str(exc))
            return
        for button in self.buttons:
            button.configure(state="disabled")
        process = self.process
        def read():
            for line in process.stdout:
                self.messages.put(line)
            process.stdout.close()
            self.messages.put((process.wait(),))
        threading.Thread(target=read, daemon=True).start()

    def poll(self):
        while not self.messages.empty():
            message = self.messages.get_nowait()
            if isinstance(message, tuple):
                self.process = None
                for button in self.buttons:
                    button.configure(state="normal")
                message = f"İşlem bitti. Çıkış kodu: {message[0]}\n"
            self.log.configure(state="normal")
            self.log.insert("end", message)
            self.log.see("end")
            self.log.configure(state="disabled")
        self.after(100, self.poll)

    def stop(self):
        if self.process and self.process.poll() is None:
            if os.name == 'nt':
                subprocess.run(['taskkill', '/PID', str(self.process.pid), '/T', '/F'],
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                    creationflags=subprocess.CREATE_NO_WINDOW)
            else:
                try:
                    os.killpg(self.process.pid, signal.SIGTERM)
                except ProcessLookupError:
                    pass

    def close(self):
        if self.case_panel.busy:
            messagebox.showinfo('Case hazırlanıyor', 'Dosya aktarımı tamamlandıktan sonra uygulamayı kapatabilirsiniz.')
            return
        self.stop()
        self.destroy()


if __name__ == "__main__":
    App().mainloop()
