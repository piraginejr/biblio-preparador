import hashlib
import json
import pathlib
import shutil
import tempfile
import unittest
from unittest.mock import Mock, patch
import consultar_claude as ia
import via_expressa as via
import via_expressa_envio as fluxo
import via_expressa_limpeza as limpeza

class CadeiaModelosTest(unittest.TestCase):
    def test_lista_real_tsv_prioriza_modelos_diretos(self):
        txt = """gemini-4-hydrogen-low\tGemini Hydrogen (Low)
claude-opus-5-5-high\tClaude Opus 5.5 (High)
gemini-4-neon-xhigh\tGemini Neon (XHigh)
claude-opus-5-5-medium\tClaude Opus 5.5 (Medium)
gemini-4-carbon-high\tGemini Carbon
claude-sonnet-5-5-high\tClaude Sonnet
gemini-helium-high\tGemini Helium
gemini-pro-orchestrator\tOrchestrator
garbage line
"""
        r=ia.interpretar_modelos(txt)
        self.assertEqual(r['modelos'],['claude-opus-5-5-high','claude-opus-5-5-medium',
            'gemini-4-neon-xhigh','gemini-4-carbon-high','claude-sonnet-5-5-high','gemini-helium-high','gemini-4-hydrogen-low'])
        self.assertEqual(r['outros'],['gemini-pro-orchestrator'])

    def test_cadeia_para_na_primeira_resposta_e_preserva_tentativas(self):
        modelos=['claude-opus-5-5-high','gemini-4-neon-high','claude-sonnet-5-5-high']
        with patch.object(ia,'status',return_value={'ativo':True,'cadeia_reserva':True}), \
             patch.object(ia,'lista_modelos',return_value={'modelos':modelos}), \
             patch.object(ia,'_analisar_modelo',side_effect=[
                 {'estado':'falha','tipo_falha':'cota','nova_consulta':True},
                 {'estado':'revisão assistida','modelo':modelos[1],'nova_consulta':True}]) as p:
            r=ia.analisar('pdf',[])
        self.assertEqual(p.call_count,2)
        self.assertEqual(r['modelo'],modelos[1])
        self.assertEqual(len(r['tentativas_modelos']),2)

    def test_sem_autenticacao_nao_prossegue(self):
        with patch.object(ia,'status',return_value={'ativo':True,'cadeia_reserva':True}), \
             patch.object(ia,'lista_modelos',return_value={'modelos':['claude-opus-5-5-high','gemini-4-neon-high']}), \
             patch.object(ia,'_analisar_modelo',return_value={'estado':'falha','tipo_falha':'autenticacao'}) as p:
            ia.analisar('pdf',[])
        self.assertEqual(p.call_count,1)

    def test_retentativa_nao_esconde_cota_nem_repete_sucesso(self):
        a=fluxo.registrar_resultado_ia({}, {'estado':'falha','tipo_falha':'cota'},agora=100)
        self.assertEqual(fluxo.politica_ia(a,agora=101)['estado'],'aguardar')
        self.assertEqual(fluxo.politica_ia(a,agora=3701)['estado'],'retentar')
        b=fluxo.registrar_resultado_ia(a,{'estado':'revisão assistida'},agora=3701)
        self.assertEqual(len(b['historico_tentativas']),1)
        self.assertEqual(fluxo.politica_ia(b,agora=999999)['estado'],'analisada')

