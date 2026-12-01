"""Verificações de contrato, figuras e interação do protótipo Streamlit."""
from contextlib import contextmanager
import hashlib
import io
import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
import shutil
from unittest.mock import patch

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
sys.path.insert(0, str(ROOT))
from telemetria_lmu.dashboard.data import DataContractError, delta_curve, load_session

HAS_UI = bool(importlib.util.find_spec('streamlit') and importlib.util.find_spec('plotly'))


@contextmanager
def fixture():
    """Sessão sintética restrita aos testes, sem dependência de gravações locais."""
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        config = {'versao':'teste','data_definicao':'2026-11-24','voltas':[8,11,12,13],
            'referencia':13,'regioes_cautela':[], 'trechos':[
                {'id':'T01','nome':'Primeiro','inicio_m':5,'fim_m':10},
                {'id':'T02','nome':'Segundo','inicio_m':10,'fim_m':15}]}
        aligned, native, features = [], [], []
        for lap, factor in [(8,1.3),(11,1.2),(12,1.1),(13,1.)]:
            for i,d in enumerate([5.,10.,15.]):
                aligned.append({'volta':lap,'distancia_m':d,'tempo_relativo_s':i*factor})
                for field,val in [('distancia',d),('velocidade',100+i),('freio',0),('acelerador',100)]:
                    native.append({'volta':lap,'variavel':field,'tempo_relativo_s':i*factor,
                                   'ts':i*factor,'valor':val})
            for t in config['trechos']:
                features.append({'volta':lap,'trecho':t['id'],'nome_trecho':t['nome'],
                    'inicio_m':t['inicio_m'],'fim_m':t['fim_m'],'cautela_distancia':False,
                    'tempo_trecho_s':factor,'delta_trecho_s':factor-1,'volta_referencia':13,
                    'velocidade_entrada_kmh':100.,'velocidade_minima_kmh':100.,'velocidade_saida_kmh':102.,
                    'tempo_freio_aplicado_s':0.,'tempo_freio_forte_s':0.,
                    'tempo_acelerador_maximo_s':factor,'inicio_frenagem_m':np.nan})
        pd.DataFrame(aligned).to_parquet(root/'voltas_alinhadas.parquet')
        pd.DataFrame(native).to_parquet(root/'amostras_nativas.parquet')
        pd.DataFrame(features).to_parquet(root/'caracteristicas_por_trecho.parquet')
        pd.DataFrame([{'volta':v,'apta_para_analise':True,'volta_completa':True,'interrupcoes':0,'tempo_oficial_s':3.}
                      for v in config['voltas']]).to_csv(root/'resumo_voltas.csv',index=False)
        (root/'config.json').write_text(json.dumps(config),encoding='utf-8')
        manifest = {'configuracao':config,'sha256':{name:hashlib.sha256((root/name).read_bytes()).hexdigest()
                    for name in ['voltas_alinhadas.parquet','amostras_nativas.parquet','resumo_voltas.csv']}}
        (root/'manifesto_trechos.json').write_text(json.dumps(manifest),encoding='utf-8')
        yield root


class InterfaceDataTest(unittest.TestCase):
    def test_selecao_automatica_resolve_referencia_e_recorta_apenas_bordas(self):
        from executar_pipeline import configurar_sessao
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            pd.DataFrame([{'volta':v,'distancia_m':d,'tempo_relativo_s':d/50}
                          for v in [2,4] for d in range(10,3496,5)]).to_parquet(root/'voltas_alinhadas.parquet')
            pd.DataFrame({'volta':[2,4],'apta_para_analise':[True,True],'tempo_oficial_s':[75,74]}).to_csv(root/'resumo_voltas.csv',index=False)
            config = configurar_sessao(root,ROOT/'config/trechos_bahrain_outer_sessoes_v1.json',root/'resolvida.json','nova-coleta')
            result = json.loads(config.read_text(encoding='utf-8'))
            self.assertEqual(result['voltas'],[2,4])
            self.assertEqual(result['referencia'],4)
            self.assertEqual(result['trechos'][0]['inicio_m'],10)
            self.assertEqual(result['trechos'][-1]['fim_m'],3495)
            self.assertEqual(result['trechos'][1]['inicio_m'],500)
            self.assertEqual(result['regioes_cautela'],[])

    def test_upload_invalido_produz_erro_de_pipeline(self):
        from executar_pipeline import processar_upload,PipelineError
        upload = io.BytesIO(b'isto nao e um banco DuckDB')
        upload.name = 'invalido.duckdb'
        with self.assertRaises(PipelineError) as error:
            processar_upload(upload)
        self.assertTrue(error.exception.details)

    def test_delta_local_e_acumulado_preservam_as_origens(self):
        with fixture() as root:
            s = load_session(root,root,root/'config.json')
            accumulated = delta_curve(s,8,s.segment('T02'))
            local = delta_curve(s,8,s.segment('T02'),local=True)
            self.assertAlmostEqual(accumulated.delta_s.iloc[0],.3)
            self.assertAlmostEqual(local.delta_s.iloc[0],0)
            self.assertAlmostEqual(local.delta_s.iloc[-1],.3)

    def test_rejeita_bases_de_outra_extracao(self):
        with fixture() as root:
            p = root/'resumo_voltas.csv'
            p.write_text(p.read_text()+'\n',encoding='utf-8')
            with self.assertRaises(DataContractError):
                load_session(root,root,root/'config.json')

    def test_rejeita_delta_adulterado_na_tabela(self):
        with fixture() as root:
            p = root/'caracteristicas_por_trecho.parquet'
            f = pd.read_parquet(p)
            f.loc[0,'delta_trecho_s'] = 99
            f.to_parquet(p)
            with self.assertRaises(DataContractError):
                load_session(root,root,root/'config.json')


