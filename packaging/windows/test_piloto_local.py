"""O piloto de interface não executa ações do servidor operacional."""
import unittest
from types import SimpleNamespace
from piloto_local import handler_piloto

class Original:
    def do_GET(self): self.events.append(("original",self.path))
    def do_POST(self): self.events.append(("original-post",self.path))
    def _json(self,data,status=200): self.events.append(("json",status))

class PilotTests(unittest.TestCase):
    def setUp(self):
        self.cls=handler_piloto(SimpleNamespace(Handler=Original),"isolado")
        self.h=self.cls();self.h.events=[]
    def test_remote_get_denied(self):
        for path in ("/api/via-expressa?acao=listar","/api/claude","/api/consulta-relatorio","/outro"):
            self.h.path=path;self.h.do_GET()
        self.assertEqual(self.h.events,[("json",403)]*4)
    def test_every_post_denied(self):
        for path in ("/api/health","/api/via-expressa","/api/action","/api/claude"):
            self.h.path=path;self.h.do_POST()
        self.assertEqual(self.h.events,[("json",403)]*4)
    def test_local_gets(self):
        for path in ("/","/api/health","/api/status","/api/job?id=teste"):
            self.h.path=path;self.h.do_GET()
        self.assertEqual(self.h.events,[("original",p) for p in ("/","/api/health","/api/status","/api/job?id=teste")])
        self.assertEqual(self.h.raiz,"isolado")
