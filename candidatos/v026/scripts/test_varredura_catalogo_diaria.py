import unittest
from datetime import datetime
import varredura_catalogo_diaria as v
class AgendaTest(unittest.TestCase):
    def test_aguarda_6h_e_retorna_depois(self):
        d=lambda dia,h:datetime(2027,1,dia,h).astimezone()
        cfg={"limpeza_incremental":True}
        aud={"quando":d(1,7).timestamp(),"lotes":[{"pendentes":1}]}
        self.assertFalse(v.due(cfg,aud,d(1,8).timestamp(),d(2,5)))
        self.assertTrue(v.due(cfg,aud,d(1,8).timestamp(),d(2,6)))
        self.assertTrue(v.due(cfg,aud,d(1,8).timestamp(),d(2,12)))
        aud["quando"]=d(2,7).timestamp()
        self.assertFalse(v.due(cfg,aud,d(2,8).timestamp(),d(2,12)))
    def test_sem_alteracoes_ou_pausado_nao_consulta(self):
        d=lambda dia,h:datetime(2027,1,dia,h).astimezone()
        au={"quando":d(1,7).timestamp(),"lotes":[{"pendentes":0}]}
        self.assertFalse(v.due({"limpeza_incremental":True},au,d(1,6).timestamp(),d(2,6)))
        self.assertFalse(v.due({"limpeza_incremental":False},au,d(1,8).timestamp(),d(2,6)))
if __name__=="__main__":unittest.main()
