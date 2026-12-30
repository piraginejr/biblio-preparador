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

### Confirmação da recuperação remota e automação da entrega

- Publicação sem force verificada nas branches: Mac
  `46501b94d45920fc7e92ce79165a080b429aaa38`, legado
  `551072722a333a782c03f3f3cbfc6326d7e6d944`. `main` permaneceu
  `a4fea951a7a5e824a7f2d3f839500d7e596b6c75`. As cinco fontes recuperadas
  tiveram seus hashes Git comparados nos dois HEADs; os quatro arquivos
  compartilhados da Via Expressa também ficaram idênticos nas duas branches.
- O pacote-base aprovado corresponde integralmente aos 98 arquivos do motor
  no HEAD Mac de recuperação (mais seu manifesto gerado). Cinco dicionários
  da cópia ativa contêm aprendizado local distinto: preservados localmente,
  não publicados nem usados no ZIP técnico. Nenhum cadastro foi modificado.
- Criada a rotina `scripts/revista_backup.py` e a ativação voluntária de
  LaunchAgent no Mac. A rotina gera ZIP sem acervo, confere SHA-256, copia
  exclusivamente para destinos existentes, registra recibos e retenta cópias
  quando o Kingston voltar. Seis testes automatizados em pastas temporárias
  passaram; scripts shell foram verificados sintaticamente. A ativação real
  exige que o responsável execute o ativador em seu ambiente autorizado.
- Neste ambiente a escrita no SSD conectado e na pasta Dropbox local é
  bloqueada pela configuração da sessão. Não afirmar que o backup no SSD
  foi executado antes da conferência do recibo. A cópia Dropbox local não é
  confirmação da nuvem. A rotina não envia commits automaticamente sem revisão.

### Homologação da rotina automática — 30/12/2026, 16h08

- Após o responsável autorizar o executável Python real, a primeira tentativa
  pelo launcher genérico continuou a falhar. O responsável preservou a cópia
  anterior e alterou apenas `ProgramArguments[0]` para o Python 3.9.6 real.
- A execução em segundo plano após recarregar o LaunchAgent terminou com
  código 0, gerou recibo novo às 16:08:07 e verificou os hashes do ZIP em ambos
  os destinos. O intervalo de 300 segundos continua configurado. O arquivo
  local, a cópia Dropbox e o SSD Kingston têm SHA-256 idêntico. O backup na
  nuvem Dropbox já havia sido confirmado pelo serviço.
- Ajuste preventivo do ativador: resolver `sys.executable` ao binário real,
  utilizá-lo no plist e na conferência inicial, comparar conteúdo semântico do
  plist, preservar configurações divergentes. Documentado em `scripts/README.md`.
- Escopo: somente ativador e documentação; não houve modificação do motor,
  ambiente de bibliotecas, app 0.2.3 ou dados operacionais. Testar as alterações
  do ativador sem modificar o LaunchAgent já homologado e preservar a versão
  anterior. A homologação bibliográfica da Via Expressa continua pendente.
- Regressão concluída: nove testes de backup/ativador aprovados, incluindo
  geração com o executável real, plist equivalente preservado sem regravação
  e rejeição de configuração divergente. Sintaxe shell válida; o gerador
  aceitou cópia temporária do plist instalado sem alterar um byte. Verificador
  do motor retornou iguais e manifestos válidos para pacote e instalação.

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
