# Piloto local 0.2.6 → 0.2.7 de simulação

Não usar como release do motor operacional. O adaptador só aceita o ZIP
identificado no checkpoint de 02/01/2027, com assinatura e chave fixadas
para o ensaio. Não integra o instalador universal nem o agente de produção.

- Atualizador e launcher usam a mesma trava; a troca só ocorre com
  servidor e processamento fechados. O perfil 0.2.6 e o backup ficam
  preservados; a seleção do 0.2.7 é um arquivo trocado atomicamente.
- O atualizador compara os hashes do motor, preserva as memórias e
  confere a cópia privada da biblioteca de simulação. O runtime não é
  reinstalado. A chave privada de teste é descartada.
- O agente executa a cada 900 segundos, mas o canal fixado admite
  apenas a transição deste piloto. Não é um canal de novas releases.
- Os scripts de ensaio/habilitação registram o procedimento da estação
  de destino. Não executar habilitação em outra estação sem nova
  conferência, identificação do launcher e aprovação do ensaio.
- O launcher não inicia monitor, não usa credenciais e bloqueia
  cadastro, alteração remota e limpeza nesta sessão.
