# Regras operacionais para o Codex neste projeto

- Ao executar Python nesta pasta do Dropbox/macOS, sempre definir `PYTHONPYCACHEPREFIX` para uma pasta temporária gravável, por exemplo `/private/tmp/biblio-pycache`. Isso evita falhas de validação causadas pela tentativa do Python de gravar bytecode em `~/Library/Caches/com.apple.python/...`.
- Evitar buscas amplas e recursivas acima da raiz do projeto, especialmente em árvores do Dropbox/iCloud. Preferir buscas com profundidade limitada ou diretórios específicos.
- Ao validar mudanças no aplicativo, preferir comandos no formato:
  `PYTHONPYCACHEPREFIX=/private/tmp/biblio-pycache python3 -m py_compile ...`
  e
  `PYTHONPYCACHEPREFIX=/private/tmp/biblio-pycache python3 -m unittest ...`
- Mudanças no motor só estão entregues ao app Mac depois de reconstruir o pacote e comparar os hashes de `99-FERRAMENTAS` no projeto, em `dist/Biblio Preparador.app/Contents/Resources/pacote-base` e na instalação ativa em Application Support. Use `packaging/macos/verificar_motor.py --comparar`. O app copia o pacote-base sobre a instalação em cada abertura; atualizar apenas Application Support perde a mudança na abertura seguinte.
- Não interromper OCR/preparação ativa para instalar atualização. Uma página recarregada não recarrega módulos Python do servidor: fechar/reabrir o app após concluir a tarefa e conferir a versão em `/api/health`.
- Correções de cadastros remotos preservam ID e diário original. Reenvio de substituição requer o ID antigo explicitamente e deve registrar o par antigo/novo; nunca reabrir automaticamente um cadastro confirmado.
- Entrega inclui versionamento e backups: mudanças compartilhadas do motor devem ser testadas e registradas nas branches `codex/app-mac-biblio` e `desenvolvimento-biblio`, nunca em `main`. Antes de commitar, conferir alterações do operador e incluir somente arquivos pertinentes; não incluir PDFs, chaves, caches nem acervo.
- Após os commits, fazer push das duas branches sem force e confirmar que os hashes locais coincidem com os remotos. Commit sem push não é entrega remota; se houver falha de rede ou divergência, registrar a pendência sem sobrescrever histórico.
- Sincronizar os arquivos entregues no projeto Dropbox e no backup `/Volumes/kingston projetos/projetos/revista`. Conferir o destino, preservar alterações locais divergentes e comparar hashes dos arquivos copiados. Não usar sincronização com exclusão nem copiar `.git` por cima de outro repositório. Se Kingston não estiver montado, informar backup pendente, sem criar um falso destino em `/Volumes`.
- A conferência final deve informar commits/branches, resultado do push, backups validados, versão do pacote e eventuais pendências. Nunca chamar de concluído um backup ou push apenas tentado.

## Continuidade permanente do Projeto Revista (decisão de 30/12/2026)

- Antes de qualquer alteração, ler `docs/REVISTA_CONTEXTO_E_CONTINUIDADE.md`, quando presente na estação, `docs/CONTINUIDADE_TECNICA.md`, `docs/DIARIO_DE_DESENVOLVIMENTO.md`, este arquivo e `99-FERRAMENTAS/PROCEDIMENTO.md`. Confirmar os HEADs remotos e conferir o motor, manifesto e versão efetivamente instalados. A aprovação expressa do responsável de 30/12/2026 torna o motor instalado e validado daquela data a referência; não o substituir por uma cópia antiga.
- Em toda etapa significativa, acrescentar ao diário técnico data, decisão do responsável, motivação, alterações, testes, resultado, commits verificáveis, estado das cópias e ponto exato de retomada. Atualizar o contexto local sem apagar o histórico e sem depender da memória das conversas. Não declarar uma entrega completa sem confirmação efetiva dos destinos.
- Guardar o registro das conversas e decisões mais relevantes em `conversas/`, fora do pacote distribuído e do Git. Registrar o pedido do responsável e a resposta/resultado da etapa; marcar claramente se é transcrição oficial ou registro de sessão. Não incluir credenciais, dados de acervo ou logs privados na documentação versionada.
- Preservar o motor anterior e as alterações locais antes de sincronizar; copiar apenas arquivos aprovados, verificar hashes e nunca apagar divergências para "igualar" destinos. Quando o Kingston ou Dropbox não puder receber arquivos, deixar um backup de entrega verificável na pasta de projeto e registrar pendência, sem simular sucesso. Confirmar GitHub, diretório do projeto, Dropbox e Kingston em cada entrega; preservar main, os dados operacionais, revisões e diários de envio.
- Após confirmar commits remotos e hashes do pacote, gerar a entrega imutável com `scripts/revista_backup.py preparar` (informar os três SHA completos previamente conferidos). A rotina `scripts/revista_backup.py sincronizar` confere os ZIPs marcados e os copia sem sobrescrever destinos divergentes. O responsável pode ativar uma única vez o LaunchAgent em `scripts/ATIVAR_BACKUP_AUTOMATICO.command`, que retenta cópias pendentes a cada cinco minutos. Ver `scripts/README.md`. Não confundir cópia na pasta Dropbox com confirmação remota da nuvem.

## Retenção automática de versões (01/01/2027)
- Seguir `docs/POLITICA_RETENCAO_MOTOR.md`. Preservar ativo, dist, homologado,
  candidatos não homologados e duas versões anteriores para rollback.
- A rotina semanal do agente de backup aplica 30 dias de estabilidade
  operacional publicada, restauração de ZIP e conferência de SHA-256 local,
  Dropbox remoto e Kingston, quarentena por 30 dias e nova verificação
  antes de retirar somente uma cópia redundante. Falha implica preservar.
- Ao promover release operacional, registrar a prova de homologação e
  publicação exigida pelo contrato da política; nunca habilitar limpeza
  só porque uma instalação ou teste sintético foi confirmado. Manter
  configuração de destino privada e preservar todo o acervo e seus diários.
