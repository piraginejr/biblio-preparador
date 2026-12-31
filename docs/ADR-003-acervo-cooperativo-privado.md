# ADR-003 — Acervo bibliográfico cooperativo e incremental privado

**Estado:** direção aprovada em 31/12/2026; arquitetura proposta, ainda não
implementada nem homologada. Complementa ADR-001 (base cooperativa) e ADR-002
(distribuição e atualização multiplataforma).

## Decisão

Todos os motores, Mac e Windows, autorizados devem poder consultar e contribuir
para um único acervo bibliográfico privado na nuvem. O aprendizado, as fichas
integrais e as evidências pertencem ao acervo, não a uma estação ou à projeção
limitada do catálogo remoto. Cada novo trabalho é uma contribuição incremental;
não é necessário sincronizar ou recalcular todo o acervo quando um item muda.

O produtor externo continua entregando pacotes de preparação: não recebe
autorização de cadastro no catálogo nem de escrita direta no banco cooperativo.
O motor valida, preserva a ficha e sincroniza o evento de contribuição.

## Separação de responsabilidades

- **Base privada cooperativa:** serviço autenticado, banco transacional central,
  histórico de revisões, evidências, identidade, associações ao catálogo,
  decisões humanas e índice de pesquisa/assinaturas. Serviço próprio em
  infraestrutura institucional autorizada é a opção preferida; hospedagem,
  tecnologia e política de acesso dependem de diagnóstico e aprovação.
- **Motores locais:** mantêm cache incremental de leitura e fila persistente de
  alterações ainda não confirmadas (outbox). Preparação offline é possível;
  reconectar sincroniza as contribuições de forma idempotente. Uma operação
  local não é exibida como publicada antes da confirmação central.
- **Catálogo oficial:** permanece a fonte de verdade dos IDs e cadastros
  efetuados. A base cooperativa preserva todos os metadados, mas o remetente
  transmite apenas campos compatíveis com a API homologada.
- **Origem e anexos:** preservar referências verificáveis aos PDFs/capas e
  ao manifesto por hash, sem duplicar automaticamente o acervo de arquivos
  pesados. Evidências e fichas completas versionadas em armazenamento
  privado apropriado; nunca compartilhar credenciais ou conteúdos privados
  por meio de repositório público.
- **Git e backups:** Git versiona código, esquema, migrações, testes e
  documentação sanitizada; uma eventual projeção cooperativa pública existente
  permanece limitada a campos explicitamente aprovados, não substitui o
  acervo privado. Dropbox e Kingston são destinos de backups versionados
  e restauração, não o banco transacional de múltiplos escritores. Não
  sincronizar arquivo SQLite aberto entre computadores.

## Identidade, revisão e sincronização

Contrato versionado com identificador interno estável de obra/edição/exemplar,
hash SHA-256 do PDF quando disponível, tombo com escopo da origem, hash da
ficha e do manifesto, revisão do lote, evidências e procedência por campo,
autor/estação autorizada, versão de motor, estado e ID oficial quando confirmado.
Hash igual indica igualdade de bytes, não autoriza automaticamente equivalência
de obra ou edição. Índices de ISBN, autor, título e assinaturas textuais
recuperam candidatos; decisão validada distingue obra, edição e exemplar.

Cada contribuição tem chave de operação única e versão anterior esperada.
O servidor aceita uma vez, atribui sequência de mudanças, registra revisões
e devolve comprovante. Clientes leem alterações desde o último cursor e
repetem requisições interrompidas sem duplicar eventos. Contribuições
concorrentes em campos distintos podem ser mescladas quando comprovadamente
compatíveis; divergências no mesmo campo tornam-se pendência visível.
Revisão humana aprovada prevalece; histórico antigo nunca é apagado por
um enriquecimento automático ou atualização do aplicativo. Não usar
última gravação vence nem relógio local como autoridade de conflito.

Operações de cadastro ou atualização oficial exigem coordenação central
por identidade e reserva de envio, conferência do diário/ID e consulta
oficial. Sem coordenação, permitir preparo e sincronização pendente, mas
não impulsionar cadastro concorrente. Resultado incerto é reconciliado,
não repetido. Atualização de metadados futuros usa ID exato e somente
campos selecionados, com teste, simulação, evidências e confirmação.

## Segurança, continuidade e homologação

- Contas individuais/por instalação, autorização de leitura e contribuição
  conforme função, separação entre revisão, envio e administração, revogação
  de acesso e trilha de auditoria. Credenciais no armazenamento seguro do
  sistema operacional; transporte autenticado e cifrado.
- Backup incremental central, histórico recuperável e exportação privada
  verificável para armazenamento independente, com teste de restauração.
  Backups técnicos do software não substituem backups de dados. Definir a
  política de retenção e escopo das cópias de dados antes de ativar o serviço.
- Migração não destrutiva: importar primeiro amostra das fichas históricas,
  revisões manuais, diários e manifestos da Via Expressa em ambiente piloto;
  apresentar conflitos/IDs sem recalcular nem cadastrar a biblioteca inteira.
- Testar em dois clientes: sincronização incremental, trabalho offline,
  colisão de revisão, tentativas repetidas, reserva concorrente de envio,
  perda de rede após confirmação, restauração e permissão revogada. Testes
  de contrato e regressão devem preservar o motor único e os IDs existentes.
- Nenhuma implantação de servidor, concessão de acesso, inscrição de
  voluntários ou transferência do acervo é executada por este ADR.
