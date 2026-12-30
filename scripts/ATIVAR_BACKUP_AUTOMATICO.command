#!/bin/bash
# Executado uma única vez pelo responsável no Terminal/Finder (não pelo agente).
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
LABEL="br.org.pibcuritiba.revista.backup"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
# O macOS pode atribuir a autorização de disco ao executável real, não ao
# launcher /usr/bin/python3. Usar exatamente o Python resolvido pelo launcher.
PYTHON_EXE="$(/usr/bin/python3 -B -c 'import pathlib,sys; print(pathlib.Path(sys.executable).resolve(strict=True))')"
mkdir -p "$ROOT/backups/recibos" "$HOME/Library/LaunchAgents"

echo "Ativando conferência automática dos backups de entrega a cada cinco minutos."
echo "Projeto: $ROOT"
echo "Python: $PYTHON_EXE"
echo "Destinos: Dropbox e Kingston. Nenhum backup diferente será sobrescrito."

"$PYTHON_EXE" -B - "$ROOT" "$PLIST" "$LABEL" "$PYTHON_EXE" <<'PY'
import pathlib, plistlib, sys
root, path, label = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2]), sys.argv[3]
config = {
    'Label': label,
    'ProgramArguments': [sys.argv[4], '-B', str(root/'scripts/revista_backup.py'), 'sincronizar'],
    'RunAtLoad': True,
    'StartInterval': 300,
    'StandardOutPath': str(root/'backups/recibos/automacao.log'),
    'StandardErrorPath': str(root/'backups/recibos/automacao-erros.log'),
    'ProcessType': 'Background',
}
data = plistlib.dumps(config)
if path.exists():
    if plistlib.loads(path.read_bytes()) != config:
        raise SystemExit('Configuração anterior diferente ou projeto movido. Não foi sobrescrita; conferir manualmente.')
else:
    with path.open('xb') as f:
        f.write(data)
print(path)
PY

DOMAIN="gui/$(id -u)"
if ! launchctl print "$DOMAIN/$LABEL" >/dev/null 2>&1; then
    launchctl bootstrap "$DOMAIN" "$PLIST"
fi
launchctl print "$DOMAIN/$LABEL" >/dev/null
echo "Agente de backup registrado. Primeira tentativa imediatamente:"
if "$PYTHON_EXE" -B "$ROOT/scripts/revista_backup.py" sincronizar; then
    echo "Cópias locais conferidas. Veja os recibos para detalhes."
else
    echo "Há cópias pendentes (permissão, volume, conflito ou pasta). A rotina tentará novamente."
fi
echo "O estado da nuvem Dropbox é independente da cópia na pasta sincronizada."
echo "Recibos: $ROOT/backups/recibos"
