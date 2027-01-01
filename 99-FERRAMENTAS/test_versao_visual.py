"""Identificação da versão efetivamente carregada, sem abrir sockets."""
import json
import unittest
from unittest.mock import Mock, patch
import biblio_app_visual as app


class VersaoVisualTest(unittest.TestCase):
    def test_tela_exibe_versao_e_motor_sem_dependencia_de_rede(self):
        pagina = app.html_atual()
        self.assertIn("v" + app.VERSAO_APP, pagina)
        self.assertIn("Motor ativo: " + app.VERSAO_MOTOR, pagina)
        self.assertIn("position:sticky", pagina)
        self.assertNotIn("__BIBLIO_VERSAO_", pagina)

    def test_saude_identifica_versao_do_servidor(self):
        handler = object.__new__(app.Handler)
        handler.path = "/api/health"
        handler._json = Mock()
        with patch.object(app.svc.JOBS, "ultimo", return_value=None):
            handler.do_GET()
        dados = handler._json.call_args.args[0]
        self.assertEqual(app.VERSAO_APP, dados["versao_app"])
        self.assertEqual(app.VERSAO_MOTOR, dados["versao_motor"])
        self.assertEqual(16, len(dados["versao_motor"]))

    def test_console_recupera_ultimo_job_sem_id(self):
        handler = object.__new__(app.Handler)
        handler.path = "/api/job"
        handler._json = Mock()
        job = Mock()
        job.como_dict.return_value = {"id": "teste", "estado": "rodando"}
        with patch.object(app.svc.JOBS, "ultimo", return_value=job):
            handler.do_GET()
        handler._json.assert_called_once_with({"id": "teste", "estado": "rodando"})
        handler._json.reset_mock()
        with patch.object(app.svc.JOBS, "ultimo", return_value=None):
            handler.do_GET()
        handler._json.assert_called_once_with({"id": None})

    def test_ciclo_e_console_disponiveis_na_interface(self):
        pagina = app.html_atual()
        self.assertIn("processar lote automaticamente", pagina)
        self.assertIn("Só preparar (sem cadastro)", pagina)
        self.assertIn("Só outros documentos", pagina)
        self.assertIn("setInterval(atualizarJob, 1200)", pagina)
        self.assertIn("await api('/api/job')", pagina)


if __name__ == "__main__":
    unittest.main()
