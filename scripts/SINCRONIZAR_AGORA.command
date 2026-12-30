#!/bin/bash
set -u
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
/usr/bin/python3 -B "$ROOT/scripts/revista_backup.py" sincronizar
ret=$?
echo "Recibos em: $ROOT/backups/recibos"
exit "$ret"
