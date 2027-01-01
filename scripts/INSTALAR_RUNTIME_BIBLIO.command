#!/bin/bash
# Bootstrap do Mac ARM: roda sem Python, Homebrew ou Xcode previamente
# instalados. Distribuir este arquivo e os scripts auxiliares assinados.
set -euo pipefail
umask 077
export PATH=/usr/bin:/bin:/usr/sbin:/sbin
fail() { printf '%s\n' "$*" >&2; exit 2; }
[[ $# == 4 ]] || fail "Uso: $0 conferir|instalar PASTA_CANAL CHAVE_PUBLICA FINGERPRINT_SHA256"
action=$1
[[ "$action" == conferir || "$action" == instalar ]] || fail "Use conferir ou instalar."
[[ $(uname -s) == Darwin && $(uname -m) == arm64 ]] || fail "Não há bootstrap homologado para este sistema/arquitetura."
channel=$(cd -- "$2" && pwd -P)
key=$3
fingerprint=$4
[[ "$fingerprint" =~ ^[a-f0-9]{64}$ && -f "$key" && ! -L "$key" ]] || fail "Chave pública ou identificação inválida."
script_dir=$(cd -- "$(dirname -- "$0")" && pwd -P)
temp=$(mktemp -d "${TMPDIR:-/private/tmp}/biblio-bootstrap.XXXXXXXX")
trap '[[ -d "$temp" ]] && rm -rf -- "$temp"' EXIT
for item in release.json release.sig; do
  source="$channel/$item"
  [[ -f "$source" && ! -L "$source" && $(stat -f '%z' "$source") -le 65536 ]] || fail "Manifesto ou assinatura inválidos."
  cp -- "$source" "$temp/$item"
done
cp -- "$key" "$temp/chave.pem"
[[ $(shasum -a 256 "$temp/chave.pem" | cut -d ' ' -f1) == "$fingerprint" ]] || fail "Chave pública não corresponde à identificação confirmada."
openssl dgst -sha256 -verify "$temp/chave.pem" -signature "$temp/release.sig" "$temp/release.json" >/dev/null ||
  fail "Assinatura do canal inválida."
field() { plutil -extract "$1" raw -o - "$temp/release.json"; }
[[ $(field canal) == operacional && $(field homologado) == true &&
   $(field plataforma) == macos && $(field min_atualizador) == 2 &&
   $(field runtime.plataforma.sistema) == Darwin && $(field runtime.plataforma.arquitetura) == arm64 ]] ||
  fail "Este canal não contém uma release arm64 autorizada com runtime completo."
name=$(field runtime.camadas.operacional.arquivo)
size=$(field runtime.camadas.operacional.bytes)
digest=$(field runtime.camadas.operacional.sha256)
[[ "$name" =~ ^backup-ambiente-operacional-[a-f0-9]{64}\.tar\.gz$ &&
   "$size" =~ ^[1-9][0-9]{0,9}$ && "$size" -le 2147483648 &&
   "$digest" =~ ^[a-f0-9]{64}$ ]] || fail "Camada inicial inválida."
source="$channel/$name"
[[ -f "$source" && ! -L "$source" && $(stat -f '%z' "$source") == "$size" ]] ||
  fail "Camada inicial não encontrada ou incompleta."
[[ $(df -Pk "$temp" | awk 'NR==2 {print $4}') -ge 8388608 ]] ||
  fail "O bootstrap precisa de 8 GiB livres para preparar o ambiente."
cp -- "$source" "$temp/$name"
[[ $(stat -f '%z' "$temp/$name") == "$size" &&
   $(shasum -a 256 "$temp/$name" | cut -d ' ' -f1) == "$digest" ]] ||
  fail "Camada inicial não corresponde ao SHA-256 assinado."

# Somente a camada oficial e autenticada é extraída, em pasta privada
# exclusiva, com as proteções padrão do bsdtar (sem -P).
mkdir "$temp/extraido"
tar -xzf "$temp/$name" -C "$temp/extraido" operacional
python="$temp/extraido/operacional/bin/python3.12"
[[ -f "$python" && ! -L "$python" && -x "$python" ]] || fail "Python dedicado ausente da camada inicial."
unset PYTHONHOME PYTHONPATH
export PYTHONNOUSERSITE=1 PYTHONDONTWRITEBYTECODE=1 PYTHONPYCACHEPREFIX="$temp/cache"
export PYTHONTZPATH="$temp/extraido/operacional/share/zoneinfo"
"$python" -B "$script_dir/atualizador_universal.py" "$action" --canal "$channel" \
  --chave "$temp/chave.pem" --fingerprint "$fingerprint" --python "$python"
