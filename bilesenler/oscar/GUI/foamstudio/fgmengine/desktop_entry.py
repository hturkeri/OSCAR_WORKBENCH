"""Frozen desktop entry; outputs live in a writable per-user directory."""
import multiprocessing

if __name__ == '__main__':
    multiprocessing.freeze_support()
    import os
    import sys
    from pathlib import Path
    home = Path(os.environ.get('LOCALAPPDATA', Path.home())) / 'FGM Studio'
    home.mkdir(parents=True, exist_ok=True)
    os.chdir(home)
    sys.stdout = sys.stderr = (home/'application.log').open('a', encoding='utf-8', buffering=1)
    try:
        from gui import App
        app = App()
        icon = Path(__file__).with_name('fgm.ico')
        if icon.exists():
            app.iconbitmap(str(icon))
        app.mainloop()
    except Exception:
        import traceback
        traceback.print_exc()
        from tkinter import messagebox
        messagebox.showerror('FGM Studio', f'Program açılamadı. Hata kaydı: {home / "application.log"}')
        raise
