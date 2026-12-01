"""Executa preparação, validação e análise exploratória de uma sessão LMU."""
import argparse
from datetime import datetime, timezone
import hashlib
from importlib.metadata import version
import json
from pathlib import Path
import subprocess
import sys
import os
import tempfile

ROOT = Path(__file__).resolve().parent
SRC = ROOT / 'src' / 'telemetria_lmu'
sys.path.insert(0, str(ROOT / 'src'))


class PipelineError(ValueError):
    """Falha de uma etapa, com diagnóstico para consulta na interface."""
    def __init__(self, message, details=''):
        super().__init__(message)
        self.details = details


def configurar_sessao(bases, modelo, destino, sha256_banco):
    """Resolve voltas e referência sem alterar a configuração histórica."""
    import pandas as pd
    from telemetria_lmu.gerar_graficos_exploratorios import grade_comum
    resumo = pd.read_csv(bases / 'resumo_voltas.csv')
    aptas = resumo.loc[resumo.apta_para_analise].sort_values(['tempo_oficial_s', 'volta'])
    if aptas.empty:
        raise PipelineError('Nenhuma volta completa e sem interrupções foi aprovada.')
    config = json.loads(modelo.read_text(encoding='utf-8'))
    comum = grade_comum(pd.read_parquet(bases / 'voltas_alinhadas.parquet'))
    limites = config['trechos']
    grade = comum.loc[comum.distancia_m.between(limites[0]['inicio_m'], limites[-1]['fim_m']), 'distancia_m']
    if grade.empty or grade.min() >= limites[0]['fim_m'] or grade.max() <= limites[-1]['inicio_m']:
        raise PipelineError('As voltas aprovadas não cobrem as nove regiões de análise.')
    limites[0]['inicio_m'], limites[-1]['fim_m'] = float(grade.min()), float(grade.max())
    config['voltas'] = sorted(int(v) for v in aptas.volta)
    config['referencia'] = int(aptas.volta.iloc[0])
    config['sha256_banco'] = sha256_banco
    config['regioes_cautela'] = [r for r in config.get('regioes_cautela', [])
                                if r.get('sha256_banco') == sha256_banco]
    destino.write_text(json.dumps(config, indent=2, ensure_ascii=False), encoding='utf-8')
    return destino


def executar_pipeline(banco, saida, *, trechos=None, selecao_automatica=False,
                     gerar_png=True, passo_m=5., limite_gap_s=.03, progresso=None):
    """Coordena os scripts existentes e retorna as pastas produzidas."""
    banco, saida = Path(banco).resolve(), Path(saida).resolve()
    if not banco.is_file():
        raise PipelineError('Arquivo de telemetria não encontrado.')
    if saida.exists():
        raise PipelineError('Escolha uma pasta nova para os resultados do pipeline.')
    if trechos and not Path(trechos).is_file():
        raise PipelineError('Configuração dos trechos não encontrada.')
    agora = datetime.now(timezone.utc)
    with banco.open('rb') as stream:
        digest = hashlib.file_digest(stream, 'sha256').hexdigest()
    bases, graficos = saida / 'bases', saida / 'graficos'

    def informar(mensagem):
        if progresso:
            progresso(mensagem)

    def etapa(rotulo, script, *parametros):
        informar(rotulo)
        result = subprocess.run([sys.executable, str(SRC / script), *map(str, parametros)],
            capture_output=True, text=True, encoding='utf-8', errors='replace',
            env={**os.environ, 'PYTHONIOENCODING':'utf-8'},
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0)
        if result.returncode:
            raise PipelineError(f'Falha ao {rotulo.lower()}.', (result.stdout + '\n' + result.stderr).strip())

    etapa('Preparar sinais e selecionar voltas', 'prepare_telemetry.py', banco, '--saida', bases,
          '--passo-m', passo_m, '--limite-gap-s', limite_gap_s)
    etapa('Validar o alinhamento espacial', 'validar_alinhamento.py', bases)
    if trechos:
        trechos = Path(trechos).resolve()
        if selecao_automatica:
            informar('Definir referência e intervalo comum')
            trechos = configurar_sessao(bases, trechos, saida / 'config_sessao.json', digest)
        etapa('Calcular tempos e características por trecho', 'extrair_caracteristicas.py',
              '--dados', bases, '--config', trechos, '--saida', saida / 'tabelas')
    if gerar_png:
        etapa('Gerar gráficos exploratórios', 'gerar_graficos_exploratorios.py', '--dados', bases, '--saida', graficos)
    manifesto = {
        'inicio_utc': agora.isoformat(), 'banco': banco.name, 'sha256_banco': digest,
        'parametros': {'passo_m': passo_m, 'limite_gap_s': limite_gap_s},
        'python': sys.version.split()[0],
        'dependencias': {nome: version(nome) for nome in ('duckdb', 'pandas', 'numpy', 'pyarrow', 'matplotlib')},
        'bases': 'bases', 'graficos': 'graficos' if gerar_png else None,
    }
    if trechos:
        manifesto.update(tabelas='tabelas', sha256_config_trechos=hashlib.sha256(trechos.read_bytes()).hexdigest())
    (saida / 'manifesto.json').write_text(json.dumps(manifesto, indent=2, ensure_ascii=False), encoding='utf-8')
    return bases, saida / 'tabelas', trechos


def processar_upload(upload, progresso=None):
    """Usa um arquivo temporário para DuckDB e mantém só o resultado em memória."""
    from telemetria_lmu.dashboard.data import load_session
    with tempfile.TemporaryDirectory(prefix='lmu_sessao_') as temporary:
        root = Path(temporary).resolve()
        banco = root / 'entrada.duckdb'
        banco.write_bytes(upload.getbuffer())
        bases, tabelas, config = executar_pipeline(banco, root / 'resultado',
            trechos=ROOT / 'config/trechos_bahrain_outer_sessoes_v1.json',
            selecao_automatica=True, gerar_png=False, progresso=progresso)
        if progresso:
            progresso('Carregar a dashboard')
        session = load_session(bases, tabelas, config)
        session.source_name = upload.name
        return session


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('banco', type=Path, help='Arquivo DuckDB exportado pelo LMU')
    parser.add_argument('--saida', type=Path, help='Pasta nova para os resultados')
    parser.add_argument('--passo-m', type=float, default=5)
    parser.add_argument('--limite-gap-s', type=float, default=.03)
    parser.add_argument('--trechos', type=Path, help='JSON de limites fixos para extrair tempos e características')
    parser.add_argument('--selecao-automatica', action='store_true', help='Resolve voltas e referência da sessão')
    args = parser.parse_args()
    agora = datetime.now(timezone.utc)
    saida = (args.saida or ROOT / 'data' / 'processed' / agora.strftime('%Y%m%dT%H%M%S%fZ')).resolve()
    try:
        executar_pipeline(args.banco, saida, trechos=args.trechos, selecao_automatica=args.selecao_automatica,
                          passo_m=args.passo_m, limite_gap_s=args.limite_gap_s, progresso=print)
    except PipelineError as exc:
        parser.exit(1, f'{exc}\n{exc.details}\n')
    print(f'Pipeline concluído: {saida}')


if __name__ == '__main__':
    main()
