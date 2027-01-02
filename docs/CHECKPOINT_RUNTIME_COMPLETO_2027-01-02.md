# Distribuição em paralelo — camada completa (02/01/2027)

**Estado: desenvolvimento e laboratório; não liberado para instalação operacional.**
Meta: primeira instalação autônoma e atualizações assinadas, com runtime dedicado,
dados preservados e rollback. Mac Apple Silicon e Windows x64 são frentes distintas;
não homologar Intel ou Windows ARM. Motor 0.2.7 operacional preservado; candidato
0.2.8 em perfil dedicado não promovido. Não cadastrar, limpar acervo ou consultar
remoto real sem autorização separada.

## Implementação desta etapa

- `packaging/distribuicao/coletar_python.py`: coleta de wheels nativos, lock SHA-256,
  instalação offline no interpretador privado, pip check, Chromium com prova local.
  Resolução inicial é descoberta, ainda não lock de distribuição aprovado.
- `packaging/windows/coletar_runtime.py`: coleta Windows x64 com hashes de
  fornecedores/manifestos Scoop fixados por commit de descoberta, incluindo
  Python standalone, Poppler, qpdf, Rclone, Tesseract, Ghostscript, LibreOffice,
  Calibre e cinco idiomas. Sem rodar scripts de manifestos ou instaladores EXE;
  MSI com extração administrativa somente no runner efêmero. Sem binários no GitHub.
- `packaging/distribuicao/contrato_runtime.py`: diagnóstico de ferramentas/módulos,
  modelo NER, idiomas, Chromium local, conversões, Rclone local, OCR e RapidOCR
  sem rede na prova. O diagnóstico requer todos os fluxos para retornar completo.
- `packaging/distribuicao/coletar_mac_extensoes.py` e camada opcional de pesquisa
  no candidato Mac: NER, Playwright/Chromium e Calibre; preservar bases antigas.
  Swift e runtime conferem caminhos internos e ambiente; falta integrar
  efetivamente extensões no pacote e verificar colisões de dependências.
- `packaging/windows/piloto_local.py`: interface piloto de leitura em localhost
  com banner explícito; todo POST e GET remoto bloqueado. Não é validação
  integral da Via Expressa ou envio. Integração com guarda de atualização no
  `operacao.py`, exigência do componente no manifesto e build offline.
- Motor em cópia isolada: memórias editáveis fora de slots por
  BIBLIO_MEMORIAS_DIR, cinco nomes permitidos, andar histórico preservado quando
  não configurado. Não publicar memórias privadas; ainda falta seed público
  revisado e merge não destrutivo. OCRmyPDF no Windows invocado por módulo Python.
  Credenciais indisponíveis no piloto; nada foi alterado no app ativo.
- Patch reproduzível `docs/patches/2027-01-02-runtime-completo-pesquisa-memorias.patch`.
  Aplicar às bases de ensaio multiplataforma e Mac integrado, não à instalação ativa.

## Evidências

- Candidato isolado: 98 arquivos no manifesto,
  SHA-256 do motor `a1d47383937c10e8441794e3316f33db23e0bb54dd3d4950e984234bdddf64aa`.
  Regressão sem rede, home e temporários próprios: 787/787 aprovados. Primeira
  passagem teve um erro do harness (arquivo Swift não copiado); repetição com
  Swift correspondente passou integralmente. Não confundir regressões com
  homologação operacional ou teste de Windows.
- Mac: 11/11 testes locais de runtime e camada opcional; Swift typecheck OK.
- Windows: 21/22 testes locais passaram, 1 ignorado por exigir Windows nativo.
  Prova anterior nativa 19/19 (run 53300926283).
- Run 53305348082, job 165080216881: primeiro ensaio nativo de coleta. Seis
  ferramentas e cinco idiomas coletados sem erro reportado. Falhou Python
  (dois python.exe) e Calibre (recurso PE não extraído), portanto diagnóstico
  incompleto. Correção: selecionar diretório Python único com Lib e DLLs,
  assegurar pip privado; extrair recurso Calibre único por assinatura conhecida,
  recusar formato desconhecido. Não executar instaladores EXE.
- Job 165080216630: Mac runner anterior cancelado antes de iniciar.
  Troca para macos-15 e repetição do laboratório; sem homologação implícita.

## Próxima etapa / gate de aviso ao escritório

1. Conferir o próximo run nativo em ambas as plataformas; corrigir falhas
   com base nos recibos, conservar locks e revisar licenças/proveniência
   (inclusive wheels, modelos RapidOCR e Chromium). Não promover relatórios
   de descoberta a inventário aprovado automaticamente.
2. Windows: empacotar runtime integral em canal piloto privado, assinatura
   de teste com âncora própria, validar primeira instalação sem Python prévio;
   prova de atualização real com dados sintéticos, guarda enquanto aberto,
   reversão induzida, tarefa agendada, saúde e preparo/simulação local.
   Somente então disponibilizar o pacote de teste do escritório.
3. Mac: integrar camada no runtime dedicado, validar relocação e ausência
   de conflitos; prova em Mac limpo e migração isolada 0.2.0 real com
   comparação de filas/revisões/metadados/diários e reversão induzida.
   Manter Vision → RapidOCR → Tesseract. No Windows RapidOCR → Tesseract.
4. Serviços externos (API, Rclone remoto, GROBID/VPN, IA autenticada)
   exigem configuração local autorizada. Não distribuir senhas, tokens ou
   dados. Validação real da API e coordenação entre estações são gates separados.
5. Não publicar instalador operacional assinado ou promover 0.2.8 até fechar
   todos os gates relevantes. Manter canal atual e motores legados intactos.

O pacote Windows **ainda não está pronto para o escritório**; o aviso solicitado
só deve ser enviado quando o gate 2 estiver evidenciado.

## Repetição native CI e publicação de fontes

- Workflow corrigido no ramo Mac, commit
  `bb896470adbccb596d96129e98f4af289d58d719`; novo run
  `53305982571` enfileirado na última consulta.
- Patch e scripts novos publicados nas duas branches de desenvolvimento
  (patch Mac `8fe2404208bc0b7f8e508d31de4f5833467d28ca`, legado
  `f84e5cc10d5d286862e6bfef2ba4e983795191cf`).
- Aviso ao escritório condicionado às evidências de pacote piloto completo;
  verificação horária de prontidão configurada. Verificação não desenvolve,
  não instala, não envia à API nem confunde os testes parciais com homologação.
