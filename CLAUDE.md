# CLAUDE.md - SAP_Gerente

## Visão Geral

Plugin QGIS para gerenciamento de produção cartográfica do Exército Brasileiro (DSG).
Gerencia atividades, unidades de trabalho, perfis, workflows e integração com SAP backend.

## Stack

- **QGIS 4.0+** / PyQt6 / Python 3
- **REST API** (SAP backend via `requests`)
- **PostgreSQL/PostGIS** (via `psycopg2`)
- **FME** (integração opcional)

## Estrutura do Projeto

```
SAP_Gerente/
├── main.py                  # Entry point do plugin (classFactory)
├── config.py                # Constantes de configuração
├── controllers/
│   └── mToolCtrl.py         # Controller principal (~900 linhas)
├── factories/               # Singletons e factories globais
│   ├── dockDirector.py      # Builder do dock widget
│   └── widgetFactory.py     # Instanciação de dialogs
├── functionsSettings/       # Registro de funções de workflow
├── modules/
│   ├── sap/api/             # Cliente REST do SAP: sapHttp.py (SapHttp, composição), sapHttpCore.py
│   │                        # (sessão, login, helpers _api*) e mixins por domínio (sapGerenciaApi,
│   │                        # sapMetadadosApi, sapCampoApi, sapModoLocalApi, sapOutrasApi; /projeto em sapEstruturaApi,
│   │                        # sapBibliotecaApi, sapPerfisApi e sapDominiosApi)
│   ├── qgis/                # Camada de integração QGIS
│   ├── fme/                 # Integração FME
│   ├── databases/           # Abstração PostgreSQL
│   ├── dsgTools/            # Processing launchers
│   └── utils/               # Mensagens e utilitários
├── widgets/                 # ~160 dialogs (bases em mDialog.py, inputDialog.py e profile*.py)
├── uis/                     # Arquivos Qt Designer (.ui)
└── tests/                   # Testes sem QGIS gráfico (veja "Testes")
```

## Convenções de Código

- **Classes:** `PascalCase` (ex: `LoadWorkUnit`, `ErrorMessageBox`)
- **Métodos:** `camelCase` (ex: `getActivityDataById`, `loadProjects`)
- **Constantes:** `UPPER_SNAKE_CASE` (ex: `SSL_VERIFY`, `TIMEOUT`)
- **Interfaces:** prefixo `I` (ex: `IQgisCtrl`, `IMessage`)
- **Singletons:** sufixo `Singleton` (ex: `LoginSingleton`)
- **Factories:** sufixo `Factory` (ex: `WidgetFactory`)
- **Dialogs gerenciais:** prefixo `M` (ex: `MStyles`, `MRules`), todos herdando de `MDialog`
- **Formulários de entrada:** prefixo `Add`, herdando de `InputDialog`
- **Imports:** absolutos com caminho completo (`from SAP_Gerente.modules...`)
- **Idioma:** português brasileiro em UI, commits e nomes de configuração
- **Sem type hints** nem docstrings extensivas

## Padrões Arquiteturais

- **Factory:** WidgetFactory, MessageFactory, MapFunctionsFactory
- **Singleton:** Login, API clients, Settings (via factories/)
- **Builder:** DockDirector + MDockBuilder para dock widget
- **MVC:** Controllers em controllers/, Views em widgets/
- **Interface contracts:** Classes abstratas com prefixo `I`

## Bases de dialogs (widgets/)

- **`MDialog`** (`mDialog.py`): base única de todos os dialogs gerenciais. Carrega o `.ui`, ordena colunas com widget na célula (`sortWidgetTableWidgetItem.py`), reaplica busca e filtros após ordenar (`hasExtraFilters`/`rowPassesExtraFilters`), mostra o contador no campo de pesquisa e lembra largura e ordenação por tela (`QSettings`).
- **`InputDialog`** (`inputDialog.py`): base única dos formulários. Modo de edição (`activeEditMode`, `setCurrentId`), `clearInput` ao abrir fora da edição e botão Cancelar.
- **Perfis (famílias consolidadas, nomes de classe mantidos):**
  - `profileLotForms.py`: formulários "copiar para outro lote" (`AddProfileLotDialog`; cada um declara `TITULO`, `CRIA` e duas opções).
  - `profileForms.py`: formulários de perfil (`AddProfileSaveDialog` cria/edita; `AddProfileOkDialog` só cria).
  - `profileManagers.py`: telas de lista de perfil (`MProfileBase`: colunas específicas, `GET`, `DELETE`).
  - `profileTables.py`: telas de perfil com tabela editável (`MProfileTableBase`: Colunas Ocultas, Menu, Temas).
- Atenção: os `create*/update*/delete*` dessas bases são chamados por nome (`getattr(self.sap, self.CRIA)`). Ao procurar métodos do `SapHttp` sem uso, considere esses nomes em texto.

## Testes

Não há CI. Os testes rodam no Python do QGIS, sem interface gráfica:

