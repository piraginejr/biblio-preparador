# Biblio Preparador — ponto canônico de continuidade

## Decisão do responsável — 30/12/2026

O motor efetivamente instalado e aprovado pelo responsável é a referência
canônica do desenvolvimento. Não regressar ao código de um checkout antigo
nem reconstruir o núcleo. O aplicativo instalado é 0.2.3 (arm64), com
manifesto do motor `f9bdf7fdbd91e77649866cc048483efae92bc8799343d212bd5647251051e2a0`.
O histórico anterior permanece no Git; a branch `main` fica preservada.

Antes de alterar: ler `AGENTS.md`, `99-FERRAMENTAS/PROCEDIMENTO.md`,
`docs/ENGENHARIA-APP-BIBLIO.md`, o ADR-001, este documento e o diário técnico.
Quando disponível na estação, consultar também o contexto completo local
`docs/REVISTA_CONTEXTO_E_CONTINUIDADE.md` e o registro privado `conversas/`.

## Base recuperada

Os HEADs remotos anteriores à recuperação eram Mac `0847f30` e legado
`03a1c052`. O motor aprovado possuía 91 arquivos no manifesto; todos foram
verificados. As cinco diferenças de fontes em relação ao HEAD Mac são:

- `biblio_ocr_neural.py` (novo): RapidOCR/ONNX compartilhado por capa e PDF,
  PP-OCRv5 latino e fallback para o provedor legado.
- `apple-vision-ocr-plugin.py`: fallback neural por página antes do Tesseract.
- `ler-capa.py`: utiliza o mesmo módulo OCR.
- `preparar-livros.py`: coordenação do OCR pelo plugin e preservação da
  classificação de apresentações por sua origem.
- `vision-ocr.swift`: informação diagnóstica de falhas do Apple Vision.

Não publicar as memórias incrementais privadas sem auditoria, o manifesto
local gerado, o binário do OCR, credenciais, acervo, filas ou diários operacionais.
O manifesto deve ser gerado e conferido no empacotamento; não confundir com o
manifesto histórico na raiz do repositório.

## Motor e decisões que permanecem

- Motor único Python/terminal/macOS; bancada aprovada com três colunas.
- Preparar corretamente pelo menos 95% dos materiais úteis únicos sem revisão
  humana ou assistida, medido por lote e não por estimativa.
- Revisões humanas protegidas por hash, mescladas e soberanas; fichas geradas
  não são o lugar de gravar decisões manuais. Não inventar metadados.
- Via Expressa: manifesto/lote/revisão, PDF/capa/ficha, hashes, tombo, consulta
  oficial de duplicidade, diário persistente, conciliação e limpeza conferida.
- Análise editorial de pendências exige evidência literal e vinculação ao
  exemplar e à revisão. A IA não cadastra por conta própria. Claude Opus
  5.5 Medium e Gemini de reserva são configurações de código, não garantia
  de disponibilidade do provedor.
- Não abrir novamente cadastros confirmados; reparos preservam o ID remoto.
- A distribuição Mac deve ter fontes, pacote e instalação ativa com hashes
  iguais. A versão atual do app não confirma sozinha a identidade do motor.

## Retomada e definição de entrega

1. Confirmar HEADs, manifesto, ausência de trabalhos ativos e alterações de
   usuário em cada destino. Não interromper OCR.
2. Preservar o motor aprovado; sincronizar mudanças compartilhadas nas branches
   `codex/app-mac-biblio` e `desenvolvimento-biblio`, sem force. O legado não precisa
   assumir módulos exclusivos da interface Mac. Conferir os commits remotos.
3. Executar regressões. Na recuperação, 421 testes existentes passaram; uma
   importação de suíte falhou por ausência de Pillow no Python 3.9.6 disponível.
   Os 4 testes novos do contrato OCR, 2 do manifesto e 21 testes críticos
   passaram (os 21 contratos sobrepõem parte dos 421). Não houve teste de OCR
   com modelos reais, de provedor IA conectado, de envio remoto ou de lote real.
4. Homologar a Via Expressa e medir lotes reais. Avaliar ganhos de OCR por
   amostragem representativa, preservando evidências e qualidade.
5. Ao terminar cada etapa, acrescentar diário técnico, registrar código/testes,
   commits e pendências; atualizar contexto local e registro de sessão.
6. Verificar cópias no projeto, Dropbox e Kingston. Nunca publicar dados
   privados ou sobrescrever destinos com alterações desconhecidas. Se algum
   destino estiver desconectado ou sem escrita permitida, registrar pendência.

Próximos desenvolvimentos depois da homologação: reduzir pendências em lotes,
medir a meta de 95%, base cooperativa, índice de assinaturas e candidatos a
duplicidade, importador autorizado no servidor e eventual Mac Intel/Windows.

O diário técnico é um registro versionável; conversas completas, evidências,
acervo e estado de trabalho são mantidos separadamente e não vão ao GitHub.

### Entrega automatizada (30/12/2026)

O motor aprovado foi publicado e conferido em `46501b94` (Mac) e
`55107272` (legado). A rotina permanente `scripts/revista_backup.py` gera
entregas técnicas identificadas pelos hashes reais das branches e do motor,
sem incluir o aprendizado privado. O LaunchAgent opcional verifica e retenta
as cópias para o Dropbox e Kingston a cada cinco minutos após ativação única
pelo responsável. O GitHub, a etapa de testes e a confirmação remota de cada
destino continuam obrigatórios; a automação de cópia não substitui portanto
o aceite bibliográfico ou as travas de revisão. Consultar `scripts/README.md`.

**Homologação em segundo plano, 30/12/2026:** o responsável autorizou o Python
real e ajustou o LaunchAgent para chamá-lo diretamente. Às 16h08 a execução
em segundo plano terminou com código 0 e registrou os SHA-256 verificados nos
dois destinos. O ativador passa a resolver o executável real e aceitar plist
semanticamente igual; não substituir autorização ou configuração divergente.
Não se alterou motor, bibliotecas, acervo nem versão do aplicativo.