class LimpezaDriveTest(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory(); self.addCleanup(t.cleanup)
        self.raiz=pathlib.Path(t.name)/'livros'; self.raiz.mkdir()
        self.origem='drive:Lotes/Lote_01'; self.cat='drive:Catalogo'
        self.pdf=b'%PDF-1.7 fixture original'
        self.sha=hashlib.sha256(self.pdf).hexdigest()
        self.ref={'caminho_relativo':'antigo.pdf','sha256':self.sha,'tamanho_bytes':len(self.pdf),'drive_id':'obj-1'}
        self.manifesto=json.dumps({'itens':[{'tombo_id':'T1','pdf':self.ref}]}).encode()
        self.ms=hashlib.sha256(self.manifesto).hexdigest()
        self.arquivos={'antigo.pdf':self.pdf, via.MANIFESTO:self.manifesto}
        self.catalogo=Mock(origem=self.cat)
        self.catalogo.candidatos_por_prova.return_value=['123/antigo_123.pdf']
        self.catalogo.sha256.return_value=self.sha
        fluxo.salvar(fluxo.controle_lote(self.raiz,self.origem)/'validacao.json',
                     {'manifesto_sha256':self.ms,'revisao_confirmada':True})
        fluxo.salvar(self.raiz/'_controle'/'envios-api.json',
                     {'envios':{self.sha:{'estado':'cadastrado','id_remoto':'123','sha256':self.sha}}})
        self.operacoes=[]
        self.patcher=patch.object(via,'executar_rclone',side_effect=self.executar)
        self.patcher.start();self.addCleanup(self.patcher.stop)

    def executar(self, acao,*args,prazo):
        self.operacoes.append((acao,args))
        if acao=='listremotes':return b'drive: drive\n'
        if acao=='lsjson':
            if '--stat' in args:
                return json.dumps({'ID':'obj-1','Size':len(self.pdf),'ModTime':'2027-01-01T12:00:00Z'}).encode()
            return json.dumps([{'Path':k,'Size':len(v),'ID':'obj-1' if k=='antigo.pdf' else 'obj-x',
                 'ModTime':'2027-01-01T12:00:00Z'} for k,v in self.arquivos.items()]).encode()
        if acao=='cat':
            return self.arquivos[args[-1].split(self.origem+'/')[-1]]
        if acao=='copy':
            lista=pathlib.Path(args[args.index('--files-from-raw')+1]).read_text().splitlines()
            for rel in lista:
                arq=pathlib.Path(args[-1])/rel;arq.parent.mkdir(parents=True,exist_ok=True)
                arq.write_bytes(self.arquivos[rel])
            return b''
        if acao=='copyto':
            self.assertIn('--immutable',args)
            rel=args[-1].split(self.origem+'/')[-1]
            b=pathlib.Path(args[-2]).read_bytes()
            if rel in self.arquivos:self.assertEqual(self.arquivos[rel],b)
            self.arquivos[rel]=b
            return b''
        if acao=='deletefile':
            self.assertIn('--drive-use-trash=true',args)
            self.assertIn(str(via.caminho_recibo_limpeza('T1',self.sha)),self.arquivos)
            del self.arquivos[args[-1].split(self.origem+'/')[-1]]
            return b''
        raise AssertionError((acao,args))

    def previa(self):
        return limpeza.conferir_lote(self.raiz,self.origem,self.catalogo)

    def test_incremental_reutiliza_prova_mas_execucao_reconfere(self):
        p=self.previa();self.assertEqual(p['copias_identicas'],1)
        self.catalogo.sha256.reset_mock()
        p=self.previa();self.assertEqual(p['reutilizadas'],1)
        self.catalogo.sha256.assert_not_called()
        self.catalogo.sha256.return_value='0'*64
        hist=limpeza.executar_lote_drive(self.raiz,self.origem,
            limpeza.status_lote(self.raiz,self.origem)['sha'],self.catalogo)
        self.assertEqual(hist['movimentos']['T1']['estado'],'mantido')
        self.assertIn('antigo.pdf',self.arquivos)
        self.assertFalse(any(x[0]=='deletefile' for x in self.operacoes))

    def test_somente_pdf_apos_recibo_e_ambas_provas(self):
        self.previa()
        sha=limpeza.status_lote(self.raiz,self.origem)['sha']
        r=limpeza.executar_lote_drive(self.raiz,self.origem,sha,self.catalogo)
        self.assertEqual(r['movimentos']['T1']['estado'],'movido_lixeira_confirmado')
        self.assertNotIn('antigo.pdf',self.arquivos)
        self.assertIn(via.MANIFESTO,self.arquivos)
        self.assertEqual(limpeza.status_lote(self.raiz,self.origem)['movidos'],1)
        self.assertEqual(self.previa()['copias_identicas'],1)
        self.assertEqual(self.previa()['arquivados'][0]['sha256'],self.sha)
        self.assertEqual(sum(x[0]=='deletefile' for x in self.operacoes),1)

    def test_manifesto_alterado_bloqueia_tudo(self):
        self.previa();sha=limpeza.status_lote(self.raiz,self.origem)['sha']
        self.arquivos[via.MANIFESTO]=b'{}'
        with self.assertRaises(ValueError):
            limpeza.executar_lote_drive(self.raiz,self.origem,sha,self.catalogo)
        self.assertIn('antigo.pdf',self.arquivos)
        self.assertFalse(any(x[0]=='deletefile' for x in self.operacoes))

    def test_ausencia_no_catalogo_nunca_libera(self):
        self.catalogo.sha256.return_value='0'*64
        self.assertEqual(self.previa()['copias_identicas'],0)
        self.assertIn('antigo.pdf',self.arquivos)

    def test_catalogo_plano_nome_alterado_com_id_exato(self):
        with tempfile.TemporaryDirectory() as td:
            base=pathlib.Path(td).resolve()
            (base/'antigo_123.pdf').write_bytes(self.pdf)
            (base/'antigo_1234.pdf').write_bytes(self.pdf)
            cat=limpeza.CatalogoBackup(self.raiz,str(base))
            self.assertEqual(cat.candidatos_por_prova('123',len(self.pdf)),['antigo_123.pdf'])

class AgendamentoTest(unittest.TestCase):
    def test_varredura_automatica_so_le_e_respeita_pausa(self):
        import biblio_app_visual as app
        with tempfile.TemporaryDirectory() as td:
            raiz=pathlib.Path(td)
            cfg=fluxo.pasta_controle(raiz)/"origem.json"
            fluxo.salvar(cfg,{"limpeza_incremental":True,"limpeza_proxima_em":0,
                              "limpeza_base":"drive:Lotes","limpeza_catalogo":"drive:Catalogo"})
            with patch.object(app.svc.JOBS,"ultimo",return_value=None),                  patch.object(app.svc.JOBS,"iniciar") as iniciar:
                self.assertTrue(app.executar_varredura_incremental(raiz,agora=100000))
                cmd=iniciar.call_args.args[1][0].comando
                self.assertIn("conferir_todos_lotes",cmd)
                self.assertNotIn("executar_lote_drive",cmd)
                self.assertFalse(app.executar_varredura_incremental(raiz,agora=100001))
                self.assertEqual(iniciar.call_count,1)

if __name__=='__main__':unittest.main()
