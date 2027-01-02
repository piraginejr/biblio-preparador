# Piloto Apple Silicon separado — 02/01/2027

**Candidato de ensaio, não release operacional homologada.** Não modificar
a instalação 0.2.7 principal, os apps legados 0.1.0/0.2.0 ou o perfil
independente de simulação 0.2.7. O piloto precisa provar primeira abertura
isolada e o runtime antes de receber qualquer credencial ou material real.
Não transformar o perfil de simulação em produção.

## Identidade fixa deste candidato integrado

- Versão 0.2.8 (candidato), motor
  `6a95ed791f045767adc79f253bcdaa08f866c6873b27106e97e583a14df9f85d`,
  95 fontes comparadas, guarda do atualizador v1 no Info.plist.
- Launcher SHA-256
  `a5bffd781e0c7b128a1f29df012c844ea2c37011b0a018c59806fc42e9fb3410`.
- Runtime id `84c6aacffa5af529bb2e118c969041c4b5d6859eafe642654c5501fbb23b67ca`,
  quatro camadas recuperadas e verificadas. Os seus arquivos/bytes/SHA
  estão em `piloto2/<id>/runtime.json` no kit. Não transportar a pasta
  de configuração nem credenciais.
- A regressão ampla do 0.2.7 exato: 781/782, só a falha antiga de
  procedência de PDFs já convertidos de apresentação. Corrigido no
  candidato, sem alterar o 0.2.7 instalado: 783/783 testes do bundle
  integrado e 23 testes do build. A decisão humana e a procedência
  explícita prevalecem sobre nome de arquivo.
- Fixture Via Expressa do candidato, Rclone alias local, 1 livro apto,
  1 documento apto, 1 revisão, 0 cadastros, 10 arquivos preservados.
  Prova de bootstrap sem Python no PATH e transação em HOME temporário
  confirmadas; Vision não confirmado na bancada gráfica.
- Playwright/Chrome e outros auxiliares opcionais do fluxo de pesquisa
  não são parte da prova básica de runtime. Testes de navegador usaram
  Playwright de uma bancada separada, sem navegador/rede externos.
  Não declarar todos os fluxos instalados sem verificações próprias.

## Próximo passo da outra estação

1. Criar **usuário macOS padrão dedicado** (ex.: biblio-piloto), autenticar
   localmente conforme permissões do macOS e abrir sessão nele. Não é
   uma conta ChatGPT nova. O novo usuário deve ter pasta Applications
   e Application Support independentes. A porta 65087 deve estar livre;
   não deixar outro motor em processamento ou aberto no mesmo Mac.
   Se optar por mesmo usuário macOS, parar: o launcher atual usa caminhos
   e identificador fixos; será necessário outro perfil implementado e
   testado. Não confundir simples cópia do .app com isolamento completo.
2. Extrair o kit privado conferido em pasta de teste do novo usuário.
   Não instalar no usuário que já contém acervo ou motor. Transferir
   somente as quatro camadas do runtime por meio dos backups verificados;
   nenhuma configuração, login de IA, token ou acervo de outro usuário.
   Usar o Python fornecido pelo runtime já restaurado **para preparar a
   bancada** ou Python existente de teste; a prova bootstrap deve usar
   exclusivamente PATH de sistema e a camada autenticada, sem Python global.
3. O script `scripts/preparar_canal_ensaio_piloto.py` cria, somente em
   /private/tmp, identidade efêmera e um canal local **primeira instalação
   apenas**, sem origens de migração, sem publicar/registrar agente.
   Ele verifica usuário, ausência de instalação/suporte, porta, hashes do
   bundle e camadas, guarda e auxiliares Vision. Exemplo:
   `python3 -B scripts/preparar_canal_ensaio_piloto.py PASTA_KIT PASTA_CAMADAS`.
   Registrar recibo público técnico (sem chave privada). A recusa em
   usuário com instalação existente é intencional.
4. Executar no usuário dedicado o bootstrap `conferir`, com o canal,
   chave pública e fingerprint impressos pelo script. Somente se passar,
   **em teste local com dados vazios**, executar `instalar` com os mesmos
   parâmetros e confirmação. Nunca copiar a assinatura de teste para o
   canal operacional Dropbox ou configurar o atualizador com essa chave.
   Não abrir nenhum app legado; abrir o bundle exato em ~/Applications
   do usuário dedicado. Confirmar versão, runtime, guarda, caminho do
   processo/raiz de dados, saúde real, fechamento/reabertura, OCR Vision
   → RapidOCR → Tesseract e fixtures de Via Expressa. Sem credenciais.
5. Manter Mac principal intocado. Verificar origem 0.2.0 **em cópia
   privada real na estação que a possui**, independentemente da instalação
   do piloto: inventário, filas, metadados, revisões, diários, memórias,
   falha induzida após troca e reversão integral. Não transportar
   credenciais. Não substituir os originais. A prova sintética 0.2.7
   não substitui a 0.2.0. A sessão macOS dedicada no Mac existente é uma
   prova de instalação isolada; Mac limpo/VM dedicada sem Python/Homebrew
   continua requisito do instalador geral.
6. Depois das provas e autorização de uma release/piloto operacional
   real, configurar credencial local da API em Keychain. Consultar antes
   para evitar cadastro duplicado; primeiro envio de **um item
   expressamente autorizado**, confirmar ID remoto e diário persistente.
   Até validar coordenação cooperativa, somente um Mac cadastra por vez.
   Sem limpeza remota ou envio de lotes por enquanto. Não habilitar envio
   na versão de simulação.

Não promova 0.2.8 nem publique instalador assinado antes de concluir
as condições de homologação definidas no ADR-002 e continuidade.
Não confundir prova com assinatura efêmera, operação piloto e release
geral. Windows e Mac Intel continuam fora deste escopo.
