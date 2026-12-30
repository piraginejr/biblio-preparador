# Diário técnico de desenvolvimento — Projeto Revista

Este diário é cumulativo, livre de dados privados, e complementa a engenharia
e o histórico Git. Uma etapa não é considerada fechada somente porque foi
planejada ou programada. Registrar o resultado efetivo e o ponto de retomada.

## 2026-12-30 — Recuperação do motor aprovado e protocolo de continuidade

- Decisão: utilizar o motor atualmente instalado e aprovado pelo responsável
  como referência, preservar toda a evolução anterior e sincronizar as áreas
  de entrega. Criar registro de decisões/conversas fora da memória do chat.
- Base Git examinada: Mac `0847f30beb6e8e9d7021da21b8521f5574f360e3`,
  legado `03a1c05210d8cdeccb3ddaaf7be6a8eef11d3fab`, main `a4fea95`.
- Motor instalado 0.2.3, hash de versão
  `f9bdf7fdbd91e77649866cc048483efae92bc8799343d212bd5647251051e2a0`.
  Os 91 hashes do manifesto foram verificados nas cópias fornecidas pelo app
  e na instalação operacional. A cópia de desenvolvimento foi restaurada a
  partir dessa instalação; as comparações do verificador canônico retornaram
  iguais, sem divergências e manifesto válido.
- Cinco fontes recuperadas: `biblio_ocr_neural.py`, `apple-vision-ocr-plugin.py`,
  `ler-capa.py`, `preparar-livros.py`, `vision-ocr.swift`. No legado também
  foram identificadas divergências compartilhadas da Via Expressa em quatro
  arquivos (`PROCEDIMENTO.md`, `test_via_expressa.py`, `via_expressa.py`,
  `via_expressa_envio.py`). A UI exclusiva Mac permanece na branch Mac.
- Testes: 421 existentes passaram; a carga de `test_via_expressa` foi bloqueada
  por ausência de Pillow. Quatro regressões de contrato do novo módulo OCR
  (sem provedor real), dois testes de manifesto e 21 contratos críticos
  passaram. Os contratos críticos se sobrepõem aos primeiros. Nenhum build
  novo, instalação, processamento do acervo, envio ou limpeza real.
- Empacotamento: preservar app aprovado; excluir contexto privado local de
  futuras distribuições. Dependências OCR documentadas sem pressupor instalação
  universal. Nenhum código do motor em uso foi modificado nesta etapa.
- Entrega remota: os commits de recuperação devem ser conferidos nas branches
  especificadas; este arquivo registra a base anterior, não antecipa os hashes
  dos commits que o contêm. Verificar o recibo local de entrega e o histórico Git.
- Pendências: homologação da Via Expressa com Pillow e do OCR/IA no ambiente
  real, verificação de instalação em execução, divergência histórica do
  checkout Dropbox e prova dos backups. Continuar da base aprovada, não
  reconstruir o motor.

## Modelo para a próxima sessão significativa

- Data e objetivo:
- Pedido e decisões aprovadas:
- Estado inicial (branches, HEADs, versão/hash do motor, trabalhos ativos):
- Arquivos alterados e motivo:
- Testes (comandos, resultado, erros/limitações):
- Implementado / testado / empacotado / instalado:
- Commits e hashes remotos verificados:
- Cópias de entrega e verificação por hash (projeto, Dropbox, Kingston):
- Pendências e ação necessária:
- Ponto exato de retomada:
