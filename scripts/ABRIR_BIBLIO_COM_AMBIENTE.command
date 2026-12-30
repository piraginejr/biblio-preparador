#!/bin/bash
# Usa o app aprovado, sem reinstalar nem substituir o motor.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
R="$ROOT/backups/ambiente/runtime"
APP="$HOME/Applications/Biblio Preparador.app/Contents/MacOS/BiblioPreparador"
if [ ! -x "$APP" ]; then
    APP="$ROOT/dist/Biblio Preparador.app/Contents/MacOS/BiblioPreparador"
fi
if /usr/bin/pgrep -x BiblioPreparador >/dev/null 2>&1; then
    echo "O Biblio está aberto. Conclua o trabalho e feche-o normalmente antes de usar este ambiente."
    exit 2
fi
export PYTHONPYCACHEPREFIX=/private/tmp/biblio-pycache
export PYTHONNOUSERSITE=1
export PYTHONPATH="$R/python/site-packages"
export PATH="$R/poppler/distribuicao/bin:$R/cli:$R/agy:$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"
export BIBLIO_RCLONE="$R/cli/rclone"
export DYLD_FALLBACK_LIBRARY_PATH="$R/poppler/distribuicao/lib"
if [ -x "$R/libreoffice/distribuicao/libreoffice/LibreOfficeDev.app/Contents/MacOS/soffice" ]; then
    export BIBLIO_SOFFICE="$R/libreoffice/distribuicao/libreoffice/LibreOfficeDev.app/Contents/MacOS/soffice"
fi
/usr/bin/python3 -B -c 'import PIL, requests; print("Pillow",PIL.__version__,"Requests",requests.__version__)'
pdfinfo -v 2>&1 | head -1
pdftotext -v 2>&1 | head -1
exec "$APP"
