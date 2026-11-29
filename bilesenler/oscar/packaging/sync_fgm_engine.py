"""Copy canonical FGM Python sources into the GUI's standalone worker engine."""
from pathlib import Path
import shutil
root=Path(__file__).resolve().parents[1]
engine=root/'GUI/foamstudio/fgmengine'
for source in (root/'fgm').glob('*.py'):
    shutil.copy2(source,engine/source.name)
shutil.copytree(root/'fgm/openfoam/tools',engine/'openfoam/tools',dirs_exist_ok=True,
                ignore=shutil.ignore_patterns('__pycache__'))
print('Bundled engine synchronized from fgm/')
