# Piloto do instalador com runtime gerenciado

Artefato de desenvolvimento. Não usar como atualização operacional nem no
canal de simulação. A instalação arm64 deriva das camadas de software
recuperadas; não inclui acervo, revisões, configurações ou credenciais.

- Aplique `patches/2027-01-01-launcher-runtime-gerenciado.patch` apenas
  sobre uma cópia de desenvolvimento da base **0.2.8 com guarda**.
- `scripts/preparar_runtime_biblio.py --piloto PASTA <camadas>` valida e
  restaura as camadas `operacional` (Python 3.12/OCR), `cli` (Rclone),
  `poppler` e `libreoffice`, usando respectivos arquivos .sha256 já
  conferidos. `agy` é opcional, fora da prova básica.
- A pasta do runtime é identificada pelo SHA-256 do manifesto canônico.
  Passe esse ID em `BIBLIO_RUNTIME_ID` ao build e use
  `BIBLIO_APP_DEST` para um bundle novo. Não reempacote a cópia original.
- O atualizador v2 confere assinatura, plataforma, origem e ID do
  manifesto, preserva o estado e prepara o runtime antes de trocar o
  bundle. O v1 não instala releases que declarem v2. Não substituir o
  agente existente sem teste e migração explícita. Sem ponteiro global:
  reverter o bundle volta a usar seu ambiente anterior.
- Apple Vision e o leitor nativo de código de barras são compilados
  no build macOS. No Mac, o OCR mantém Vision → RapidOCR → Tesseract.
  Em Windows não usar Vision; a ordem é RapidOCR → Tesseract.
  Windows e Mac Intel exigem novas camadas e testes próprios.
- `INSTALAR_RUNTIME_BIBLIO.command` é bootstrap arm64 sem Python
  global: verifica a chave fixada, a assinatura e os hashes antes de
  carregar Python dedicado. Só é distribuível após prova em um Mac
  limpo e assinatura do instalador e dos scripts inclusos.

Antes de publicar: provar runtime e Via Expressa no bundle real e em
estações limpas, verificar o remoto autorizado em modo leitura, fechar
a matriz de versões de origem (incluindo 0.2.0 em cópia) e confirmar
que o launcher realmente usa o runtime declarado e que a reversão
funciona. Incluir ferramentas auxiliares restantes por fluxo, verificar
licenças de redistribuição e homologar o instalador. A assinatura do
manifesto não substitui a assinatura do instalador macOS.
