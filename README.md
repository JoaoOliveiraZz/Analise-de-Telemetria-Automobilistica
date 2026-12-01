# Análise de telemetria do Le Mans Ultimate

Pipeline em Python para transformar uma sessão DuckDB do simulador em bases auditadas, gráficos comparáveis por distância e tabelas de tempos e características por trecho. O estágio atual cobre pré-processamento e análise exploratória do estudo piloto.

```text
repositorio/
├── executar_pipeline.py       # Entrada única: prepara, valida e gera gráficos
├── iniciar_interface.py       # Inicia o painel local no navegador
├── app.py                     # Coordenação dos componentes da interface
├── requirements.txt           # Dependências diretas e versões
├── requirements-interface.txt # Dependências opcionais do painel
├── src/telemetria_lmu/         # Processamento, qualidade e análise
│   └── dashboard/             # Leitura auditada, figuras, componentes e tema
├── data/raw/                  # Exportações DuckDB locais, ignoradas pelo Git
├── data/processed/            # Saídas por execução, ignoradas pelo Git
└── docs/metodologia.md        # Critérios, produtos e limites do estudo piloto
```

## Execução local

Use Python 3.12 e uma exportação DuckDB do Le Mans Ultimate. Execute na raiz do repositório. No PowerShell:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe executar_pipeline.py "data/raw/sessao.duckdb"
```

Coloque sua exportação em `data/raw/` ou passe o caminho do banco já existente. No Linux ou macOS, use `python3.12` para criar o ambiente e `.venv/bin/python` para executar os comandos. O banco é aberto somente para leitura.

Cada execução bem-sucedida gera uma pasta em `data/processed/` com `bases/`, `graficos/` e `manifesto.json`. O manifesto registra o hash SHA-256 da entrada, os parâmetros e as versões usadas. `--saida` permite indicar outra pasta nova. Os padrões são grade de 5 m e interrupção para intervalos superiores a 0,03 s no GPS Time.

O diagnóstico de sincronização é uma auditoria complementar, independente da geração dos gráficos de desempenho:

```powershell
.\.venv\Scripts\python.exe src/telemetria_lmu/diagnosticar_sincronizacao.py "data/raw/sessao.duckdb" --saida data/processed/diagnostico
```

O diagnóstico verifica a gravação inteira para investigar sua qualidade. A comparação de desempenho usa somente as voltas aprovadas pelo filtro. Veja os [critérios e resultados do estudo piloto](docs/metodologia.md).

As comparações seguem o [método v1](docs/metodo_comparacao.md): referência fixa, mesmo intervalo comum entre todas as voltas e delta acumulado zerado no início. Os testes de suporte espacial podem ser executados com `python -m unittest discover -s tests` no ambiente do projeto.

Os [nove trechos fixos e as definições das características](docs/trechos.md) estão na configuração `config/trechos_bahrain_outer_v1.json`, específica das voltas 8, 11, 12 e 13 desta sessão. Para extrair as tabelas de uma base já preparada:

```powershell
.\.venv\Scripts\python.exe src/telemetria_lmu/extrair_caracteristicas.py --dados data/processed/EXECUCAO/bases --saida data/processed/tabelas_trechos
```

Para incluí-las na execução completa, acrescente `--trechos config/trechos_bahrain_outer_v1.json` ao comando do pipeline. A extração rejeita seleções de voltas ou suportes espaciais incompatíveis; outras sessões exigem configuração própria. A saída contém CSV, uma cópia CSV com separadores brasileiros para Excel, Parquet e um manifesto com hashes das entradas, configuração e script. Use uma pasta de saída nova a cada execução.

O repositório versiona código e documentação. As gravações, os Parquets, os relatórios e gráficos gerados, o ambiente virtual e os materiais acadêmicos de entrega permanecem fora do versionamento.

## Interface exploratória

O protótipo usa Streamlit e Plotly. A aplicação inicia com indicadores, filtros e áreas de gráficos vazios. O painel processa uma sessão por vez, localmente, sem envio das bases a um serviço externo.

Clique em **Selecionar sessões** no menu lateral para abrir o modal. Arraste um arquivo `.duckdb` ou use **Upload** para abrir o explorador (até 1 GB). **Concluir seleção** inicia preparação, seleção das voltas, validação espacial e extração de características. O andamento aparece na tela e, ao concluir, os gráficos são preenchidos. Uma nova seleção substitui a anterior ao confirmar. Fechar o modal sem concluir preserva a análise atual. **Limpar seleção** remove o arquivo e os resultados da interface.

O coordenador existente `executar_pipeline.py` é reutilizado pela interface. O DuckDB e suas saídas ficam em uma pasta temporária, descartada depois da leitura; o resultado é mantido na memória da sessão do navegador, sem histórico permanente. Filtrar voltas e trechos reutiliza esse resultado, sem executar o pipeline novamente. A interface gera as figuras interativas diretamente, dispensando a exportação de PNGs durante o upload.

Os critérios de qualidade permanecem os mesmos. As voltas aprovadas e os motivos de exclusão podem ser consultados na interface. A referência é a volta aprovada de menor tempo oficial (empate resolvido pelo número da volta). Com uma única volta aprovada, seus sinais continuam disponíveis e o panorama informa a ausência de comparação. Arquivos inválidos ou sem voltas aprovadas deixam os gráficos vazios, com diagnóstico, sem manter dados de outra sessão.

Na raiz do repositório, com o ambiente virtual ativo:

```powershell
python -m pip install -r requirements-interface.txt
python iniciar_interface.py
```

Neste workspace, que possui o ambiente virtual na pasta acima do repositório, também é possível executar a partir da raiz do workspace:

```powershell
.\.venv\Scripts\python.exe repositorio\iniciar_interface.py
```

O navegador abre em `http://127.0.0.1:8501`. Use `--sem-abrir` para iniciar somente o servidor e Ctrl+C no terminal para encerrá-lo. `--porta` permite escolher outra porta. O servidor escuta apenas no computador local.

