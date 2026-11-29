"""Keep redistribution notices alongside the frozen application."""
from importlib.metadata import distributions
from pathlib import Path
import shutil
import sys

root = Path(__file__).resolve().parent.parent
dest = Path(sys.argv[1]) if len(sys.argv)>1 else root/'dist'/'FGMStudio'/'licenses'
dest.mkdir(parents=True, exist_ok=True)
for distribution in distributions():
    for entry in distribution.files or []:
        if any(word in str(entry).lower() for word in ('license', 'copying', 'copyright', 'notice')):
            source = Path(distribution.locate_file(entry))
            if source.is_file():
                target = dest/distribution.metadata['Name']/Path(str(entry))
                if '..' not in target.parts:
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(source,target)
for source in (Path(sys.base_prefix)/'LICENSE.txt',):
    if source.exists():
        shutil.copy2(source, dest/'Python-LICENSE.txt')
for name in ('tcl8.6','tk8.6'):
    source = Path(sys.base_prefix)/'tcl'/name/'license.terms'
    if source.exists():
        shutil.copy2(source, dest/f'{name}-license.terms')
