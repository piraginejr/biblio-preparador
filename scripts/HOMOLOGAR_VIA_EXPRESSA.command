#!/bin/bash
# Executado pelo responsável em seu Terminal: dependências somente em venv temporário.
set -euo pipefail
umask 077
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
BASE="$ROOT/dist/Biblio Preparador.app/Contents/Resources/pacote-base/99-FERRAMENTAS"
INSTALADO="$HOME/Library/Application Support/Biblio Preparador/revista/99-FERRAMENTAS"
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"
export PYTHONPYCACHEPREFIX=/private/tmp/biblio-pycache
RESULTADOS="$ROOT/backups/homologacao-via-expressa"
mkdir -p "$RESULTADOS"
EXECUCAO="$(mktemp -d "$RESULTADOS/execucao-$(date +%Y%m%d-%H%M%S)-XXXXXX")"
exec > >(tee -a "$EXECUCAO/execucao.log") 2>&1
echo "Homologação isolada da Via Expressa (não realiza cadastros)."
echo "Relatório: $EXECUCAO"
PYTHON="$(/usr/bin/python3 -B -c 'import pathlib,sys; print(pathlib.Path(sys.executable).resolve(strict=True))')"
echo "Interpretador do launcher: $PYTHON"
"$PYTHON" -B "$ROOT/packaging/macos/verificar_motor.py" "$ROOT/99-FERRAMENTAS" --comparar "$BASE"
"$PYTHON" -B "$ROOT/packaging/macos/verificar_motor.py" "$ROOT/99-FERRAMENTAS" --comparar "$INSTALADO"
TEMP="$(mktemp -d "${TMPDIR:-/tmp}/biblio-via-expressa.XXXXXX")"
mkdir -p "$TEMP/home"
trap 'echo "Relatórios preservados em $EXECUCAO"' EXIT
# Usar as bibliotecas já existentes se o Python do app conseguir importá-las.
if "$PYTHON" -B -c 'import PIL, requests; print("Pillow", PIL.__version__, "Requests", requests.__version__)'; then
    SITE="$("$PYTHON" -B -c 'import site; print(site.getusersitepackages())')"
else
    echo "Dependências ausentes. Criando ambiente isolado temporário, sem instalar no Python do app."
    "$PYTHON" -B -m venv "$TEMP/venv"
    PYTHON="$TEMP/venv/bin/python"
    "$PYTHON" -B -m pip --disable-pip-version-check install --no-input --only-binary=:all: --retries 1 --timeout 15 'Pillow>=10,<12' 'requests>=2.32,<3' 'urllib3<2'
    SITE=""
fi
# Testes nunca usam pastas de trabalho do app; apenas cópia do pacote conferido.
cp -R "$BASE" "$TEMP/99-FERRAMENTAS"
echo "Executando testes com HOME isolado e bloqueio de conexões ao catálogo."
HOME="$TEMP/home" PYTHONPATH="$SITE" "$PYTHON" -B "$ROOT/scripts/homologar_via_expressa.py" \
    --motor "$TEMP/99-FERRAMENTAS" --relatorio "$EXECUCAO/resultado.json"
