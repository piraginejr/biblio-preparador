"""Janela piloto isolada e somente leitura. Não habilita cadastro, chave,
limpeza, consulta remota, upload nem monitor automático."""
from http.server import ThreadingHTTPServer
import urllib.parse

GETS=frozenset(("/", "/api/health", "/api/status", "/api/job"))

def handler_piloto(module,raiz):
    class Pilot(module.Handler):
        def _html(self):
            body=module.html_atual().replace("<body>",'<body><div style="background:#ffdf9d;color:#392503;padding:12px;text-align:center;font-weight:bold">PILOTO WINDOWS — somente leitura; cadastro, consulta remota e limpeza bloqueados.</div>',1)
            b=body.encode("utf8")
            self.send_response(200);self.send_header("Content-Type","text/html; charset=utf-8")
            self.send_header("Cache-Control","no-store")
            self.send_header("X-Biblio-Motor",module.VERSAO_MOTOR)
            self.send_header("Content-Length",str(len(b)));self.end_headers();self.wfile.write(b)
        def do_GET(self):
            if urllib.parse.urlparse(self.path).path not in GETS:
                self._json({"erro":"Ação indisponível no piloto sem cadastro."},403);return
            super().do_GET()
        def do_POST(self):
            self._json({"erro":"Piloto de leitura: nenhuma alteração ou chamada remota autorizada."},403)
    Pilot.raiz=raiz
    return Pilot

def abrir(motor,raiz,*,abrir_browser=True):
    # Não chama main() original: ele iniciaria monitor de retentativas.
    import importlib
    import sys
    import webbrowser
    sys.path.insert(0,str(motor))
    mod=importlib.import_module("biblio_app_visual")
    mod.svc.inicializar_biblioteca(raiz)
    h=handler_piloto(mod,raiz)
    with ThreadingHTTPServer(("127.0.0.1",0),h) as server:
        url=f"http://127.0.0.1:{server.server_port}/"
        print("PILOTO SOMENTE LEITURA "+url,flush=True)
        if abrir_browser:webbrowser.open(url)
        try:server.serve_forever()
        except KeyboardInterrupt:pass
    return {"estado":"piloto_encerrado"}
