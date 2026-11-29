"""Windowed entry point; all writes use a per-user application directory."""
import multiprocessing
if __name__=='__main__':
    multiprocessing.freeze_support()
    import os,sys,traceback
    from pathlib import Path
    logs=Path(os.environ.get('LOCALAPPDATA',str(Path.home())))/'FGM Studio/logs'
    logs.mkdir(parents=True,exist_ok=True)
    stream=(logs/'desktop.log').open('a',encoding='utf-8',buffering=1)
    sys.stdout=stream;sys.stderr=stream
    try:
        print('FGM Studio startup',sys.argv,flush=True)
        from native_studio import main
        raise SystemExit(main())
    except Exception:
        traceback.print_exc();raise
