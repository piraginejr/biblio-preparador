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
