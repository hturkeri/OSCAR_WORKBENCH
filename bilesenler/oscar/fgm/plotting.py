"""Table loading, indexed slices and embedded Matplotlib views."""
from pathlib import Path
import json
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
import numpy as np
from matplotlib.figure import Figure
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg, NavigationToolbar2Tk
from equilibrium_report import plot_comparison

LABELS = {'Z': 'Z', 'Zmean': 'Ortalama Z', 'Zseg': 'Normalize Z varyansı',
          'eta': 'Normalize entalpi kaybı/kazancı η',
          'phi': 'Eşdeğerlik oranı φ', 'c': 'Normalize ilerleme c',
          'enthalpy_defect': 'Entalpi defekti [J/kg]',
          'enthalpyDefect': 'Entalpi defekti [J/kg]'}


class EquilibriumPanel(ttk.Frame):
    def __init__(self, parent, folder):
        super().__init__(parent,padding=10)
        self.folder=folder
        self.rows=[]
        self.attempts=[]
        bar=ttk.Frame(self); bar.pack(fill='x')
        ttk.Button(bar,text='Manifold klasöründen yükle',command=self.load_current).pack(side='left')
        ttk.Button(bar,text='Başka klasör seç',command=self.browse).pack(side='left',padx=6)
        self.axis=tk.StringVar(value='Z')
        box=ttk.Combobox(bar,textvariable=self.axis,values=['Z','phi'],state='readonly',width=8)
        box.pack(side='left'); box.bind('<<ComboboxSelected>>',lambda e:self.draw())
        self.status=tk.StringVar(value='η=0 alev çıkışını taze karışımın HP dengesiyle karşılaştırır.')
        ttk.Label(self,textvariable=self.status,wraplength=1000).pack(fill='x',pady=8)
        self.figure=Figure(figsize=(9,7),layout='constrained')
        self.canvas=FigureCanvasTkAgg(self.figure,master=self)
        toolbar=NavigationToolbar2Tk(self.canvas,self,pack_toolbar=False)
        toolbar.pack(side='bottom',fill='x')
        self.canvas.get_tk_widget().pack(fill='both',expand=True)

    def load_current(self):
        self.load(self.folder.get())

    def browse(self):
        folder=filedialog.askdirectory()
        if folder:
            self.load(folder)

    def load(self, folder):
        try:
            meta=json.loads((Path(folder)/'metadata.json').read_text(encoding='utf-8'))
            rows=meta.get('flames',[])
            if not rows or any('T_equilibrium_HP_K' not in r for r in rows):
                raise ValueError('Bu çıktıda denge raporu yok. Yeni sürümle manifoldu yeniden üretin.')
            self.rows=rows
            self.attempts=meta.get('flame_attempts',[])
            self.draw()
        except Exception as exc:
            messagebox.showerror('Denge raporu',str(exc),parent=self)

    def draw(self):
        if not self.rows:
            return
        plot_comparison(self.figure,self.rows,self.axis.get())
        raw=max(abs(r['delta_T_raw_K']) for r in self.rows)
        corrected=max(abs(r['delta_T_corrected_K']) for r in self.rows)
        failed=sum(not r['equilibrium_raw_pass'] or not r['equilibrium_corrected_pass'] for r in self.rows)
        interpolated=sum(r.get('status')=='interpolated' for r in self.attempts)
        counterflow=any(r.get('flame_type')=='counterflow-premixed' for r in self.rows)
        note=' Counterflow: HP dengesi sağ girişe dayatılır; bu bir sınır kontrolüdür.' if counterflow else ''
        self.status.set(f'{len(self.rows)} çözüm | En büyük |ΔT|: ham {raw:.4f} K, düzeltilmiş {corrected:.4f} K | '
                        f'Tolerans dışında: {failed}. İnterpole Z sayısı: {interpolated}. Kontrol toleransı: max(2 K, %0.1 T_eq).'+note)
        self.canvas.draw_idle()


def load_table(path):
    with np.load(path, allow_pickle=False) as data:
        if 'Zmean' in data:
            keys = ['Zmean', 'Zseg', 'c', 'eta' if 'eta' in data else 'enthalpyDefect']
        elif 'Z' in data:
            keys = ['Z', 'c', 'eta' if 'eta' in data else 'enthalpy_defect']
        elif 'phi' in data:
            keys = ['phi', 'c']
        else:
            raise ValueError('Tanınmayan manifold/PDF dosyası')
        axes = {key: np.array(data[key], dtype=float) for key in keys}
        values = np.array(data['values'], dtype=float)
        columns = list(map(str, data['columns']))
    for axis in axes.values():
        if axis.ndim != 1 or not len(axis) or not np.isfinite(axis).all() or np.any(np.diff(axis) <= 0):
            raise ValueError('Eksenler sonlu ve kesin artan olmalı')
    if values.shape != (*[len(a) for a in axes.values()], len(columns)) or not np.isfinite(values).all():
        raise ValueError('Tablo boyutu veya değerleri geçersiz')
    return axes, columns, values