@unittest.skipUnless(HAS_UI, 'Instale requirements-interface.txt para testar a interface.')
class InterfaceUITest(unittest.TestCase):
    def test_mapa_mantem_a_mesma_escala_ao_filtrar_voltas(self):
        from telemetria_lmu.dashboard.charts import heatmap
        with fixture() as root:
            s = load_session(root,root,root/'config.json')
            all_laps = heatmap(s,[8,11,12]).data[0]
            filtered = heatmap(s,[12]).data[0]
            self.assertEqual(all_laps.zmax,filtered.zmax)
            self.assertEqual(filtered.zmin,-filtered.zmax)

    def test_pedais_preservam_degraus_nativos(self):
        from telemetria_lmu.dashboard.charts import telemetry
        with fixture() as root:
            s = load_session(root,root,root/'config.json')
            fig = telemetry(s,[12,13],s.segment('T02'),True)
            self.assertEqual(fig.data[1].line.shape,'hv')
            self.assertEqual(fig.data[2].line.shape,'hv')
            self.assertAlmostEqual(fig.data[3].y[0],0)

    def test_filtros_e_estado_vazio_sem_erros(self):
        from streamlit.testing.v1 import AppTest
        with fixture() as root, patch.dict(os.environ,{'LMU_BASES':str(root),'LMU_TABELAS':str(root),'LMU_CONFIG':str(root/'config.json')}):
            # Componentes comparativos preservados para a futura ligação ao pipeline.
            script = '''
import os
from pathlib import Path
from telemetria_lmu.dashboard.data import load_session
from telemetria_lmu.dashboard.components import sidebar, header, overview, segment_detail
s = load_session(Path(os.environ['LMU_BASES']), Path(os.environ['LMU_TABELAS']), Path(os.environ['LMU_CONFIG']))
target, segment, visible = sidebar(s)
header(s, target)
overview(s, target, visible)
segment_detail(s, target, segment)
'''
            app = AppTest.from_string(script,default_timeout=30).run()
            self.assertFalse(app.exception)
            app.selectbox(key='target_lap').set_value(8).run()
            self.assertFalse(app.exception)
            self.assertEqual(app.metric[1].value,'+0,600 s')
            app.selectbox(key='segment').set_value('T01').run()
            app.toggle(key='all_laps_detail').set_value(True).run()
            app.radio(key='delta_origin').set_value('Início do intervalo comum').run()
            self.assertFalse(app.exception)
            app.multiselect(key='visible_laps').set_value([]).run()
            self.assertFalse(app.exception)
            self.assertTrue(any('Selecione ao menos' in el.value for el in app.info))

    def test_aplicacao_inicia_vazia_sem_carregar_bases_antigas(self):
        from streamlit.testing.v1 import AppTest
        with patch('telemetria_lmu.dashboard.data.load_session',side_effect=AssertionError('Não deve ler dados')):
            app = AppTest.from_file(str(ROOT/'app.py'),default_timeout=30).run()
            self.assertFalse(app.exception)
            self.assertEqual([m.value for m in app.metric],['—']*4)
            self.assertTrue(all(widget.disabled for widget in app.selectbox))
            self.assertTrue(app.multiselect[0].disabled)
            self.assertEqual(len(app.get('plotly_chart')),0)
            self.assertFalse(app.dataframe)

    def test_modal_processa_um_arquivo_sem_reexecutar_ao_filtrar(self):
        from streamlit.testing.v1 import AppTest
        with fixture() as root:
            session = load_session(root,root,root/'config.json')
        with patch('executar_pipeline.processar_upload', return_value=session) as process:
            app = AppTest.from_file(str(ROOT/'app.py'),default_timeout=30).run()
            app.button(key='select_sessions').click().run()
            self.assertFalse(app.exception)
            self.assertFalse(app.file_uploader[0].accept_multiple_files)
            self.assertTrue(app.button(key='confirm_sessions').disabled)
            app.file_uploader(key='session_files').set_value(('sessao.duckdb',b'arquivo de teste','application/octet-stream')).run()
            self.assertFalse(app.exception)
            app.button(key='confirm_sessions').click().run()
            self.assertFalse(app.exception)
            self.assertEqual(app.dataframe[0].value['Arquivo'].tolist(),['sessao.duckdb'])
            self.assertEqual(len(app.session_state['selected_sessions']),1)
            self.assertEqual(app.metric[1].value,'+0,600 s')
            self.assertGreater(len(app.get('plotly_chart')),0)
            process.assert_called_once()
            app.selectbox(key='target_lap').set_value(11).run()
            app.run()
            process.assert_called_once()
            app.button(key='clear_sessions').click().run()
            self.assertFalse(app.exception)
            self.assertFalse(app.dataframe)
            self.assertEqual(app.session_state['selected_sessions'],[])
            self.assertEqual([m.value for m in app.metric],['—']*4)

    def test_erro_na_troca_de_arquivo_nao_mantem_graficos_anteriores(self):
        from streamlit.testing.v1 import AppTest
        from executar_pipeline import PipelineError
        with fixture() as root:
            session = load_session(root,root,root/'config.json')
        with patch('executar_pipeline.processar_upload',side_effect=[session,PipelineError('Arquivo inválido')]):
            app = AppTest.from_file(str(ROOT/'app.py'),default_timeout=30).run()
            for name in ['correto.duckdb','invalido.duckdb']:
                app.button(key='select_sessions').click().run()
                app.file_uploader(key='session_files').set_value((name,b'teste','application/octet-stream')).run()
                app.button(key='confirm_sessions').click().run()
                self.assertFalse(app.exception)
            self.assertTrue(app.error)
            self.assertIsNone(app.session_state['active_session'])
            self.assertEqual(len(app.get('plotly_chart')),0)
            self.assertEqual([m.value for m in app.metric],['—']*4)

    def test_uma_unica_volta_mostra_sinais_sem_comparacao_falsa(self):
        from streamlit.testing.v1 import AppTest
        with fixture() as root:
            session = load_session(root,root,root/'config.json')
        for field in ['aligned','native','features','summary','quality']:
            frame = getattr(session,field)
            setattr(session,field,frame.loc[frame.volta==13].copy())
        session.config['voltas'] = [13]
        with patch('executar_pipeline.processar_upload',return_value=session):
            app = AppTest.from_file(str(ROOT/'app.py'),default_timeout=30).run()
            app.button(key='select_sessions').click().run()
            app.file_uploader(key='session_files').set_value(('unica.duckdb',b'teste','application/octet-stream')).run()
            app.button(key='confirm_sessions').click().run()
            self.assertFalse(app.exception)
            self.assertTrue(any('Apenas uma volta' in el.value for el in app.info))
            self.assertEqual(app.selectbox(key='target_lap').value,13)


