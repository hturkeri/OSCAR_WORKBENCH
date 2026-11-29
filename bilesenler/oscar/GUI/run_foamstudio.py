"""Start FoamStudio (also used as the PyInstaller entry script)."""
import sys

from foamstudio.app import main

if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        import traceback
        from pathlib import Path
        import os
        log = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "OSCAR CFD" / "startup-error.log"
        log.parent.mkdir(parents=True, exist_ok=True)
        log.write_text(traceback.format_exc(), encoding="utf-8")
        raise
