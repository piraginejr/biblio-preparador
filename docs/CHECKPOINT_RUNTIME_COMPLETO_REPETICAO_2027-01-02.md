# Segunda coleta Windows — 02/01/2027

Run 53305982571, job 165082204360: **22/22 testes nativos aprovados**,
incluindo transação com fixture de primeira instalação, atualização e reversão,
integridade, guarda Win32 entre processos e bloqueio de ações do piloto.
Não equivale a instalação de todo o runtime ou homologação da Via Expressa.

A segunda coleta reconheceu Python standalone, seis ferramentas e idiomas.
Diagnóstico: pdfinfo, pdftotext, pdftoppm, qpdf, Tesseract, Ghostscript e Rclone
retornaram OK; idiomas eng, fra, osd, por, spa. Falharam:

- Calibre portátil: recurso PE sem assinatura de arquivo reconhecida.
- Wheels: setuptools-84.2.1 contém metadados internos além dos metadados de raiz;
  inventário anterior recusava o wheel. Não chegou a instalar módulos.
- Chromium: instalação não executou por ausência do módulo Playwright.
- LibreOffice: sonda soffice.exe recusada; falta prova de conversão.

Correções de laboratório:
- inventário aceita apenas um METADATA de raiz; dois testes sintéticos passaram,
  incluindo rejeição de duas entradas de raiz;
- Calibre 9.22.0: MSI x64 oficial, hash de manifesto público Microsoft WinGet,
  blob `1ff2942ffe2333ccded1416defc7fa2b49a43f43`,
  SHA-256 `1775dda3d82d04f4280cc71d8b40cc4a1904ed879d6bb654c88d896e7e55bdf6`.
  Extração administrativa no runner descartável, não instalação no operador.
- LibreOffice: entrada de console soffice.com, AppData e temporários dedicados,
  diagnósticos com causas de falha; aguardar prova real.
- Testes transacionais locais após correção: 21 aprovados e 1 Win32 ignorado.
  O resultado nativo de 22/22 é da integração anterior, sem reetiquetá-lo.
- Próxima execução inclui teste de inventário de wheels e ambas as plataformas.
  Mac anterior ainda aguardava runner na consulta. Não considerar homologado.

O primeiro ZIP técnico e suas cópias foram preservados; esta etapa possui
backup incremental específico, sem sobrescrita. Gate de aviso permanece
inalterado: não enviar ao escritório até runtime integral auditado e pacote
piloto privado com instalação limpa, atualização, reversão, guarda, agendamento
e preparo/simulação aprovados no Windows nativo. Mac: não promover 0.2.8.

Fontes atualizadas nos dois ramos: último commit de contrato Mac
`4ad3e117c04c0e2eb272737538310a5691837cd0`, legado
`3ae60c34709479205d368afe4f225897497274d9`.
Terceiro laboratório acionado pelo commit de workflow Mac
`60fdd6fb581c1dad5356fbb1a3039af1433ec7ca`.

Run do terceiro laboratório: `53306491580` (enfileirado na consulta inicial).
