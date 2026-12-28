# ADR-001 — Via Expressa, tombo Chicago e base cooperativa

**Decisão aprovada em 27/12/2026.** A primeira entrega implementa a simulação
da Via Expressa. Cadastro remoto, carga da base e publicação cooperativa são
etapas posteriores.

## Auditoria externa

O responsável pelo lote verifica o PDF, a capa e a ficha no próprio ambiente.
A auditoria determina a obra contida no PDF, o tipo documental, a edição, a
cidade de publicação e o idioma do miolo. Ela registra as páginas examinadas,
a legibilidade, a quantidade de páginas do PDF e a paginação impressa quando
disponível. Um caso sem evidência suficiente fica em revisão com causa e fonte.

A cidade da edição confirmada fica em `lugar`, na bibliografia, na nota completa
e na referência autor-data, tanto no Chicago 17 quanto no 18. A nota curta
mantém sua forma abreviada. ISBN e outras ausências legítimas recebem o
tratamento do tipo documental e da edição.

## Contrato e simulação

O fornecedor publica a revisão fechada depois de concluir os arquivos. O
`00_MANIFESTO_VIA_EXPRESSA.json` declara `contrato_pacote` igual a
`pacote_pre_preparado_v1`, o identificador do lote, a revisão e os itens. Cada
item tem tombo único, estado `apto`, `revisar` ou `outro_tipo`, motivos quando aplicáveis e
referências estruturadas `pdf`, `capa` e `ficha`. Cada referência traz
`caminho_relativo`, `tamanho_bytes`, `sha256` e, na origem Drive, `drive_id`.
Os arquivos ocupam a raiz do lote, `_capas` e `_metadados`, respectivamente.
Manifestos legados do piloto são aceitos e identificados no relatório.
O estado `outro_tipo` mantém o motivo e o destino sugerido no relatório e
fica fora da validação de candidatos a cadastro como livro.

O comando aceita pasta local ou montada e, opcionalmente, um remoto rclone
já configurado. O adaptador rclone lista o inventário, verifica IDs e tamanhos
declarados e baixa um trio candidato por vez em uma pasta temporária privada.
A conferência automatizada inclui hashes, decodificação da capa JPEG, cidade
nas referências, auditoria bibliográfica existente e amostras de texto do PDF.
O relatório identifica itens órfãos e pendências. Com a raiz do Biblio
configurada, a simulação também considera o diário e as revisões humanas
locais. Uma divergência de revisão do manifesto é registrada no relatório.

Um próximo passo poderá reutilizar o mecanismo de cadastro, com consulta
oficial, diário persistente e conciliação de resultado incerto. A pasta
temporária serve apenas para o conteúdo de um item. A API de cadastro atual
recebe anexos. Para transferir Drive → servidor sem passagem pelo Mac, será
necessário um importador autorizado no servidor.

## Base cooperativa e deduplicação

A revisão humana local tem precedência sobre enriquecimento automático.
O snapshot da casa pode ser consultado offline. A distribuição pelo GitHub
usará uma projeção explicitamente aprovada de campos e assinaturas.

SHA-256 identifica igualdade binária. ISBN validado precisa ser ligado à
edição. MinHash e SimHash recuperam candidatos para confirmação bibliográfica
ou textual mais forte, inclusive para volumes, traduções e fragmentos.
A carga inicial precisa verificar a versão do algoritmo e os vetores de
referência e vincular o índice a cadastros oficiais com procedência.

## Entrega e regressões

O procedimento de entrada preserva revisões, motivos e diário. Os testes
cobrem hashes divergentes, mudança de manifesto, caminhos externos,
compatibilidade legada, cidade no Chicago 18, proteção do diário e limpeza
dos temporários rclone. Na distribuição Mac, a comparação do motor usa
`packaging/macos/verificar_motor.py --comparar`.
