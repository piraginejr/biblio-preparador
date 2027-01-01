# Política permanente de retenção automática do Biblio Preparador

Aprovada em 01/01/2027. A limpeza é subordinada à recuperação, não à economia
de espaço. **Nunca utilizar esta rotina para limpar o acervo.**

## Regras

- Preservar a instalação em uso, a referência homologada, o dist canônico,
  candidatos ainda não homologados, e as duas versões semânticas anteriores
  disponíveis para rollback imediato (todas as cópias conhecidas dessas versões).
- Só tratar cópias de pacotes macOS .app geradas pelo instalador ou pelos
  diretórios de desenvolvimento reconhecidos. Não remover fontes, ambientes,
  dependências, chaves, configurações, documentos, acervo, diários, metadados,
  revisões humanas nem ZIPs históricos. App com identidade, manifesto, caminho
  ou conteúdo inesperado é preservado.
- Exigir 30 dias decorridos da homologação operacional publicada e coincidente
  com motor instalado, e idade mínima de 30 dias da cópia. Uma instalação
  experimental ou homologação sintética não inicia o prazo.
- Arquivar o pacote integral em ZIP imutável nomeado pelo SHA-256 da árvore;
  extrair em pasta temporária e comparar arquivos, diretórios, modos e hashes.
  O ditto preserva metadados do macOS. Não substituir ZIPs divergentes.
- Conferir SHA-256 do ZIP de projeto, da cópia em Dropbox local, da leitura
  integral do objeto no Dropbox remoto e do Kingston montado. Ausência,
  divergência, permissão recusada ou arquivo em sincronização impedem limpeza.
- Mover atomicamente a cópia excedente à quarentena por mais 30 dias,
  registrando caminho original e hash. Só remover o pacote isolado da
  quarentena depois da segunda verificação integral de recuperação, estado de
  homologação e todos os destinos. Manter ZIP e recibo de recuperação.
- Sem app em execução, com trava operacional livre; nunca fechar o app
  ou interromper trabalho. Interrupção/estado incerto preserva os restantes.
- Inventário e auditoria semanal no próprio agente de backup de cinco em cinco
  minutos. Recibos em `backups/retencao/`; logs de cada execução em
  `auditoria-*.json`; último estado em `ultimo.json`. Uma execução que não
  cumprir os pré-requisitos não altera os pacotes e será revista no próximo
  ciclo semanal. Controle no script `scripts/revista_retencao.py`.
- `python3 -B scripts/revista_retencao.py --auditoria` lista as versões e hashes
  sem alterar pacotes. Não é necessário executar esse comando na rotina normal.

## Integração obrigatória ao procedimento de publicação

A versão estável fica em `docs/MOTOR_HOMOLOGADO.json`. Para uma release
operacional futura, o processo que publica e lê de volta o canal homologado
deve registrar os campos abaixo **apenas quando as respectivas evidências
forem confirmadas**. A auditoria de retenção nunca declara homologação.

- `estado: homologado_operacional`
- `app_versao`, `motor_sha256`, `commit_fontes_verificado` (SHA Git de 40)
- `homologacao_operacional.confirmado_em` (ISO 8601 com fuso, data real)
- `homologacao_operacional.commit_publicado` (SHA Git confirmado da release)
- `homologacao_operacional.envio_documentos_verificado: true`
- `homologacao_operacional.console_duas_janelas: true`

Sem essa prova, preservar tudo. Não falsificar valores para habilitar a rotina.
Na configuração privada `backups/retencao/config.json`, informar o remote
Dropbox já autorizado no rclone e o caminho da pasta replicada, em
`dropbox_remote`. Não versionar esta configuração; não publicar tokens.
O software não altera autenticação ou permissões. A conferência remota é uma
leitura do arquivo completo, nunca somente metadados.

Recuperação: o registro de quarentena indica caminho original, arquivo ZIP
e SHA-256. Antes de restaurar, verificar o SHA, extrair o ZIP em local isolado
com ditto, comparar a árvore e restaurar como pacote separado; a instalação
é feita pelo procedimento normal de rollback. Não substituir instalação ativa.
