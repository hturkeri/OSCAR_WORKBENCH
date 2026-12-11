"""Adiabatic outlet/equilibrium diagnostics; never overwrite flame temperatures."""
import csv
from pathlib import Path
import numpy as np


def compare_temperatures(equilibrium, raw_outlet, corrected_outlet):
    tolerance = max(2., .001*equilibrium)
    return dict(T_equilibrium_HP_K=float(equilibrium), T_burnt_raw_K=float(raw_outlet),
        T_burnt_corrected_K=float(corrected_outlet),
        delta_T_raw_K=float(raw_outlet-equilibrium),
        delta_T_corrected_K=float(corrected_outlet-equilibrium),
        relative_error_raw_percent=float(100*(raw_outlet-equilibrium)/equilibrium),
        relative_error_corrected_percent=float(100*(corrected_outlet-equilibrium)/equilibrium),
        equilibrium_tolerance_K=float(tolerance),
        equilibrium_raw_pass=bool(abs(raw_outlet-equilibrium)<=tolerance),
        equilibrium_corrected_pass=bool(abs(corrected_outlet-equilibrium)<=tolerance))


def plot_comparison(figure, rows, axis='Z'):
    if not rows or any('T_equilibrium_HP_K' not in r for r in rows):
        raise ValueError('Bu tabloda denge karşılaştırması yok. Manifoldu yeniden üretin.')
    rows=[r for r in rows if r.get(axis) is not None and np.isfinite(r[axis])]
    if not rows:
        raise ValueError('Seçilen eksende sonlu veri yok.')
    rows=sorted(rows,key=lambda r:r[axis])
    x=np.array([r[axis] for r in rows])
    figure.clear()
    upper, lower = figure.subplots(2,1,sharex=True)
    for key,label,style in [('T_equilibrium_HP_K','Taze karışım HP dengesi','k--'),
                            ('T_burnt_raw_K','Alev çıkışı (ham)','o-'),
                            ('T_burnt_corrected_K','Tablo c=1, η=0 (düzeltilmiş)','s-')]:
        upper.plot(x,[r[key] for r in rows],style,label=label,markersize=5)
    upper.set_ylabel('Sıcaklık [K]'); upper.legend(fontsize=8); upper.grid(alpha=.25)
    for key,label,style in [('delta_T_raw_K','Ham çıkış − denge','o-'),
                            ('delta_T_corrected_K','Düzeltilmiş çıkış − denge','s-')]:
        lower.plot(x,[r[key] for r in rows],style,label=label)
    tol=np.array([r['equilibrium_tolerance_K'] for r in rows])
    lower.fill_between(x,-tol,tol,color='gray',alpha=.15,label='Kontrol toleransı')
    lower.axhline(0,color='black',linewidth=.8)
    lower.set_xlabel('Mixture fraction Z' if axis=='Z' else 'Eşdeğerlik oranı φ')
    lower.set_ylabel('ΔT [K]'); lower.legend(fontsize=8); lower.grid(alpha=.25)
    counterflow=any(r.get('flame_type')=='counterflow-premixed' for r in rows)
    upper.set_title('Counterflow: dayatılan ürün girişi / HP denge kontrolü' if counterflow
                    else 'Adyabatik alev çıkışı / HP denge sıcaklığı')


def write_report(out, rows):
    from matplotlib.figure import Figure
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    out=Path(out)
    keys=['Z','phi','flame_type','inlet_T_K','mdot_reactants_kg_m2_s','mdot_products_kg_m2_s',
          *compare_temperatures(1,1,1).keys()]
    with (out/'equilibrium_comparison.csv').open('w',newline='',encoding='utf-8') as stream:
        writer=csv.DictWriter(stream,fieldnames=keys,extrasaction='ignore')
        writer.writeheader(); writer.writerows(rows)
    text=['# Adyabatik denge kontrolü', '',
          'Referans: aynı taze karışım bileşimi, giriş entalpisi ve basıncı ile Cantera HP dengesi.',
          'Karşılaştırma yalnız η=0 içindir. Yanmış sıcaklık, maksimum sıcaklık değil çıkış / c=1 değeridir.',
          'Kontrol toleransı max(2 K, %0.1 T_eq); fiziksel bir eşitlik garantisi değildir.',
          'Sonlu alan, ağ çözünürlüğü ve yavaş kimya fark yaratabilir. Entalpi düzeltmesi kimyasal dengeyi zorlamaz.', '',
          '| φ | Z | T_eq [K] | T_çıkış ham [K] | T_çıkış düzeltilmiş [K] | ΔT ham [K] | ΔT düzeltilmiş [K] | Ham / düzeltilmiş kontrol |',
          '|---|---|---|---|---|---|---|---|']
    if any(r.get('flame_type')=='counterflow-premixed' for r in rows):
        text.insert(2,'Counterflow: sağ ürün girişine HP denge sıcaklığı ve bileşimi dayatılır. '
                    'Bu grafik sınır koşulu kontrolüdür; bağımsız dengeye ulaşma veya kendi kendine yanan alev kanıtı değildir.')
    for r in rows:
        status=lambda key:'Uygun' if r[key] else 'İncele'
        phi=f"{r['phi']:.5g}" if r.get('phi') is not None else '∞ (saf yakıt)'
        text.append(f"| {phi} | {r['Z']:.7g} | {r['T_equilibrium_HP_K']:.4f} | {r['T_burnt_raw_K']:.4f} | {r['T_burnt_corrected_K']:.4f} | {r['delta_T_raw_K']:+.4f} | {r['delta_T_corrected_K']:+.4f} | {status('equilibrium_raw_pass')} / {status('equilibrium_corrected_pass')} |")
    (out/'equilibrium_report.md').write_text('\n'.join(text)+'\n',encoding='utf-8')
    figure=Figure(figsize=(9,7),layout='constrained'); FigureCanvasAgg(figure)
    plot_comparison(figure,rows)
    figure.savefig(out/'equilibrium_comparison.png',dpi=150)
