# Via Expressa — reduzir consultas da IA incorporada no motor

Orientação proposta ao produtor, 01/01/2027. Aplicar permanentemente a
**todos os lotes anteriores (revisões não destrutivas), atuais e futuros**,
sem reabrir cadastro confirmado, alterar material humano aprovado ou
duplicar acervo. O produtor prepara e simula; não cadastra, não vincula,
não atualiza nem limpa pela API.

1. Fixar e conferir o motor de simulação 0.2.6, branch `motor-homologado`,
   manifesto `docs/MOTOR_HOMOLOGADO.json`, 94 SHA-256, commit
   `14bce2fb83d3a88aa8437ad6f510d1f00ee9708d` e contrato
   `pacote_pre_preparado_v1` / validação `via_expressa_multitipos_v2`.
   Executar simulador local antes de publicar cada revisão; corrigir
   automaticamente divergências comprovadas de hashes, anexos, idioma,
   OCR, páginas, tipo e campos. Congelar revisão e distribuir relatório.
2. Verificar a totalidade da fonte primária: capa, rosto, verso, CIP,
   copyright, créditos, sumário, índice, colofão e páginas finais;
   OCR direcionado de imagens e créditos, amostras de miolo (início,
   meio, 75%), número real de páginas PDF e impresso separadamente,
   integridade do encerramento, capítulos/volumes/tomos e conversão
   digital. Preservar PDF original. Se OCR gerar novos bytes, registrar
   nova revisão e os dois hashes, nunca sobrescrever evidência.
3. Ficha completa, campos coerentes e rastreabilidade por campo:
   valor, tipo de fonte, página PDF precisa (distinta da impressa),
   pequeno trecho comprobatório, confiança, data, divergências. Preservar
   campos bibliográficos já exigidos, Chicago 17 e 18 e metadados originais
   mesmo quando a API não transmite. Para livro, não declarar cidade
   confirmada sem prova de edição, referências Chicago coerentes,
   `evidencias.edicao_cidade`, `ocr_legibilidade`, `idioma`, `tipo_obra`.
   Diferenciar autor, tradutor, organizador, instituição, endosso, gráfica,
   editora, copyright original, reimpressão, edição digital e impressa.
4. Pesquisa complementar em fontes bibliográficas confiáveis (editor,
   catálogo nacional/biblioteca, ISBN/DOI/ISSN), guardar URL pública,
   data, metadados e prova de que correspondem à mesma edição/obra.
   Não atribuir ISBN/ano/cidade de outra edição, nem inventar dado nem
   preencher por plausibilidade. Ausência real/declarada é distinta de
   informação ainda não investigada. Se faltarem créditos essenciais
   e não houver prova, solicitar exemplar autorizado melhor ou revisão
   editorial; não repetir uma consulta IA sobre a mesma evidência.
5. Classificar corretamente todos os tipos do contrato multitipos:
   livro, revista/periódico integral, artigo/resenha, jornal/boletim,
   tese/dissertação/trabalho acadêmico, sermão, documento, apostila etc.
   Para artigos/revistas informar periódico e ano do fascículo coerentes,
   volumes, números, páginas, DOI, ISSN quando existentes; para acadêmicos,
   autoria, instituição, natureza e ano; não confundir tipo com extensão.
   Documentos genuinamente anônimos não recebem autoria fabricada.
   Compilações web/catálogos ou obras fracionadas somente entram em rota
   cadastrável quando o conteúdo real e a completude a justificarem.
6. Classificar pendência com motivo/evidência faltante e próximo passo:
   corrigível por regra determinística (corrigir antes da entrega), pesquisa
   bibliográfica adicional, fonte ilegível/incompleta (melhorar cópia
   autorizada), conflito de edição/homônimo, ausência de dado comprovada,
   tipo sem rota comprovada, ou caso realmente passível de revisão IA.
   Guardar resultados negativos, fonte e data, evitar refazer pesquisa
   sem novo PDF/fonte. Não afrouxar validações, não alterar contrato
   existente unilateralmente, guardar novas informações como evidências
   adicionais. Motor deverá distinguir sem rota comprovada e ausência
   irrecuperável da fila de retentativas (melhoria a implementar/homologar).
7. Comparar títulos iguais com autor(es), ISBN, edição, versão, editora,
   cidade, ano, volume/tomo e tipo. Duplicidade automática só byte a byte
   (SHA-256); correspondência bibliográfica candidata não é duplicidade
   confirmada nem vínculo. Usar apenas catálogo/exportação de leitura
   autorizado se disponível, sem chamada API do produtor; preservar
   correspondência e histórico.
8. Entregar relatório por lote/revisão com totais: aptos por tipo;
   confirmação anterior preservada; pendências por motivo e próximo
   passo; sem rota comprovada; problemas realmente solucionáveis por IA;
   dados não transmitíveis mas preservados; resultado da simulação,
   versão/commit/SHA. Medir redução de encaminhamentos e de novas consultas
   efetivas do motor, por lote e cumulativamente, sem inflar aptidão.