def table_slice(axes, values, field, varying, fixed):
    """Return data with dimensions in requested order, regardless of storage order."""
    if len(set(varying)) != len(varying) or any(k not in axes for k in varying):
        raise ValueError('Farklı ve geçerli eksenler seçin')
    selection = tuple(slice(None) if k in varying else fixed[k] for k in axes) + (field,)
    kept = [k for k in axes if k in varying]
    result = values[selection]
    return np.transpose(result, [kept.index(k) for k in varying])


class PlotPanel(ttk.Frame):
    def __init__(self, parent, folder, filename):
        super().__init__(parent, padding=10)
        self.folder, self.filename = folder, filename
        self.axes = {}
        self.selectors = {}
        bar = ttk.Frame(self)
        bar.pack(fill='x')
        ttk.Button(bar, text='Çıktı klasöründen yükle', command=self.load_current).pack(side='left')
        ttk.Button(bar, text='NPZ dosyası seç', command=self.browse).pack(side='left', padx=6)
        self.compare_button = ttk.Button(bar, text='Sabit Z’de entalpi karşılaştır',
                                        command=self.compare_enthalpy, state='disabled')
        self.compare_button.pack(side='left', padx=6)
        self.all_curves = tk.BooleanVar(value=False)
        ttk.Checkbutton(bar, text='Tüm aile eğrileri', variable=self.all_curves,
                        command=self.changed).pack(side='left')
        self.status = tk.StringVar(value='Bir manifold.npz veya table.npz yükleyin.')
        ttk.Label(self, textvariable=self.status, wraplength=1000).pack(fill='x', pady=6)
        controls = ttk.Frame(self)
        controls.pack(fill='x')
        self.field = tk.StringVar()
        self.mode = tk.StringVar(value='Eğri')
        self.x = tk.StringVar()
        self.y = tk.StringVar()
        self.boxes = {}
        for i, (label, var, choices) in enumerate([
            ('Alan', self.field, []), ('Görünüm', self.mode, ['Eğri', 'Renk haritası', 'Eğri ailesi']),
            ('X ekseni', self.x, []), ('Y / aile ekseni', self.y, [])]):
            ttk.Label(controls, text=label).grid(row=0, column=i, sticky='w')
            box = ttk.Combobox(controls, textvariable=var, values=choices, state='readonly', width=24)
            box.grid(row=1, column=i, sticky='ew', padx=(0, 6))
            box.bind('<<ComboboxSelected>>', self.changed)
            self.boxes[label] = box
            controls.columnconfigure(i, weight=1)
        self.slices = ttk.LabelFrame(self, text='Sabit eksenler — gerçek tablo düğümleri', padding=6)
        self.slices.pack(fill='x', pady=8)
        self.figure = Figure(figsize=(9, 5), dpi=100, layout='constrained')
        self.canvas = FigureCanvasTkAgg(self.figure, master=self)
        toolbar = NavigationToolbar2Tk(self.canvas, self, pack_toolbar=False)
        toolbar.update()
        toolbar.pack(side='bottom', fill='x')
        self.canvas.get_tk_widget().pack(fill='both', expand=True)
        self.figure.add_subplot().text(.5, .5, 'Grafik için tablo yükleyin', ha='center', va='center')
        self.canvas.draw()

    def browse(self):
        path = filedialog.askopenfilename(filetypes=[('NumPy tabloları', '*.npz')])
        if path:
            self.load(path)

    def load_current(self):
        self.load(Path(self.folder.get()) / self.filename)

    def load(self, path):
        try:
            axes, columns, values = load_table(path)
        except Exception as exc:
            messagebox.showerror('Tablo yüklenemedi', str(exc), parent=self)
            return
        self.axes, self.columns, self.values = axes, columns, values
        self.compare_button.configure(state='normal' if 'c' in axes and
            any(k in axes for k in ('eta','enthalpy_defect','enthalpyDefect')) else 'disabled')
        self.path = Path(path)
        self.boxes['Alan']['values'] = columns
        self.field.set('T_K' if 'T_K' in columns else columns[0])
        for key in ('X ekseni', 'Y / aile ekseni'):
            self.boxes[key]['values'] = list(axes)
        self.x.set('c' if 'c' in axes else next(iter(axes)))
        self.y.set(next(k for k in axes if k != self.x.get()))
        for widget in self.slices.winfo_children():
            widget.destroy()
        self.selectors = {}
        for i, (key, axis) in enumerate(axes.items()):
            ttk.Label(self.slices, text=LABELS.get(key, key)).grid(row=0, column=i, sticky='w')
            box = ttk.Combobox(self.slices, state='readonly', width=22,
                              values=[f'{j}: {v:.8g}' for j, v in enumerate(axis)])
            box.grid(row=1, column=i, sticky='ew', padx=(0, 6))
            initial = int(np.argmin(abs(axis))) if key == 'eta' else 0
            if key in ('Z', 'Zmean', 'phi') and 'T_K' in columns:
                temperature = values[..., columns.index('T_K')]
                other = tuple(j for j in range(temperature.ndim) if j != list(axes).index(key))
                initial = int(np.argmax(np.max(temperature, axis=other)))
            box.current(initial)
            box.bind('<<ComboboxSelected>>', self.changed)
            self.selectors[key] = box
            self.slices.columnconfigure(i, weight=1)
        self.changed()

    def compare_enthalpy(self):
        enthalpy = next((k for k in ('eta','enthalpy_defect','enthalpyDefect') if k in self.axes), None)
        if enthalpy is None or 'c' not in self.axes:
            return
        self.x.set('c')
        self.y.set(enthalpy)
        self.mode.set('Eğri ailesi')
        self.all_curves.set(True)
        # Existing Z/Zmean and variance selections remain fixed.
        self.changed()

    def changed(self, event=None):
        if not self.axes:
            return
        try:
            self.draw()
        except Exception as exc:
            self.status.set(f'Grafik çizilemedi: {exc}')

    def draw(self):
        x, y, mode = self.x.get(), self.y.get(), self.mode.get()
        varying = [x] if mode == 'Eğri' else [x, y]
        if len(set(varying)) != len(varying):
            self.status.set('X ve Y / aile eksenleri farklı olmalı.')
            self.figure.clear()
            self.canvas.draw_idle()
            return
        fixed = {k: box.current() for k, box in self.selectors.items()}
        for k, box in self.selectors.items():
            box.configure(state='disabled' if k in varying else 'readonly')
        a = table_slice(self.axes, self.values, self.columns.index(self.field.get()), varying, fixed)
        self.figure.clear()
        ax = self.figure.add_subplot()
        if mode == 'Eğri':
            ax.plot(self.axes[x], a, marker='.', linewidth=1.7)
            ax.set_ylabel(self.field.get())
            ax.grid(alpha=.25)
        elif mode == 'Renk haritası':
            if len(self.axes[x]) < 2 or len(self.axes[y]) < 2:
                raise ValueError('Renk haritası için her iki eksende en az iki düğüm gerekir; eğri görünümünü kullanın.')
            mesh = ax.pcolormesh(self.axes[x], self.axes[y], a.T, shading='nearest', cmap='viridis')
            self.figure.colorbar(mesh, ax=ax, label=self.field.get())
            ax.set_ylabel(LABELS.get(y, y))
        else:
            count = len(self.axes[y])
            indices = (np.arange(count) if self.all_curves.get() else
                       np.unique(np.linspace(0, count-1, min(8, count)).astype(int)))
            for j in indices:
                ax.plot(self.axes[x], a[:, j], label=f'{y}={self.axes[y][j]:.6g}')
            ax.legend(fontsize=8, ncol=max(1, (len(indices)+11)//12))
            ax.set_ylabel(self.field.get())
            ax.grid(alpha=.25)
        ax.set_xlabel(LABELS.get(x, x))
        conditions = ', '.join(f'{k}={self.axes[k][fixed[k]]:.6g}' for k in self.axes if k not in varying)
        ax.set_title(f'{self.field.get()}\n{conditions}', fontsize=11)
        self.status.set(f'{self.path.name} | {self.values.shape[:-1]} düğüm | {conditions}' +
                        (f' | {len(indices)} defekt/aile eğrisi; sabit Z/Zmean kutusundan karışımı değiştirebilirsiniz.'
                         if mode == 'Eğri ailesi' else ''))
        self.canvas.draw_idle()
