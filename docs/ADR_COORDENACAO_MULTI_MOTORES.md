# ADR — Coordenação transacional de múltiplos motores Biblio Preparador
Status: decisão arquitetural proposta, prioridade antes de liberar envios
concorrentes em máquinas independentes. 01/01/2027.

## Contexto e limites atuais
A Via Expressa usa lotes no Drive, Rclone, diário oficial da instalação,
JobManager e trava local. A 0.2.6 candidata prevê limpeza incremental às 06h,
recibo compartilhado no Drive e confirmação prévia. A trava local não é
distribuída. Rclone/Drive, Dropbox e arquivos JSON sincronizados não oferecem
uma aquisição de trava transacional adequada para vários operadores.
Recibos de limpeza não substituem o diário central. Não afirmar 95% ou 100%
de automação concorrente enquanto não homologar os conflitos e recuperação.

## Solução proposta
1. Manter Drive como acervo/pacotes, Catálogo único backup PDF final;
   metadados, manifestos, evidências e recibos preservados. Drive não é fila
   concorrente nem banco de dados de locks. Outra IA prepara somente.
2. Serviço central autenticado (API administrativa própria) com base
   transacional, por exemplo PostgreSQL, após confirmar infraestrutura
   e restrições da API Biblio. Não copiar arquivo SQLite ativo em Dropbox.
   Guardar manifesto/revisão, tombo, SHA-256, histórico de metadados,
   ID do Catálogo, estado, evidência, tentativas, prazo e responsável
   temporário. Identidade por SHA e tombo+revisão, nunca título isolado.
3. Fila central: claim atômico com lease/heartbeat e fencing token
   monotônico, conflito de tombo e SHA, idempotência por SHA, retomada quando
   a máquina cai. Processamento paralelo só de tarefas distintas. Não
   presumir que a API Biblio suporta idempotency key; verificar contrato.
4. Envio: adquirir claim, marcar operação iniciada em transação antes
   de POST, conservar resposta e ID, reconciliar cadastrado/incerto.
   Falha de rede após POST permanece em estado incerto e exige reconciliação
   de leitura; nunca prosseguir ao POST em outra máquina por lease expirado.
   Preservar correspondências e revisão humana.
5. Um único ciclo global de conferência às 06h (após backups das 03h):
   chave única por data local, coordenação central permite líder eleito
   e outro motor assumir após expiração segura. Consultar apenas novos
   SHA ou pendências; inspeção/limpeza mutuamente exclusiva com trabalho
   no mesmo objeto. Remoção com prova integral e recibo (Lixeira Drive,
   não purge), uma confirmação de lote. Enquanto não houver coordenação
   central, manter uma única Mac responsável, sem concorrência destrutiva.
6. Console global, acompanhar máquina, lote, etapa, cadastros, erros,
   pendências, limpeza e recibos; máquinas podem ser Mac ou Windows com
   instalador e atualização versionada. Operadores autenticados com
   permissão mínima, nenhuma chave API ou token incluído em código público.
7. Auditar com testes de duas instâncias: claim concorrente, queda após POST,
   lease vencido, mesma obra em dois lotes, revisão posterior, duplicidade
   de SHA, limpeza de cópia alterada, duas máquinas iniciando às 06h,
   falta de rede, retomada e histórico. Backup incremental do banco e
   restauração provada. Não trocar arquitetura aprovada sem homologação.

## Transição operacional
- Neste Mac 0.2.6, usar instalador com `--coordenador` explicitamente para
  agenda e primeira conferência; outros operadores não registram agenda
  global. Os controles locais e recibos não constituem exclusão mútua
  distribuída. Não usar outros motores para enviar simultaneamente o mesmo
  lote ou executar limpeza remota; preferir que preparem/validem lotes
  distintos sem cadastrar até centralização.
- Centralização é pendência crítica de engenharia, não funcionalidade
  implementada. Confirmar hospedagem (servidor já autorizado ou serviço
  dedicado), custos, acesso e contrato da API antes de provisionar.

