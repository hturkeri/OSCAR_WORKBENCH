# Source after OpenFOAM's etc/bashrc.
FGM_PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
export PATH="$FGM_PROJECT_DIR/platforms/$WM_OPTIONS/bin:$PATH"
export LD_LIBRARY_PATH="$FGM_PROJECT_DIR/platforms/$WM_OPTIONS/lib:$LD_LIBRARY_PATH"
