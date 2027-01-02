# Windows x64: RapidOCR latino offline — 02/01/2027

O run [53306491580](https://github.com/piraginejr/biblio-preparador/actions/runs/53306491580)
passou nas provas nativas de transação, guarda, bloqueio piloto e
inventário de wheels. O relatório Windows não registrou falha de
coleta: LibreOffice/Poppler, Rclone local, Tesseract/OCRmyPDF e Calibre
funcionaram, assim como os imports, Chromium local e modelo NER.
A única prova local negativa foi RapidOCR offline.

O inventário do runner tinha os três modelos padrão da wheel, mas
não tinha o reconhecedor latino PP-OCRv5 escolhido no Biblio. A coleta
Windows passou a incluir esse ONNX exato, verificando SHA-256
`b20bd37c168a570f583afbc8cd7925603890efbcdc000a59e22c269d160b5f5a`
antes e depois de copiar. O arquivo do fornecedor e o modelo já testado
em macOS conferiram com o [catálogo oficial](https://github.com/RapidAI/RapidOCR/blob/main/python/rapidocr/default_models.yaml).
A prova continua com sockets bloqueados e agora registra o motivo das
falhas locais, sem baixar modelos durante o uso.

O mesmo inventário trazia opencv-python e opencv-python-headless
na mesma versão, ambos proprietários do namespace cv2. Para Windows
usa-se só headless, exigido pelo RapidOCR, e o coletor rejeita a
combinação antes de instalar as wheels. A interface não depende de
janelas OpenCV. [Orientação do mantenedor](https://github.com/opencv/opencv-python).
Não trocar o OpenCV dos runtimes macOS existentes.

## Gate de distribuição ainda aberto

- Só considerar runtime comprovado após recibo nativo com todas as
  provas locais aprovadas e inventário/locks do mesmo build.
- Concluir auditoria de proveniência/licenças dos componentes e avisos
  incluídos: não tomar o campo do empacotador como licença do binário.
  Em particular, o inventário de descoberta rotula a receita Poppler
  como MIT, mas a documentação do projeto indica GPL; identificar as
  licenças e os arquivos de origem dos binários/DLLs realmente copiados.
  Conferir também os termos específicos de
  [Ghostscript](https://www.ghostscript.com/faq/index.html),
  Chromium, Calibre e dos pesos ONNX/modelos NER. Não promover o
  relatório de descoberta a inventário aprovado.
- Depois, gerar e testar pacote privado Windows x64: primeira instalação
  sem Python global, atualização e rollback, agendamento e guarda nativa,
  preparo e Via Expressa com fixtures sem acesso à API ou ao Drive real.
  Não entregar ao escritório antes da validação; nenhum motor ativo ou
  canal homologado é alterado por estes ensaios.
