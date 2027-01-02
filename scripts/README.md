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

## Cópia automática do documento de continuidade (30/12/2026)

Autorização específica do responsável para replicar somente o documento integral
`docs/REVISTA_CONTEXTO_E_CONTINUIDADE.md` em Dropbox e Kingston, separadamente
dos ZIPs técnicos. O agente existente executa a mesma rotina a cada 300 segundos;
não é necessário reinstalá-lo. A pasta `continuidade/` dentro de cada destino
contém `REVISTA_CONTEXTO_E_CONTINUIDADE.md` (versão atual) e `historico/<sha256>.md`
(revisões imutáveis). O checkout antigo e seu diretório docs permanecem intactos.
O histórico local fica em `backups/continuidade/historico/`; tudo isso permanece
fora do GitHub, da distribuição e dos ZIPs técnicos. A pasta de conversas não é
copiada por essa rotina.

A cada modificação significativa, salvar o contexto e registrar imediatamente
a revisão local, antes de iniciar outra alteração:

```sh
PYTHONPYCACHEPREFIX=/private/tmp/biblio-pycache python3 -B scripts/revista_backup.py registrar-contexto
launchctl kickstart gui/$(id -u)/br.org.pibcuritiba.revista.backup
```

A sincronização captura automaticamente o documento salvo que estiver disponível
na execução seguinte, mesmo sem o acionamento manual. Para preservar também
revisões intermediárias entre os intervalos, registrar cada revisão como acima.
As revisões ficam pendentes localmente quando destinos estiverem indisponíveis;
a rotina as replica quando voltarem. Só a cópia atual reconhecida e previamente
arquivada pode ser substituída; alterações externas divergentes, links e
históricos corrompidos são preservados e reportados. A origem ausente ou vazia
não substitui nenhuma cópia. Conferir `backups/recibos/continuidade.json`, hashes
dos destinos e confirmação independente da nuvem Dropbox. A geração de conteúdo
continua sendo responsabilidade do desenvolvedor, não do serviço de cópia.

### Prioridade à revisão atual e retomada de histórico (02/01/2027)

O agente tenta primeiro a cópia imutável de SHA da **revisão atual** e confere
a revisão anterior do documento estável. Se ambas estiverem verificadas e
não houver conflito, atualiza a cópia estável antes de retentar o restante
do histórico. Uma revisão antiga momentaneamente inacessível não impede
a replicação de um checkpoint novo. Cada pendência permanece no recibo;
`estado=verificado` exige a cópia estável E todo o histórico verificados.
Os campos `copia_atual`, `revisao_atual_historico`,
`historico_verificado` e `historico_pendentes` distinguem essas provas.
Um destino estável que contém continuação mais recente (a origem está
defasada e é prefixo do destino) não é rebaixado; edição desconhecida e
histórico divergente também são preservados. Em conflito, reconciliar
documentos entre contas antes de continuar. O histórico imutável do
checkpoint pode existir mesmo se a cópia estável estiver pendente.

## Backups privados da Via Expressa

Snapshots verificados de fichas integrais, manifesto, validação e recibos de
envio ficam em `backups/acervo-via-expressa/`, fora do Git e do pacote
técnico. Após conferir a integridade de um ZIP imutável, registrar ao lado
dele o marcador `.sha256` no mesmo formato dos ZIPs técnicos. O LaunchAgent
existente replica somente ZIPs marcados para `acervo-via-expressa/` sob
cada destino privado, com verificação de hash, permissão 0600 para novos
arquivos e sem sobrescrever cópias divergentes. O disco desmontado não é
substituído por uma pasta fictícia. O recibo por ZIP fica em
`backups/recibos/`. A automação replica snapshots gerados; não captura
automaticamente a ficha original nem implementa um banco multiusuário.

## Cópia do runtime operacional conda

A camada gerenciada de testes (CPython do CLT) não equivale ao ambiente
operacional do aplicativo. Quando o ambiente original conda for encontrado
e conferido, capturar sua instalação sem interromper o motor:

```sh
PYTHONPYCACHEPREFIX=/private/tmp/biblio-pycache python3 -B scripts/ambiente_biblio.py capturar-operacional "$HOME/Applications/.biblio-ocr"
```

O comando produz `backup-ambiente-operacional-<hash>.tar.gz` com marca
verificada, separada das camadas gerenciadas antigas. Inclui artefatos
pertencentes a pacotes do conda-forge, distribuições pip instaladas e o
modelo OCR local declarado; exclui caches, bytecode, histórico de comandos
e variáveis de ambiente do conda. Recusa origem desconhecida, caminhos
externos e arquivo não atribuído a pacote/modelo autorizado; conferir a
divergência em vez de copiar dados livres. Não inclui configurações de
usuário, diários, acervo, credenciais ou conexões. O LaunchAgent existente
replica o arquivo e a marca nos destinos privados, sem sobrescrever.

Para incluir a captura do runtime no LaunchAgent existente, ativar uma vez:

```sh
PYTHONPYCACHEPREFIX=/private/tmp/biblio-pycache python3 -B scripts/ambiente_biblio.py ativar-operacional
```

O estado privado em `backups/ambiente/operacional-automatico.json` indica a
origem fixa `~/Applications/.biblio-ocr`. A cada ciclo a rotina verifica
um sinal de metadados do sistema de arquivos (modo, tamanho, mtime, ctime,
inode e links, ignorando caches); quando há mudança, gera novo snapshot
com SHA-256 e preserva os anteriores. Não relê todos os binários da origem
a cada ciclo inalterado; o sincronizador continua validando a integridade
dos snapshots e cópias. Um arquivo desconhecido ou ambiente em mutação
impede a captura daquela revisão e deixa recibo pendente, sem descarte dos
backups válidos. Conferir `backups/recibos/ambiente-operacional.json` e o
recibo por arquivo. Alteração deliberada do runtime exige teste e captura
explícita antes de homologar nova versão, ainda que o agente automatize
as revisões subsequentes.

Restauração em pasta nova:

```sh
PYTHONPYCACHEPREFIX=/private/tmp/biblio-pycache python3 -B scripts/ambiente_biblio.py restaurar CAMINHO_DO_BACKUP_OPERACIONAL CAMINHO_NOVO
```

Conferir o manifesto, arquitetura, versões e execução real de Python,
dependências e ferramentas restauradas. Conda pode conter caminhos
absolutos nos scripts ou binários; não confundir restauração byte a byte com
instalador relocável em outro computador. Não sobrepor o ambiente ativo.
O teste de restauração e o hash em ambos os destinos são necessários para
considerar a proteção comprovada; preservar o ambiente de referência até
homologar primeira instalação/atualização (ADR-002).

## Homologação isolada da Via Expressa

Executar `scripts/HOMOLOGAR_VIA_EXPRESSA.command` no Terminal autorizado.
Compara motor, pacote e instalação, tenta usar Pillow/Requests do
interpretador do launcher ou instala somente em ambiente virtual temporário
se faltarem, copia o motor empacotado e executa os testes com HOME isolado
e conexões Python bloqueadas. O relatório e log ficam em
`backups/homologacao-via-expressa/execucao-*/`, sem acervo real. A integração
com PDF de amostra requer Poppler instalado; ausência fica explicitamente
registrada como teste ignorado, não como aprovação. Não há envio, OCR de
produção, modificação da instalação ou substituição de bibliotecas do app.
Só denominar homologação concluída após resultados efetivos e avaliação
controlada de lote real. Caso rede ou dependências estejam indisponíveis,
guardar log e resolver a pendência sem alterar o motor.
