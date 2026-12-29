# Biblio Preparador

Preparação, OCR, catalogação, revisão visual e envio de materiais para o Biblio.
O motor Python existente é compartilhado pelo fluxo de terminal e pelo app Mac
nativo com WebView; não são dois motores independentes.

## Continuar em outro Mac

Comece por [Migração e continuidade](docs/MIGRACAO-E-CONTINUIDADE.md).
É necessário transferir **o código pelo Git e o estado operacional por uma
cópia privada**. Clonar o repositório sozinho não recupera filas, PDFs ou
decisões locais que estejam fora do Git.

```bash
git clone --branch codex/app-mac-biblio https://github.com/piraginejr/biblio-preparador.git
cd biblio-preparador
```

- App Mac: branch `codex/app-mac-biblio`.
- Motor legado: branch `desenvolvimento-biblio`.
- Não desenvolver nem publicar alterações em `main`.
- Regras de entrega, preservação e backups: [AGENTS.md](AGENTS.md).
- Engenharia: [docs/ENGENHARIA-APP-BIBLIO.md](docs/ENGENHARIA-APP-BIBLIO.md).
- Dependências: [packaging/DEPENDENCIAS-MAC.md](packaging/DEPENDENCIAS-MAC.md).
- Reparo de anexos existentes, sem ficha nova: [docs/REPARO-DE-ANEXOS.md](docs/REPARO-DE-ANEXOS.md).

O construtor atual gera um aplicativo para Mac Apple Silicon (arm64).
Windows ainda não tem instalador; Mac Intel requer adaptação e validação.

## Simular a Via Expressa

Com Poppler e Pillow disponíveis, aponte o motor para a pasta que contém
`00_MANIFESTO_VIA_EXPRESSA.json`, inclusive uma pasta do Google Drive montada
no computador. O comando testa os itens declarados aptos, lista pendências e
grava um relatório fora do lote. Os itens em revisão e os materiais classificados
como `outro_tipo` mantêm seus motivos e destinos no relatório. O Drive pode
baixar sob demanda os arquivos lidos no teste.

```bash
PYTHONPYCACHEPREFIX=/private/tmp/biblio-pycache python3 \
  99-FERRAMENTAS/via_expressa.py "/caminho/do/lote" \
  --raiz-biblio "/caminho/da/biblioteca/livros" \
  --relatorio "/caminho/privado/resultado-via-expressa.json"
```

`--raiz-biblio` acrescenta a conferência do diário e das revisões humanas.
O comando acima indica elegibilidade local. No aplicativo Mac, abra **Enviar**
e use **Via Expressa do Drive**. Informe a pasta que contém os lotes uma vez
e escolha **Listar lotes**. Selecione um lote, valide, confira o relatório e
confirme **Enviar aptos**. Se houver interrupção, selecione a mesma revisão
e use **Retomar envio**. A origem também pode ser uma pasta do Drive
montada no Mac. Para usar rclone, o remoto precisa estar configurado na
máquina. A seção **Chave da API neste Mac** guarda a chave de cadastro no
Chaves do macOS, quando necessário.

Em máquinas com rclone autenticado, use `--origem-rclone "remoto:caminho/do/lote"`
no lugar da pasta local. O motor confere os IDs e tamanhos disponíveis no Drive
e baixa cada trio apto em um diretório temporário descartável. Configure
`BIBLIO_RCLONE` se o binário estiver fora do `PATH`. Ao final, o relatório
indica se o manifesto ainda corresponde à revisão inicial. O contrato está
no [ADR-001](docs/ADR-001-motor-tombo-cooperativo-chicago.md).

## Segurança

Senhas, acervo, filas, caches, auditorias privadas e pacotes de migração não
devem ir para o GitHub. Os dados do operador ficam fora do `.app`, em
`~/Library/Application Support/Biblio Preparador/revista`.

Antes de enviar novamente um material, preservar e conferir os diários de
envio. Nunca tratar a ausência de arquivos locais já liberados como autorização
para recriar cadastros remotos.
