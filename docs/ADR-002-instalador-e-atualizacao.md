# ADR-002 — Instalador inicial e atualizações controladas do Biblio Preparador

**Decisão do responsável em 30/12/2026:** o mesmo motor deve funcionar em
outro Mac do responsável e nas máquinas Windows dos voluntários. A primeira
instalação deve ser simples; as atualizações posteriores devem ser gerenciadas
pelo aplicativo, sem reconstituir manualmente bibliotecas ou configurações.

Estado: arquitetura proposta e base de ambiente recuperada, ainda não há
instalador multiplataforma publicado nem atualizador em produção.

## Princípio: um motor, distribuições específicas

- Um único núcleo Python, contratos bibliográficos, revisão, Via Expressa,
  diário e testes comuns. O pacote de cada plataforma identifica o hash exato
  desse núcleo; jamais copiar binários do Mac para Windows nem duplicar a lógica.
- Manter a bancada visual e decisões já aprovadas; o servidor local é a base
  compartilhada. Mac mantém o wrapper Swift; Windows terá um launcher nativo
  simples para o mesmo servidor/bancada, com WebView2 quando disponível,
  validado antes de homologar. Não refazer a interface nem o motor.
- Separar runtime gerenciado, código distribuído, configuração privada e
  estado operacional. Instalação side-by-side; nenhuma atualização apaga
  revisões, diários, filas, metadados, acervo ou conexões locais.
- Componentes nativos e dependências Python específicos de arquitetura/OS.
  Congelar a versão homologada de CPython, bibliotecas e ferramentas.
  Testar eventual mudança de versão do Python separadamente; o motor hoje
  passou com CPython 3.9.6, que não é uma proposta de runtime futuro.

## Primeira instalação

1. Instalador Mac (pacote assinado/notarizado ou app com instalação
   guiada) e Windows (instalador EXE ou MSI assinado, por usuário quando
   possível). Produzir em ambientes de build do próprio sistema operacional.
2. Instalar o runtime dedicado do Biblio e utilitários de leitura/conversão
   homologados. Incluir artefatos recuperáveis, versões e hashes; não
   depender do Python global, de cache Codex, Homebrew ou venv de outro app.
   Conferir licenças e obrigações de distribuição de cada componente.
3. Criar/verificar diretórios privados. Assistente para configurar a origem
   do acervo, API, IA opcional e permissões locais. Credenciais mantidas em
   Keychain macOS/Credential Manager Windows; jamais embaladas no instalador.
4. Diagnóstico automático pós-instalação, teste sintético offline, consulta
   autorizada em modo leitura quando pertinente. Ausência de dependência
   bloqueia somente o fluxo dependente, com causa e ação visíveis.

## Atualização gerenciada pelo próprio aplicativo

- Separar atualizador do núcleo do motor: o aplicativo consulta a versão
  publicada no canal estável e apresenta o changelog e estado da atualização.
  Um auxiliar de atualização pode baixar o pacote em segundo plano, conferir
  assinatura e SHA-256 e preparar uma versão candidata sem tocar na ativa.
- Manifesto de release assinado, com versão de app, hash do motor, versões
  de dependências, OS, arquitetura, URL/arquivo, tamanho, SHA-256,
  compatibilidade de esquema, notas e versão mínima do atualizador.
  Assinatura com chave privada mantida fora do código/repositório;
  os instaladores incorporam apenas a chave pública e verificam a identidade
  do publicador. Não aceitar artefatos soltos de branches nem URLs arbitrárias.
- Atualização só de uma versão previamente homologada e publicada no canal
  estável. Sem atualização durante OCR, preparo, revisão em gravação, envio,
  limpeza ou migração. Ao concluir tarefas, preservar dados, registrar backup
  e migrar somente o necessário. Verificar o novo pacote e o health do motor
  reaberto; reverter à versão anterior se falhar. Nunca deletar dados para
  conseguir instalar. Reversão de código não desfaz cadastros remotos.
- Canal piloto controlado separado do canal de voluntários. Na equipe,
  atualização segura centralizada com registro de versão instalada; não
  auto-publicar commits experimentais. Proteger o voluntário de configuração
  de desenvolvimento ou de dependências que ele não deveria manipular.

## Marcos de aceite

1. **Base local:** ambiente Mac autônomo, inventário, backup/restauração de
   dependências/configurações, homologação Via Expressa. Preservar estado
   atual do app e do acervo.
2. **Instalador Mac:** instalação limpa em segundo Mac, verificação real
   da origem/integração de dependências, reabrir e comparar motor; testar
   restauração e reversão sem alterar o acervo atual.
3. **Windows piloto:** mapear caminhos, nomes Unicode, locks, subprocessos,
   lixeira, OCR e dependências nativas; substituir somente adaptadores de
   plataforma necessários. Construir e executar regressões em Windows real
   ou ambiente de CI Windows; testar 64-bit antes de outra arquitetura.
4. **Publicação e atualizador:** pacote assinado, manifesto verificável,
   testes de arquivo adulterado, download interrompido, falta de espaço,
   tarefa em andamento, migração incompatível, recuperação/reversão.
5. **Distribuição:** aprovar o piloto e só então disponibilizar canal
   estável para os voluntários. Manter main protegida, backups e histórico.

Não considerar instalador pronto sem teste de primeira instalação em ambiente
limpo. Não considerar atualizador pronto antes de testar upgrade/rollback
com cópia de dados representativa e sem cadastro produtivo. A atualização
automática não pode virar distribuição automática de código ainda não aprovado.