## Complemento aprovado para desenho: fila cooperativa de limpeza por lote
Solicitação do responsável: operadores trabalham cooperativamente com
milhares de arquivos; cada operador precisa disparar a limpeza do lote uma
única vez e o ambiente deve completar automaticamente quando a conferência
do Catálogo estiver disponível. Regra PARA TODOS os lotes anteriores,
atuais e futuros, documentos/livros/trabalhos acadêmicos/revistas/outros
tipos cadastráveis e todos os motores Mac/Windows. Não depender de qual
máquina enviou. Esta etapa é planejada, ainda não implementada em 0.2.6.

### Autorização durável e execução
1. No console, ação **Agendar limpeza deste lote** com resumo claro:
   autoriza mover para a Lixeira do Google Drive somente os PDFs redundantes
   da revisão escolhida que venham a ter cadastro oficialmente confirmado
   e cópia idêntica no Catálogo. Uma única confirmação por lote; não pedir
   nova confirmação individual ou quando o backup aparecer. Congelar a
   seleção de tombo+revisão+SHA-256 e escopo; registrar autor, data, consentimento.
   Não autoriza apagar Catálogo, fichas, capas, manifesto, recibos ou
   versões/arquivos diferentes; não autoriza esvaziar a Lixeira.
2. Serviço central persiste pedidos e itens com chave única
   (origem/lote, tombo, SHA, revisão). Se o operador fechar o motor,
   solicitação permanece. Vários operadores podem agendar lotes diferentes;
   pedido duplicado é idempotente, com uma única limpeza. Exibir status
   global, progresso e possibilidade de pausar/cancelar itens ainda não
   movidos. Implementar perfil de quem autoriza e quem executa.
3. Estados: aguardando cadastro confirmado, aguardando cópia, pronto para
   verificar, verificando, prova completa, movendo/recibo gravado,
   movimentado confirmado, bloqueado/alterado, cancelado, falha transitória.
   Envio incerto/correspondência não confirmada não passa. Pendência sem
   prova não é erro fatal e não bloqueia os demais. Duplicidades de
   SHA só com prova oficial; igualdade de título jamais.
4. Primeiro exame se o Catálogo já disponível; depois, a partir das 06h,
   após rotinas encadeadas das 03h, serviço/único coordenador processa a
   fila incremental. Indexar presença de pastas/IDs, consultar apenas os
   novos ou pendentes. Cache é triagem; para move sempre confirmar cadastro,
   mesmo SHA-256 integral no Catálogo e no PDF do lote, tamanho, ID de
   objeto e revisão antes de gravação e releitura do recibo compartilhado.
   Após confirmação do movimento via Drive Lixeira, fechar item; não
   reprocessar os concluídos. Esperar o próximo ciclo em falta de cópia,
   erro temporário, cota ou falta de rede; manter PDF original.
5. Lease/fencing e exclusividade transacional (fila central) para evitar
   que dois motores limpem/reprocessem o mesmo item. O serviço central
   idealmente executa agendamento independente do Mac, ou escolhe um
   coordenador confiável e admite failover. No estágio provisório 0.2.6,
   única máquina coordenadora e varredura somente leitura. Não habilitar
   limpeza destrutiva automática em várias instalações sem centralização.
6. Manifesto/revisão alterados: reaproveitar autorização apenas de identidade
   exatamente idêntica, com prova de equivalência e política explícita;
   qualquer SHA/ID/conflito alterado permanece bloqueado para nova autorização
   de revisão (nunca recriar PDF arquivado). Outra IA observa recibos de
   limpeza para todos os lotes e consulta o Catálogo quando precisar do
   PDF; não cadastra, não limpa, não duplica acervo.
7. Diário central preserva metadados completos e decisões, com backup
   incremental e auditoria. Registrar total autorizado, confirmados, sem
   backup, limpos, bloqueados e economia de bytes. Medir esta automação
   separadamente da taxa de correção bibliográfica.

### Próximo ciclo de desenvolvimento
Antes de implantação concorrente, verificar infraestrutura/API e submeter
fila central + autorização persistente à homologação. Teste inicial com
pequeno lote autorizado, duas instâncias concorrentes, cópia ausente que
surge amanhã, interrupção após recibo e antes/depois da Lixeira, cancelamento,
nova revisão, mesma SHA em outro lote, queda do coordenador, retomada sem
duplicidade. Preservar 0.2.5 e candidata 0.2.6 já empacotada; apresentar
próxima candidata com estratégia, não alegar que está operacional hoje.