RAW = ROOT/'data/raw/Bahrain International Circuit_P_2026-10-09T22_05_49Z.duckdb'


@unittest.skipUnless(RAW.is_file(), 'Integração opcional: requer a coleta original local, ignorada pelo Git.')
class PipelineIntegrationTest(unittest.TestCase):
    def test_upload_reproduz_resultados_originais(self):
        from executar_pipeline import processar_upload
        upload = io.BytesIO(RAW.read_bytes())
        upload.name = 'sessao_original.duckdb'
        steps = []
        session = processar_upload(upload,steps.append)
        self.assertEqual(session.laps,[8,11,12,13])
        self.assertEqual(session.reference,13)
        self.assertEqual(len(session.features),36)
        np.testing.assert_allclose(session.features.groupby('volta').delta_trecho_s.sum(),
                                   [2.2562655256656,.5337361172445,.2277150972732,0],rtol=0,atol=1e-8)
        self.assertTrue(session.features.loc[session.features.trecho=='T02','cautela_distancia'].all())
        self.assertEqual(steps[-1],'Carregar a dashboard')

    def test_outros_numeros_de_volta_e_outra_origem_nao_herdam_cautela(self):
        import duckdb
        from executar_pipeline import processar_upload
        from telemetria_lmu.dashboard.charts import accumulated,telemetry,speeds
        with tempfile.TemporaryDirectory() as tmp:
            copy = Path(tmp)/'renumerada.duckdb'
            shutil.copyfile(RAW,copy)
            with duckdb.connect(str(copy)) as con:
                con.execute('UPDATE "Lap" SET value = value + 100')
            upload = io.BytesIO(copy.read_bytes())
            upload.name = copy.name
            session = processar_upload(upload)
        self.assertEqual(session.laps,[108,111,112,113])
        self.assertEqual(session.reference,113)
        self.assertFalse(session.features.cautela_distancia.any())
        self.assertEqual(len(accumulated(session,[108,111,112],108).data),3)
        self.assertEqual(len(telemetry(session,[108,113],session.segment('T02'),True).data),8)
        self.assertEqual(len(speeds(session,[108,113],session.segment('T02')).data),2)


if __name__ == '__main__':
    unittest.main()