A aplicação não carrega automaticamente a coleta anterior nem usa os caminhos de bases processadas para preencher o painel inicial. O modelo `config/trechos_bahrain_outer_sessoes_v1.json` preserva os nove trechos de Bahrain, com voltas e referência resolvidas a cada execução. Somente as bordas externas são recortadas ao suporte comum disponível, sem extrapolação. Sessões que não cobrem as nove regiões são recusadas com diagnóstico. A ressalva de 720–755 m só é aplicada quando o hash do banco corresponde à coleta em que foi investigada. A configuração histórica `trechos_bahrain_outer_v1.json` permanece preservada.

`executar_pipeline.py` coordena o processamento, mantém a execução por terminal e expõe funções para a interface. `dashboard/data.py` concentra leitura e cálculo; `charts.py`, as figuras Plotly; `components.py`, as seções, os filtros e o modal; `theme.py` e `.streamlit/config.toml`, a aparência. `app.py` mantém o resultado e executa somente os uploads pendentes.

Os componentes comparativos aceitam números variáveis de voltas, cores dinâmicas e alternância entre delta local e acumulado. A origem do acumulado é o início comum resolvido na execução, e não um ponto presumido.

Execute `python -m unittest discover -s tests` para verificar o método, a extração e a interface. Os testes cobrem upload, preenchimento da dashboard, filtros sem reprocessamento, limpeza, falhas e sessão com uma volta. Os testes de integração com o banco original e uma cópia renumerada são executados quando a coleta original está disponível em `data/raw/`; em outros checkouts são ignorados. As demais verificações utilizam dados sintéticos exclusivos dos testes.

Para usar a seleção automática de voltas e referência também pelo terminal:

```powershell
python executar_pipeline.py data/raw/sessao.duckdb --trechos config/trechos_bahrain_outer_sessoes_v1.json --selecao-automatica
```