```bash
set QT_QPA_PLATFORM=offscreen
"C:\Program Files\QGIS 4.2.0\bin\python-qgis.bat" tests/smoke_ui.py          # base de dialogs
"C:\Program Files\QGIS 4.2.0\bin\python-qgis.bat" tests/golden_lote.py       # formulários "por lote"
"C:\Program Files\QGIS 4.2.0\bin\python-qgis.bat" tests/golden_forms.py      # formulários de perfil
"C:\Program Files\QGIS 4.2.0\bin\python-qgis.bat" tests/golden_managers.py   # telas de lista de perfil
"C:\Program Files\QGIS 4.2.0\bin\python-qgis.bat" tests/golden_tables.py     # telas de tabela editável
"C:\Program Files\QGIS 4.2.0\bin\python-qgis.bat" tests/golden_perfis.py     # Regras, Estilos e Workflows (tabela editável)
"C:\Program Files\QGIS 4.2.0\bin\python-qgis.bat" tests/golden_ut.py         # Redesenhar, Cortar e Unir Unidade de Trabalho
"C:\Program Files\QGIS 4.2.0\bin\python-qgis.bat" tests/golden_sap.py         # cliente REST (365 cenários)
```

Os `golden_*.py` são testes de "retrato": abrem as telas com um SAP simulado e comparam com o retrato em `tests/golden/*.json`. Ao mudar uma tela de propósito, rode com `--record` depois de revisar as diferenças. Há ainda `test_edicao_metadado.py` `test_fila_grupo.py` `test_dock.py` (painel lateral) `test_novo_lote.py` (Novo Lote rápido: escala pelo MI, processo de criação, retomada e tela) e `test_novas_rotas.py` (Situação do Lote, Resumo de Produção, último login/perfil em Permissões, edição de palavra-chave/responsável e limpeza de logs; fluxos de tela com SAP simulado).

## Comandos Úteis

```bash
# Setup de dev (Windows)
.dev/setup_dev_windows.bat

# Ver mudanças
git diff

# Branch viva (QGIS 4 / Qt6): é daqui que se ramifica
git checkout qgis4

# Branch antiga (QGIS 3 / PyQt5), congelada
git checkout master
```

## Git

- **Branch viva:** `qgis4` (QGIS 4 / Qt6). Todo trabalho novo sai daqui.
- **`master`:** congelado na 1.31.6 (PyQt5, último commit 2026-02-26). Não corrija bugs nele: parte do que está lá já foi consertado na `qgis4`.
- **Commits:** em português, com referência a versão (ex: "1.31.6 - alteração fluxo")
- **Sem CI/CD.** Os testes de `tests/` rodam à mão (veja "Testes"). O núcleo do wizard (`modules/sap/wizard/`) é escrito sem Qt e sem HTTP justamente para poder ser exercitado fora do QGIS.

## Pontos de Atenção

- `mToolCtrl.py` e o cliente `SapHttp` (em `modules/sap/api/`) são o coração do plugin. Para um endpoint novo, ponha o método no mixin do domínio (`/projeto` em `sapEstruturaApi.py`, `sapBibliotecaApi.py`, `sapPerfisApi.py` ou `sapDominiosApi.py`; `/gerencia` em `sapGerenciaApi.py` etc.) usando `_apiGet/_apiCreate/_apiUpdate/_apiDelete`
- SSL verification está desabilitado (`SSL_VERIFY=False`)
- O plugin suporta modo local (SAP Local) para operação offline
- Widget factory cria dialogs dinamicamente — verificar `widgetFactory.py` ao adicionar novos
- Novo dialog gerencial: herde de `MDialog`; novo formulário: herde de `InputDialog`; novo perfil: veja as famílias `profile*.py` antes de copiar uma tela existente
- `functionsSettings.py` registra todas as funções de workflow — atualizar ao criar novas

## Painel lateral

Os grupos e a ordem das ferramentas de cada aba ficam em `factories/dockOrganizacao.py` (`ORGANIZACAO`). Ferramenta nova registrada no `DockDirector` deve ser incluída ali; sem isso ela aparece no fim, em "Outras" (o `tests/test_dock.py` falha se faltar).

## Novo Lote (rápido)

Ferramenta ao lado do Novo Lote (guiado), que continua como era (cinco telas). Tela única (`widgets/novoLoteRapido.py`): linha de produção, lista de MI (a escala sai do MI/INOM), nome do lote, projeto e banco de edição; o resto usa padrões em "Opções avançadas" (bloco 1, CQ Revisão/Correção, UT = folha/9, EPSG 4674, todas as subfases da linha, perfis do lote mais novo da linha). A criação fica em `modules/sap/wizard/novoLoteProcesso.py` (sem Qt, retomável: depois de uma falha, repetir continua do passo que parou) e as regras puras em `modules/sap/wizard/novoLoteRapidoState.py`. Num SAP limpo o projeto novo leva o nome do lote.
