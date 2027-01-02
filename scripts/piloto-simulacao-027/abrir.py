"""Sessão de simulação; nunca abre o motor ou o acervo operacional."""
import fcntl
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from urllib.parse import urlsplit
from atualizar_simulacao import selecionado, verificar_motor

base = Path(__file__).resolve().parent
if (base / "atualizacao.lock").is_symlink() or (base / "simulacao.lock").is_symlink():
    raise RuntimeError("Trava da simulação inválida.")
gate = (base / "atualizacao.lock").open("a+b")
try:
    fcntl.flock(gate, fcntl.LOCK_SH | fcntl.LOCK_NB)
except BlockingIOError:
    print("Atualização em andamento. Aguarde para abrir a simulação.", file=sys.stderr)
    sys.exit(2)
tools, versao = selecionado(base)
verificar_motor(tools, versao)

sys.path.insert(0, str(tools))
import biblio_app_visual as app

def etapas_preparar(raiz, com_internet=True):
    # Mantém a esteira publicada, sem iniciar serviços de infraestrutura.
    return [etapa for etapa in etapas_publicadas(raiz, com_internet)
            if not any(str(arg).endswith("/gerenciar-grobid.py") for arg in etapa.comando)]

etapas_publicadas = app.svc.etapas_preparar
app.svc.etapas_preparar = etapas_preparar

class Sessao(app.Handler):
    raiz = base / "livros"

    def do_GET(self):
        path = urlsplit(self.path).path
        if path == "/api/claude":
            return self._json({"ativo": False})
        if path not in {"/", "/api/health", "/api/status", "/api/job"}:
            return self._json({"erro": "Indisponível na sessão de preparo e simulação."}, 403)
        return super().do_GET()

    def do_POST(self):
        if urlsplit(self.path).path not in {"/api/action", "/api/upload"}:
            return self._json({"erro": "Indisponível na sessão de preparo e simulação."}, 403)
        return super().do_POST()

    def _action(self, action):
        if action not in {"abrir_entrada", "preparar", "preparar_sem_internet",
                          "reprocessar_pendentes", "abrir_revisao", "simular_envio"}:
            return self._json({"erro": "Cadastro, alteração remota e limpeza estão desativados."}, 403)
        return super()._action(action)

html = app.html_atual
app.html_atual = lambda: html().replace("<title>Biblio Preparador", "<title>Preparo e simulação — Biblio Preparador").replace(
    "<body>", '<body><div style="background:#f4e1bd;padding:10px 20px;color:#203e2d">'
    f'Preparo e simulação {versao} · biblioteca independente · sem cadastro, alteração remota ou limpeza</div>', 1)

with (base / "simulacao.lock").open("a+") as lock:
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        print("A sessão de preparo já está aberta.", file=sys.stderr)
        sys.exit(2)
    if Sessao.raiz.is_symlink():
        raise RuntimeError("A biblioteca de simulação precisa ser independente.")
    app.svc.inicializar_biblioteca(Sessao.raiz)
    server = app.ThreadingHTTPServer(("127.0.0.1", 0), Sessao)
    url = f"http://127.0.0.1:{server.server_address[1]}/"
    print(url, flush=True)
    if "--sem-abrir" not in sys.argv:
        subprocess.run(["/usr/bin/open", url], check=True)
    server.serve_forever()
