# Entrega e backup automático do Projeto Revista

## Configuração única no Mac

1. Conectar o Kingston. Confirmar que o volume e a pasta `projetos/revista`
   existem; o procedimento não cria destinos fictícios.
2. No Finder, abrir `scripts/ATIVAR_BACKUP_AUTOMATICO.command` uma vez.
   O usuário registra um LaunchAgent de sua própria sessão, sem sudo, para
   conferir a pasta `backups` a cada cinco minutos. Se o macOS pedir acesso
   ao SSD/removable volumes ou à pasta sincronizada, conceder apenas o acesso
   desejado. Se não houver permissão, os recibos apontam a pendência.
3. Para conferir imediatamente, abrir `scripts/SINCRONIZAR_AGORA.command`.
   Consultar `backups/recibos/*.json` e os logs da automação.

### Identidade do Python e autorização do macOS

Em 30/12/2026, o acionamento em segundo plano pelo launcher `/usr/bin/python3`
falhou ao acessar Documentos, mesmo após o responsável ter autorizado o
interpretador no macOS. Apontar `ProgramArguments[0]` diretamente para o
executável real de Python 3.9.6 e recarregar o LaunchAgent resolveu: código de
saída 0 e novo recibo com os dois destinos conferidos. O ativador resolve
`sys.executable` até o caminho real antes de gerar o plist e usa esse mesmo
executável na conferência inicial. Não troca o ambiente Python do motor,
não instala bibliotecas e não altera a autorização do sistema.

Se o Python mudar após atualização do macOS ou das ferramentas de desenvolvimento,
conferir a autorização do novo executável e repetir o teste em segundo plano.
Uma configuração já existente e diferente não será substituída pelo ativador;
preservar cópia da anterior, reconciliar somente após conferir a divergência
e recarregar o serviço. Plists semanticamente idênticos são aceitos mesmo que
tenham formatação diferente. O sucesso exige recibo com data nova e código de
saída 0 do próprio LaunchAgent, não apenas uma execução manual no Terminal.

A instalação deve ser realizada pelo responsável ou em um ambiente com
permissão explícita. O sistema de execução isolado pode não conseguir escrever
em `/Volumes` ou no Dropbox mesmo que o usuário tenha acesso no Finder.
Não há como garantir entrega a um disco desconectado. A rotina é idempotente:
quando o volume voltar, confere os backups marcados e retoma as cópias pendentes;
um destino existente e divergente nunca é sobrescrito. A rotina verifica a
pasta Dropbox local; a confirmação **na nuvem** depende da sincronização do
cliente ou do recibo do conector do Dropbox.

Para desativar, o responsável pode executar em seu Terminal:
`launchctl bootout gui/$(id -u)/br.org.pibcuritiba.revista.backup` e, se quiser,
remover a configuração correspondente em `~/Library/LaunchAgents/`.
Não alterar o arquivo de configuração de outro agente.

## Fluxo obrigatório para cada entrega de desenvolvimento

- Antes: preservar dados/revisões; conferir branch, código e motor aprovado.
- Alterar uma regra por vez e testar; quando houver modificação no motor,
  empacotar e conferir hashes do motor fonte, pacote e instalação ativa.
- Registrar mudanças aprovadas e fazer push sem force nas duas branches.
  Conferir os hashes dos commits remotos. Nunca publicar dados privados.
- Atualizar `docs/DIARIO_DE_DESENVOLVIMENTO.md`, o contexto local e o registro
  privado de conversas. Documentar falhas e pendências.
- Criar ZIP técnico imutável com os SHA completos dos três HEADs reais
  **previamente verificados** (a ferramenta não autentica a sessão GitHub):

```sh
python3 -B scripts/revista_backup.py preparar \
  --mac SHA_MAC_REAL --legado SHA_LEGADO_REAL --main SHA_MAIN_REAL
```

O ZIP vem do pacote-base aprovado, não das memórias incrementais privadas do
motor ativo. A ferramenta exige fontes e pacote conformes ao manifesto, e
estrutura de acervo embutida vazia. Não inclui `conversas/`, dados de trabalho,
chaves, PDFs nem o contexto privado local. O marcador `.sha256` é publicado
depois da conferência do ZIP; só arquivos com esse marcador são sincronizados.

Se o destino já tiver o arquivo, compara os hashes. Se não houver cópia,
cria uma sem sobrescrever nada e verifica o SHA-256 após a gravação. A rotina
registra estado de cada destino; só considere entregue após confirmação.
O script não faz commits cegos, não altera o motor operacional e não instala
novas versões. Os commits precisam representar trabalho revisado e testado.

O checkout antigo do Dropbox não é automaticamente substituído por ZIP. Para
sincronizar as árvores Git, primeiro reconcilie seu estado local sem destruir
alterações divergentes. Uma cópia técnica e o GitHub preservam o motor enquanto
isso. O projeto local reconstruído por cópias verificáveis não é um clone Git
completo; criar/alinhar um checkout com rede e escrita autorizadas é uma etapa
separada, sem sobrescrever acervo ou `.git` existente.
