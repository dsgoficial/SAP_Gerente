# -*- coding: utf-8 -*-
# Fumaça do SAP Gerente com o versionamento: o QGIS 4 real, sem interface,
# monta o painel (`factories/dockDirector.py`) contra o servidor FALSO
# (`servidor_falso.py`), abre CADA ação registrando exceção, e roda os cenários
# da integração do versionamento. Grava um JSON com o resultado e o registro de
# todas as chamadas HTTP, que o `conferir_chamadas.py` confere contra o
# roteador do servidor Node.
#
# Uso (QGIS 4, sem interface):
#   QT_QPA_PLATFORM=offscreen <python-qgis do QGIS 4> fumaca_painel.py \
#       --saida <arquivo.json> [--plugin <pasta SAP_Gerente a testar>]
#
# `--plugin` aponta OUTRA cópia do plugin (um worktree do HEAD, por exemplo)
# para provar que os cenários REPROVAM o estado anterior. A pasta tem de se
# chamar `SAP_Gerente`, porque o plugin se importa pelo nome do pacote.
#
# Nada aqui toca sistema real: o servidor é local e fictício, o perfil do QGIS é
# uma pasta temporária e as caixas de mensagem são interceptadas.

import argparse
import json
import os
import re
import sys
import tempfile
import time
import traceback

AQUI = os.path.dirname(os.path.abspath(__file__))
PLUGIN_PADRAO = os.path.abspath(os.path.join(AQUI, '..', '..'))


def argumentos():
    p = argparse.ArgumentParser()
    p.add_argument('--saida', required=True)
    p.add_argument('--plugin', default=PLUGIN_PADRAO)
    return p.parse_args()


ARGS = argumentos()
PLUGIN = os.path.abspath(ARGS.plugin)
if os.path.basename(PLUGIN) != 'SAP_Gerente':
    sys.exit('--plugin tem de ser uma pasta chamada SAP_Gerente')

# Perfil do QGIS descartável: a fumaça não escreve no perfil de quem a roda.
PERFIL = tempfile.mkdtemp(prefix='fumaca_sap_gerente_')
os.environ['QGIS_CUSTOM_CONFIG_PATH'] = PERFIL
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

sys.path.insert(0, AQUI)
sys.path.insert(0, os.path.dirname(PLUGIN))

from qgis.core import QgsApplication  # noqa: E402

APP = QgsApplication([], False)
APP.initQgis()
# `processing` mora nos plugins de núcleo do QGIS.
sys.path.append(os.path.join(QgsApplication.pkgDataPath(), 'python', 'plugins'))

from unittest import mock  # noqa: E402
from qgis.PyQt import QtCore, QtWidgets  # noqa: E402
from qgis import gui  # noqa: E402
import qgis.utils  # noqa: E402

import servidor_falso  # noqa: E402


class IfaceFalso:
    # O bastante do `iface` para o plugin montar o painel sem a janela do QGIS.
    def __init__(self):
        self._janela = QtWidgets.QMainWindow()
        self._canvas = gui.QgsMapCanvas()

    def mainWindow(self):
        return self._janela

    def mapCanvas(self):
        return self._canvas

    def firstRightStandardMenu(self):
        if '_menuAjuda' not in self.__dict__:
            self._menuAjuda = self._janela.menuBar().addMenu('Ajuda')
        return self._menuAjuda

    def __getattr__(self, nome):
        return mock.MagicMock(name='iface.' + nome)


qgis.utils.iface = IfaceFalso()

# Caixas de mensagem e diálogos modais: registrados, nunca bloqueiam.
MENSAGENS = []


def _caixa(tipo):
    def mostrar(parent, title, text, *args, **kwargs):
        MENSAGENS.append({'tipo': tipo, 'titulo': title, 'texto': text})
        if tipo == 'question':
            return QtWidgets.QMessageBox.StandardButton.Yes
        return QtWidgets.QMessageBox.StandardButton.Ok
    return staticmethod(mostrar)


for _tipo in ('critical', 'information', 'warning', 'question'):
    setattr(QtWidgets.QMessageBox, _tipo, _caixa(_tipo))

RESPOSTA_INPUT = {'texto': 'Motivo de teste: clone criado por engano', 'ok': True}
QtWidgets.QInputDialog.getMultiLineText = staticmethod(
    lambda *a, **k: (RESPOSTA_INPUT['texto'], RESPOSTA_INPUT['ok'])
)
QtWidgets.QInputDialog.getText = staticmethod(
    lambda *a, **k: (RESPOSTA_INPUT['texto'], RESPOSTA_INPUT['ok'])
)

from SAP_Gerente.modules.qgis.qgisCtrl import QgisCtrl  # noqa: E402
from SAP_Gerente.modules.sap.api import sapHttp as moduloSapHttp  # noqa: E402
from SAP_Gerente.modules.sap.api.sapHttp import SapHttp  # noqa: E402
from SAP_Gerente.controllers.mToolCtrl import MToolCtrl  # noqa: E402
from SAP_Gerente.factories.dockDirector import DockDirector  # noqa: E402
from SAP_Gerente.factories.mDockBuilder import MDockBuilder  # noqa: E402

try:
    from SAP_Gerente.widgets import versionamento as moduloVersionamento
except ImportError:
    moduloVersionamento = None

# O diálogo da perda (2.13.0: o do SAP Operador, copiado em `modules/versionamento`) não
# abre na fumaça: decide pelo RESPOSTA_INPUT, como as caixas de texto.
try:
    from SAP_Gerente.modules.versionamento import painel as _painelVersionamento
    _painelVersionamento.set_loss_decider(
        lambda dados, acao: RESPOSTA_INPUT['texto'] if RESPOSTA_INPUT['ok'] else None)
except ImportError:
    pass


def esperar(condicao, teto=15.0):
    fim = time.time() + teto
    while time.time() < fim:
        APP.processEvents()
        if condicao():
            return True
        time.sleep(0.01)
    APP.processEvents()
    return condicao()


def textos(tipo=None, desde=0):
    return [m['texto'] for m in MENSAGENS[desde:] if tipo is None or m['tipo'] == tipo]


SERVIDOR, ESTADO, BASE = servidor_falso.iniciar()


def cenario_falso(**valores):
    import requests
    requests.post(BASE + '/__cenario', json=valores, timeout=5)


def chamadas(metodo=None, prefixo='', desde=0):
    with ESTADO.lock:
        lista = list(ESTADO.chamadas[desde:])
    return [
        c for c in lista
        if (metodo is None or c['metodo'] == metodo) and c['caminho'].startswith(prefixo)
    ]


qgisCtrl = QgisCtrl()
sap = SapHttp(qgis=qgisCtrl)
sap.setServer(BASE)
sap.setToken('token-falso')
controller = MToolCtrl(qgis=qgisCtrl, sapCtrl=sap)
builder = MDockBuilder()
DockDirector().constructSapMDock(builder, controller, qgisCtrl, sap)
dock = builder.getResult()
controller.dockSap = dock

# Camadas de acompanhamento (provedor `sapacompanhamento`, 2.5.0): a sessão do
# plugin, como o `initGui` a registra. O temporizador de 10 s é lido aqui e
# depois alongado, para o delta dos cenários sair só do tique que eles chamam.
try:
    from SAP_Gerente.modules import acompanhamento as moduloAcompanhamento
except ImportError:
    moduloAcompanhamento = None


def _registrarAcompanhamento():
    if moduloAcompanhamento is None:
        return None, None
    agendador = moduloAcompanhamento.registrar(
        servidor=sap.getServer, token=sap.getToken, reautenticar=lambda: False)
    intervalo = agendador.intervalo()
    agendador._temporizador.setInterval(3600 * 1000)
    agendador.tratado.connect(lambda idCamada, saida: TRATADOS.append((idCamada, saida)))
    return agendador, intervalo


TRATADOS = []
AGENDADOR, INTERVALO_INICIAL = _registrarAcompanhamento()

RESULTADO = {'acoes': {}, 'cenarios': [], 'mensagens_ao_abrir': {}}

# --- 1. Abrir cada ação do painel --------------------------------------------
for nome in list(dock.widgets):
    inicio = len(MENSAGENS)
    try:
        widget = dock.widgets[nome]()
        widget.show()
        APP.processEvents()
        widget.close()
        APP.processEvents()
        RESULTADO['acoes'][nome] = 'ok'
    except Exception:
        RESULTADO['acoes'][nome] = traceback.format_exc(limit=4)
    erros = textos('critical', inicio)
    if erros:
        RESULTADO['mensagens_ao_abrir'][nome] = erros

# --- 2. Cenários da integração ------------------------------------------------
CENARIOS = []


def cenario(funcao):
    CENARIOS.append(funcao)
    return funcao


def abrir(nome):
    if nome not in dock.widgets:
        raise AssertionError('a ação "{0}" não está no painel'.format(nome))
    widget = dock.widgets[nome]()
    widget.show()
    APP.processEvents()
    return widget


def itens(combo):
    return [(combo.itemText(i), combo.itemData(i)) for i in range(combo.count())]


@cenario
def item1_combos_gerar_ut_so_base_versionada():
    """Gerar UT (simples e avançado) lista SÓ a base versionada (tipo 4), com rótulo, e nunca os tipos 1 a 3 que o servidor 3.37.0 ainda devolve."""
    vistos = []
    for nome in ('Gerar Unidades de Trabalho', 'Gerar Unidades de Trabalho Avançado'):
        w = abrir(nome)
        lista = itens(w.databasesCb)
        w.close()
        ids = [d for _, d in lista if d not in ('', None)]
        assert ids == [4], '{0}: esperado só o dado de produção 4, veio {1}'.format(nome, lista)
        rotulo = [t for t, d in lista if d == 4][0]
        assert 'Base versionada' in rotulo and 'base-edgv-1' in rotulo, '{0}: rótulo do tipo 4 = {1!r}'.format(nome, rotulo)
        vistos.append(rotulo)
    return 'só o tipo 4 nos dois combos: {0}'.format(vistos[0])


@cenario
def item2_bases_versionadas_so_repo():
    """O cadastro do dado de produção não tem tipo a escolher nem IP/porta/banco: só o repo_id (lista do serviço), e grava o tipo 4 fixo."""
    from SAP_Gerente.widgets.addProductionDataForm import AddProductionDataForm
    desde = len(ESTADO.chamadas)
    form = AddProductionDataForm(controller, sap, qgisCtrl)
    form.show()
    APP.processEvents()
    sobras = [n for n in ('typeProductionDataCb', 'ipDBLe', 'portDBLe', 'nameDBLe') if hasattr(form, n)]
    assert not sobras, 'o cadastro ainda tem campo dos tipos 1 a 3: {0}'.format(sobras)
    assert form.repoCb.isVisible(), 'o campo do repo_id não aparece'
    repos = [form.repoCb.itemData(i) for i in range(form.repoCb.count())]
    assert repos == ['base-edgv-1'], 'lista de bases do serviço: {0}'.format(repos)
    form.repoCb.setCurrentIndex(0)
    form.okBtn.click()
    APP.processEvents()
    posts = chamadas('POST', '/api/producao/dado_producao', desde)
    assert posts, 'não gravou o dado de produção'
    corpo = posts[-1]['corpo']
    # Sem o tipo desde 2026-12-05: o servidor grava o 4 e recusa a chave.
    assert corpo == {'dado_producao': [{'configuracao_producao': 'base-edgv-1'}]}, corpo
    assert not chamadas('GET', '/api/producao/tipo_dado_producao', desde), 'leu o domínio de tipos'
    return 'corpo {0}'.format(corpo)


@cenario
def item2_sem_acesso_a_lista_digita_repo():
    """Se o repasse recusa GET /repos (403), o repo_id é digitado e nenhuma caixa de erro aparece."""
    from SAP_Gerente.widgets.addProductionDataForm import AddProductionDataForm
    cenario_falso(reposProibido=True)
    try:
        inicio = len(MENSAGENS)
        desde = len(ESTADO.chamadas)
        form = AddProductionDataForm(controller, sap, qgisCtrl)
        form.show()
        APP.processEvents()
        assert form.repoCb.count() == 0, 'lista deveria vir vazia'
        assert not textos('critical', inicio), 'caixa de erro: {0}'.format(textos('critical', inicio))
        form.repoCb.setEditText('base-digitada')
        form.okBtn.click()
        APP.processEvents()
        corpo = chamadas('POST', '/api/producao/dado_producao', desde)[-1]['corpo']
        assert corpo['dado_producao'][0]['configuracao_producao'] == 'base-digitada', corpo
        form.close()
    finally:
        cenario_falso(reposProibido=False)
    return 'digitado e gravado'


CONEXAO_PG_SALVA = 'pg_salva_fumaca'


def _salvarConexaoPostgres(salvar):
    # Uma conexão PostgreSQL salva no QGIS, com usuário e senha gravados: a
    # 2.3.0 a listava no "Importar Camadas" como banco de produção. O endereço
    # é local e a porta recusa na hora (nenhuma tela pode ficar esperando).
    settings = QtCore.QSettings()
    if not salvar:
        settings.remove('PostgreSQL/connections/{0}'.format(CONEXAO_PG_SALVA))
        return
    prefixo = 'PostgreSQL/connections/{0}/'.format(CONEXAO_PG_SALVA)
    for chave, valor in (('host', '127.0.0.1'), ('port', '1'), ('database', 'banco_producao_ficticio'),
                         ('username', 'usuario_ficticio'), ('password', 'senha-ficticia'),
                         ('savePassword', 'true'), ('saveUsername', 'true')):
        settings.setValue(prefixo + chave, valor)


@cenario
def item3_importar_camadas_so_base_versionada():
    """Importar Camadas lista SÓ a base versionada (nem as conexões PostgreSQL salvas no QGIS), lê os datasets do repositório (schema.nome), sem PostGIS, e importa."""
    _salvarConexaoPostgres(True)
    try:
        w = abrir('Importar Camadas')
    finally:
        _salvarConexaoPostgres(False)
    textosCombo = [t for t, _ in itens(w.databasesCb)]
    assert not any(CONEXAO_PG_SALVA in t for t in textosCombo), \
        'listou a conexão PostgreSQL salva: {0}'.format(textosCombo)
    assert textosCombo[1:] and all('Base versionada' in t for t in textosCombo[1:]), \
        'o combo tem o que não é base versionada: {0}'.format(textosCombo)
    alvo = [i for i in range(w.databasesCb.count()) if 'Base versionada' in w.databasesCb.itemText(i)]
    desde = len(ESTADO.chamadas)
    with mock.patch('psycopg2.connect') as pg:
        w.databasesCb.setCurrentIndex(alvo[0])
        APP.processEvents()
        assert not pg.called, 'abriu conexão PostGIS para a base versionada'
    linhas = [w.getRowData(i) for i in range(w.tableWidget.rowCount())]
    pares = sorted((l['schema'], l['nome']) for l in linhas)
    assert pares == [('edgv', 'cobter_area_construida_a'), ('edgv', 'elemnat_curva_nivel_l')], pares
    lidos = chamadas('GET', '/api/versionamento/servico/repos/base-edgv-1/datasets', desde)
    assert lidos, 'não leu os datasets pelo repasse'
    w.tableWidget.cellWidget(0, 0).layout().itemAt(0).widget().setChecked(True)
    nomeMarcado = w.getRowData(0)['nome']
    w.saveTable()
    APP.processEvents()
    posts = chamadas('POST', '/api/producao/configuracao/camadas', desde)
    assert posts and posts[-1]['corpo'] == {'camadas': [{'nome': nomeMarcado, 'schema': 'edgv'}]}, posts
    w.close()
    return 'importada {0}'.format(nomeMarcado)


@cenario
def item3_import_layers_nao_quebra_depois_de_gravar():
    """Defeito antigo: `mToolCtrl.importLayers` quebrava DEPOIS de gravar (fábrica devolvia None)."""
    desde = len(ESTADO.chamadas)
    resposta = controller.importLayers([{'nome': 'teste_p', 'schema': 'edgv'}])
    assert chamadas('POST', '/api/producao/configuracao/camadas', desde), 'não gravou'
    return 'devolveu {0!r}'.format(resposta)


def _esperarTarefa(widget, jobId):
    assert esperar(lambda: 'succeeded' in widget.statusLb.text(), 20), \
        'a tarefa {0} não terminou: {1!r}'.format(jobId, widget.statusLb.text())


@cenario
def item4_versionar_lote_com_progresso_sem_travar():
    """Versionar Lote: POST com dado_producao_id, 202 com job_id, progresso por QgsTask sem travar."""
    if moduloVersionamento is not None:
        moduloVersionamento.VersionamentoJobTask.INTERVALO = 0.3
    w = abrir('Versionar Lote')
    w.lotesCb.setCurrentIndex(w.lotesCb.findData(10))
    w.basesCb.setCurrentIndex(w.basesCb.findData(4))
    desde = len(ESTADO.chamadas)
    t0 = time.time()
    w.okBtn.click()
    duracaoClique = time.time() - t0
    posts = chamadas('POST', '/api/versionamento/lote/', desde)
    assert posts and posts[-1]['caminho'] == '/api/versionamento/lote/10', posts
    assert posts[-1]['corpo'] == {'dado_producao_id': 4}, posts[-1]['corpo']
    tiques = {'n': 0}
    relogio = QtCore.QTimer()
    relogio.timeout.connect(lambda: tiques.__setitem__('n', tiques['n'] + 1))
    relogio.start(20)
    vistos = set()

    def progresso():
        vistos.add(w.statusLb.text())
        return 'succeeded' in w.statusLb.text()
    assert esperar(progresso, 20), 'a tarefa não terminou: {0!r}'.format(w.statusLb.text())
    relogio.stop()
    leituras = chamadas('GET', '/api/versionamento/servico/jobs/job-lote-10', desde)
    assert len(leituras) >= 3, 'leu a tarefa {0} vezes'.format(len(leituras))
    assert any('running' in v for v in vistos), 'o progresso intermediário não apareceu: {0}'.format(vistos)
    assert duracaoClique < 0.5, 'o clique travou a interface por {0:.2f} s'.format(duracaoClique)
    assert tiques['n'] >= 10, 'o laço de eventos não girou durante a tarefa ({0} tiques)'.format(tiques['n'])
    w.close()
    return 'clique {0:.3f} s, {1} leituras, {2} tiques'.format(duracaoClique, len(leituras), tiques['n'])


@cenario
def item4_acompanhar_e_descartar():
    """Acompanhar Versionamento: lista (o clone do lote e o da atividade, filho dele; sem a coluna Bloco desde a 2.6.0), acompanha a tarefa e descarta com motivo."""
    w = abrir('Acompanhar Versionamento')
    assert w.tabela.rowCount() == 2, 'linhas: {0}'.format(w.tabela.rowCount())
    cabecalhos = [w.tabela.horizontalHeaderItem(i).text() for i in range(w.tabela.columnCount())]
    assert 'Bloco' not in cabecalhos, cabecalhos
    colEstado, colTarefa = cabecalhos.index('Estado'), cabecalhos.index('Tarefa')
    estados = [w.tabela.item(i, colEstado).text() for i in range(2)]
    assert estados == ['vivo', 'vivo'], estados
    assert 'running: Copiando feições (20)' == w.tabela.item(0, colTarefa).text(), w.tabela.item(0, colTarefa).text()
    assert 'job-atividade-90' == w.tabela.item(1, colTarefa).text(), w.tabela.item(1, colTarefa).text()
    ESTADO.leiturasJob.pop('job-atividade-90', None)
    w.tabela.selectRow(1)
    desde = len(ESTADO.chamadas)
    w.acompanharBtn.click()
    _esperarTarefa(w, 'job-atividade-90')
    w.tabela.selectRow(1)
    desde = len(ESTADO.chamadas)
    w.descartarBtn.click()
    APP.processEvents()
    posts = chamadas('POST', '/api/versionamento/repositorio/', desde)
    assert posts and posts[-1]['caminho'] == '/api/versionamento/repositorio/2/descartar', posts
    assert posts[-1]['corpo'] == {'motivo': RESPOSTA_INPUT['texto']}, posts[-1]['corpo']
    w.close()
    return 'descartado com motivo'


@cenario
def modelo_acompanhar_coluna_e_atualizar_lote():
    """"Acompanhar Versionamento" (2.11.0, obra "o motor de versionamento versiona o modelo", fase 1): a coluna Modelo diz a revisão de cada repositório e, no atrasado, a do pai, em vermelho e com o que fazer; a base em dia não leva selo; a última publicação aparece só para ver; "Atualizar modelo do lote" simula (nada muda), mostra o que muda, confirma e aplica, e o lote sobe; com perda, pede o motivo e o manda em aceitar_perda. Reprova a 2.10.0 (sem a coluna, sem o botão e sem a leitura da base)."""
    if moduloVersionamento is not None:
        moduloVersionamento.VersionamentoJobTask.INTERVALO = 0.2
    ESTADO.revBase, ESTADO.revLote, ESTADO.revAtividade, ESTADO.perdasModelo = 2, 1, 1, 0
    ESTADO.atualizacoesModelo = {}
    desde = len(ESTADO.chamadas)
    w = abrir('Acompanhar Versionamento')
    cabecalhos = [w.tabela.horizontalHeaderItem(i).text() for i in range(w.tabela.columnCount())]
    assert 'Modelo' in cabecalhos, cabecalhos
    col = cabecalhos.index('Modelo')
    linhas = {w.tabela.item(i, 2).text(): w.tabela.item(i, col) for i in range(w.tabela.rowCount())}
    assert linhas['lote-10'].text() == 'r1, atrasado: pai em r2', linhas['lote-10'].text()
    # O atraso é só do lote (chefe, 2026-12-12, P7): a atividade na revisão do lote está em
    # dia, com a nota discreta e SEM a cor de alerta, mesmo com o lote atrás da base.
    assert linhas['atividade-90'].text() == 'r1, em dia com o lote (lote atrás da base)', linhas['atividade-90'].text()
    assert 'atrasado' not in linhas['atividade-90'].text().lower(), linhas['atividade-90'].text()
    assert linhas['atividade-90'].toolTip() == 'O lote está atrás da base; o gerente atualiza o lote.', linhas['atividade-90'].toolTip()
    assert linhas['atividade-90'].foreground().color().name() != '#a23434', linhas['atividade-90'].foreground().color().name()
    assert 'gerente' in linhas['lote-10'].toolTip(), linhas['lote-10'].toolTip()
    assert linhas['lote-10'].foreground().color().name() == '#a23434', linhas['lote-10'].foreground().color().name()
    assert chamadas('GET', '/api/versionamento/modelo/base/4', desde), 'não leu a revisão da base'
    texto = w.modeloLb.text()
    assert 'Base em r2, EDGV Topo 2.0 0.21.0.' in texto and 'pedida em 12/12/2026 10:30' in texto and 'SAP web' in texto, texto
    assert 'ATRASADO: lote-10 (lote)' in texto and 'atividade-90' not in texto, texto
    # Simula, confirma (a caixa de pergunta responde Sim) e aplica.
    w.tabela.selectRow([w.tabela.item(i, 2).text() for i in range(w.tabela.rowCount())].index('lote-10'))
    inicio = len(MENSAGENS)
    desde = len(ESTADO.chamadas)
    w.atualizarModeloBtn.click()
    assert esperar(lambda: ESTADO.revLote == 2 and not w.acompanhador.emAndamento(), 20), \
        (ESTADO.revLote, w.statusLb.text(), textos(None, inicio))
    esperar(lambda: any('subiu de r1 para r2' in t for t in textos('information', inicio)), 5)
    posts = chamadas('POST', '/api/versionamento/modelo/lote/', desde)
    assert [p['corpo'] for p in posts] == [{'simular': True, 'aceitar_perda': None, 'dado_producao_id': 4},
                                           {'simular': False, 'aceitar_perda': None, 'dado_producao_id': 4}], posts
    assert all(p['caminho'] == '/api/versionamento/modelo/lote/10/atualizar' for p in posts), posts
    perguntas = textos('question', inicio)
    assert perguntas and 'De r1 para r2 (simulação: nada mudou).' in perguntas[-1] and \
        '1 valor novo de domínio e 1 rótulo de valor trocado' in perguntas[-1], perguntas
    infos = textos('information', inicio)
    assert any('O modelo do lote subiu de r1 para r2' in t and 'Atualizar ou Finalizar' in t for t in infos), infos
    esperar(lambda: w.tabela.rowCount() and 'atrasado' not in w.tabela.item(0, col).text(), 5)
    assert w.tabela.item(0, col).text() == 'r2' and w.tabela.item(1, col).text() == 'r1, atrasado: pai em r2', \
        [w.tabela.item(i, col).text() for i in range(w.tabela.rowCount())]
    # Agora a atividade é que está atrás do PRÓPRIO lote: o selo e a cor de alerta voltam para ela.
    assert w.tabela.item(1, col).foreground().color().name() == '#a23434' and \
        'Atualizar ou Finalizar' in w.tabela.item(1, col).toolTip(), w.tabela.item(1, col).toolTip()
    # Com perda: o motivo vai em aceitar_perda.
    ESTADO.revBase, ESTADO.perdasModelo = 3, 2
    respostaAntes = dict(RESPOSTA_INPUT)
    RESPOSTA_INPUT.update(texto=' A EDGV nova retira o valor do domínio ', ok=True)
    w.atualizar()
    w.tabela.selectRow(0)
    desde = len(ESTADO.chamadas)
    w.atualizarModeloBtn.click()
    assert esperar(lambda: ESTADO.revLote == 3 and not w.acompanhador.emAndamento(), 20), (ESTADO.revLote, w.statusLb.text())
    posts = chamadas('POST', '/api/versionamento/modelo/lote/', desde)
    assert [p['corpo'].get('aceitar_perda') for p in posts] == [None, {'motivo': 'A EDGV nova retira o valor do domínio'}], posts
    w.close()
    RESPOSTA_INPUT.update(respostaAntes)
    ESTADO.revBase, ESTADO.revLote, ESTADO.perdasModelo = 2, 1, 0
    return 'lote de r1 a r2 com confirmação e de r2 a r3 com aceite de perda'


@cenario
def modelo_lote_com_campo_e_classe_novos():
    """"Atualizar modelo do lote" com campo e classe acrescentados (2.12.0, obra "o motor de versionamento versiona o modelo", fase 2): a simulação lista as classes novas, e a subida diz ao gerente que a classe nova chega aos operadores quando ele a cadastra em "Importar Camadas" e a põe na subfase. Reprova a 2.11.0 (a subida diz só a contagem, e o gerente não sabe que a classe nova espera a configuração da subfase)."""
    if moduloVersionamento is not None:
        moduloVersionamento.VersionamentoJobTask.INTERVALO = 0.2
    ESTADO.revBase, ESTADO.revLote, ESTADO.revAtividade, ESTADO.perdasModelo = 2, 1, 1, 0
    ESTADO.atualizacoesModelo = {}
    ESTADO.mudancasModelo = [
        {'kind': 'field_added', 'class': 'cobter_massa_dagua_a', 'field': 'situacao_fisica', 'destructive': False, 'step': None},
        {'kind': 'class_added', 'class': 'infra_nova_p', 'field': None, 'destructive': False, 'step': None}]
    try:
        w = abrir('Acompanhar Versionamento')
        w.tabela.selectRow([w.tabela.item(i, 2).text() for i in range(w.tabela.rowCount())].index('lote-10'))
        inicio = len(MENSAGENS)
        w.atualizarModeloBtn.click()
        assert esperar(lambda: ESTADO.revLote == 2 and not w.acompanhador.emAndamento(), 20), \
            (ESTADO.revLote, w.statusLb.text(), textos(None, inicio))
        esperar(lambda: any('subiu de r1 para r2' in t for t in textos('information', inicio)), 5)
        perguntas = textos('question', inicio)
        assert perguntas and '1 campo novo e 1 classe nova' in perguntas[-1] and 'Classes novas: infra_nova_p.' in perguntas[-1], perguntas
        infos = textos('information', inicio)
        assert any('O modelo do lote subiu de r1 para r2' in t and 'Classe nova no modelo: infra_nova_p.' in t and
                   '"Importar Camadas"' in t and 'subfase' in t for t in infos), infos
        w.close()
    finally:
        ESTADO.mudancasModelo = None
        ESTADO.revBase, ESTADO.revLote, ESTADO.perdasModelo = 2, 1, 0
    return 'classe nova com o que fazer'


@cenario
def modelo_classes_novas_persistentes():
    """"Acompanhar Versionamento" (2.12.0, P10 e P12): a coluna "Classes novas" diz, na linha do lote, a classe do modelo sem camada de subfase e a cadastrada que o lote ainda não recebeu, em vermelho e com o que fazer na dica; a linha da base, no quadro do modelo, diz as classes sem camada; "não se sabe" quando o SAP manda nulo; nada na atividade nem sem pendência. Reprova a 2.11.0 (sem a coluna e sem a linha da base)."""
    ESTADO.revBase, ESTADO.revLote, ESTADO.revAtividade = 2, 2, 2
    ESTADO.classesLote = {'classes_sem_camada': ['edgv.infra_outra_p'], 'classes_a_receber': ['edgv.infra_nova_p']}
    ESTADO.classesBase = ['edgv.infra_outra_p']
    try:
        w = abrir('Acompanhar Versionamento')
        cabecalhos = [w.tabela.horizontalHeaderItem(i).text() for i in range(w.tabela.columnCount())]
        assert 'Classes novas' in cabecalhos, cabecalhos
        col = cabecalhos.index('Classes novas')
        linhas = {w.tabela.item(i, 2).text(): w.tabela.item(i, col) for i in range(w.tabela.rowCount())}
        assert linhas['lote-10'].text() == 'sem camada: edgv.infra_outra_p; a receber: edgv.infra_nova_p', linhas['lote-10'].text()
        assert linhas['lote-10'].foreground().color().name() == '#a23434', linhas['lote-10'].foreground().color().name()
        assert '"Importar Camadas"' in linhas['lote-10'].toolTip() and '"Atualizar modelo do lote"' in linhas['lote-10'].toolTip(), \
            linhas['lote-10'].toolTip()
        assert linhas['atividade-90'].text() == '', linhas['atividade-90'].text()
        assert 'Classes do modelo sem camada de subfase: edgv.infra_outra_p.' in w.modeloLb.text(), w.modeloLb.text()
        # O SAP não sabe (nulo): "não se sabe", sem cor de alerta.
        ESTADO.classesLote = {'classes_sem_camada': None}
        ESTADO.classesBase = None
        w.atualizar()
        linhas = {w.tabela.item(i, 2).text(): w.tabela.item(i, col) for i in range(w.tabela.rowCount())}
        assert linhas['lote-10'].text() == 'não se sabe', linhas['lote-10'].text()
        assert linhas['lote-10'].foreground().color().name() != '#a23434'
        assert 'Classes do modelo' not in w.modeloLb.text(), w.modeloLb.text()
        # Nada pendente: vazio.
        ESTADO.classesLote = {'classes_sem_camada': [], 'classes_a_receber': []}
        w.atualizar()
        linhas = {w.tabela.item(i, 2).text(): w.tabela.item(i, col) for i in range(w.tabela.rowCount())}
        assert linhas['lote-10'].text() == '', linhas['lote-10'].text()
        w.close()
    finally:
        ESTADO.classesLote = None
        ESTADO.classesBase = None
        ESTADO.revBase, ESTADO.revLote, ESTADO.revAtividade = 2, 1, 1
    return 'sem camada e a receber no lote, sem camada na base'


@cenario
def modelo_lote_com_perda_e_perda_aceita():
    """"Atualizar modelo do lote" com perda (2.13.0, obra "o motor de versionamento versiona o modelo", fase 3, roteiro declarado): a simulação mede a perda por classe e os passos do roteiro; o aceite abre o diálogo do SAP Operador (a cópia em `modules/versionamento`) com a medida por classe, o relatório da simulação e o cabeçalho do gerente; não aceitar não aplica nada (só o POST da simulação) e diz que o lote continua na revisão; aceito, o motivo vai em aceitar_perda, e a mensagem diz a perda por classe, o motivo e o recibo. A coluna "Perda aceita" do Acompanhar diz a perda que o operador aceitou, com quem, e a dica com a revisão, a hora de Brasília, o motivo, a classe e o recibo; "não informada" sem a chave (o SAP 3.64.0). Reprova a 2.12.0 (o QInputDialog sem a medida por classe, a mensagem só com a contagem e sem a coluna)."""
    from SAP_Gerente.modules.versionamento import painel as painelVersionamento
    if moduloVersionamento is not None:
        moduloVersionamento.VersionamentoJobTask.INTERVALO = 0.2
    ESTADO.revBase, ESTADO.revLote, ESTADO.revAtividade, ESTADO.perdasModelo = 2, 1, 1, 3
    ESTADO.atualizacoesModelo = {}
    ESTADO.perdasPorClasse = {'edgv.infra_ferrovia_l': 2, 'edgv.cobter_massa_dagua_a': 1}
    ESTADO.passosModelo = [{'index': 0, 'op': 'swap_domain', 'rows_rewritten': 1834, 'losses': 3, 'unintegrated_losses': 3}]
    ESTADO.mudancasModelo = [{'kind': 'domain_swapped', 'class': 'edgv.infra_ferrovia_l', 'field': 'limite_legal',
                              'destructive': True, 'step': 0}]
    ESTADO.perdasAceitas = {'atividade-90': [{'atualizacao_id': 41, 'de': 1, 'para': 2, 'total': 2,
                                              'por_classe': [{'classe': 'edgv.infra_ferrovia_l', 'total': 2}],
                                              'motivo': 'O Sim vai a 9999 pelo roteiro', 'por': 'Cb Silva',
                                              'em': '2026-12-13T05:10:00Z', 'origem': 'atualizar'}]}
    vistos = []
    original = painelVersionamento.ask_loss_acceptance
    decisoes = [None, 'A EDGV nova troca o domínio do limite legal']

    def perguntar(parent, dados, acao='Atualizar', gerente=False, mudou=False, detalhe=None):
        # O diálogo de verdade, com o que o Gerente passou; a decisão vem da lista.
        dialogo = painelVersionamento.LossDialog(parent, dados, acao, gerente, mudou, detalhe)
        vistos.append({'acao': acao, 'gerente': gerente, 'cabeca': dialogo.findChild(QtWidgets.QLabel, 'modelLossHeader').text(),
                       'detalhe': dialogo.detail.text() if not dialogo.detail.isHidden() else '',
                       'tabela': [[dialogo.table.item(r, c).text() for c in range(dialogo.table.columnCount())]
                                  for r in range(dialogo.table.rowCount())]})
        dialogo.close()
        return decisoes.pop(0)
    painelVersionamento.ask_loss_acceptance = perguntar
    try:
        w = abrir('Acompanhar Versionamento')
        cabecalhos = [w.tabela.horizontalHeaderItem(i).text() for i in range(w.tabela.columnCount())]
        assert 'Perda aceita' in cabecalhos, cabecalhos
        col = cabecalhos.index('Perda aceita')
        linhas = {w.tabela.item(i, 2).text(): w.tabela.item(i, col) for i in range(w.tabela.rowCount())}
        assert linhas['atividade-90'].text() == '2 valores, por Cb Silva', linhas['atividade-90'].text()
        dica = linhas['atividade-90'].toolTip()
        assert dica == ('r1 para r2: 2 valores perdidos, aceita por Cb Silva em 13/12/2026 02:10 (edgv.infra_ferrovia_l: 2). '
                        'Motivo: "O Sim vai a 9999 pelo roteiro". Recibo: atualização do modelo nº 41.'), dica
        assert linhas['lote-10'].text() == '', linhas['lote-10'].text()
        # Não aceitar: só a simulação vai ao SAP, e o lote fica.
        w.tabela.selectRow([w.tabela.item(i, 2).text() for i in range(w.tabela.rowCount())].index('lote-10'))
        inicio = len(MENSAGENS)
        desde = len(ESTADO.chamadas)
        w.atualizarModeloBtn.click()
        assert esperar(lambda: vistos and not w.acompanhador.emAndamento(), 20), (w.statusLb.text(), textos(None, inicio))
        esperar(lambda: any('Perda não aceita' in t for t in textos('information', inicio)), 5)
        posts = chamadas('POST', '/api/versionamento/modelo/lote/', desde)
        assert [p['corpo']['simular'] for p in posts] == [True] and ESTADO.revLote == 1, (posts, ESTADO.revLote)
        assert any('Perda não aceita: nada mudou, e o lote lote-10 continua em r1.' in t for t in textos('information', inicio)), \
            textos(None, inicio)
        v = vistos[0]
        assert v['acao'] == 'Atualizar modelo do lote' and v['gerente'], v
        assert v['tabela'] == [['edgv.cobter_massa_dagua_a', '1'], ['edgv.infra_ferrovia_l', '2']], v['tabela']
        assert v['cabeca'].startswith('Nada mudou ainda. 3 valores de edições não integradas do lote se perdem') and \
            'visível ao gerente' not in v['cabeca'], v['cabeca']
        assert 'Perdas por classe na revisão: edgv.cobter_massa_dagua_a: 1; edgv.infra_ferrovia_l: 2.' in v['detalhe'] and \
            'Passos do roteiro: troca de domínio em edgv.infra_ferrovia_l.limite_legal (1834 linhas regravadas, 3 valores perdidos).' \
            in v['detalhe'], v['detalhe']
        # Aceitar: o motivo vai em aceitar_perda, e a mensagem diz a perda, o motivo e o recibo.
        inicio = len(MENSAGENS)
        desde = len(ESTADO.chamadas)
        w.atualizarModeloBtn.click()
        assert esperar(lambda: ESTADO.revLote == 2 and not w.acompanhador.emAndamento(), 20), (ESTADO.revLote, w.statusLb.text())
        esperar(lambda: any('subiu de r1 para r2' in t for t in textos('information', inicio)), 5)
        posts = chamadas('POST', '/api/versionamento/modelo/lote/', desde)
        assert [p['corpo'].get('aceitar_perda') for p in posts] == [None, {'motivo': 'A EDGV nova troca o domínio do limite legal'}], posts
        aplicada = max(ESTADO.atualizacoesModelo)
        infos = textos('information', inicio)
        assert any('Perda aceita: 3 valores (edgv.cobter_massa_dagua_a: 1; edgv.infra_ferrovia_l: 2), com o motivo '
                   '"A EDGV nova troca o domínio do limite legal". Recibo: atualização do modelo nº {0};'.format(aplicada) in t
                   for t in infos), infos
        # O SAP 3.64.0, sem a chave: "não informada".
        ESTADO.perdasAceitas = None
        w.atualizar()
        linhas = {w.tabela.item(i, 2).text(): w.tabela.item(i, col) for i in range(w.tabela.rowCount())}
        assert linhas['atividade-90'].text() == 'não informada', linhas['atividade-90'].text()
        w.close()
    finally:
        painelVersionamento.ask_loss_acceptance = original
        ESTADO.perdasPorClasse = None
        ESTADO.passosModelo = None
        ESTADO.mudancasModelo = None
        ESTADO.perdasAceitas = None
        ESTADO.revBase, ESTADO.revLote, ESTADO.perdasModelo = 2, 1, 0
    return 'perda medida por classe, não aceita e aceita com recibo; coluna Perda aceita'


def _dialogoDaPerda(vistos, decisoes):
    # Troca `painel.ask_loss_acceptance` por uma que monta o diálogo de verdade com o que o
    # Gerente passou, lê o que ele mostra e decide pela lista (None: "Não aceitar").
    from SAP_Gerente.modules.versionamento import painel as painelVersionamento
    original = painelVersionamento.ask_loss_acceptance

    def texto(dialogo, nome):
        w = getattr(dialogo, nome, None)
        return w.text() if w is not None and not w.isHidden() else ''

    def perguntar(parent, dados, acao='Atualizar', gerente=False, mudou=False, detalhe=None):
        # Roda dentro de um slot do Qt: exceção aqui derruba o QGIS (o PyQt6 aborta), e
        # por isso o que falha vira registro, e a decisão volta assim mesmo.
        visto = {'acao': acao, 'gerente': gerente, 'mudou': mudou}
        try:
            dialogo = painelVersionamento.LossDialog(parent, dados, acao, gerente, mudou, detalhe)
            amostra = getattr(dialogo, 'sample', None)
            visto.update({'cabeca': dialogo.findChild(QtWidgets.QLabel, 'modelLossHeader').text(),
                          'detalhe': texto(dialogo, 'detail'), 'base': texto(dialogo, 'baseInfo'),
                          'tabela': [[dialogo.table.item(r, c).text() for c in range(dialogo.table.columnCount())]
                                     for r in range(dialogo.table.rowCount())],
                          'amostra': [[amostra.item(r, c).text() for c in range(amostra.columnCount())]
                                      for r in range(amostra.rowCount())]
                          if amostra is not None and not amostra.isHidden() else []})
            dialogo.close()
        except Exception:
            visto['erro'] = traceback.format_exc()[-600:]
        vistos.append(visto)
        return decisoes.pop(0) if decisoes else None
    painelVersionamento.ask_loss_acceptance = perguntar
    return lambda: setattr(painelVersionamento, 'ask_loss_acceptance', original)


@cenario
def modelo_lote_perda_da_base_nao_pede_aceite():
    """"Atualizar modelo do lote" (2.13.0, rodada 2, achado 3 da revisão cruzada): o aceite e o motivo só se pedem pela perda NÃO integrada do lote (`losses.unintegrated`, a régua do motor na subida de clone). Com 412 valores perdidos na revisão e nenhum não integrado, a subida não abre o diálogo da perda: a confirmação diz que a perda já foi aceita na base, nada vai em aceitar_perda, e a mensagem não diz "Perda aceita". Com 3 não integrados (de 415), o diálogo mostra 3, por classe pela amostra, e os 412 da base à parte, sem somar; aceito, a mensagem diz os 3 e os 412 como informação. Reprova a entrega de 2026-12-13 (o motivo pedido pelos 412)."""
    if moduloVersionamento is not None:
        moduloVersionamento.VersionamentoJobTask.INTERVALO = 0.2
    FER, COB = 'edgv.infra_ferrovia_l', 'edgv.cobter_massa_dagua_a'
    ESTADO.revBase, ESTADO.revLote, ESTADO.revAtividade = 2, 1, 1
    ESTADO.perdasModelo, ESTADO.perdasNaoIntegradas = 412, 0
    ESTADO.perdasPorClasse = {FER: 412}
    ESTADO.mudancasModelo = [{'kind': 'domain_swapped', 'class': FER, 'field': 'limite_legal', 'destructive': True, 'step': 0}]
    ESTADO.passosModelo = [{'index': 0, 'op': 'swap_domain', 'rows_rewritten': 1834, 'losses': 412, 'unintegrated_losses': 0}]
    vistos = []
    restaurar = _dialogoDaPerda(vistos, [MOTIVO_LOTE_R2])
    try:
        w = abrir('Acompanhar Versionamento')
        w.tabela.selectRow([w.tabela.item(i, 2).text() for i in range(w.tabela.rowCount())].index('lote-10'))
        inicio = len(MENSAGENS); desde = len(ESTADO.chamadas)
        w.atualizarModeloBtn.click()
        assert esperar(lambda: ESTADO.revLote == 2 and not w.acompanhador.emAndamento(), 20), (ESTADO.revLote, w.statusLb.text(), textos(None, inicio))
        esperar(lambda: any('subiu de r1 para r2' in t for t in textos('information', inicio)), 5)
        assert not vistos, vistos
        posts = chamadas('POST', '/api/versionamento/modelo/lote/', desde)
        assert [p['corpo'].get('aceitar_perda') for p in posts] == [None, None], posts
        perguntas = textos('question', inicio)
        assert perguntas and 'Em edição não integrada deste clone, a perda que pede o aceite: 0.' in perguntas[-1] and \
            'Já aceitas na publicação do modelo na base (só informação, fora do aceite): 412.' in perguntas[-1], perguntas
        infos = textos('information', inicio)
        assert any('A revisão também perdeu 412 valores que vieram da base' in t and 'Perda aceita' not in t for t in infos), infos
        # 3 não integrados de 415: o diálogo pede o aceite dos 3, e os 412 vão como informação.
        ESTADO.revBase, ESTADO.revLote = 3, 2
        ESTADO.perdasModelo, ESTADO.perdasNaoIntegradas = 415, 3
        ESTADO.perdaBaseAceita = {'modelo_rev': 3, 'rotulo': 'EDGV Topo 2.0 0.22.0', 'motivo': 'Roteiro da EDGV 0.22.0',
                                  'por': 'Cap Publicador', 'em': '2026-12-12T18:00:00Z'}
        ESTADO.perdasPorClasse = {FER: 414, COB: 1}
        ESTADO.amostraModelo = [
            {'class': COB, 'dsg_id': 'c-1', 'step': 0, 'field': 'tipo', 'before': '1', 'after': '9999', 'unintegrated': True},
            {'class': FER, 'dsg_id': 'f-1', 'step': 0, 'field': 'limite_legal', 'before': '1', 'after': '9999', 'unintegrated': True},
            {'class': FER, 'dsg_id': 'f-2', 'step': 0, 'field': 'limite_legal', 'before': '2', 'after': '1', 'unintegrated': True},
            {'class': FER, 'dsg_id': 'f-3', 'step': 0, 'field': 'limite_legal', 'before': '1', 'after': '9999', 'unintegrated': False}]
        inicio = len(MENSAGENS); desde = len(ESTADO.chamadas)
        w.atualizar()
        w.tabela.selectRow([w.tabela.item(i, 2).text() for i in range(w.tabela.rowCount())].index('lote-10'))
        w.atualizarModeloBtn.click()
        assert esperar(lambda: ESTADO.revLote == 3 and not w.acompanhador.emAndamento(), 20), (ESTADO.revLote, w.statusLb.text(), textos(None, inicio))
        esperar(lambda: any('subiu de r2 para r3' in t for t in textos('information', inicio)), 5)
        assert vistos and 'erro' not in vistos[0], vistos
        v = vistos[0]
        assert v['cabeca'].startswith('Nada mudou ainda. 3 valores de edições não integradas do lote se perdem'), v['cabeca']
        assert v['tabela'] == [[COB, '1'], [FER, '2']], v['tabela']
        assert len(v['amostra']) == 3 and all(l[5] == 'não integrada' for l in v['amostra']), v['amostra']
        # A classe da base sai da amostra do SAP (1 linha de 412): o diálogo não a diz.
        assert v['base'].startswith('Só para informação: a revisão também perde 412 valores que vieram da base') and \
            '(r3, EDGV Topo 2.0 0.22.0: 412 valores por Cap Publicador em 12/12/2026 15:00, com o motivo "Roteiro da EDGV 0.22.0")' \
            in v['base'] and 'não entra neste aceite' in v['base'], v['base']
        posts = chamadas('POST', '/api/versionamento/modelo/lote/', desde)
        assert [p['corpo'].get('aceitar_perda') for p in posts] == [None, {'motivo': MOTIVO_LOTE_R2}], posts
        infos = textos('information', inicio)
        assert any('Perda aceita: 3 valores ({0}: 1; {1}: 2), com o motivo "{2}".'.format(COB, FER, MOTIVO_LOTE_R2) in t and
                   'A revisão também perdeu 412 valores que vieram da base' in t for t in infos), infos
        w.close()
    finally:
        restaurar()
        ESTADO.perdasNaoIntegradas = None
        ESTADO.perdasPorClasse = None
        ESTADO.amostraModelo = None
        ESTADO.perdaBaseAceita = None
        ESTADO.passosModelo = None
        ESTADO.mudancasModelo = None
        ESTADO.revBase, ESTADO.revLote, ESTADO.revAtividade, ESTADO.perdasModelo = 2, 1, 1, 0
    return 'sem perda não integrada, sem aceite; com 3 de 415, o aceite dos 3 e os 412 como informação'



@cenario
def modelo_lote_exige_aceite_e_avisos_de_regra():
    """"Atualizar modelo do lote" (2.13.0, rodada 3): a decisão do aceite é a chave do SAP (`exige_aceite` da linha da simulação), nunca a conta do plugin: com a chave verdadeira e nenhuma perda não integrada no relatório, o diálogo da perda abre, e não aceitar não manda nada. Os avisos de regra de topologia (`avisos_de_regra`, a regra que cita código que sai do domínio) aparecem no relatório da simulação e no resultado, como aviso que não bloqueia. Reprova a entrega da rodada 2 (a conta própria e o aviso calado)."""
    if moduloVersionamento is not None:
        moduloVersionamento.VersionamentoJobTask.INTERVALO = 0.2
    FER = 'edgv.infra_ferrovia_l'
    AVISO = 'a regra R-7 lê o campo limite_legal, do qual a revisão tira o código 2'
    ESTADO.revBase, ESTADO.revLote, ESTADO.revAtividade = 2, 1, 1
    ESTADO.perdasModelo, ESTADO.perdasNaoIntegradas = 412, 0
    ESTADO.perdasPorClasse, ESTADO.perdasNaoIntegradasPorClasse = {FER: 412}, {}
    ESTADO.avisosRegra = [{'rule': 'R-7', 'class': FER, 'field': 'limite_legal', 'code': '2', 'message': AVISO}]
    ESTADO.exigeAceite = True
    ESTADO.mudancasModelo = [{'kind': 'domain_swapped', 'class': FER, 'field': 'limite_legal', 'destructive': True, 'step': 0}]
    linhaAviso = 'Aviso de regra (não bloqueia): {0} (regra R-7; {1}.limite_legal; código 2).'.format(AVISO, FER)
    vistos = []
    restaurar = _dialogoDaPerda(vistos, [None])
    try:
        w = abrir('Acompanhar Versionamento')
        w.tabela.selectRow([w.tabela.item(i, 2).text() for i in range(w.tabela.rowCount())].index('lote-10'))
        inicio = len(MENSAGENS); desde = len(ESTADO.chamadas)
        w.atualizarModeloBtn.click()
        assert esperar(lambda: any('Perda não aceita' in t for t in textos('information', inicio)), 20), textos(None, inicio)
        assert len(vistos) == 1 and 'erro' not in vistos[0], vistos
        assert linhaAviso in vistos[0]['detalhe'], vistos[0]
        posts = chamadas('POST', '/api/versionamento/modelo/lote/', desde)
        assert [p['corpo'].get('simular') for p in posts] == [True] and ESTADO.revLote == 1, posts
        # Sem a exigência, a confirmação diz o aviso, e o resultado também.
        ESTADO.exigeAceite = None
        inicio = len(MENSAGENS); desde = len(ESTADO.chamadas)
        w.atualizarModeloBtn.click()
        assert esperar(lambda: ESTADO.revLote == 2 and not w.acompanhador.emAndamento(), 20), (ESTADO.revLote, textos(None, inicio))
        esperar(lambda: any('subiu de r1 para r2' in t for t in textos('information', inicio)), 5)
        assert len(vistos) == 1, vistos
        perguntas = textos('question', inicio)
        assert perguntas and linhaAviso in perguntas[-1], perguntas
        infos = [t for t in textos('information', inicio) if 'subiu de r1 para r2' in t]
        assert infos and linhaAviso in infos[-1], infos
        w.close()
    finally:
        restaurar()
        ESTADO.exigeAceite = None
        ESTADO.avisosRegra = None
        ESTADO.perdasNaoIntegradas = None
        ESTADO.perdasNaoIntegradasPorClasse = None
        ESTADO.perdasPorClasse = None
        ESTADO.mudancasModelo = None
        ESTADO.revBase, ESTADO.revLote, ESTADO.revAtividade, ESTADO.perdasModelo = 2, 1, 1, 0
    return 'a chave exige_aceite decide; o aviso de regra na simulação e no resultado'


@cenario
def fase4_importar_camadas_sem_classe_retirada():
    """Importar Camadas (2.14.0, fase 4): a classe aposentada que o `/datasets` ainda lista (`retired: true`, só de leitura no motor) não se oferece; a renomeada aparece pelo nome novo. Reprova a 2.13.0 (oferecia a retirada)."""
    ESTADO.datasetsExtra = [{'name': 'edgv.classe_retirada_a', 'fields': [], 'geometry_type': 'MultiPolygon', 'srid': 4674,
                             'retired': True},
                            {'name': 'edgv.classe_renomeada_a', 'fields': [], 'geometry_type': 'MultiPolygon', 'srid': 4674,
                             'former_names': ['edgv.classe_antiga_a']}]
    try:
        w = abrir('Importar Camadas')
        alvo = [i for i in range(w.databasesCb.count()) if 'Base versionada' in w.databasesCb.itemText(i)]
        w.databasesCb.setCurrentIndex(alvo[0])
        APP.processEvents()
        nomes = sorted(w.getRowData(i)['nome'] for i in range(w.tableWidget.rowCount()))
        w.close()
    finally:
        ESTADO.datasetsExtra = None
    assert 'classe_retirada_a' not in nomes, 'ofereceu a classe retirada: {0}'.format(nomes)
    assert 'classe_renomeada_a' in nomes and 'classe_antiga_a' not in nomes, nomes
    return 'sem a retirada; a renomeada pelo nome novo'


@cenario
def fase4_acompanhar_classes_renomeadas_e_retiradas():
    """"Acompanhar Versionamento" e "Atualizar modelo do lote" (2.14.0, fase 4): a última publicação na base diz a classe renomeada, o que o SAP acompanhou (camadas, estilos, definições), o que ficou para o gerente (`para_tras`) e o aviso da classe que sai com camada (`avisos_retirada`), da `identidade` da linha do SAP 3.66.0; a subida do lote com o renome e a retirada no relatório diz o destino de cada classe. Reprova a 2.13.0 (nada disso aparecia)."""
    if moduloVersionamento is not None:
        moduloVersionamento.VersionamentoJobTask.INTERVALO = 0.2
    VELHA, NOVA, FER = 'edgv.cobter_massa_dagua_a', 'edgv.cobter_massa_agua_a', 'edgv.infra_ferrovia_l'
    ESTADO.identidadePublicacao = {
        'mudam_de_classe': 3, 'renomeadas': 3, 'reclassificadas': 0, 'sem_destino': 0,
        'acompanhado': {'renomes': [{'de': VELHA, 'para': NOVA}], 'camadas': 1, 'estilos': 2, 'definicoes': 1,
                        'para_tras': [{'tabela': 'qgis.qgis_models', 'id': 5, 'nome': 'Limpeza',
                                       'motivo': 'o modelo de processamento (XML) cita a classe: o SAP não o reescreve'}]},
        'avisos_retirada': [{'classe': FER, 'op': 'retire_class', 'passo': 1, 'para': [],
                             'o_que_fazer': 'A classe {0} sai do modelo e é camada de 1 subfase(s) (Hidrografia).'.format(FER)}]}
    ESTADO.revBase, ESTADO.revLote, ESTADO.revAtividade, ESTADO.perdasModelo = 2, 1, 1, 0
    ESTADO.mudancasModelo = [{'kind': 'class_renamed', 'class': NOVA, 'detail': VELHA, 'destructive': True, 'step': 0},
                             {'kind': 'class_retired', 'class': FER, 'destructive': True, 'step': 1}]
    ESTADO.passosModelo = [{'index': 0, 'op': 'rename_class', 'from': [VELHA], 'to': [NOVA]},
                           {'index': 1, 'op': 'retire_class', 'from': [FER], 'to': [], 'disposition': 'deprecate',
                            'reason': 'classe extinta'}]
    try:
        w = abrir('Acompanhar Versionamento')
        texto = w.modeloLb.text()
        assert 'a classe {0} foi renomeada para {1}'.format(VELHA, NOVA) in texto, texto
        assert 'O SAP passou ao nome novo 1 camada(s), 2 estilo(s) e 1 definição(ões)' in texto, texto
        assert 'Ficou para o gerente: qgis.qgis_models nº 5 "Limpeza"' in texto, texto
        assert 'A classe {0} sai do modelo e é camada de 1 subfase(s) (Hidrografia).'.format(FER) in texto, texto
        w.tabela.selectRow([w.tabela.item(i, 2).text() for i in range(w.tabela.rowCount())].index('lote-10'))
        inicio = len(MENSAGENS)
        w.atualizarModeloBtn.click()
        assert esperar(lambda: ESTADO.revLote == 2 and not w.acompanhador.emAndamento(), 20), (ESTADO.revLote, textos(None, inicio))
        esperar(lambda: any('subiu de r1 para r2' in t for t in textos('information', inicio)), 5)
        perguntas = textos('question', inicio)
        assert perguntas and 'Classes: a classe {0} foi renomeada para {1}; a classe {2} saiu do modelo (classe extinta).'.format(
            VELHA, NOVA, FER) in perguntas[-1], perguntas
        infos = [t for t in textos('information', inicio) if 'subiu de r1 para r2' in t]
        assert infos and 'Classes do modelo: a classe {0} foi renomeada para {1}'.format(VELHA, NOVA) in infos[-1], infos
        w.close()
    finally:
        ESTADO.identidadePublicacao = None
        ESTADO.mudancasModelo = None
        ESTADO.passosModelo = None
        ESTADO.revBase, ESTADO.revLote, ESTADO.revAtividade, ESTADO.perdasModelo = 2, 1, 1, 0
    return 'a publicação e a subida do lote dizem as classes renomeadas e retiradas'


MOTIVO_LOTE_R2 = 'O roteiro da EDGV troca o domínio do limite legal'
MOTIVO_PERDA_CAMPO = 'O valor de campo cai no A SER PREENCHIDO pelo roteiro'
PERDA_CAMPO = {
    'atualizacao_id': 91, 'total': 1, 'perdas': [{'classe': 'edgv.infra_ferrovia_l', 'total': 1}],
    'amostra': [{'classe': 'edgv.infra_ferrovia_l', 'geocodigo': 'g-1', 'passo': 0, 'campo': 'limite_legal',
                 'antes': '1', 'depois': '9999', 'nao_integrada': True}],
    'ja_aceita_na_base': {'total': 412, 'perdas': [{'classe': 'edgv.infra_ferrovia_l', 'total': 412}],
                          'por': 'Cap Publicador', 'em': '2026-12-12T18:00:00Z'}}


@cenario
def campo_finalizacao_com_perda_aceita_ou_nao():
    """Finalização do campo com perda (2.13.0, rodada 2, achado 4 da revisão cruzada; regra 4): a subida forçada do modelo do clone recusa 409 `modelo_com_perda`. "Finalizar com o servidor" abre o diálogo da perda do Operador (a medida da atividade levada a campo, a já aceita na base à parte); não aceitar não manda mais nada, a atividade fica e o aviso diz a medida e a saída; aceitar repete o POST com aceitar_perda e finaliza. "Devolver campo" faz o mesmo no finalizar_modo_local. Reprova a entrega de 2026-12-13 (só avisava o 409)."""
    vistos = []
    restaurar = _dialogoDaPerda(vistos, [None, MOTIVO_PERDA_CAMPO, MOTIVO_PERDA_CAMPO])
    try:
        arquivo = _campoReal()
        _devolverComConflito(arquivo)
        ESTADO.perdaCampo[77] = dict(PERDA_CAMPO)
        rota = ROTA_FINALIZAR_SERVIDOR.format(77)
        desde = len(ESTADO.chamadas)
        vistas = _finalizarComServidorNoPainel(77)
        assert [c['status'] for c in chamadas('POST', rota, desde)] == [409], vistas
        assert 77 not in ESTADO.finalizadas, ESTADO.finalizadas
        avisos = [m['texto'] for m in vistas if m['tipo'] == 'warning']
        assert avisos and avisos[-1].startswith('Perda não aceita: nada mudou (perderia 1 valor: edgv.infra_ferrovia_l: 1)') and \
            '"Finalizar com o servidor" repete a medida e o pedido do aceite.' in avisos[-1], vistas
        assert not any(m['tipo'] == 'critical' for m in vistas), vistas
        assert vistos and 'erro' not in vistos[0], (vistos, vistas)
        v = vistos[0]
        assert v['acao'] == 'Finalizar com o servidor' and 'da atividade levada a campo se perde' in v['cabeca'], v
        assert v['tabela'] == [['edgv.infra_ferrovia_l', '1']] and len(v['amostra']) == 1, v
        assert '412 valores' in v['base'] and 'por Cap Publicador em 12/12/2026 15:00' in v['base'], v['base']
        desde = len(ESTADO.chamadas)
        vistas = _finalizarComServidorNoPainel(77)
        finais = chamadas('POST', rota, desde)
        assert [c['status'] for c in finais] == [409, 200], vistas
        assert finais[1]['corpo'] == {'usuario_uuid': EXECUTOR, 'motivo': MOTIVO_FINALIZAR,
                                      'aceitar_perda': {'motivo': MOTIVO_PERDA_CAMPO}}, finais[1]['corpo']
        assert ESTADO.finalizadas.get(77, {}).get('sem_arquivo') is True, ESTADO.finalizadas
        # "Devolver campo": o mesmo no finalizar_modo_local.
        arquivo = _prepararCampo()
        ESTADO.perdaCampo[77] = dict(PERDA_CAMPO)
        desde = len(ESTADO.chamadas)
        vistas = _devolverCampo(arquivo)
        puts = chamadas('PUT', ROTA_FINALIZAR, desde)
        assert [c['status'] for c in puts] == [409, 200], vistas
        assert puts[1]['corpo'].get('aceitar_perda') == {'motivo': MOTIVO_PERDA_CAMPO}, puts[1]['corpo']
        assert vistos[-1]['acao'] == 'Devolver campo', vistos[-1]
        assert [a['rota'] for a in ESTADO.aceitesCampo[-2:]] == ['finalizar_com_servidor', 'finalizar_modo_local'], ESTADO.aceitesCampo
        assert any('finalizada' in m['texto'] for m in vistas if m['tipo'] == 'information'), vistas
    finally:
        restaurar()
        ESTADO.perdaCampo.clear()
    return 'não aceita (aviso com a saída), aceita no Finalizar com o servidor e no Devolver campo'


@cenario
def modelo_lote_recebe_classes():
    """"Atualizar modelo do lote" com classe cadastrada que o clone do lote não tem (2.12.0, P12): com o lote em dia, recebe as classes (`POST /modelo/lote/:id/receber_classes`), simulando antes (nada muda), mostrando o que o lote recebe e aplicando com a confirmação; a coluna "Classes novas" esvazia. Com o lote atrás da base, a simulação da subida diz que depois de subir o lote recebe a classe, e a mensagem final diz que recebeu. Reprova a 2.11.0 (com o lote em dia o botão pede a subida, que o SAP recusa por `modelo_em_dia`, e nada diz da classe)."""
    if moduloVersionamento is not None:
        moduloVersionamento.VersionamentoJobTask.INTERVALO = 0.2
    ESTADO.revBase, ESTADO.revLote, ESTADO.revAtividade, ESTADO.perdasModelo = 2, 2, 2, 0
    ESTADO.atualizacoesModelo = {}
    ESTADO.classesLote = {'classes_sem_camada': [], 'classes_a_receber': ['edgv.infra_nova_p']}
    try:
        w = abrir('Acompanhar Versionamento')
        nomes = [w.tabela.item(i, 2).text() for i in range(w.tabela.rowCount())]
        w.tabela.selectRow(nomes.index('lote-10'))
        inicio = len(MENSAGENS)
        desde = len(ESTADO.chamadas)
        w.atualizarModeloBtn.click()
        assert esperar(lambda: any('recebeu' in t for t in textos('information', inicio)) and not w.acompanhador.emAndamento(), 20), \
            (w.statusLb.text(), textos(None, inicio))
        posts = chamadas('POST', '/api/versionamento/modelo/lote/', desde)
        assert [(p['caminho'], p['corpo']) for p in posts] == [
            ('/api/versionamento/modelo/lote/10/receber_classes', {'simular': True, 'dado_producao_id': 4}),
            ('/api/versionamento/modelo/lote/10/receber_classes', {'simular': False, 'dado_producao_id': 4})], posts
        perguntas = textos('question', inicio)
        assert perguntas and 'Simulação (nada mudou): o lote lote-10 recebe a classe edgv.infra_nova_p, com 3 feições.' in perguntas[-1], perguntas
        infos = textos('information', inicio)
        assert any('O lote lote-10 recebeu a classe edgv.infra_nova_p, com 3 feições. As atividades do lote a recebem no '
                   'próximo Atualizar ou Finalizar.' in t for t in infos), infos
        col = [w.tabela.horizontalHeaderItem(i).text() for i in range(w.tabela.columnCount())].index('Classes novas')
        esperar(lambda: w.tabela.rowCount() and w.tabela.item(0, col).text() == '', 5)
        assert w.tabela.item(0, col).text() == '', w.tabela.item(0, col).text()
        # O lote atrás da base: sobe e recebe numa só atualização.
        ESTADO.revBase = 3
        ESTADO.classesLote = {'classes_sem_camada': [], 'classes_a_receber': ['edgv.infra_outra_p']}
        w.atualizar()
        w.tabela.selectRow([w.tabela.item(i, 2).text() for i in range(w.tabela.rowCount())].index('lote-10'))
        inicio = len(MENSAGENS)
        desde = len(ESTADO.chamadas)
        w.atualizarModeloBtn.click()
        assert esperar(lambda: ESTADO.revLote == 3 and not w.acompanhador.emAndamento(), 20), (ESTADO.revLote, textos(None, inicio))
        esperar(lambda: any('subiu de r2 para r3' in t for t in textos('information', inicio)), 5)
        posts = chamadas('POST', '/api/versionamento/modelo/lote/', desde)
        assert all(p['caminho'] == '/api/versionamento/modelo/lote/10/atualizar' for p in posts) and len(posts) == 2, posts
        perguntas = textos('question', inicio)
        assert perguntas and 'Depois de subir, o lote recebe a classe cadastrada: edgv.infra_outra_p.' in perguntas[-1], perguntas
        infos = textos('information', inicio)
        assert any('subiu de r2 para r3' in t and 'recebeu a classe edgv.infra_outra_p' in t for t in infos), infos
        w.close()
    finally:
        ESTADO.classesLote = None
        ESTADO.revBase, ESTADO.revLote, ESTADO.revAtividade, ESTADO.perdasModelo = 2, 1, 1, 0
    return 'em dia: recebe; atrasado: sobe e recebe'


@cenario
def modelo_sap_anterior_sem_coluna_quebrada():
    """Com o SAP anterior à 3.63.0 (sem as colunas e sem as rotas do modelo), "Acompanhar Versionamento" abre sem caixa de erro, a coluna diz "não informada" e a linha da base diz que não leu."""
    cenario_falso(modeloServidor=False)
    try:
        inicio = len(MENSAGENS)
        w = abrir('Acompanhar Versionamento')
        cabecalhos = [w.tabela.horizontalHeaderItem(i).text() for i in range(w.tabela.columnCount())]
        col = cabecalhos.index('Modelo')
        valores = {w.tabela.item(i, col).text() for i in range(w.tabela.rowCount())}
        assert valores == {'não informada'}, valores
        assert 'revisão do modelo não lida' in w.modeloLb.text(), w.modeloLb.text()
        assert not textos('critical', inicio), textos('critical', inicio)
        w.close()
    finally:
        cenario_falso(modeloServidor=True)
    return 'não informada'


@cenario
def modelo_devolver_campo_com_lote_a_frente():
    """Devolver campo com o lote à frente do arquivo (`dados.modelo` da devolução, SAP 3.63.0): a mensagem diz a revisão em que o arquivo voltou e que o clone do servidor se atualiza na finalização."""
    ESTADO.revArquivoCampo, ESTADO.revLoteCampo = 1, 2
    arquivo = _prepararCampo()
    vistas = _devolverCampo(arquivo)
    infos = [m['texto'] for m in vistas if m['tipo'] == 'information']
    assert any('O arquivo voltou na revisão r1 do modelo, e o lote está em r2: o clone do servidor se atualiza na finalização' in t
               for t in infos), vistas
    return infos[-1]


@cenario
def item5_tipo_etapa_e_padroes_vem_do_servidor():
    """Etapa 6 'Integração': o combo de tipo de etapa e os padrões de etapas vêm do servidor."""
    w = abrir('Criar Etapas Padrão')
    padroes = [d for _, d in itens(w.defaultCb)]
    w.close()
    assert 4 in padroes, 'Criar Etapas Padrão usa a lista fixa: {0}'.format(padroes)
    from SAP_Gerente.widgets.addProfileProductionSetting import AddProfileProductionSetting
    form = AddProfileProductionSetting(controller, None)
    form.loadSteps(controller.getSapStepType())
    tipos = [d for _, d in itens(form.stepCb)]
    form.close()
    assert 6 in tipos, 'tipo de etapa 6 ausente: {0}'.format(tipos)
    return 'padrões {0}, tipos de etapa {1}'.format(padroes, tipos)


# Campo da base versionada sem banco local (2.5.0, decisão do chefe da DGEO,
# 2026-12-03): "Preparar campo" grava o pacote na tabela `sap_campo` do
# GeoPackage baixado e o SHA-256 ao lado; "Devolver campo" lê tudo do arquivo.
# O contrato da tabela é `modules/versionamento/sapcampo.py` (cópia do SAP
# Operador). O quadro "Controle" do SAP Operador é imitado por
# `sapcampo.gravarControle`, a mesma função que ele chama.

SENHA_GERENTE = 'senha-do-gerente-no-sap-falsa'
EXECUTOR = '00000000-0000-4000-8000-000000000001'
INICIO_CAMPO = '2026-10-13T11:00:00Z'
FIM_CAMPO = '2026-10-13T15:00:00Z'


def _settingsFalso(chave):
    return {'sapmanager:user': 'gerente', 'sapmanager:password': SENHA_GERENTE}.get(chave)


def _zerarCampo():
    with ESTADO.lock:
        ESTADO.iniciadas.clear()
        ESTADO.emCampo.clear()
        ESTADO.campoRecebido.clear()
        ESTADO.campoCancelado.clear()
        ESTADO.devolucao.clear()
        ESTADO.finalizadas.clear()
        ESTADO.reiniciarEmCampo = False
        ESTADO.soltarEmCampo = False
        ESTADO.campoRecusa = None
        ESTADO.conflitosFinalizar = 0
        ESTADO.campoPendenteSempre = False
        ESTADO.sessaoResolvida = False
        ESTADO.pendentesServidor = None
        ESTADO.geracaoClone.clear()
        ESTADO.campoEntregue.clear()
        ESTADO.idaAtual.clear()
        ESTADO.retomadas.clear()
        ESTADO.retomarRecusa = None


def _sapcampo():
    from SAP_Gerente.modules.versionamento import sapcampo
    return sapcampo


def _registro(arquivo):
    return _sapcampo().ler(arquivo)


def _preencherControle(arquivo, usuarioUuid=EXECUTOR):
    # O que o operador grava no quadro "Controle" do SAP Operador.
    _sapcampo().gravarControle(arquivo, 'Operador de Campo', usuarioUuid, INICIO_CAMPO, FIM_CAMPO)


def _prepararNoPainel(atividade, pasta):
    w = abrir('Preparar campo')
    w.activityIdLe.setText(str(atividade))
    if pasta is not None:
        w.pastaCampoFw.setFilePath(pasta)
    inicio = len(MENSAGENS)
    with mock.patch.object(qgisCtrl, 'getSettingsVariable', side_effect=_settingsFalso):
        w.okBtn.click()
    APP.processEvents()
    QtWidgets.QApplication.restoreOverrideCursor()
    w.close()
    return MENSAGENS[inicio:]


def _prepararCampo(controle=True):
    # O estado de uma atividade do tipo 4 levada a campo: a pasta com o
    # GeoPackage (com a `sap_campo`) e o `.sha256`, e o controle preenchido
    # pelo operador.
    _zerarCampo()
    pasta = tempfile.mkdtemp(prefix='fumaca_campo_')
    vistas = _prepararNoPainel(77, pasta)
    arquivo = os.path.join(pasta, 'atividade-77.gpkg')
    assert os.path.isfile(arquivo), 'o Preparar campo não gravou o arquivo: {0}'.format(vistas)
    if controle:
        _preencherControle(arquivo)
    return arquivo


def _devolverCampo(arquivo):
    w = abrir('Devolver campo')
    if arquivo is not None:
        w.arquivoCampoFw.setFilePath(arquivo)
    inicio = len(MENSAGENS)
    w.okBtn.click()
    APP.processEvents()
    QtWidgets.QApplication.restoreOverrideCursor()
    w.close()
    return MENSAGENS[inicio:]


def _indice(lista, metodo, caminho):
    for i, c in enumerate(lista):
        if c['metodo'] == metodo and c['caminho'] == caminho:
            return i
    return None


def _shaDoArquivo(caminho):
    import hashlib
    with open(caminho, 'rb') as f:
        return hashlib.sha256(f.read()).hexdigest()


@cenario
def item7_preparar_campo_grava_sap_campo_e_sha256():
    """Preparar campo: inicia o modo local, DEPOIS baixa o clone em fluxo, grava a sap_campo (atividade, pacote, moldura, sem controle) e SÓ ENTÃO o SHA-256 ao lado."""
    import hashlib
    import sqlite3
    sapcampo = _sapcampo()
    _zerarCampo()
    pasta = tempfile.mkdtemp(prefix='fumaca_campo_')
    desde = len(ESTADO.chamadas)
    vistas = _prepararNoPainel(77, pasta)
    lista = chamadas(desde=desde)
    iniciar = _indice(lista, 'PUT', '/api/gerencia_producao/iniciar_modo_local')
    baixar = _indice(lista, 'GET', '/api/versionamento/atividade/77/campo')
    assert iniciar is not None, 'não iniciou o modo local: {0}'.format(vistas)
    assert baixar is not None and baixar > iniciar, \
        'o campo tem de ser baixado depois do iniciar_modo_local (iniciar {0}, baixar {1})'.format(iniciar, baixar)
    assert not chamadas('PUT', '/api/gerencia_producao/finalizar_modo_local', desde), 'finalizou no Preparar'
    arquivo = os.path.join(pasta, 'atividade-77.gpkg')
    assert sorted(os.listdir(pasta)) == ['atividade-77.gpkg', 'atividade-77.gpkg.sha256'], \
        'a pasta não tem só o arquivo e o .sha256: {0}'.format(os.listdir(pasta))
    # O clone baixado está no arquivo: a identidade do repositório é a do servidor.
    conexao = sqlite3.connect(arquivo)
    try:
        repo = conexao.execute("SELECT value FROM dsg_meta WHERE key = 'repo_id'").fetchone()[0]
        tabelas = [r[0] for r in conexao.execute("SELECT name FROM sqlite_master WHERE type = 'table'")]
        casaControle = conexao.execute(
            'SELECT ' + ' OR '.join("'sap_campo' GLOB ?" for _ in sapcampo.PADROES_DE_CONTROLE_DO_SERVICO),
            sapcampo.PADROES_DE_CONTROLE_DO_SERVICO).fetchone()[0]
    finally:
        conexao.close()
    assert repo == 'atividade-77', 'o arquivo não é o clone da atividade: {0}'.format(repo)
    assert 'sap_campo' in tabelas, tabelas
    assert casaControle == 0, 'o nome sap_campo casa com o que o serviço compara na devolução'
    registro = sapcampo.ler(arquivo)
    versionamento = registro['pacote']['dados']['atividade']['versionamento']
    assert registro['atividade_id'] == 77 and registro['versao_contrato'] == sapcampo.VERSAO_CONTRATO, registro
    assert versionamento['arquivo'] == 'atividade-77.gpkg', versionamento
    assert versionamento['repo_id'] == 'atividade-77', 'o pacote ficou sem o repo_id do clone: {0}'.format(versionamento)
    assert 'sha256' not in versionamento, 'o SHA-256 foi para dentro do arquivo que ele mede: {0}'.format(versionamento)
    assert registro['moldura'].upper().startswith('POLYGON'), registro['moldura']
    assert all(registro[c] is None for c in sapcampo.COLUNAS_CONTROLE + sapcampo.COLUNAS_ENVIO), \
        'o Preparar campo preencheu controle ou marca: {0}'.format(registro)
    # O SHA-256 ao lado mede o arquivo COM a sap_campo: calculado depois dela.
    lado = sapcampo.lerSha256(arquivo)
    agora = _shaDoArquivo(arquivo)
    doServidor = hashlib.sha256(servidor_falso.ARQUIVO_CAMPO).hexdigest()
    assert lado == agora, 'o .sha256 ({0}) não é o do arquivo pronto ({1})'.format(lado, agora)
    assert lado != doServidor, 'o .sha256 é o do download, calculado antes da sap_campo'
    assert not any(m['tipo'] == 'critical' for m in vistas), vistas
    assert any(agora in m['texto'] for m in vistas if m['tipo'] == 'information'), vistas
    return '{0} bytes, sha256 {1}..., moldura {2}'.format(os.path.getsize(arquivo), agora[:12], registro['moldura'][:40])


@cenario
def item7_preparar_sem_pasta_nao_inicia():
    """Preparar campo sem a pasta: recusa ANTES de iniciar o modo local."""
    _zerarCampo()
    desde = len(ESTADO.chamadas)
    vistas = _prepararNoPainel(77, None)
    assert not chamadas(desde=desde), 'chamou o servidor sem ter onde gravar o campo: {0}'.format(
        [(c['metodo'], c['caminho']) for c in chamadas(desde=desde)])
    assert any('pasta' in m['texto'] for m in vistas if m['tipo'] == 'critical'), vistas
    return 'recusado sem mutar'


@cenario
def item7_preparar_recusa_atividade_fora_da_base_versionada():
    """Preparar campo, atividade de dado que não é base versionada (tipo 2, de um servidor 3.37.0): recusa com o motivo ANTES de iniciar o modo local, e nada é gravado."""
    _zerarCampo()
    pasta = tempfile.mkdtemp(prefix='fumaca_campo_')
    desde = len(ESTADO.chamadas)
    vistas = _prepararNoPainel(78, pasta)
    assert not chamadas('PUT', '/api/gerencia_producao/iniciar_modo_local', desde), \
        'iniciou o modo local de atividade que não é base versionada'
    erros = [m['texto'] for m in vistas if m['tipo'] == 'critical']
    assert erros and 'não é uma base versionada' in erros[-1] and 'Nada foi iniciado' in erros[-1], vistas
    assert not os.listdir(pasta), 'gravou na pasta do campo: {0}'.format(os.listdir(pasta))
    return erros[-1]


@cenario
def item7_preparar_nao_grava_segredo():
    """Preparar campo: nem a sap_campo nem o .sha256 levam login, senha do gerente no SAP, banco local, FME ou insumos."""
    import sqlite3
    arquivo = _prepararCampo(controle=False)
    conexao = sqlite3.connect(arquivo)
    try:
        linha = conexao.execute('SELECT * FROM sap_campo').fetchone()
    finally:
        conexao.close()
    texto = json.dumps([str(v) for v in linha], ensure_ascii=False)
    with open(arquivo + '.sha256', encoding='utf-8') as f:
        texto += f.read()
    achados = [s for s in (SENHA_GERENTE, '"password"', '"user"', 'local_db', 'login_info') if s in texto]
    assert not achados, 'segredo gravado no arquivo de campo: {0}'.format(achados)
    atividade = _registro(arquivo)['pacote']['dados']['atividade']
    assert 'fme' not in atividade and 'insumos' not in atividade, sorted(atividade)
    return 'chaves do pacote: {0}'.format(sorted(_registro(arquivo)['pacote']))


@cenario
def item7_preparar_falha_depois_de_iniciar_avisa_e_limpa():
    """Falha ao gravar a sap_campo DEPOIS do iniciar_modo_local: diz o que fazer ("Atividades em campo" e "Retomar preparo", decisão do chefe de 2026-12-05, sem cancelar o campo nem reiniciar), zera a entrega no servidor (retomada com o erro no motivo, porque o arquivo baixado saiu da pasta) e não deixa arquivo pela metade na pasta. Reprova o Gerente que mandava cancelar o campo e reiniciar."""
    sapcampo = _sapcampo()
    _zerarCampo()
    pasta = tempfile.mkdtemp(prefix='fumaca_campo_')
    desde = len(ESTADO.chamadas)
    with mock.patch.object(sapcampo, 'criar', side_effect=sapcampo.SapCampoError('o disco encheu (falso)')):
        vistas = _prepararNoPainel(77, pasta)
    assert chamadas('PUT', '/api/gerencia_producao/iniciar_modo_local', desde), 'o cenário não chegou ao iniciar'
    erros = [m['texto'] for m in vistas if m['tipo'] == 'critical']
    assert erros and 'o disco encheu (falso)' in erros[-1] and 'já foi iniciado no servidor' in erros[-1] \
        and '"Atividades em campo"' in erros[-1] and '"Retomar preparo"' in erros[-1], vistas
    assert '"Cancelar campo"' not in erros[-1] and 'reinicie a atividade' not in erros[-1], \
        'ainda manda cancelar o campo e reiniciar: {0}'.format(erros[-1])
    assert not os.listdir(pasta), 'sobrou arquivo pela metade: {0}'.format(os.listdir(pasta))
    lista = chamadas(desde=desde)
    baixar = _indice(lista, 'GET', '/api/versionamento/atividade/77/campo')
    retomar = _indice(lista, 'POST', '/api/versionamento/atividade/77/campo/retomar')
    assert baixar is not None and retomar is not None and retomar > baixar, \
        'a entrega do arquivo que saiu da pasta não foi zerada: {0}'.format([(c['metodo'], c['caminho']) for c in lista])
    assert 'o disco encheu (falso)' in (lista[retomar]['corpo'] or {}).get('motivo', ''), lista[retomar]['corpo']
    assert 77 not in ESTADO.campoEntregue, 'o servidor ficou com o arquivo como entregue'
    return erros[-1].replace('\n', ' | ')


def _atividadesEmCampo():
    w = abrir('Atividades em campo')
    APP.processEvents()
    return w


def _linhasDaTabela(w):
    return [[w.tabelaTw.item(i, j).text() for j in range(w.tabelaTw.columnCount())]
            for i in range(w.tabelaTw.rowCount())]


def _retomarNoPainel(w, atividade, pasta, motivo=''):
    for i in range(w.tabelaTw.rowCount()):
        if w.tabelaTw.item(i, 0).text() == str(atividade):
            w.tabelaTw.selectRow(i)
    if pasta is not None:
        w.pastaCampoFw.setFilePath(pasta)
    w.motivoLe.setText(motivo)
    inicio = len(MENSAGENS)
    with mock.patch.object(qgisCtrl, 'getSettingsVariable', side_effect=_settingsFalso):
        w.retomarBtn.click()
    APP.processEvents()
    QtWidgets.QApplication.restoreOverrideCursor()
    return MENSAGENS[inicio:]


def _idaDoArquivo(caminho):
    import sqlite3
    conexao = sqlite3.connect(caminho)
    try:
        return conexao.execute('SELECT trip FROM dsg_field_trip WHERE k = 1').fetchone()[0]
    finally:
        conexao.close()


@cenario
def item7_atividades_em_campo_avisa_sem_arquivo_e_retoma():
    """Atividades em campo (decisão do chefe de 2026-12-05): a atividade que o QGIS largou em campo sem arquivo (iniciada, sem download) aparece com SEM ARQUIVO ENTREGUE e o aviso; "Retomar preparo" chama a retomada ANTES do download, com o motivo, grava o arquivo com a sap_campo e o .sha256 na pasta, e a lista volta sem o aviso."""
    sapcampo = _sapcampo()
    _zerarCampo()
    with ESTADO.lock:
        ESTADO.iniciadas.add(77)
        ESTADO.emCampo.add(77)
    w = _atividadesEmCampo()
    linhas = _linhasDaTabela(w)
    assert len(linhas) == 1 and linhas[0][0] == '77' and linhas[0][-1] == 'SEM ARQUIVO ENTREGUE', linhas
    assert 'Brasília' in linhas[0][3] and linhas[0][2] == 'Cap Gerente', linhas
    assert 'SEM arquivo entregue' in w.avisoLb.text() and '(77)' in w.avisoLb.text(), w.avisoLb.text()
    pasta = tempfile.mkdtemp(prefix='fumaca_campo_')
    desde = len(ESTADO.chamadas)
    vistas = _retomarNoPainel(w, 77, pasta, 'o QGIS caiu no preparo')
    lista = chamadas(desde=desde)
    retomar = _indice(lista, 'POST', '/api/versionamento/atividade/77/campo/retomar')
    baixar = _indice(lista, 'GET', '/api/versionamento/atividade/77/campo')
    assert retomar is not None and baixar is not None and baixar > retomar, \
        'a retomada tem de vir antes do download: {0}'.format([(c['metodo'], c['caminho']) for c in lista])
    assert lista[retomar]['corpo'] == {'motivo': 'o QGIS caiu no preparo'}, lista[retomar]['corpo']
    assert not chamadas('PUT', '/api/gerencia_producao/iniciar_modo_local', desde), 'reiniciou o modo local'
    perguntas = [m['texto'] for m in vistas if m['tipo'] == 'question']
    assert perguntas and 'não registrou arquivo de campo entregue' in perguntas[-1], vistas
    arquivo = os.path.join(pasta, 'atividade-77.gpkg')
    assert sorted(os.listdir(pasta)) == ['atividade-77.gpkg', 'atividade-77.gpkg.sha256'], os.listdir(pasta)
    assert sapcampo.ler(arquivo)['atividade_id'] == 77
    assert sapcampo.lerSha256(arquivo) == _shaDoArquivo(arquivo)
    assert any('retomado' in m['texto'] for m in vistas if m['tipo'] == 'information'), vistas
    assert not any(m['tipo'] == 'critical' for m in vistas), vistas
    assert _linhasDaTabela(w)[0][-1] == 'arquivo entregue' and 'todas com o arquivo' in w.avisoLb.text(), \
        (_linhasDaTabela(w), w.avisoLb.text())
    w.close()
    return 'ida {0}; aviso antes: {1}'.format(_idaDoArquivo(arquivo), linhas[0])


@cenario
def item7_retomar_invalida_a_copia_anterior():
    """Retomar depois de um arquivo entregue (a cópia anterior existe fora da pasta): a pergunta avisa que o arquivo já foi entregue, o arquivo novo tem identidade nova, a cópia velha devolvida é recusada com campo_substituido e nada é finalizado, e o arquivo novo volta e finaliza."""
    import shutil
    arquivo = _prepararCampo(controle=False)
    velhaPasta = tempfile.mkdtemp(prefix='fumaca_campo_velho_')
    velha = os.path.join(velhaPasta, 'atividade-77.gpkg')
    shutil.copy(arquivo, velha)
    shutil.copy(arquivo + '.sha256', velha + '.sha256')
    os.remove(arquivo)
    os.remove(arquivo + '.sha256')
    w = _atividadesEmCampo()
    assert _linhasDaTabela(w)[0][-1] == 'arquivo entregue', _linhasDaTabela(w)
    vistas = _retomarNoPainel(w, 77, os.path.dirname(arquivo))
    w.close()
    perguntas = [m['texto'] for m in vistas if m['tipo'] == 'question']
    assert perguntas and 'JÁ FOI ENTREGUE' in perguntas[-1], vistas
    assert not any(m['tipo'] == 'critical' for m in vistas), vistas
    assert ESTADO.retomadas.get(77) == [None], 'a retomada sem motivo foi com corpo: {0}'.format(ESTADO.retomadas)
    idaVelha, idaNova = _idaDoArquivo(velha), _idaDoArquivo(arquivo)
    assert idaVelha != idaNova, 'o arquivo novo tem a identidade do anterior ({0})'.format(idaNova)
    _preencherControle(velha)
    desde = len(ESTADO.chamadas)
    vistasVelha = _devolverCampo(velha)
    erros = [m['texto'] for m in vistasVelha if m['tipo'] == 'critical']
    assert erros and 'SUBSTITUÍDO' in erros[-1] and 'campo_substituido' in erros[-1], vistasVelha
    assert not chamadas('PUT', '/api/gerencia_producao/finalizar_modo_local', desde), 'finalizou com a cópia velha'
    _preencherControle(arquivo)
    vistasNova = _devolverCampo(arquivo)
    assert any('finalizada' in m['texto'] for m in vistasNova if m['tipo'] == 'information'), vistasNova
    return 'velha {0} recusada, nova {1} finalizada: {2}'.format(idaVelha, idaNova, erros[-1][:90])


@cenario
def item7_retomar_recusas_nao_baixam():
    """Retomar recusado: o arquivo do clone já na pasta barra antes de qualquer chamada; campo_ja_devolvido diz para finalizar e nao_em_campo para atualizar, e nenhuma baixa arquivo."""
    _zerarCampo()
    with ESTADO.lock:
        ESTADO.iniciadas.add(77)
        ESTADO.emCampo.add(77)
    w = _atividadesEmCampo()
    cheia = tempfile.mkdtemp(prefix='fumaca_campo_')
    with open(os.path.join(cheia, 'atividade-77.gpkg'), 'wb') as f:
        f.write(b'arquivo que ja estava na pasta')
    desde = len(ESTADO.chamadas)
    vistas = _retomarNoPainel(w, 77, cheia)
    erros = [m['texto'] for m in vistas if m['tipo'] == 'critical']
    assert erros and 'Já existe o arquivo atividade-77.gpkg' in erros[-1] and 'Nada foi retomado' in erros[-1], vistas
    assert not chamadas('POST', '/api/versionamento/atividade/77/campo/retomar', desde), 'retomou com o arquivo na pasta'
    saidas = [erros[-1][:60]]
    for codigo, frase in (('campo_ja_devolvido', 'Finalize a atividade'), ('nao_em_campo', 'Atualize a lista')):
        with ESTADO.lock:
            ESTADO.retomarRecusa = codigo
        pasta = tempfile.mkdtemp(prefix='fumaca_campo_')
        desde = len(ESTADO.chamadas)
        vistas = _retomarNoPainel(w, 77, pasta)
        erros = [m['texto'] for m in vistas if m['tipo'] == 'critical']
        assert erros and codigo in erros[-1] and frase in erros[-1] and 'Nada foi retomado' in erros[-1], vistas
        assert chamadas('POST', '/api/versionamento/atividade/77/campo/retomar', desde), 'não chamou a retomada'
        assert not chamadas('GET', '/api/versionamento/atividade/77/campo', desde), 'baixou depois da recusa'
        assert not os.listdir(pasta), os.listdir(pasta)
        saidas.append(codigo)
    w.close()
    return ', '.join(saidas)


@cenario
def item7_devolver_sobe_campo_e_finaliza():
    """Devolver campo: lê tudo da sap_campo, sobe o arquivo (binário, em fluxo), SÓ ENTÃO chama finalizar_modo_local com o controle do arquivo, e grava as marcas depois."""
    arquivo = _prepararCampo()
    sha = _shaDoArquivo(arquivo)
    desde = len(ESTADO.chamadas)
    vistas = _devolverCampo(arquivo)
    lista = chamadas(desde=desde)
    subir = _indice(lista, 'POST', '/api/versionamento/atividade/77/campo')
    finalizar = _indice(lista, 'PUT', '/api/gerencia_producao/finalizar_modo_local')
    assert subir is not None, 'não subiu o campo: {0}'.format(vistas)
    assert finalizar is not None and finalizar > subir, 'finalizou antes de subir o campo'
    corpo = lista[subir]['corpo']
    assert corpo.get('sha256') == sha and corpo.get('content_type') == 'application/geopackage+sqlite3', corpo
    assert lista[finalizar]['status'] == 200, lista[finalizar]
    assert lista[finalizar]['corpo'] == {'atividade_id': 77, 'usuario_uuid': EXECUTOR,
                                        'data_inicio': INICIO_CAMPO, 'data_fim': FIM_CAMPO}, lista[finalizar]['corpo']
    registro = _registro(arquivo)
    assert (registro['enviado_sha256'], registro['enviado_repo_id'], registro['enviado_seq']) == (sha, 'atividade-77', 1), \
        'as marcas da devolução não ficaram na sap_campo: {0}'.format(registro)
    assert any('finalizada' in m['texto'] for m in vistas if m['tipo'] == 'information'), vistas
    assert not any(m['tipo'] == 'critical' for m in vistas), vistas
    return '{0} bytes enviados, finalizar {1}'.format(corpo.get('binario'), lista[finalizar]['status'])


@cenario
def item7_devolver_sem_controle_recusa_sem_servidor():
    """Devolver campo com o controle incompleto (sem usuario_uuid, sem nada, ou UUID que não é v4): recusa com o campo que falta, SEM nenhuma chamada ao servidor."""
    vistos = []
    for nome, preencher in (('sem usuario_uuid', lambda a: _preencherControle(a, usuarioUuid=None)),
                            ('sem controle', lambda a: None),
                            ('uuid que não é v4', lambda a: _preencherControle(a, usuarioUuid='u-1'))):
        arquivo = _prepararCampo(controle=False)
        preencher(arquivo)
        antes = _shaDoArquivo(arquivo)
        desde = len(ESTADO.chamadas)
        vistas = _devolverCampo(arquivo)
        feitas = [(c['metodo'], c['caminho']) for c in chamadas(desde=desde)]
        assert not feitas, '{0}: chamou o servidor: {1}'.format(nome, feitas)
        erros = [m['texto'] for m in vistas if m['tipo'] == 'critical']
        assert erros and 'usuario_uuid' in erros[-1] and 'Nada foi enviado' in erros[-1], (nome, vistas)
        assert 77 in ESTADO.emCampo, '{0}: a atividade saiu de campo'.format(nome)
        assert _shaDoArquivo(arquivo) == antes, '{0}: a recusa mexeu no arquivo'.format(nome)
        vistos.append(erros[-1])
    return vistos[0]


@cenario
def item7_finalizar_tipo4_conflito_abre_resolucao():
    """Devolver campo, tipo 4: o 409 conflito_versionamento abre a resolução do módulo comum e finaliza de novo."""
    from SAP_Gerente.modules.versionamento import painel
    arquivo = _prepararCampo()
    ESTADO.conflitosFinalizar = 1
    visto = {}

    def execFalso(dialogo):
        visto['linhas'] = dialogo.table.rowCount()
        visto['sessao'] = (dialogo.resolver.repo, dialogo.resolver.session)
        dialogo.table.selectRow(0)
        # "Manter a minha" descarta a edição do outro lado: com justificativa
        # (decisão do chefe de 2026-12-03, em branco é recusada).
        dialogo.decide('mine', reason='o campo confere com a vistoria', ask=False)
        visto['pendentes'] = dialogo.pending
        return QtWidgets.QDialog.DialogCode.Accepted

    desde = len(ESTADO.chamadas)
    with mock.patch.object(painel.ConflictDialog, 'exec', execFalso):
        vistas = _devolverCampo(arquivo)
    finais = chamadas('PUT', '/api/gerencia_producao/finalizar_modo_local', desde)
    assert [c['status'] for c in finais] == [409, 200], [c['status'] for c in finais]
    assert visto.get('sessao') == ('lote-10', 'sessao-1'), visto
    assert visto.get('linhas') == 1, 'a resolução não leu os itens da sessão: {0}'.format(visto)
    # Com a atividade do pacote, os itens, o revisado e a posição na fila vão
    # pelas rotas da atividade no SAP (3.56.0), que aceitam o gerente; o
    # repasse só lê, e o PUT nele levava 403 no servidor real (2026-12-05).
    itens_ = chamadas('GET', '/api/versionamento/atividade/77/sessao/itens', desde)
    resolve = chamadas('POST', '/api/versionamento/servico/repos/lote-10/sessions/sessao-1/resolve', desde)
    assert itens_ and all(c['autorizacao'] for c in itens_), 'itens da sessão sem token pelo SAP'
    putsNoRepasse = [c for c in ESTADO.chamadas[desde:]
                     if c['metodo'] == 'PUT' and '/api/versionamento/servico/' in c['caminho']]
    assert not putsNoRepasse, 'PUT pelo repasse, que o servidor recusa: {0}'.format(
        [c['caminho'] for c in putsNoRepasse])
    assert chamadas('PUT', '/api/versionamento/atividade/77/sessao/cursor', desde),         'a posição na fila não foi gravada pela rota da atividade'
    assert resolve, 'a decisão não foi gravada pelo repasse'
    # Sessão de merge (`mode` push, no lote): "o meu" é a origem, o trabalho de campo.
    assert (resolve[-1]['corpo'].get('result') or {}).get('properties') == {'nome': 'C'}, resolve[-1]['corpo']
    assert len(chamadas('POST', '/api/versionamento/atividade/77/campo', desde)) == 1, 'subiu o campo duas vezes'
    assert not any(m['tipo'] == 'critical' for m in vistas), vistas
    return 'sessão {0}, {1} item, pendentes depois {2}'.format(visto['sessao'], visto['linhas'], visto['pendentes'])


@cenario
def item7_finalizar_tipo4_conflito_fechado_e_reenvio():
    """Conflito com a tela fechada: mensagem com a sessão; a segunda devolução NÃO sobe o mesmo campo de novo (a marca na sap_campo muda os bytes, e vale a identidade)."""
    from SAP_Gerente.modules.versionamento import painel
    arquivo = _prepararCampo()
    ESTADO.conflitosFinalizar = 1
    sha = _shaDoArquivo(arquivo)
    desde = len(ESTADO.chamadas)
    with mock.patch.object(painel.ConflictDialog, 'exec',
                           lambda d: QtWidgets.QDialog.DialogCode.Rejected):
        vistas = _devolverCampo(arquivo)
    erros = [m['texto'] for m in vistas if m['tipo'] == 'critical']
    assert erros and 'sessao-1' in erros[-1] and 'continua em modo local' in erros[-1], vistas
    assert [c['status'] for c in chamadas('PUT', '/api/gerencia_producao/finalizar_modo_local', desde)] == [409]
    registro = _registro(arquivo)
    assert registro['enviado_sha256'] == sha and registro['enviado_seq'] == 1, registro
    assert _shaDoArquivo(arquivo) != sha, 'a marca não mudou os bytes: o reenvio não exercita a identidade'
    desde = len(ESTADO.chamadas)
    vistas = _devolverCampo(arquivo)
    assert not chamadas('POST', '/api/versionamento/atividade/77/campo', desde), 'subiu de novo o mesmo campo'
    assert [c['status'] for c in chamadas('PUT', '/api/gerencia_producao/finalizar_modo_local', desde)] == [200]
    return erros[-1].replace('\n', ' | ')


# Justificativa da resolução (decisão de 2026-10-15, a mesma do SAP Operador
# 4.4.1, e decisão do chefe de 2026-12-03 na tela nova do Operador,
# `conflitos/dialogo.py`): obrigatória em "Editar resultado" e quando o
# resultado DESCARTA a edição do outro lado ("Manter a minha" contra a outra
# edição, `conflitos.nucleo.discarded_fields`), recusada na tela antes de
# enviar; opcional em "Manter a outra" e na depreciação, que em branco vão com
# o nome da decisão (`painel.UNJUSTIFIED`, os textos do dsg-edit). O servidor
# falso recusa a justificativa em branco como o serviço real (409). Um cenário
# por eixo.

RESOLVE = '/api/versionamento/servico/repos/lote-10/sessions/sessao-1/resolve'


def _telaDeConflito(depreciado=False):
    # A tela de conflito do módulo comum sobre a sessão do 409 do finalizar
    # (merge no lote-10, "o meu" é o trabalho de campo), com o cliente do
    # serviço e as rotas da atividade (77) montados como o
    # `devolverCampo.resolverConflito` monta.
    from SAP_Gerente.modules.versionamento import client as clienteVersionamento
    from SAP_Gerente.modules.versionamento import painel
    with ESTADO.lock:
        ESTADO.sessaoResolvida = False
        ESTADO.itemDepreciado = depreciado
    cliente = clienteVersionamento.Client(clienteVersionamento.service_base(sap.getServer()), token=sap.getToken)
    dialogo = painel.ConflictDialog(None, painel.SessionResolver(
        cliente, 'lote-10', 'sessao-1', sap=sap.rotasDaSessao(77)))
    dialogo.table.selectRow(0)
    APP.processEvents()
    return painel, dialogo


def _formulario(razao='', resultado=None, visto=None):
    # `Form.exec` falso: preenche a justificativa (e o resultado), aperta OK e
    # devolve o que o formulário decidiu; `visto` guarda a recusa mostrada.
    def executar(dialogo):
        if resultado is not None:
            dialogo.controls['result'][0].setPlainText(json.dumps(resultado, ensure_ascii=False))
        dialogo.controls['reason'][0].setPlainText(razao)
        dialogo.accept()
        if visto is not None:
            problema = getattr(dialogo, 'problem', None)
            visto['problema'] = problema.text() if problema is not None else None
        aceito = dialogo.result() == QtWidgets.QDialog.DialogCode.Accepted.value
        return QtWidgets.QDialog.DialogCode.Accepted if aceito else QtWidgets.QDialog.DialogCode.Rejected
    return executar


def _textoDoPainel(painel, nome):
    # O texto do plugin; o plugin anterior à 2.4.2 não o tem.
    return getattr(painel, nome, '(ausente no plugin: {0})'.format(nome))


def _recusaDoDescarte(painel):
    # O texto da recusa da justificativa em branco quando o resultado descarta
    # a edição do outro lado; o plugin anterior à tela nova não o tem.
    regras = getattr(painel, 'conflict_rules', None)
    return getattr(regras, 'DISCARD_REASON_REQUIRED', '(ausente no plugin: DISCARD_REASON_REQUIRED)')


def _decisao(desde):
    # A única decisão do trecho: o corpo do POST resolve, aceito (200).
    feitas = chamadas('POST', RESOLVE, desde)
    assert len(feitas) == 1, 'esperava 1 pedido de resolução: {0}'.format(
        [(c['status'], c['corpo']) for c in feitas])
    assert feitas[0]['status'] == 200, 'o serviço recusou a resolução: {0} {1}'.format(
        feitas[0]['status'], feitas[0]['corpo'])
    return feitas[0]['corpo']


@cenario
def item7_resolucao_manter_a_minha_em_branco_recusada():
    """"Usar a minha" em todos os campos (`conflictAllMine`) e "Gravar o resultado" sem completar a justificativa sugerida ("Mantive a minha edição.") descarta a edição do outro lado (o nome B do lote): recusada na tela com o motivo (`conflitos.nucleo.DISCARD_REASON_REQUIRED`) e nada vai ao serviço (decisão do chefe de 2026-12-03; os botões do painel encaixado de 2026-12-11 só preenchem o Resultado). Reprova a tela anterior, que gravava "Manter o meu (sem justificativa)"."""
    painel, dialogo = _telaDeConflito()
    assert dialogo.allMine.objectName() == 'conflictAllMine' and dialogo.allMine.text() == 'Usar a minha', \
        (dialogo.allMine.objectName(), dialogo.allMine.text())
    desde = len(ESTADO.chamadas)
    dialogo.allMine.click()
    assert dialogo.reason.text() == 'Mantive a minha edição. ', dialogo.reason.text()
    dialogo.edit.click()
    feitas = chamadas('POST', RESOLVE, desde)
    assert not feitas, '"Manter a minha" em branco foi ao serviço: {0}'.format(
        [(c['status'], c['corpo']) for c in feitas])
    assert dialogo.notice.text().startswith(_recusaDoDescarte(painel)), dialogo.notice.text()
    dialogo.close()
    return dialogo.notice.text()


@cenario
def item7_resolucao_manter_a_minha_com_justificativa():
    """"Usar a minha" em todos os campos e a justificativa no campo da tela: "Gravar o resultado" grava a justificativa digitada e o lado do campo (caminho feliz)."""
    painel, dialogo = _telaDeConflito()
    dialogo.allMine.click()
    dialogo.reason.setText('o campo confere com a vistoria')
    desde = len(ESTADO.chamadas)
    dialogo.edit.click()
    corpo = _decisao(desde)
    assert corpo['reason'] == 'o campo confere com a vistoria', corpo
    assert corpo['result']['properties'] == {'nome': 'C'} and corpo['delete'] is False, corpo
    assert dialogo.notice.text().startswith('Decisão gravada'), dialogo.notice.text()
    dialogo.close()
    return 'reason {0!r}, result {1}'.format(corpo['reason'], corpo['result'])


@cenario
def item7_resolucao_manter_a_outra_sem_justificativa():
    """"Usar a outra" em todos os campos (`conflictAllTheirs`), sem completar a justificativa: não descarta a edição do outro lado, então grava com a justificativa que a escolha sugere ("Usei a do lote.", painel encaixado de 2026-12-11) e o lado do lote."""
    painel, dialogo = _telaDeConflito()
    assert dialogo.allTheirs.objectName() == 'conflictAllTheirs' and dialogo.allTheirs.text() == 'Usar a outra', \
        (dialogo.allTheirs.objectName(), dialogo.allTheirs.text())
    desde = len(ESTADO.chamadas)
    dialogo.allTheirs.click()
    dialogo.edit.click()
    corpo = _decisao(desde)
    assert corpo['reason'] == 'Usei a do lote.', corpo
    assert corpo['result']['properties'] == {'nome': 'B'} and corpo['delete'] is False, corpo
    dialogo.close()
    return 'reason {0!r}, result {1}'.format(corpo['reason'], corpo['result'])


@cenario
def item7_resolucao_justificativa_so_espacos():
    """Justificativa só de espaços vale como em branco: "Manter a minha", que descarta a outra edição, é recusada e nada vai ao serviço."""
    painel, dialogo = _telaDeConflito()
    desde = len(ESTADO.chamadas)
    dialogo.guard(lambda: dialogo.decide('mine', reason='   ', ask=False))
    feitas = chamadas('POST', RESOLVE, desde)
    assert not feitas, 'justificativa só de espaços foi ao serviço: {0}'.format(
        [(c['status'], c['corpo']) for c in feitas])
    assert dialogo.notice.text().startswith(_recusaDoDescarte(painel)), dialogo.notice.text()
    dialogo.close()
    return dialogo.notice.text()


@cenario
def item7_resolucao_justificativa_digitada_vai_aparada():
    """Justificativa digitada vai sem os espaços das pontas: "Manter a outra" com "  o lote vale  " grava "o lote vale"."""
    painel, dialogo = _telaDeConflito()
    desde = len(ESTADO.chamadas)
    dialogo.guard(lambda: dialogo.decide('theirs', reason='  o lote vale  ', ask=False))
    corpo = _decisao(desde)
    assert corpo['reason'] == 'o lote vale', corpo
    dialogo.close()
    return 'reason {0!r}'.format(corpo['reason'])


@cenario
def item7_resolucao_campo_justificativa_na_tela():
    """A tela de conflito tem o campo "Justificativa": o texto digitado nele vai com "Usar a minha" e "Gravar o resultado", e o campo se limpa depois de gravar."""
    painel, dialogo = _telaDeConflito()
    campo = dialogo.findChild(QtWidgets.QLineEdit, 'conflictReason')
    assert campo is not None, 'a tela de conflito não tem o campo de justificativa (conflictReason)'
    assert campo.accessibleName() == 'Justificativa', campo.accessibleName()
    dialogo.allMine.click()
    campo.setText('o campo confere com a vistoria')
    desde = len(ESTADO.chamadas)
    dialogo.edit.click()
    corpo = _decisao(desde)
    assert corpo['reason'] == 'o campo confere com a vistoria', corpo
    assert campo.text() == '', 'o campo não se limpou depois de gravar: {0!r}'.format(campo.text())
    dialogo.close()
    return 'reason {0!r}, campo depois {1!r}'.format(corpo['reason'], campo.text())


@cenario
def item7_resolucao_editar_em_branco_recusada_no_formulario():
    """"Editar" com a justificativa em branco: o valor digitado na tabela campo a campo (a tela da 4.5.0 do Operador, que trocou o formulário "Editar resultado" por "Gravar o resultado") é recusado na tela, com o motivo, e nada vai ao serviço."""
    painel, dialogo = _telaDeConflito()
    desde = len(ESTADO.chamadas)
    dialogo.set_choice('nome', 'edit')
    dialogo.set_typed('nome', 'C corrigido')
    dialogo.reason.setText('  ')
    dialogo.edit.click()
    feitas = chamadas('POST', RESOLVE, desde)
    assert not feitas, 'a edição sem justificativa foi ao serviço: {0}'.format(
        [(c['status'], c['corpo']) for c in feitas])
    esperado = _textoDoPainel(painel, 'EDIT_REASON_REQUIRED')
    assert dialogo.notice.text() == esperado, 'recusa mostrada na tela: {0!r}'.format(dialogo.notice.text())
    dialogo.close()
    return dialogo.notice.text()


@cenario
def item7_resolucao_editar_em_branco_sem_formulario():
    """"Editar resultado" em branco sem o formulário (decisão programática): recusado antes de enviar, com a mensagem na tela."""
    painel, dialogo = _telaDeConflito()
    desde = len(ESTADO.chamadas)
    dialogo.guard(lambda: dialogo.decide('edit', reason='', edited={'nome': 'C corrigido'}, ask=False))
    feitas = chamadas('POST', RESOLVE, desde)
    assert not feitas, 'a edição sem justificativa foi ao serviço: {0}'.format(
        [(c['status'], c['corpo']) for c in feitas])
    esperado = _textoDoPainel(painel, 'EDIT_REASON_REQUIRED')
    assert dialogo.notice.text() == esperado, dialogo.notice.text()
    dialogo.close()
    return dialogo.notice.text()


@cenario
def item7_resolucao_editar_com_justificativa():
    """"Editar" com justificativa grava o resultado composto com o valor digitado na tabela e a justificativa digitada (controle)."""
    painel, dialogo = _telaDeConflito()
    desde = len(ESTADO.chamadas)
    dialogo.set_choice('nome', 'edit')
    dialogo.set_typed('nome', 'C corrigido')
    dialogo.reason.setText('nome conferido no campo')
    dialogo.edit.click()
    corpo = _decisao(desde)
    assert corpo['reason'] == 'nome conferido no campo', corpo
    assert corpo['result']['properties'] == {'nome': 'C corrigido'} and corpo['delete'] is False, corpo
    dialogo.close()
    return 'reason {0!r}, result {1}'.format(corpo['reason'], corpo['result'])


@cenario
def item7_resolucao_depreciacao_sem_justificativa():
    """Item contra depreciação com a justificativa em branco: grava "Aceitar a depreciação (sem justificativa)" e a feição ausente."""
    try:
        painel, dialogo = _telaDeConflito(depreciado=True)
        assert dialogo.items and dialogo.items[0].get('only_absent'), dialogo.items
        desde = len(ESTADO.chamadas)
        with mock.patch.object(painel.Form, 'exec', _formulario(razao='')):
            dialogo.deprecation.click()
        corpo = _decisao(desde)
        assert corpo['reason'] == 'Aceitar a depreciação (sem justificativa)', corpo
        assert corpo['delete'] is True and corpo['result'] is None and corpo['id'] == servidor_falso.ITEM_DEPRECIADO, corpo
        dialogo.close()
    finally:
        with ESTADO.lock:
            ESTADO.itemDepreciado = False
    return 'reason {0!r}, delete {1}'.format(corpo['reason'], corpo['delete'])


@cenario
def item7_finalizar_tipo4_nao_em_campo_confere():
    """nao_em_campo na devolução (fora de campo e sem arquivo devolvido desta ida): sem marca na sap_campo, confere o arquivo com o clone no servidor e finaliza só sem versão a mais; com a marca de uma devolução ANTERIOR a uma edição, para sem finalizar."""
    sapcampo = _sapcampo()
    arquivo = _campoReal()
    ESTADO.emCampo.discard(77)
    ESTADO.geracaoClone[77] = _versoesCapturadas(arquivo)
    desde = len(ESTADO.chamadas)
    vistas = _devolverCampo(arquivo)
    finais = chamadas('PUT', '/api/gerencia_producao/finalizar_modo_local', desde)
    assert [c['status'] for c in chamadas('POST', '/api/versionamento/atividade/77/campo', desde)] == [409]
    assert [c['status'] for c in chamadas('GET', '/api/versionamento/servico/repos/atividade-77/status', desde)] == [200], \
        'finalizou sem conferir o arquivo com o clone no servidor'
    assert [c['status'] for c in finais] == [200], vistas
    assert not any(m['tipo'] == 'critical' for m in vistas), vistas
    assert _registro(arquivo)['enviado_seq'] == 3, 'a marca conferida não foi gravada'
    arquivo = _prepararCampo()
    ESTADO.emCampo.discard(77)
    # A marca diz que voltou o arquivo com 0 versões capturadas; este tem 1.
    sapcampo.gravarEnvio(arquivo, '0' * 64, 'atividade-77', 0)
    desde = len(ESTADO.chamadas)
    vistas = _devolverCampo(arquivo)
    assert not chamadas('PUT', '/api/gerencia_producao/finalizar_modo_local', desde), 'finalizou com edições perdidas'
    assert not chamadas('POST', '/api/versionamento/atividade/77/campo', desde), 'tentou subir de novo'
    erros = [m['texto'] for m in vistas if m['tipo'] == 'critical']
    assert erros and 'depois de devolvido' in erros[-1], vistas
    return erros[-1]


@cenario
def item7_finalizar_tipo4_arquivo_mudado_no_campo():
    """Arquivo mudado no campo (o quadro Controle gravou na sap_campo, o SAP Operador deixou a conferência ao lado): sobe o arquivo de agora, não o SHA-256 do Preparar."""
    arquivo = _prepararCampo(controle=False)
    lado = _sapcampo().lerSha256(arquivo)
    _preencherControle(arquivo)
    with open(arquivo + '.sap-conferido.json', 'w', encoding='utf-8') as f:
        json.dump({'repo_id': 'atividade-77', 'sha256': lado}, f)
    agora = _shaDoArquivo(arquivo)
    assert lado != agora, 'o controle não mudou os bytes: o cenário não exercita nada'
    desde = len(ESTADO.chamadas)
    vistas = _devolverCampo(arquivo)
    subidas = chamadas('POST', '/api/versionamento/atividade/77/campo', desde)
    assert len(subidas) == 1 and subidas[0]['corpo']['sha256'] == agora, subidas
    assert [c['status'] for c in chamadas('PUT', '/api/gerencia_producao/finalizar_modo_local', desde)] == [200], vistas
    assert _registro(arquivo)['enviado_sha256'] == agora
    assert not any(m['tipo'] == 'critical' for m in vistas), vistas
    return 'subiu o sha256 de agora ({0}...), não o do Preparar ({1}...)'.format(agora[:12], lado[:12])


def _gpkgComEdicaoSoNoWal(destino):
    # O estado de um GeoPackage que o QGIS editou e não consolidou: a edição
    # está só no `-wal`, e a `sap_campo` com o controle está no arquivo.
    # Copiado enquanto a conexão que editou está aberta (o fechamento faria o
    # checkpoint).
    import shutil
    import sqlite3
    sapcampo = _sapcampo()
    registro = sapcampo.ler(destino)
    for resto in (destino, destino + '-wal', destino + '-shm'):
        if os.path.exists(resto):
            os.remove(resto)
    origem = os.path.join(tempfile.mkdtemp(prefix='fumaca_wal_'), 'origem.gpkg')
    conexao = sqlite3.connect(origem)
    conexao.execute('CREATE TABLE f_teste (dsg_id TEXT PRIMARY KEY, nome TEXT)')
    conexao.execute("INSERT INTO f_teste VALUES ('f-1', 'antes')")
    conexao.commit()
    conexao.close()
    sapcampo.criar(origem, registro['atividade_id'], registro['pacote'], registro['moldura'])
    _preencherControle(origem)
    conexao = sqlite3.connect(origem)
    conexao.execute('PRAGMA journal_mode=WAL')
    conexao.execute('PRAGMA wal_checkpoint(TRUNCATE)')
    conexao.execute('PRAGMA wal_autocheckpoint=0')
    conexao.execute("UPDATE f_teste SET nome = 'editado em campo' WHERE dsg_id = 'f-1'")
    conexao.commit()
    for sufixo in ('', '-wal'):
        shutil.copyfile(origem + sufixo, destino + sufixo)
    conexao.close()


def _nomeNoArquivo(conteudo):
    # Abre bytes de GeoPackage SOZINHOS (sem `-wal`) e lê a feição de teste.
    import sqlite3
    caminho = os.path.join(tempfile.mkdtemp(prefix='fumaca_lido_'), 'lido.gpkg')
    with open(caminho, 'wb') as f:
        f.write(conteudo)
    conexao = sqlite3.connect(caminho)
    try:
        return conexao.execute("SELECT nome FROM f_teste WHERE dsg_id = 'f-1'").fetchone()[0]
    finally:
        conexao.close()


@cenario
def item7_finalizar_tipo4_consolida_o_wal():
    """Edição só no -wal: o checkpoint TRUNCATE a leva para o arquivo ANTES de ler a sap_campo e subir; sem ele, ela não chegaria."""
    arquivo = _prepararCampo()
    _gpkgComEdicaoSoNoWal(arquivo)
    with open(arquivo, 'rb') as f:
        semGuarda = _nomeNoArquivo(f.read())
    assert semGuarda == 'antes', 'a preparação não deixou a edição só no -wal: {0}'.format(semGuarda)
    desde = len(ESTADO.chamadas)
    vistas = _devolverCampo(arquivo)
    assert chamadas('POST', '/api/versionamento/atividade/77/campo', desde), 'não subiu: {0}'.format(vistas)
    recebido = _nomeNoArquivo(ESTADO.ultimoBinario)
    assert recebido == 'editado em campo', 'a edição do -wal não chegou ao corpo enviado: {0}'.format(recebido)
    wal = arquivo + '-wal'
    assert not os.path.exists(wal) or os.path.getsize(wal) == 0, 'sobrou -wal com conteúdo'
    assert [c['status'] for c in chamadas('PUT', '/api/gerencia_producao/finalizar_modo_local', desde)] == [200], vistas
    return 'só o arquivo: {0!r}; corpo enviado: {1!r}'.format(semGuarda, recebido)


@cenario
def item7_finalizar_tipo4_wal_em_uso_recusa():
    """Arquivo em uso (leitor aberto segura o -wal): recusa com mensagem clara e não sobe nem finaliza."""
    import sqlite3
    arquivo = _prepararCampo()
    _gpkgComEdicaoSoNoWal(arquivo)
    leitor = sqlite3.connect(arquivo, isolation_level=None)
    try:
        leitor.execute('BEGIN')
        leitor.execute('SELECT count(*) FROM f_teste').fetchone()
        desde = len(ESTADO.chamadas)
        vistas = _devolverCampo(arquivo)
    finally:
        leitor.execute('COMMIT')
        leitor.close()
    assert not chamadas('POST', '/api/versionamento/atividade/77/campo', desde), 'subiu o arquivo em uso'
    assert not chamadas('PUT', '/api/gerencia_producao/finalizar_modo_local', desde), 'finalizou'
    erros = [m['texto'] for m in vistas if m['tipo'] == 'critical']
    assert erros and 'atividade-77.gpkg-wal' in erros[-1] and 'Nada foi enviado' in erros[-1], vistas
    return erros[-1]


@cenario
def item7_finalizar_tipo4_recusas_do_campo():
    """field_diverged, field_tampered e campo_pendente: mensagem clara e nenhuma finalização calada."""
    vistos = []
    for recusa in ('field_diverged', 'field_tampered'):
        arquivo = _prepararCampo()
        ESTADO.campoRecusa = recusa
        desde = len(ESTADO.chamadas)
        vistas = _devolverCampo(arquivo)
        erros = [m['texto'] for m in vistas if m['tipo'] == 'critical']
        assert erros and recusa in erros[-1] and 'Nada mudou no servidor' in erros[-1], (recusa, vistas)
        assert not chamadas('PUT', '/api/gerencia_producao/finalizar_modo_local', desde), \
            '{0}: finalizou com o campo recusado'.format(recusa)
        assert _registro(arquivo)['enviado_sha256'] is None, recusa
        vistos.append(recusa)
    arquivo = _prepararCampo()
    ESTADO.campoPendenteSempre = True
    vistas = _devolverCampo(arquivo)
    erros = [m['texto'] for m in vistas if m['tipo'] == 'critical']
    assert erros and 'campo_pendente' in erros[-1], vistas
    assert not any(m['tipo'] == 'information' for m in vistas), vistas
    vistos.append('campo_pendente')
    return ', '.join(vistos)


def _repositorioDeCampo(caminho, repo='atividade-77'):
    # Um GeoPackage de campo com a parte do repositório do versionamento que a
    # devolução lê (`dsg_meta`, `dsg_seq`, `dsg_revisions`) e uma tabela
    # editável cuja captura faz `dsg_seq` andar, como os gatilhos do serviço
    # (`storage-gpkg`). Criado pelo GDAL, para o QGIS abri-lo pelo `ogr` como
    # abre o de verdade. Fica com 3 versões capturadas, 2 pendentes de registro.
    import sqlite3
    from osgeo import ogr
    ds = ogr.GetDriverByName('GPKG').CreateDataSource(caminho)
    camada = ds.CreateLayer('f_teste', geom_type=ogr.wkbNone)
    for nome in ('dsg_id', 'nome'):
        camada.CreateField(ogr.FieldDefn(nome, ogr.OFTString))
    ds = None
    conexao = sqlite3.connect(caminho, isolation_level=None)
    conexao.executescript('''
        CREATE TABLE dsg_meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
        CREATE TABLE dsg_seq (k INTEGER PRIMARY KEY CHECK (k = 1), last INTEGER NOT NULL);
        INSERT INTO dsg_seq VALUES (1, 0);
        CREATE TABLE dsg_revisions (rev_seq INTEGER PRIMARY KEY, id TEXT NOT NULL UNIQUE,
          seq_first INTEGER, seq_last INTEGER);
        CREATE TRIGGER f_teste_captura_insert AFTER INSERT ON f_teste
          BEGIN UPDATE dsg_seq SET last = last + 1 WHERE k = 1; END;
        CREATE TRIGGER f_teste_captura_update AFTER UPDATE ON f_teste
          BEGIN UPDATE dsg_seq SET last = last + 1 WHERE k = 1; END;
        CREATE TRIGGER f_teste_captura_delete AFTER DELETE ON f_teste
          BEGIN UPDATE dsg_seq SET last = last + 1 WHERE k = 1; END;
    ''')
    conexao.executemany('INSERT INTO dsg_meta VALUES (?, ?)', [
        ('family', 'dsg-versioning'), ('repo_id', repo), ('parent_id', 'lote-10')])
    conexao.execute("INSERT INTO f_teste (dsg_id, nome) VALUES ('f-1', 'do servidor')")
    conexao.execute("INSERT INTO dsg_revisions VALUES (1, 'rev-1', 1, 1)")
    conexao.execute("INSERT INTO f_teste (dsg_id, nome) VALUES ('f-2', 'de campo')")
    conexao.execute("UPDATE f_teste SET nome = 'de campo, editado' WHERE dsg_id = 'f-2'")
    conexao.execute('PRAGMA journal_mode=WAL')
    conexao.close()


def _versoesCapturadas(caminho):
    import sqlite3
    conexao = sqlite3.connect(caminho)
    try:
        return conexao.execute('SELECT last FROM dsg_seq WHERE k = 1').fetchone()[0]
    finally:
        conexao.close()


def _abrirNoQgis(caminho, editar=False):
    # O gerente (ou o operador) reabre o arquivo devolvido no QGIS, pelo `ogr`,
    # e opcionalmente grava uma edição nova nele.
    from qgis.core import QgsFeature, QgsProject, QgsVectorLayer
    camada = QgsVectorLayer(caminho + '|layername=f_teste', 'campo reaberto', 'ogr')
    assert camada.isValid(), 'o QGIS não abriu o arquivo de campo: {0}'.format(camada.error().summary())
    QgsProject.instance().addMapLayer(camada)
    lidas = sorted(f['nome'] for f in camada.getFeatures())
    if editar:
        assert camada.startEditing()
        nova = QgsFeature(camada.fields())
        nova['dsg_id'] = 'f-3'
        nova['nome'] = 'gravada depois da devolução'
        assert camada.addFeature(nova)
        assert camada.commitChanges(), camada.commitErrors()
    QgsProject.instance().removeMapLayer(camada.id())
    APP.processEvents()
    return lidas


def _devolverComConflito(arquivo):
    # Primeira devolução: o arquivo volta ao servidor e o merge para num
    # conflito, com a tela fechada. A atividade continua em modo local.
    from SAP_Gerente.modules.versionamento import painel
    ESTADO.conflitosFinalizar = 1
    desde = len(ESTADO.chamadas)
    with mock.patch.object(painel.ConflictDialog, 'exec',
                           lambda d: QtWidgets.QDialog.DialogCode.Rejected):
        vistas = _devolverCampo(arquivo)
    assert [c['status'] for c in chamadas('POST', '/api/versionamento/atividade/77/campo', desde)] == [200], vistas
    assert [c['status'] for c in chamadas('PUT', '/api/gerencia_producao/finalizar_modo_local', desde)] == [409], vistas
    return _registro(arquivo)


def _campoReal():
    # O arquivo preparado trocado por um repositório que o QGIS abre pelo
    # `ogr` (3 versões capturadas), com a MESMA `sap_campo` e o controle.
    sapcampo = _sapcampo()
    arquivo = _prepararCampo(controle=False)
    registro = sapcampo.ler(arquivo)
    os.remove(arquivo)
    _repositorioDeCampo(arquivo)
    sapcampo.criar(arquivo, registro['atividade_id'], registro['pacote'], registro['moldura'])
    _preencherControle(arquivo)
    return arquivo


@cenario
def item7_finalizar_tipo4_devolvido_e_reaberto_no_qgis():
    """Devolvido, reaberto no QGIS (nenhuma edição) e devolvido de novo: compara a identidade do repositório, não sobe de novo e finaliza."""
    arquivo = _campoReal()
    registro = _devolverComConflito(arquivo)
    lidas = _abrirNoQgis(arquivo)
    assert lidas == ['de campo, editado', 'do servidor'], lidas
    agora = _shaDoArquivo(arquivo)
    assert agora != registro['enviado_sha256'], 'os bytes não mudaram: o cenário não exercita a identidade'
    assert _versoesCapturadas(arquivo) == 3, 'reabrir capturou versão nova'
    desde = len(ESTADO.chamadas)
    vistas = _devolverCampo(arquivo)
    assert not chamadas('POST', '/api/versionamento/atividade/77/campo', desde), 'subiu de novo o arquivo já devolvido'
    assert [c['status'] for c in chamadas('PUT', '/api/gerencia_producao/finalizar_modo_local', desde)] == [200], vistas
    assert not any(m['tipo'] == 'critical' for m in vistas), vistas
    assert registro.get('enviado_repo_id') == 'atividade-77' and registro.get('enviado_seq') == 3, \
        'a devolução não marcou a identidade e as versões do arquivo: {0}'.format(registro)
    return 'bytes mudaram ({0}... -> {1}...), identidade igual, finalizado sem subir de novo'.format(
        registro['enviado_sha256'][:10], agora[:10])


@cenario
def item7_finalizar_tipo4_edicao_depois_da_devolucao_recusa():
    """Devolvido e editado depois no QGIS: a edição nova não some calada; recusa com o motivo, sem subir nem finalizar."""
    arquivo = _campoReal()
    _devolverComConflito(arquivo)
    _abrirNoQgis(arquivo, editar=True)
    assert _versoesCapturadas(arquivo) == 4, 'a edição no QGIS não foi capturada'
    desde = len(ESTADO.chamadas)
    vistas = _devolverCampo(arquivo)
    assert not chamadas('PUT', '/api/gerencia_producao/finalizar_modo_local', desde), 'finalizou com edição perdida'
    assert not chamadas('POST', '/api/versionamento/atividade/77/campo', desde), 'tentou subir o arquivo editado'
    erros = [m['texto'] for m in vistas if m['tipo'] == 'critical']
    assert erros and '1 edição(ões) gravada(s) depois de devolvido' in erros[-1] and 'nada foi finalizado' in erros[-1], vistas
    return erros[-1]


@cenario
def item7_finalizar_tipo4_marca_perdida_e_edicao_nova_recusa():
    """Devolução aceita e a marca não gravada na sap_campo; depois, edição nova no QGIS: o servidor recusa o outro arquivo (409 campo_ja_devolvido, o primeiro vale, decisão de 2026-12-05), e o Gerente para com a mensagem do que fazer, sem conferir pela geração e sem finalizar. Reprova o Gerente que só repassava a frase do servidor."""
    sapcampo = _sapcampo()
    arquivo = _campoReal()
    desde = len(ESTADO.chamadas)
    with mock.patch.object(sapcampo, 'gravarEnvio', side_effect=sapcampo.SapCampoError('o disco encheu (falso)')):
        vistas = _devolverCampo(arquivo)
    assert [c['status'] for c in chamadas('POST', '/api/versionamento/atividade/77/campo', desde)] == [200], vistas
    assert not chamadas('PUT', '/api/gerencia_producao/finalizar_modo_local', desde), vistas
    erros = [m['texto'] for m in vistas if m['tipo'] == 'critical']
    assert erros and 'a marca da devolução não foi gravada' in erros[-1], vistas
    assert _registro(arquivo)['enviado_sha256'] is None, 'a marca foi gravada'
    assert ESTADO.geracaoClone.get(77) == 3, ESTADO.geracaoClone
    _abrirNoQgis(arquivo, editar=True)
    assert _versoesCapturadas(arquivo) == 4, 'a edição no QGIS não foi capturada'
    desde = len(ESTADO.chamadas)
    vistas = _devolverCampo(arquivo)
    assert [(c['status'], (c['corpo'] or {}).get('binario') is not None)
            for c in chamadas('POST', '/api/versionamento/atividade/77/campo', desde)] == [(409, True)], vistas
    assert not chamadas('PUT', '/api/gerencia_producao/finalizar_modo_local', desde), 'finalizou com a edição nova perdida'
    assert not chamadas('GET', '/api/versionamento/servico/repos/atividade-77/status', desde), \
        'conferiu pela geração depois do campo_ja_devolvido'
    erros = [m['texto'] for m in vistas if m['tipo'] == 'critical']
    assert erros and 'campo_ja_devolvido' in erros[-1] and 'o primeiro devolvido vale' in erros[-1] \
        and 'nada foi finalizado' in erros[-1] and '"Devolver campo" com o arquivo que foi devolvido' in erros[-1], vistas
    assert _registro(arquivo)['enviado_sha256'] is None, 'gravou a marca de uma devolução recusada'
    return erros[-1].replace('\n', ' | ')


@cenario
def item7_finalizar_tipo4_marca_perdida_mesmo_arquivo_finaliza():
    """Devolução aceita e a marca não gravada; o MESMO arquivo de novo: o servidor o aceita como foi (already_returned, decisão de 2026-12-05), e a devolução grava a marca e finaliza."""
    sapcampo = _sapcampo()
    arquivo = _campoReal()
    with mock.patch.object(sapcampo, 'gravarEnvio', side_effect=sapcampo.SapCampoError('o disco encheu (falso)')):
        _devolverCampo(arquivo)
    sha = _shaDoArquivo(arquivo)
    desde = len(ESTADO.chamadas)
    vistas = _devolverCampo(arquivo)
    subidas = chamadas('POST', '/api/versionamento/atividade/77/campo', desde)
    assert [c['status'] for c in subidas] == [200] and subidas[0]['corpo']['sha256'] == sha, subidas
    assert [c['status'] for c in chamadas('PUT', '/api/gerencia_producao/finalizar_modo_local', desde)] == [200], vistas
    assert not any(m['tipo'] == 'critical' for m in vistas), vistas
    registro = _registro(arquivo)
    assert (registro['enviado_sha256'], registro['enviado_seq']) == (sha, 3), registro
    return 'mesmo sha256 aceito ({0}...), marca gravada e finalizado'.format(sha[:12])


# "Cancelar campo" (decisão do chefe de 2026-12-05, contrato do
# versionamento, seção 15): no mesmo lugar do "Preparar campo" e do "Devolver
# campo", com motivo obrigatório e confirmação que diz que o trabalho de campo
# não devolvido se perde. O 409 `em_campo` do reinício e da zona de perigo
# ganha o caminho pelas ações do painel.

ROTA_CANCELAR = '/api/versionamento/atividade/77/campo/cancelar'
MOTIVO_CANCELAR = 'notebook do campo perdido na viagem'


def _cancelarNoPainel(atividade, motivo):
    w = abrir('Cancelar campo')
    w.activityIdLe.setText(str(atividade))
    w.motivoTe.setPlainText(motivo)
    inicio = len(MENSAGENS)
    w.okBtn.click()
    APP.processEvents()
    QtWidgets.QApplication.restoreOverrideCursor()
    w.close()
    return MENSAGENS[inicio:]


@cenario
def fase4_devolver_campo_gestos_seguem_o_renome_e_a_linhagem():
    """Devolver campo (2.14.0, fase 4): o arquivo foi a campo antes de uma revisão do modelo e volta depois de o lote subir. O gesto gravado na classe que o lote renomeou vai ao SAP com o nome novo; o da classe transferida ou fundida vai como está, e o SAP 3.66.0 o leva à sucessora pela linhagem; o da feição sem sucessora única volta com o 409 `gesto_sem_sucessora`, e o gerente lê a frase do SAP, sem finalizar, com os gestos pendentes no arquivo. Reprova a entrega das 15:09 (o gesto do renome ia com a classe velha)."""
    sapcampo = _sapcampo()
    ANTIGA, NOVA = 'edgv.classe_antiga_a', 'edgv.classe_renomeada_a'
    RETIRADA, TRANSFERIDA = 'edgv.classe_retirada_a', 'edgv.classe_transferida_a'
    ESTADO.datasetsExtra = [{'name': RETIRADA, 'fields': [], 'geometry_type': 'MultiPolygon', 'srid': 4674, 'retired': True},
                            {'name': NOVA, 'fields': [], 'geometry_type': 'MultiPolygon', 'srid': 4674,
                             'former_names': [ANTIGA]}]
    ESTADO.campoNoLote = True
    finalizar = '/api/gerencia_producao/finalizar_modo_local'
    try:
        # (a) renomeada: segue o nome novo; transferida: vai como está (o SAP segue a linhagem).
        arquivo = _prepararCampo()
        sapcampo.gravarGesto(arquivo, ANTIGA, '0b6f2c8e-4d1a-4f3b-9c2e-1a2b3c4d5e6f', 'duvida', 'conferir em campo')
        sapcampo.gravarGesto(arquivo, TRANSFERIDA, '1c7a3d9f-5e2b-4a4c-8d3f-2b3c4d5e6f70', 'confirmada')
        ESTADO.gestosQualidade = []
        desde = len(ESTADO.chamadas)
        vistas = _devolverCampo(arquivo)
        classes = sorted(g.get('classe') for g in ESTADO.gestosQualidade)
        assert classes == [NOVA, TRANSFERIDA], 'o gesto não seguiu o renome, ou não foi o da transferida: {0} {1}'.format(
            classes, vistas)
        assert _indice(chamadas(desde=desde), 'PUT', finalizar) is not None, vistas
        assert not any(m['tipo'] == 'critical' for m in vistas), vistas
        # (b) sem sucessora única: o 409 do SAP com a frase dele; nada finaliza, o gesto fica pendente.
        arquivo = _prepararCampo()
        sapcampo.gravarGesto(arquivo, RETIRADA, '2d8b4e0a-6f3c-4b5d-9e4a-3c4d5e6f7081', 'duvida', 'feição em dúvida')
        ESTADO.gestosQualidade = []
        ESTADO.classesSemSucessora = {RETIRADA}
        desde = len(ESTADO.chamadas)
        vistas = _devolverCampo(arquivo)
        lista = chamadas(desde=desde)
        assert _indice(lista, 'POST', '/api/qualidade/gestos') is not None, 'o gesto da retirada não foi ao SAP'
        assert _indice(lista, 'PUT', finalizar) is None, 'finalizou com gesto recusado'
        assert not ESTADO.gestosQualidade, ESTADO.gestosQualidade
        texto = ' '.join(m['texto'] for m in vistas if m['tipo'] == 'critical')
        assert 'Nenhum gesto foi gravado: a feição 2d8b4e0a-6f3c-4b5d-9e4a-3c4d5e6f7081 da classe {0}'.format(RETIRADA) in texto \
            and 'fica como está, com os gestos pendentes' in texto, texto
        assert len(sapcampo.lerGestos(arquivo, pendentes=True)) == 1, 'o gesto recusado ficou marcado como enviado'
    finally:
        ESTADO.datasetsExtra = None
        ESTADO.campoNoLote = False
        ESTADO.classesSemSucessora = None
    return 'renome pelo nome novo; transferida pela linhagem do SAP; sem sucessora, a frase do SAP'


@cenario
def fase4_aceite_da_perda_pergunta_de_novo_quando_so_a_identidade_mudou():
    """A finalização do campo (2.14.0, achado 9 da revisão cruzada da fase 4): o SAP recusa de novo o pedido que já levava o aceite, com os MESMOS valores e outra identidade (o campo criou mais uma feição na classe que saiu). O gerente lê a medida nova e decide de novo, como o SAP ("A identidade também mudou") e o motor (`expected.identity`) tratam; a recusa com a mesma medida, inclusive a mesma identidade com outra amostra, sobe como veio. Reprova a entrega das 15:09 (subia como erro)."""
    from SAP_Gerente.modules.sap.api.contrato import ErroVersionamento, CODIGO_MODELO_COM_PERDA

    def recusa(n, amostra):
        dados = {'perdas': {'total': 2, 'por_classe': [{'classe': 'edgv.cobter_massa_dagua_a', 'total': 2}]},
                 'identidade': {'total': n, 'mudam_de_classe': n, 'sem_destino': n, 'nao_integradas': n - 2,
                                'por_classe': [{'classe': 'edgv.infra_ferrovia_l', 'total': n, 'sem_destino': n}],
                                'amostra': [{'classe': 'edgv.infra_ferrovia_l', 'geocodigo': 'g-{0}'.format(i),
                                             'destino': 'sem_destino'} for i in amostra]}}
        return ErroVersionamento('Perda de valor na subida do modelo.', status=409, codigo=CODIGO_MODELO_COM_PERDA,
                                 dados=dados)

    perguntas = []

    def aceitar(dados, acao, mudou=False):
        perguntas.append(((dados.get('identidade') or {}).get('total'), mudou))
        return 'perda conferida com o operador de campo'

    corpo, perda = {}, {}
    assert SapHttp._aceiteDaPerda(recusa(3, [1, 2]), corpo, aceitar, 'Devolver campo', perda), 'não pediu o aceite'
    assert 'aceitar_perda' in corpo, corpo
    novaIdentidade = SapHttp._aceiteDaPerda(recusa(4, [1, 2]), corpo, aceitar, 'Devolver campo', perda)
    assert novaIdentidade and perguntas == [(3, False), (4, True)], \
        'a recusa com outra identidade e os mesmos valores subiu sem perguntar de novo: {0}'.format(perguntas)
    mesma = SapHttp._aceiteDaPerda(recusa(4, [3, 4]), corpo, aceitar, 'Devolver campo', perda)
    assert not mesma and len(perguntas) == 2, 'a mesma medida com outra amostra perguntou de novo: {0}'.format(perguntas)
    return 'identidade nova pergunta de novo; a mesma medida sobe'


@cenario
def item9_cancelar_campo_com_motivo_e_confirmacao():
    """Cancelar campo: confirma dizendo que o trabalho de campo não devolvido se perde, chama POST .../campo/cancelar com {motivo} e mostra a hora em Brasília; depois, o arquivo daquela ida não finaliza nada (nao_em_campo). Reprova o Gerente sem a ação."""
    arquivo = _prepararCampo()
    assert 77 in ESTADO.emCampo
    desde = len(ESTADO.chamadas)
    vistas = _cancelarNoPainel(77, '  ' + MOTIVO_CANCELAR + '  ')
    perguntas = [m['texto'] for m in vistas if m['tipo'] == 'question']
    assert perguntas and 'SE PERDE' in perguntas[0] and 'atividade 77' in perguntas[0], vistas
    posts = chamadas('POST', ROTA_CANCELAR, desde)
    assert [c['status'] for c in posts] == [200], vistas
    assert posts[0]['corpo'] == {'motivo': MOTIVO_CANCELAR}, posts[0]['corpo']
    assert posts[0]['autorizacao'], 'cancelou sem o token'
    assert 77 not in ESTADO.emCampo and ESTADO.campoCancelado.get(77) == MOTIVO_CANCELAR, ESTADO.campoCancelado
    infos = [m['texto'] for m in vistas if m['tipo'] == 'information']
    assert infos and 'cancelado' in infos[-1] and '05/12/2026 10:30 (Brasília)' in infos[-1], vistas
    assert not any(m['tipo'] == 'critical' for m in vistas), vistas
    desde = len(ESTADO.chamadas)
    vistas = _devolverCampo(arquivo)
    assert [c['status'] for c in chamadas('POST', '/api/versionamento/atividade/77/campo', desde)] == [409], vistas
    assert not [c for c in chamadas('PUT', '/api/gerencia_producao/finalizar_modo_local', desde) if c['status'] == 200], \
        'finalizou com o arquivo de uma ida cancelada'
    assert any(m['tipo'] == 'critical' for m in vistas), vistas
    return infos[-1]


@cenario
def item9_cancelar_campo_recusas():
    """Cancelar campo: sem motivo (ou curto) e com a confirmação negada não chama o servidor; fora de campo (409 nao_em_campo) e sem clone vivo (404) dizem por quê e que nada foi cancelado."""
    _zerarCampo()
    vistos = []
    for motivo in ('', '  ', 'ab'):
        desde = len(ESTADO.chamadas)
        vistas = _cancelarNoPainel(77, motivo)
        assert not chamadas(desde=desde), 'motivo {0!r}: chamou o servidor'.format(motivo)
        erros = [m['texto'] for m in vistas if m['tipo'] == 'critical']
        assert erros and 'motivo é obrigatório' in erros[-1] and 'Nada foi cancelado' in erros[-1], (motivo, vistas)
    vistos.append('sem motivo')
    _prepararCampo()
    desde = len(ESTADO.chamadas)
    with mock.patch.object(QtWidgets.QMessageBox, 'question',
                           staticmethod(lambda *a, **k: QtWidgets.QMessageBox.StandardButton.No)):
        _cancelarNoPainel(77, MOTIVO_CANCELAR)
    assert not chamadas('POST', ROTA_CANCELAR, desde), 'cancelou com a confirmação negada'
    assert 77 in ESTADO.emCampo
    vistos.append('confirmação negada')
    ESTADO.emCampo.discard(77)
    desde = len(ESTADO.chamadas)
    vistas = _cancelarNoPainel(77, MOTIVO_CANCELAR)
    assert [c['status'] for c in chamadas('POST', ROTA_CANCELAR, desde)] == [409], vistas
    erros = [m['texto'] for m in vistas if m['tipo'] == 'critical']
    assert erros and 'não está em campo (nao_em_campo)' in erros[-1] and 'Nada foi cancelado' in erros[-1], vistas
    vistos.append(erros[-1].split('\n')[0])
    desde = len(ESTADO.chamadas)
    vistas = _cancelarNoPainel(99, MOTIVO_CANCELAR)
    assert [c['status'] for c in chamadas('POST', '/api/versionamento/atividade/99/campo/cancelar', desde)] == [404], vistas
    erros = [m['texto'] for m in vistas if m['tipo'] == 'critical']
    assert erros and 'não tem clone vivo' in erros[-1] and 'Nada foi cancelado' in erros[-1], vistas
    vistos.append('404')
    return ' | '.join(vistos)


@cenario
def item9_reiniciar_e_soltar_em_campo_dizem_o_que_fazer():
    """409 em_campo do reiniciar e da zona de perigo (soltar as atividades da pessoa): a frase do servidor e o caminho pelo painel ("Devolver campo" ou "Cancelar campo"), como erro, sem sucesso calado. Reprova o Gerente que só repassava a frase com as rotas."""
    _zerarCampo()
    ESTADO.reiniciarEmCampo = True
    ESTADO.soltarEmCampo = True
    try:
        vistas = _maquinaDeEstado('Reiniciar Atividades em Execução ou Pausadas', 'activityIdLe', '5')
        erros = [m['texto'] for m in vistas if m['tipo'] == 'critical']
        assert erros and 'Nada foi reiniciado' in erros[-1] and '"Cancelar campo"' in erros[-1] \
            and '"Devolver campo"' in erros[-1], vistas
        assert not any(m['tipo'] == 'information' for m in vistas), vistas
        inicio = len(MENSAGENS)
        desde = len(ESTADO.chamadas)
        controller.deleteSapUserActivities(EXECUTOR)
        soltar = chamadas('DELETE', '/api/perigo/atividades/usuario/' + EXECUTOR, desde)
        assert [c['status'] for c in soltar] == [409], soltar
        assert soltar[0]['corpo'] == {'confirmar': EXECUTOR}, soltar[0]['corpo']
        erros2 = textos('critical', inicio)
        assert erros2 and 'Nada foi solto' in erros2[-1] and '"Cancelar campo"' in erros2[-1], erros2
    finally:
        ESTADO.reiniciarEmCampo = False
        ESTADO.soltarEmCampo = False
    return erros[-1].replace('\n', ' | ')


# "Finalizar com o que o servidor recebeu" (decisão do chefe de 2026-12-05):
# o arquivo de campo devolvido se perdeu ou foi alterado depois da devolução, e
# o servidor já tem o que voltou. A ação confere `field_returned` no `status`
# do clone (primeira barreira, mensagem rápida), confirma dizendo que as
# edições que não chegaram ao servidor se perdem, e chama a rota do servidor
# `POST .../campo/finalizar_com_servidor` com `{usuario_uuid, motivo}`, que é a
# autoridade: confere de novo, recusa com código e grava o evento com o motivo.

ACAO_FINALIZAR_SERVIDOR = 'Finalizar com o que o servidor recebeu'
ROTA_FINALIZAR = '/api/gerencia_producao/finalizar_modo_local'
ROTA_FINALIZAR_SERVIDOR = '/api/versionamento/atividade/{0}/campo/finalizar_com_servidor'
ROTA_STATUS_77 = '/api/versionamento/servico/repos/atividade-77/status'
MOTIVO_FINALIZAR = 'arquivo devolvido perdido junto com o pendrive'


def _finalizarComServidorNoPainel(atividade, executor=EXECUTOR, motivo=MOTIVO_FINALIZAR):
    w = abrir(ACAO_FINALIZAR_SERVIDOR)
    w.activityIdLe.setText(str(atividade))
    if executor is not None:
        indice = w.executorCb.findData(executor)
        assert indice >= 0, 'o executor {0} não está na lista: {1}'.format(executor, itens(w.executorCb))
        w.executorCb.setCurrentIndex(indice)
    w.motivoTe.setPlainText(motivo)
    inicio = len(MENSAGENS)
    w.okBtn.click()
    APP.processEvents()
    QtWidgets.QApplication.restoreOverrideCursor()
    w.close()
    return MENSAGENS[inicio:]


def _soListaDeUsuarios(desde):
    # Abrir a tela lê a lista de usuários; a recusa no formulário não lê mais nada.
    feitas = [(c['metodo'], c['caminho']) for c in chamadas(desde=desde)]
    return feitas and all(c in (('GET', '/api/gerencia_producao/habilitacao_usuario'),
                                ('GET', '/api/acompanhamento/usuarios_sem_perfil')) for c in feitas)


@cenario
def item9_finalizar_com_o_servidor_arquivo_alterado():
    """Arquivo devolvido (finalização parada num conflito) e editado depois no QGIS: "Devolver campo" recusa e aponta a ação nova; "Finalizar com o que o servidor recebeu" lê field_returned, confirma dizendo o que se perde (hora em Brasília, versões, executor) e chama POST .../campo/finalizar_com_servidor SEM arquivo, com {usuario_uuid, motivo}, e nunca o finalizar_modo_local. Reprova o Gerente sem a ação."""
    arquivo = _campoReal()
    _devolverComConflito(arquivo)
    versoes = ESTADO.devolucao[77]['versions']
    _abrirNoQgis(arquivo, editar=True)
    desde = len(ESTADO.chamadas)
    vistas = _devolverCampo(arquivo)
    assert not chamadas('PUT', ROTA_FINALIZAR, desde), 'finalizou com a edição nova perdida'
    erros = [m['texto'] for m in vistas if m['tipo'] == 'critical']
    assert erros and 'depois de devolvido' in erros[-1] and '"{0}"'.format(ACAO_FINALIZAR_SERVIDOR) in erros[-1], vistas
    desde = len(ESTADO.chamadas)
    vistas = _finalizarComServidorNoPainel(77, motivo='  ' + MOTIVO_FINALIZAR + '  ')
    perguntas = [m['texto'] for m in vistas if m['tipo'] == 'question']
    assert perguntas and 'SE PERDEM' in perguntas[0] and 'atividade 77' in perguntas[0], vistas
    assert '05/12/2026 11:10' in perguntas[0] and '{0} versão(ões)'.format(versoes) in perguntas[0] \
        and 'Cb Executor de Campo' in perguntas[0], perguntas[0]
    rota = ROTA_FINALIZAR_SERVIDOR.format(77)
    lista = chamadas(desde=desde)
    status = _indice(lista, 'GET', ROTA_STATUS_77)
    finalizar = _indice(lista, 'POST', rota)
    assert status is not None and finalizar is not None and status < finalizar, \
        'não conferiu a devolução antes de finalizar: {0}'.format([(c['metodo'], c['caminho']) for c in lista])
    finais = chamadas('POST', rota, desde)
    assert [c['status'] for c in finais] == [200], vistas
    assert finais[0]['corpo'] == {'usuario_uuid': EXECUTOR, 'motivo': MOTIVO_FINALIZAR}, finais[0]['corpo']
    assert finais[0]['autorizacao'], 'finalizou sem o token'
    assert not chamadas('PUT', ROTA_FINALIZAR, desde), 'chamou o finalizar_modo_local em vez da rota própria'
    assert not [c for c in chamadas('POST', '/api/versionamento/atividade/77/campo', desde) if c['caminho'] == '/api/versionamento/atividade/77/campo'], 'subiu o arquivo alterado'
    assert ESTADO.finalizadas.get(77, {}).get('sem_arquivo') is True, ESTADO.finalizadas
    infos = [m['texto'] for m in vistas if m['tipo'] == 'information']
    assert infos and 'finalizada' in infos[-1] and '05/12/2026 11:10' in infos[-1] \
        and '{0} versão(ões)'.format(versoes) in infos[-1], vistas
    assert not any(m['tipo'] == 'critical' for m in vistas), vistas
    return infos[-1].replace('\n', ' | ')


@cenario
def item9_finalizar_com_o_servidor_arquivo_perdido_e_conflito():
    """Arquivo devolvido e perdido (apagado da pasta), com conflito na finalização: com a tela de conflito fechada, diz a sessão e que nada foi finalizado; com a resolução aceita, finaliza de novo (409 e 200) pela rota própria, sem arquivo nenhum. Reprova o Gerente sem a ação."""
    from SAP_Gerente.modules.versionamento import painel
    arquivo = _campoReal()
    _devolverComConflito(arquivo)
    os.remove(arquivo)
    rota = ROTA_FINALIZAR_SERVIDOR.format(77)
    ESTADO.conflitosFinalizar = 1
    desde = len(ESTADO.chamadas)
    with mock.patch.object(painel.ConflictDialog, 'exec',
                           lambda d: QtWidgets.QDialog.DialogCode.Rejected):
        vistas = _finalizarComServidorNoPainel(77)
    assert [c['status'] for c in chamadas('POST', rota, desde)] == [409], vistas
    erros = [m['texto'] for m in vistas if m['tipo'] == 'critical']
    assert erros and 'sessao-1' in erros[-1] and 'não foi finalizada' in erros[-1] \
        and '"{0}" de novo'.format(ACAO_FINALIZAR_SERVIDOR) in erros[-1], vistas
    assert 77 not in ESTADO.finalizadas
    ESTADO.conflitosFinalizar = 1
    visto = {}

    def execFalso(dialogo):
        visto['sessao'] = (dialogo.resolver.repo, dialogo.resolver.session)
        return QtWidgets.QDialog.DialogCode.Accepted

    desde = len(ESTADO.chamadas)
    with mock.patch.object(painel.ConflictDialog, 'exec', execFalso):
        vistas = _finalizarComServidorNoPainel(77)
    assert [c['status'] for c in chamadas('POST', rota, desde)] == [409, 200], vistas
    assert visto.get('sessao') == ('lote-10', 'sessao-1'), visto
    assert not [c for c in chamadas('POST', '/api/versionamento/atividade/77/campo', desde) if c['caminho'] == '/api/versionamento/atividade/77/campo'], 'subiu arquivo'
    assert not chamadas('PUT', ROTA_FINALIZAR, desde), 'chamou o finalizar_modo_local'
    assert ESTADO.finalizadas.get(77, {}).get('usuario_uuid') == EXECUTOR, ESTADO.finalizadas
    assert not any(m['tipo'] == 'critical' for m in vistas), vistas
    return 'tela fechada: {0} | aceita: 409 e 200'.format(erros[-1].split('\n')[-1])


# "Concluir merge com perda" (2026-12-06): a atividade presa no 409
# `edicoes_depois_do_merge` do finaliza (o serviço caiu entre o merge no
# destino e o encerramento do clone, e o clone recebeu trabalho depois). A ação
# pede o motivo, confirma dizendo que o trabalho posterior ao merge não entra
# no destino, e chama `POST .../concluir_merge_com_perda` com `{motivo,
# confirmar_perda: true}`; o aviso final diz a perda e o arquivo de resgate.

ACAO_MERGE_COM_PERDA = 'Concluir merge com perda'
ROTA_MERGE_COM_PERDA = '/api/versionamento/atividade/{0}/concluir_merge_com_perda'
MOTIVO_MERGE = 'serviço caiu no merge e o operador salvou depois'


def _concluirMergeNoPainel(atividade, motivo=MOTIVO_MERGE):
    w = abrir(ACAO_MERGE_COM_PERDA)
    w.activityIdLe.setText(str(atividade))
    w.motivoTe.setPlainText(motivo)
    inicio = len(MENSAGENS)
    w.okBtn.click()
    APP.processEvents()
    QtWidgets.QApplication.restoreOverrideCursor()
    w.close()
    return MENSAGENS[inicio:]


@cenario
def item9_concluir_merge_com_perda():
    """Concluir merge com perda, ao lado de "Finalizar com o que o servidor recebeu": sem motivo não chama o servidor; confirmação negada não conclui; confirmada, chama POST .../concluir_merge_com_perda com {motivo, confirmar_perda: true} e diz a perda e o arquivo de resgate; sem merge pendente mostra a recusa do servidor com o caminho comum. Reprova o Gerente sem a ação."""
    vistos = []
    rota = ROTA_MERGE_COM_PERDA.format(77)
    for motivo in ('', '   ', 'ab'):
        desde = len(ESTADO.chamadas)
        vistas = _concluirMergeNoPainel(77, motivo=motivo)
        assert not chamadas(desde=desde), 'motivo {0!r}: chamou o servidor'.format(motivo)
        erros = [m['texto'] for m in vistas if m['tipo'] == 'critical']
        assert erros and 'motivo é obrigatório' in erros[-1] and 'Nada foi concluído' in erros[-1], (motivo, vistas)
    vistos.append('sem motivo')
    ESTADO.mergePreso.add(77)
    try:
        desde = len(ESTADO.chamadas)
        with mock.patch.object(QtWidgets.QMessageBox, 'question',
                               staticmethod(lambda *a, **k: QtWidgets.QMessageBox.StandardButton.No)):
            _concluirMergeNoPainel(77)
        assert not chamadas('POST', rota, desde), 'concluiu com a confirmação negada'
        vistos.append('confirmação negada')
        desde = len(ESTADO.chamadas)
        vistas = _concluirMergeNoPainel(77, motivo='  ' + MOTIVO_MERGE + '  ')
        perguntas = [m['texto'] for m in vistas if m['tipo'] == 'question']
        assert perguntas and 'atividade 77' in perguntas[0] and 'NÃO entra no destino' in perguntas[0] \
            and 'resgate' in perguntas[0], vistas
        finais = chamadas('POST', rota, desde)
        assert [c['status'] for c in finais] == [200], vistas
        assert finais[0]['corpo'] == {'motivo': MOTIVO_MERGE, 'confirmar_perda': True}, finais[0]['corpo']
        assert finais[0]['autorizacao'], 'concluiu sem o token'
        assert ESTADO.mergesConcluidos.get(77, {}).get('motivo') == MOTIVO_MERGE, ESTADO.mergesConcluidos
        infos = [m['texto'] for m in vistas if m['tipo'] == 'information']
        assert infos and 'merge sessao-9 concluído' in infos[-1] and 'geração 40 no merge, 43 no clone' in infos[-1] \
            and 'resgate-atividade-77-' in infos[-1] and '3 evento(s) de 2 classe(s)' in infos[-1], vistas
        assert not any(m['tipo'] == 'critical' for m in vistas), vistas
        vistos.append(infos[-1])
    finally:
        ESTADO.mergePreso.discard(77)
    desde = len(ESTADO.chamadas)
    vistas = _concluirMergeNoPainel(77)
    assert [c['status'] for c in chamadas('POST', rota, desde)] == [409], vistas
    erros = [m['texto'] for m in vistas if m['tipo'] == 'critical']
    assert erros and 'não registra merge' in erros[-1] and 'finaliza a atividade normalmente' in erros[-1], vistas
    vistos.append('sem merge pendente')
    return ' | '.join(v.replace('\n', ' ') for v in vistos)


@cenario
def item9_concluir_merge_em_andamento():
    """Concluir merge com perda cuja aplicação segue no serviço (decisão do chefe de 2026-12-06, contrato seção 20): UM clique, e a camada HTTP repete sozinha o pedido que volta 409 operacao_em_andamento (duas vezes), com a barra de progresso, até o 200; nenhuma caixa de erro nem de aviso, o resultado sai na informação. A recusa do serviço (409 recusa_versionamento) sai como AVISO com a frase do serviço, sem repetir, e o ID e o motivo ficam na tela. Reprova o Gerente anterior, que não repetia (um 409 e o aviso de "clique de novo") e mostrava a recusa como erro."""
    try:
        from SAP_Gerente.modules.versionamento import andamento
    except ImportError:
        andamento = None  # o Gerente anterior, para reprovar pelo comportamento
    rota = ROTA_MERGE_COM_PERDA.format(77)
    # A conclusão do cenário anterior fica no falso; esta começa sem ela.
    ESTADO.mergesConcluidos.pop(77, None)
    ESTADO.mergePreso.add(77)
    try:
        # A recusa do serviço: aviso, um pedido só.
        ESTADO.mergeRecusado.add(77)
        w = abrir(ACAO_MERGE_COM_PERDA)
        w.activityIdLe.setText('77')
        w.motivoTe.setPlainText(MOTIVO_MERGE)
        desde = len(ESTADO.chamadas)
        inicio = len(MENSAGENS)
        w.okBtn.click()
        APP.processEvents()
        QtWidgets.QApplication.restoreOverrideCursor()
        vistas = [m for m in MENSAGENS[inicio:] if m['tipo'] != 'question']
        assert [c['status'] for c in chamadas('POST', rota, desde)] == [409], vistas
        assert [m['tipo'] for m in vistas] == ['warning'] and 'stale_generation' in vistas[0]['texto'], vistas
        assert w.activityIdLe.text() == '77' and w.motivoTe.toPlainText() == MOTIVO_MERGE, \
            (w.activityIdLe.text(), w.motivoTe.toPlainText())
        aviso = vistas[0]['texto']
        ESTADO.mergeRecusado.discard(77)

        # O andamento: dois 409 e o 200, num clique só, com a barra.
        ESTADO.mergeEmAndamento[77] = 2
        textos = []
        relogio = QtCore.QTimer()
        relogio.setInterval(100)

        def ler():
            espera = andamento.active() if andamento else None
            if espera is not None and espera.dialog.labelText() not in textos:
                textos.append(espera.dialog.labelText())
        relogio.timeout.connect(ler)
        relogio.start()
        desde = len(ESTADO.chamadas)
        inicio = len(MENSAGENS)
        w.okBtn.click()
        relogio.stop()
        APP.processEvents()
        QtWidgets.QApplication.restoreOverrideCursor()
        vistas = [m for m in MENSAGENS[inicio:] if m['tipo'] != 'question']
        w.close()
        finais = chamadas('POST', rota, desde)
        assert [c['status'] for c in finais] == [409, 409, 200], ([c['status'] for c in finais], vistas)
        assert all(c['corpo'] == {'motivo': MOTIVO_MERGE, 'confirmar_perda': True} for c in finais), finais
        assert any('A conclusão do merge com perda continua no servidor.' in t and 'Etapa 1 de 1' in t for t in textos), textos
        assert [m['tipo'] for m in vistas] == ['information'] and 'merge sessao-9 concluído' in vistas[0]['texto'], vistas
        return 'recusa: {0} | barra: {1} | depois: {2}'.format(
            aviso.replace('\n', ' '), textos[0].replace('\n', ' ') if textos else '', vistas[0]['texto'].replace('\n', ' '))
    finally:
        ESTADO.mergePreso.discard(77)
        ESTADO.mergeEmAndamento.pop(77, None)
        ESTADO.mergeRecusado.discard(77)


@cenario
def item9_finalizar_com_o_servidor_recusas():
    """Finalizar com o que o servidor recebeu, primeira barreira no Gerente: sem executor e sem motivo (ou curto) não chamam o servidor; fora da base versionada e com o clone em campo sem arquivo devolvido recusam antes da rota; confirmação negada não finaliza; a marca de campo que sobrou com o arquivo já recebido não impede (o servidor a tira e finaliza). Reprova o Gerente sem a ação."""
    vistos = []
    _zerarCampo()
    desde = len(ESTADO.chamadas)
    vistas = _finalizarComServidorNoPainel(77, executor=None)
    assert _soListaDeUsuarios(desde), 'sem executor: chamou o servidor além da lista de usuários'
    erros = [m['texto'] for m in vistas if m['tipo'] == 'critical']
    assert erros and 'Escolha quem executou o campo' in erros[-1] and 'Nada foi finalizado' in erros[-1], vistas
    vistos.append('sem executor')
    for motivo in ('', '   ', 'ab'):
        desde = len(ESTADO.chamadas)
        vistas = _finalizarComServidorNoPainel(77, motivo=motivo)
        assert _soListaDeUsuarios(desde), 'motivo {0!r}: chamou o servidor além da lista de usuários'.format(motivo)
        erros = [m['texto'] for m in vistas if m['tipo'] == 'critical']
        assert erros and 'motivo é obrigatório' in erros[-1] and 'Nada foi finalizado' in erros[-1], (motivo, vistas)
    vistos.append('sem motivo')
    desde = len(ESTADO.chamadas)
    vistas = _finalizarComServidorNoPainel(78)
    assert not chamadas('POST', ROTA_FINALIZAR_SERVIDOR.format(78), desde), 'finalizou atividade fora da base versionada'
    assert not chamadas('GET', '/api/versionamento/servico/', desde), 'leu o serviço de atividade fora da base versionada'
    erros = [m['texto'] for m in vistas if m['tipo'] == 'critical']
    assert erros and 'não é uma base versionada' in erros[-1] and 'Nada foi finalizado' in erros[-1], vistas
    vistos.append('tipo 2')
    _prepararCampo()
    # O clone existe no serviço, em campo, sem arquivo devolvido.
    ESTADO.geracaoClone[77] = 1
    rota = ROTA_FINALIZAR_SERVIDOR.format(77)
    desde = len(ESTADO.chamadas)
    vistas = _finalizarComServidorNoPainel(77)
    assert [c['status'] for c in chamadas('GET', ROTA_STATUS_77, desde)] == [200], vistas
    assert not chamadas('POST', rota, desde), 'chamou a rota sem arquivo devolvido'
    assert not any(m['tipo'] == 'question' for m in vistas), 'pediu confirmação sem arquivo devolvido'
    erros = [m['texto'] for m in vistas if m['tipo'] == 'critical']
    assert erros and 'não recebeu nenhum arquivo de campo' in erros[-1] and '"Devolver campo"' in erros[-1] \
        and '"Cancelar campo"' in erros[-1] and 'Nada foi finalizado' in erros[-1], vistas
    vistos.append(erros[-1])
    arquivo = _prepararCampo()
    ESTADO.campoPendenteSempre = True
    try:
        _devolverCampo(arquivo)
        assert 77 in ESTADO.emCampo and ESTADO.devolucao.get(77), 'o cenário não deixou a devolução com a marca de campo'
        desde = len(ESTADO.chamadas)
        with mock.patch.object(QtWidgets.QMessageBox, 'question',
                               staticmethod(lambda *a, **k: QtWidgets.QMessageBox.StandardButton.No)):
            _finalizarComServidorNoPainel(77)
        assert chamadas('GET', ROTA_STATUS_77, desde), 'não conferiu a devolução'
        assert not chamadas('POST', rota, desde), 'finalizou com a confirmação negada'
        vistos.append('confirmação negada')
        desde = len(ESTADO.chamadas)
        vistas = _finalizarComServidorNoPainel(77)
        assert [c['status'] for c in chamadas('POST', rota, desde)] == [200], vistas
        assert 77 not in ESTADO.emCampo and ESTADO.finalizadas.get(77, {}).get('sem_arquivo') is True, ESTADO.finalizadas
        assert not any(m['tipo'] == 'critical' for m in vistas), vistas
        vistos.append('marca que sobrou: finalizada')
    finally:
        ESTADO.campoPendenteSempre = False
    return ' | '.join(v.replace('\n', ' ') for v in vistos)


@cenario
def item9_finalizar_com_o_servidor_autoridade_e_do_servidor():
    """Com a primeira barreira do Gerente contornada (a leitura do status dizendo que o arquivo voltou), quem recusa é a rota do servidor, com código: em campo sem arquivo (campo_pendente), campo cancelado sem arquivo (campo_nao_devolvido), não foi a campo (nao_foi_a_campo) e já finalizada (atividade_finalizada). O Gerente mostra a frase do servidor e o caminho pelo painel, e nada é finalizado. Reprova o Gerente sem a ação e o que finalizasse pelo finalizar_modo_local."""
    falso = {'pacote': servidor_falso.pacote(77, 4, True), 'repo_id': 'atividade-77',
             'at': servidor_falso.DEVOLVIDO_EM, 'versions': 2, 'actor': 'gerente'}
    vistos = []

    def tentar(atividade):
        desde = len(ESTADO.chamadas)
        with mock.patch.object(sap, 'fieldReturnOnServer', lambda *a, **k: falso):
            vistas = _finalizarComServidorNoPainel(atividade)
        assert not chamadas('PUT', ROTA_FINALIZAR, desde), 'chamou o finalizar_modo_local'
        return [c['status'] for c in chamadas('POST', ROTA_FINALIZAR_SERVIDOR.format(atividade), desde)], vistas

    _prepararCampo()
    feitas, vistas = tentar(77)
    erros = [m['texto'] for m in vistas if m['tipo'] == 'critical']
    assert feitas == [409] and erros and 'nenhum arquivo de campo voltou' in erros[-1] \
        and 'Nada foi finalizado' in erros[-1] and '"Cancelar campo"' in erros[-1], (feitas, vistas)
    vistos.append('campo_pendente')
    _cancelarNoPainel(77, MOTIVO_CANCELAR)
    assert ESTADO.campoCancelado.get(77), 'o cenário não cancelou o campo'
    feitas, vistas = tentar(77)
    erros = [m['texto'] for m in vistas if m['tipo'] == 'critical']
    assert feitas == [409] and erros and 'campo foi cancelado sem arquivo' in erros[-1] \
        and 'Nada foi finalizado' in erros[-1] and 'reinicie a atividade' in erros[-1], (feitas, vistas)
    vistos.append('campo_nao_devolvido')
    feitas, vistas = tentar(79)
    erros = [m['texto'] for m in vistas if m['tipo'] == 'critical']
    assert feitas == [409] and erros and 'não foi levada a campo' in erros[-1] \
        and 'Confira o ID da atividade' in erros[-1], (feitas, vistas)
    vistos.append('nao_foi_a_campo')
    ESTADO.finalizadas[77] = {'usuario_uuid': EXECUTOR}
    feitas, vistas = tentar(77)
    erros = [m['texto'] for m in vistas if m['tipo'] == 'critical']
    assert feitas == [409] and erros and 'já está finalizada' in erros[-1], (feitas, vistas)
    vistos.append('atividade_finalizada')
    assert not any(m['tipo'] == 'information' for m in vistas), vistas
    return ' | '.join(vistos)


@cenario
def item7_finalizar_tipo4_servidor_sem_todas_as_versoes():
    """A resposta da devolução diz menos versões capturadas que o arquivo tem: para sem finalizar, agora e na próxima tentativa (enviado_divergente na sap_campo)."""
    arquivo = _campoReal()
    ESTADO.pendentesServidor = 1
    desde = len(ESTADO.chamadas)
    vistas = _devolverCampo(arquivo)
    assert [c['status'] for c in chamadas('POST', '/api/versionamento/atividade/77/campo', desde)] == [200], vistas
    assert not chamadas('PUT', '/api/gerencia_producao/finalizar_modo_local', desde), 'finalizou com versão de campo a menos'
    erros = [m['texto'] for m in vistas if m['tipo'] == 'critical']
    assert erros and 'servidor tem 1 versão(ões)' in erros[-1] and 'o arquivo tem 2' in erros[-1], vistas
    assert _registro(arquivo)['enviado_divergente'] in erros[-1], _registro(arquivo)['enviado_divergente']
    desde = len(ESTADO.chamadas)
    vistas = _devolverCampo(arquivo)
    assert not chamadas('PUT', '/api/gerencia_producao/finalizar_modo_local', desde), 'a segunda tentativa finalizou'
    assert not chamadas('POST', '/api/versionamento/atividade/77/campo', desde), 'a segunda tentativa subiu de novo'
    segunda = [m['texto'] for m in vistas if m['tipo'] == 'critical']
    assert segunda and segunda[-1] == erros[-1], vistas
    return erros[-1]


@cenario
def item10_criar_integracao_do_lote():
    """Criar Integração do Lote: POST /api/versionamento/lote/:id/integracao com subfase_id e dado_producao_id opcional."""
    w = abrir('Criar Integração do Lote')
    w.lotesCb.setCurrentIndex(w.lotesCb.findData(10))
    APP.processEvents()
    subfases = [d for _, d in itens(w.subfasesCb)]
    assert subfases == [None, 31, 32], 'subfases do lote 10: {0}'.format(subfases)
    w.subfasesCb.setCurrentIndex(w.subfasesCb.findData(32))
    desde = len(ESTADO.chamadas)
    inicio = len(MENSAGENS)
    w.okBtn.click()
    APP.processEvents()
    w.basesCb.setCurrentIndex(w.basesCb.findData(4))
    w.okBtn.click()
    APP.processEvents()
    posts = chamadas('POST', '/api/versionamento/lote/', desde)
    assert [p['caminho'] for p in posts] == ['/api/versionamento/lote/10/integracao'] * 2, posts
    assert posts[0]['corpo'] == {'subfase_id': 32}, posts[0]['corpo']
    assert posts[1]['corpo'] == {'subfase_id': 32, 'dado_producao_id': 4}, posts[1]['corpo']
    assert any('atividade 901' in t for t in textos('information', inicio)), textos(None, inicio)
    w.close()
    return 'corpos {0} e {1}'.format(posts[0]['corpo'], posts[1]['corpo'])


@cenario
def bases_versionadas_so_lista_base_versionada():
    """A ação "Bases versionadas" (era "Configurações de Conexão" até a 2.4.0, decisão do chefe de 2026-10-15) lista SÓ a base versionada (as linhas dos tipos 1 a 3 que o servidor 3.37.0 devolve ficam de fora) e a edição grava o repo_id sem a chave do tipo, que o servidor recusa desde 2026-12-05 (ele grava o 4)."""
    assert 'Configurações de Conexão' not in dock.widgets, 'o painel ainda tem a ação com o nome antigo'
    w = abrir('Bases versionadas')
    assert w.windowTitle() == 'Bases versionadas', 'título da lista: {0!r}'.format(w.windowTitle())
    linhas = [w.getRowData(i) for i in range(w.tableWidget.rowCount())]
    pares = [(l['id'], l['tipo_dado_producao_id']) for l in linhas]
    assert pares == [(4, 4)], 'a lista tem o que não é base versionada: {0}'.format(pares)
    desde = len(ESTADO.chamadas)
    inicio = len(MENSAGENS)
    indice = w.tableWidget.model().index(0, 1)
    w.handleEditBtn(indice)
    form = w.addProductionDataFormDlg
    APP.processEvents()
    assert form.windowTitle() == 'Adicionar Base Versionada', 'título do formulário: {0!r}'.format(form.windowTitle())
    assert form.getRepoId() == 'base-edgv-1', 'a edição não trouxe o repo_id: {0!r}'.format(form.getRepoId())
    form.okBtn.click()
    APP.processEvents()
    puts = chamadas('PUT', '/api/producao/dado_producao', desde)
    assert puts and puts[-1]['corpo'] == {'dado_producao': [
        {'configuracao_producao': 'base-edgv-1', 'id': 4}]}, puts
    assert not textos('critical', inicio), textos('critical', inicio)
    w.close()
    return 'ação e título "{0}"; linhas {1}; editado: {2}'.format(w.windowTitle(), pares, puts[-1]['corpo'])


@cenario
def fme_fora_do_painel_e_da_copia_do_lote():
    """O FME saiu do SAP 3.0 (2026-10-14): nenhuma ação de FME no painel, nenhuma caixa de FME na cópia entre lotes, e o corpo da cópia sem `copiar_fme`, que o servidor recusa desde 2026-12-05 (até ali o Gerente mandava `false` fixo)."""
    acoesFme = [n for n in dock.widgets if 'fme' in n.lower()]
    assert acoesFme == [], 'ações de FME no painel: {0}'.format(acoesFme)
    w = abrir('Copiar Configurações do Lote')
    caixas = [c.text() for c in w.findChildren(QtWidgets.QCheckBox) if 'fme' in c.text().lower()]
    assert caixas == [], 'caixa de FME na cópia: {0}'.format(caixas)
    w.lotDestCb.setCurrentIndex(w.lotDestCb.findData(10))
    APP.processEvents()
    w.lotSourceCb.addItem('Lote 11', 11)
    w.lotSourceCb.setCurrentIndex(w.lotSourceCb.findData(11))
    desde = len(ESTADO.chamadas)
    w.okBtn.click()
    APP.processEvents()
    posts = chamadas('POST', '/api/producao/configuracao/lote/copiar', desde)
    assert len(posts) == 1, posts
    corpo = posts[0]['corpo']
    assert 'copiar_fme' not in corpo, corpo
    assert (corpo['lote_id_origem'], corpo['lote_id_destino']) == (11, 10), corpo
    w.close()
    return 'painel sem FME; corpo da cópia sem copiar_fme ({0} chaves)'.format(len(corpo))


@cenario
def defeito_dock_widget_v2_show_info():
    """DockWidgetV2.showInfo usava `message` indefinida (NameError)."""
    from SAP_Gerente.widgets.dockWidgetV2 import DockWidgetV2
    caixa = mock.MagicMock()
    alvo = mock.MagicMock()
    alvo.messageFactory.createMessage.return_value = caixa
    DockWidgetV2.showInfo(alvo, 'Aviso', 'texto de teste')
    caixa.show.assert_called_once_with(alvo, 'Aviso', 'texto de teste')
    return 'mostrou o texto'


@cenario
def defeito_qgis_api_base64():
    """QgisApi.setProjectVariable/getProjectVariable usavam `base64` sem importar."""
    from SAP_Gerente.modules.qgis.api.qgisApi import QgisApi
    api = QgisApi()
    api.setProjectVariable('sap_gerente_fumaca', 'valor çá')
    lido = api.getProjectVariable('sap_gerente_fumaca')
    assert lido == 'valor çá', lido
    return 'ida e volta: {0}'.format(lido)


def _maquinaDeEstado(nome, campo, valor):
    w = abrir(nome)
    getattr(w, campo).setText(valor)
    inicio = len(MENSAGENS)
    w.okBtn.click()
    APP.processEvents()
    w.close()
    return MENSAGENS[inicio:]


@cenario
def item8_reiniciar_mostra_descarte_do_clone_que_falhou():
    """Reiniciar: o servidor (desde a 3.38.0) devolve `dados.versionamento {ok: false, falhas, providencia}` quando o clone da atividade encerrada não foi descartado no serviço; a tela mostra a mensagem do servidor, a falha com a atividade e o repositório e a providência, COMO ERRO. Reprova a 2.5.0 sem esta correção, que só lia `dados.revogacao` (o servidor parou de mandar) e dizia sucesso calado."""
    vistas = _maquinaDeEstado('Reiniciar Atividades em Execução ou Pausadas', 'activityIdLe', '5')
    texto = '\n'.join(m['texto'] for m in vistas)
    assert 'Atividade reiniciada com sucesso' in texto, vistas
    assert 'FALHOU' in texto and 'O serviço de versionamento não respondeu' in texto, vistas
    assert 'repositório 31' in texto and 'continuam vivos' in texto, vistas
    assert any(m['tipo'] == 'critical' for m in vistas), 'a falha do descarte não saiu como erro'
    assert 'Executado com sucesso!' not in texto, vistas
    return texto.replace('\n', ' | ')


@cenario
def item8_pausar_e_voltar_mostram_a_mensagem_do_servidor():
    """Pausar (`dados` nulo, o clone passa para a pausada) e Retornar (`versionamento.ok: true`, dois clones descartados): a mensagem é a do servidor, como aviso, e a volta diz quantos clones descartou. Reprova a leitura da `revogacao`, que não diria nada do descarte."""
    vistas = _maquinaDeEstado('Pausar Atividades em Execução', 'activityIdLe', '5')
    texto = '\n'.join(m['texto'] for m in vistas)
    assert 'Atividade pausada com sucesso' in texto, vistas
    assert not any(m['tipo'] == 'critical' for m in vistas), vistas
    vistas = _maquinaDeEstado('Retornar Atividades para Etapa Anterior', 'activityIdLe', '6')
    texto2 = '\n'.join(m['texto'] for m in vistas)
    assert 'voltou para a etapa anterior' in texto2 and 'descartado em 2' in texto2, vistas
    assert not any(m['tipo'] == 'critical' for m in vistas), vistas
    return (texto + ' | ' + texto2).replace('\n', ' | ')


def _semCursorDeEspera():
    while QtWidgets.QApplication.overrideCursor() is not None:
        QtWidgets.QApplication.restoreOverrideCursor()


@cenario
def item1_alteracoes_e_problemas_abrem_so_para_ver():
    """"Alterações de Fluxo" e "Problemas Reportados" abrem a atividade no SAP Operador SÓ PARA VER, com a sessão do Gerente (`openSapActivity`), e o cursor de espera volta sempre, inclusive quando o Operador não está instalado (aí sai uma caixa de erro, sem exceção). Reprova a 2.5.0 sem esta correção: `startSapFP` sem sessão levanta exceção e o cursor fica preso."""
    vistos = []
    for nome in ('Alterações de Fluxo', 'Problemas Reportados'):
        w = abrir(nome)
        novo = _OperadorNovo()
        _semCursorDeEspera()
        with mock.patch.dict(qgis.utils.plugins, {'SAP_Operador': novo}):
            try:
                w.openActivity(77)
            except Exception as e:
                raise AssertionError('{0}: abrir a atividade levantou {1}: {2}'.format(nome, type(e).__name__, e))
        assert QtWidgets.QApplication.overrideCursor() is None, '{0}: o cursor de espera ficou preso'.format(nome)
        assert len(novo.chamadas) == 1, '{0}: o Operador não recebeu a atividade: {1}'.format(nome, novo.chamadas)
        dados, sessao = novo.chamadas[0]
        assert isinstance(sessao, dict) and sessao.get('somente_leitura') is True, sessao
        assert callable(sessao.get('token')), 'token não é função: {0!r}'.format(sessao)
        assert dados['dados']['atividade']['id'] == 77, dados
        inicio = len(MENSAGENS)
        semOperador = {k: v for k, v in qgis.utils.plugins.items() if k != 'SAP_Operador'}
        with mock.patch.dict(qgis.utils.plugins, semOperador, clear=True):
            try:
                w.openActivity(77)
            except Exception as e:
                raise AssertionError('{0}: sem o Operador levantou {1}: {2}'.format(nome, type(e).__name__, e))
        assert QtWidgets.QApplication.overrideCursor() is None, '{0}: cursor preso sem o Operador'.format(nome)
        assert any('SAP Operador' in t for t in textos('critical', inicio)), textos(None, inicio)
        w.close()
        vistos.append(nome)
    return 'só para ver e cursor livre em {0}'.format(vistos)


def _chavesDeExtracao():
    """Cada `getValuesFromLayer('<função>', '<campo>')` escrito nos widgets."""
    import re as _re
    achadas = []
    pasta = os.path.join(PLUGIN, 'widgets')
    for arquivo in sorted(os.listdir(pasta)):
        if not arquivo.endswith('.py'):
            continue
        with open(os.path.join(pasta, arquivo), encoding='utf-8') as f:
            for m in _re.finditer(r"getValuesFromLayer\(\s*'(\w+)'\s*,\s*'(\w+)'", f.read()):
                achadas.append((arquivo, m.group(1), m.group(2)))
    return achadas


@cenario
def item2_redefinir_propriedades_ut_extrai_da_camada():
    """"Redefinir Propriedades da Unidade de Trabalho": o botão de extrair lê os IDs da camada pela chave certa (`resetEstimatedTimeAndDifficulty`), toda chave de extração escrita nos widgets existe no `functionsSettings`, e uma chave sem configuração vira caixa de erro, não KeyError. Reprova a 2.5.0 sem esta correção, que pedia `resetEstimatedTimeAndDifficultys` e estourava KeyError antes do try."""
    from SAP_Gerente.factories.functionsSettingsSingleton import FunctionsSettingsSingleton
    configuracao = FunctionsSettingsSingleton.getInstance()
    faltam = []
    for arquivo, funcao, campo in _chavesDeExtracao():
        try:
            configuracao.getSettings(funcao, campo)
        except KeyError:
            faltam.append('{0}: {1}/{2}'.format(arquivo, funcao, campo))
    assert not faltam, 'chave de extração sem configuração: {0}'.format(faltam)
    w = abrir('Redefinir Propriedades da Unidade de Trabalho')
    pedidos = []

    def valores(camada, campo, todos, escolher):
        pedidos.append(camada)
        return [11, 12] if camada == 'subfase_' else []
    with mock.patch.object(qgisCtrl, 'getFieldValuesFromLayer', side_effect=valores):
        try:
            w.on_extractFieldBtn_clicked()
        except Exception as e:
            raise AssertionError('extrair levantou {0}: {1}'.format(type(e).__name__, e))
    assert w.workspacesIdLe.text() == '11,12', 'IDs extraídos: {0!r} (camadas pedidas {1})'.format(
        w.workspacesIdLe.text(), pedidos)
    w.close()
    inicio = len(MENSAGENS)
    try:
        saida = controller.getValuesFromLayer('funcaoQueNaoExiste', 'activity')
    except Exception as e:
        raise AssertionError('chave desconhecida levantou {0}: {1}'.format(type(e).__name__, e))
    assert saida == '', saida
    assert any('funcaoQueNaoExiste' in t for t in textos('critical', inicio)), textos(None, inicio)
    return '{0} chaves de extração conferidas; extraiu {1}'.format(len(_chavesDeExtracao()), w.workspacesIdLe.text())


def _camadaMemoria(nome, epsg, geometrias, soLeitura=False):
    from qgis.core import QgsFeature, QgsGeometry, QgsVectorLayer
    camada = QgsVectorLayer('Polygon?crs=EPSG:{0}&field=nome:string'.format(epsg), nome, 'memory')
    feicoes = []
    for rotulo, wkt in geometrias:
        f = QgsFeature(camada.fields())
        f.setAttributes([rotulo])
        f.setGeometry(QgsGeometry.fromWkt(wkt))
        feicoes.append(f)
    camada.dataProvider().addFeatures(feicoes)
    camada.setReadOnly(soLeitura)
    QgsProject.instance().addMapLayer(camada)
    return camada


def _emSrc(wkt, de, para):
    from qgis.core import QgsCoordinateReferenceSystem, QgsCoordinateTransform, QgsGeometry
    g = QgsGeometry.fromWkt(wkt)
    g.transform(QgsCoordinateTransform(QgsCoordinateReferenceSystem(de), QgsCoordinateReferenceSystem(para),
                                       QgsProject.instance()))
    return g.asWkt()


def _naTela(pontos, de, para):
    from qgis.core import QgsCoordinateReferenceSystem, QgsCoordinateTransform, QgsPointXY
    t = QgsCoordinateTransform(QgsCoordinateReferenceSystem(de), QgsCoordinateReferenceSystem(para),
                               QgsProject.instance())
    saida = []
    for x, y in pontos:
        p = t.transform(QgsPointXY(x, y))
        saida.append((p.x(), p.y()))
    return saida


def _desenharArea(ferramenta, cantos):
    from qgis.core import QgsPointXY
    ferramenta.start()
    for x, y in cantos:
        ferramenta.mouseClick(QgsPointXY(x, y), QtCore.Qt.MouseButton.LeftButton)
    ferramenta.mouseClick(QgsPointXY(*cantos[0]), QtCore.Qt.MouseButton.RightButton)
    APP.processEvents()


def _nomes(camada):
    return sorted(f['nome'] for f in camada.getFeatures())


@cenario
def item3_remover_feicoes_so_em_camada_editavel_e_na_area():
    """"Remover Feições em Área": a área desenhada na tela (EPSG:3857) vai ao SRC de cada camada; só camada vetorial visível que o provedor deixa editar entra (a marcada só leitura fica intacta e fora de edição); a camada sem feição na área nem entra em edição; o pedido de feições vai pelo retângulo da área no SRC da camada; e o corte (clip) muda só a feição que toca a área. Reprova a 2.5.0 sem esta correção: ela comparava a área da tela com a geometria no SRC da camada (não apagava a feição da camada em EPSG:31982), punha toda camada visível em edição e lia a camada inteira."""
    from qgis.core import QgsCoordinateReferenceSystem, QgsRectangle
    from SAP_Gerente.modules.qgis.mapTools.removeByIntersect import RemoveByIntersect
    from SAP_Gerente.modules.qgis.mapTools.removeByClip import RemoveByClip
    _limparProjeto()
    canvas = qgis.utils.iface.mapCanvas()
    canvas.setDestinationCrs(QgsCoordinateReferenceSystem('EPSG:3857'))
    # A área desenhada vai de -51 a -49 de longitude e de -16 a -14 de
    # latitude; `dentro` está toda nela, `meio` atravessa a borda leste (-49) e
    # `longe` fica fora.
    dentro = 'POLYGON((-50.2 -15.2,-49.8 -15.2,-49.8 -14.8,-50.2 -14.8,-50.2 -15.2))'
    meio = 'POLYGON((-49.5 -15.2,-48.5 -15.2,-48.5 -14.8,-49.5 -14.8,-49.5 -15.2))'
    longe = 'POLYGON((10 10,11 10,11 11,10 11,10 10))'
    a4326 = _camadaMemoria('editavel_4326', 4326, [('dentro', dentro), ('meio', meio), ('longe', longe)])
    a31982 = _camadaMemoria('editavel_31982', 31982, [('dentro', _emSrc(dentro, 'EPSG:4326', 'EPSG:31982'))])
    soLeitura = _camadaMemoria('so_leitura', 4326, [('dentro', dentro)], soLeitura=True)
    semNada = _camadaMemoria('sem_nada_na_area', 4326, [('longe', longe)])
    cantos = _naTela([(-51, -16), (-49, -16), (-49, -14), (-51, -14)], 'EPSG:4326', 'EPSG:3857')
    pedidos = []
    original = a31982.getFeatures

    def espiao(*args):
        pedidos.append(QgsFeatureRequest(args[0]) if args and isinstance(args[0], QgsFeatureRequest) else None)
        return original(*args)
    a31982.getFeatures = espiao
    try:
        _desenharArea(RemoveByIntersect(), cantos)
        assert _nomes(a4326) == ['longe'], 'EPSG:4326: {0}'.format(_nomes(a4326))
        assert _nomes(a31982) == [], 'EPSG:31982 (área levada ao SRC da camada): {0}'.format(_nomes(a31982))
        assert _nomes(soLeitura) == ['dentro'] and not soLeitura.isEditable(), 'a camada só leitura foi tocada'
        assert not semNada.isEditable(), 'a camada sem feição na área entrou em edição'
        filtrados = [p for p in pedidos if p is not None and not p.filterRect().isNull()]
        assert filtrados, 'o pedido de feições não foi pelo retângulo: {0}'.format(pedidos)
        retangulo = filtrados[0].filterRect()
        assert retangulo.xMinimum() > 100000 and retangulo.yMinimum() > 1000000, \
            'o retângulo não está no SRC da camada (EPSG:31982): {0}'.format(retangulo.toString())
        for camada in (a4326, a31982):
            camada.rollBack()
        assert _nomes(a4326) == ['dentro', 'longe', 'meio'], _nomes(a4326)
        # O corte: só as feições que tocam a área mudam; a que atravessa a
        # borda fica só com a parte de fora (a leste de -49).
        _desenharArea(RemoveByClip(), cantos)
        ids = {f['nome']: f.id() for f in a4326.getFeatures()}
        mudadas = set(a4326.editBuffer().changedGeometries()) if a4326.editBuffer() else set()
        assert mudadas == {ids['dentro'], ids['meio']}, 'o corte mudou {0}, as feições na área são {1}'.format(
            sorted(mudadas), [ids['dentro'], ids['meio']])
        resto = a4326.getFeature(ids['meio']).geometry().boundingBox()
        assert abs(resto.xMinimum() - (-49)) < 1e-6 and abs(resto.xMaximum() - (-48.5)) < 1e-6, \
            'o que sobrou da feição na borda: {0}'.format(resto.toString())
        assert not soLeitura.isEditable() and not semNada.isEditable()
    finally:
        for camada in (a4326, a31982, soLeitura, semNada):
            if camada.isEditable():
                camada.rollBack()
        _limparProjeto()
    return 'intersecção e corte só nas editáveis, área no SRC de cada camada, pedido por retângulo'


@cenario
def item4_acompanhar_mostra_sessao_integracao_e_filtra_pendencia():
    """"Acompanhar Versionamento" mostra a sessão de conflito aberta (`sessao_id` do repositório) e, na linha do lote, a integração dele na base (`GET /versionamento/integracoes_base`, a mais nova: em conflito, com a sessão); "Só com pendência" esconde a linha sem pendência, e o descarte age na linha visível. Reprova a 2.5.0 sem esta correção, que não tinha as colunas, não lia a trilha do portão nem tinha o filtro."""
    cenario_falso(repositoriosComPendencia=True)
    try:
        desde = len(ESTADO.chamadas)
        w = abrir('Acompanhar Versionamento')
        assert chamadas('GET', '/api/versionamento/integracoes_base', desde), 'não leu a integração do lote na base'
        cabecalhos = [w.tabela.horizontalHeaderItem(i).text() for i in range(w.tabela.columnCount())]
        assert 'Sessão de conflito' in cabecalhos and 'Integração na base' in cabecalhos, cabecalhos
        colSessao, colIntegracao = cabecalhos.index('Sessão de conflito'), cabecalhos.index('Integração na base')
        linhas = {w.tabela.item(i, 2).text(): (w.tabela.item(i, colSessao).text(), w.tabela.item(i, colIntegracao).text())
                  for i in range(w.tabela.rowCount())}
        assert linhas['atividade-90'][0] == servidor_falso.SESSAO_DA_ATIVIDADE, linhas
        assert 'conflito' in linhas['lote-10'][1] and 'sessao-int-2' in linhas['lote-10'][1], linhas
        assert set(linhas) == {'lote-10', 'atividade-90', 'atividade-91'}, linhas
        w.pendenciaCkb.setChecked(True)
        APP.processEvents()
        visiveis = sorted(w.tabela.item(i, 2).text() for i in range(w.tabela.rowCount()))
        assert visiveis == ['atividade-90', 'lote-10'], 'com o filtro: {0}'.format(visiveis)
        w.tabela.selectRow([w.tabela.item(i, 2).text() for i in range(w.tabela.rowCount())].index('atividade-90'))
        desde = len(ESTADO.chamadas)
        w.descartar()
        descartes = chamadas('POST', '/api/versionamento/repositorio/', desde)
        assert descartes and descartes[-1]['caminho'] == '/api/versionamento/repositorio/2/descartar', descartes
        w.close()
    finally:
        cenario_falso(repositoriosComPendencia=False)
    return 'sessão {0}; integração "{1}"; filtro {2}'.format(linhas['atividade-90'][0], linhas['lote-10'][1], visiveis)


@cenario
def item6_criar_banco_de_edicao_com_tarefa_e_contagens():
    """"Criar Banco de Edição" (grupo das bases versionadas), contra as formas do servidor 3.56.0: lista os MI do lote (sem repetir a folha de duas versões); oferece só o SRID que o servidor aceita (EPSG:31965 a 31985) e o sugere pelo fuso do INOM (22S: EPSG:31982), exigindo a escolha quando as folhas caem em dois fusos (22S e 23S); não oferece escolha de modelo (desde o SAP 3.61.0 o tipo do banco sai do lote: nem combo de modelo, nem de produto, e o corpo não leva `modelo` nem `produto`) e diz na tela que o modelo é a EDGV Topo 2.0 e o tipo de carta sai do lote; recusa o nome fora do padrão do banco; oferece a base de extração (as bases versionadas de `GET /producao/dado_producao`, mais "Automática"), e o lote com duas bases mostra a recusa 400 do servidor até a escolha, que vai em `dado_producao_id_extracao`; acompanha `GET /banco_edicao/job/:id` (id UUID) com o progresso PERCENTUAL até 100%, mostra as contagens por classe e, quando a origem termina `com_perda`, avisa como erro com o relatório por classe. Reprova a 2.5.0 sem esta função (a ação não existe no painel), a primeira versão dela (SRID 6210 e 5396 no combo, sem a base de extração, `feito` lido como contagem e a perda calada) e a 2.8.1 (combo Modelo, e o `modelo` no corpo, que o servidor 3.61.0 recusa)."""
    if moduloVersionamento is not None:
        moduloVersionamento.VersionamentoJobTask.INTERVALO = 0.3
    cenario_falso(loteDuasBases=True, segundaBase=True, criacoesBancoEdicao=0, leiturasBancoEdicao={})
    try:
        w = abrir('Criar Banco de Edição')
        srids = [w.sridCb.itemData(i) for i in range(1, w.sridCb.count())]
        assert srids and all(31965 <= s <= 31985 for s in srids), 'SRID fora da faixa do servidor: {0}'.format(srids)
        extracao = [w.extracaoCb.itemData(i) for i in range(w.extracaoCb.count())]
        assert extracao == [None, 4, 6], 'bases de extração oferecidas: {0}'.format(extracao)
        w.lotesCb.setCurrentIndex(w.lotesCb.findData(10))
        APP.processEvents()
        mis = [w.misLw.item(i).data(QtCore.Qt.ItemDataRole.UserRole) for i in range(w.misLw.count())]
        assert mis == ['2965-2-NE', '2965-2-NO', '2966-1-NO'], 'MI do lote: {0}'.format(mis)
        # Todos os MI: dois fusos, o SRID fica por escolher e o pedido é recusado.
        assert w.sridCb.itemData(w.sridCb.currentIndex()) is None, 'escolheu SRID com folhas em dois fusos'
        assert '22S' in w.sugestaoLb.text() and '23S' in w.sugestaoLb.text(), w.sugestaoLb.text()
        inicio = len(MENSAGENS)
        desde = len(ESTADO.chamadas)
        w.okBtn.click()
        assert not chamadas('POST', '/api/versionamento/banco_edicao', desde), 'pediu o banco sem SRID'
        assert textos('critical', inicio), 'a falta do SRID não foi avisada'
        # Só as duas folhas do 22S: o SRID sugerido é o 31982.
        w.todosCkb.setChecked(False)
        for i in range(w.misLw.count()):
            if w.misLw.item(i).data(QtCore.Qt.ItemDataRole.UserRole).startswith('2965'):
                w.misLw.item(i).setCheckState(QtCore.Qt.CheckState.Checked)
        APP.processEvents()
        assert w.sridCb.itemData(w.sridCb.currentIndex()) == 31982, 'SRID sugerido: {0!r} ({1})'.format(
            w.sridCb.itemData(w.sridCb.currentIndex()), w.sugestaoLb.text())
        # Sem escolha de modelo nem de produto (SAP 3.61.0): o tipo sai do lote,
        # e a tela diz isso.
        assert not hasattr(w, 'modeloCb') and not hasattr(w, 'produtoCb'), 'o diálogo ainda oferece modelo'
        assert 'Topo 2.0' in w.tipoLb.text() and 'sai do lote' in w.tipoLb.text(), w.tipoLb.text()
        # Nome fora do padrão do banco: recusado antes do servidor.
        w.nomeLe.setText('Edição Lote 10')
        inicio = len(MENSAGENS)
        desde = len(ESTADO.chamadas)
        w.okBtn.click()
        assert not chamadas('POST', '/api/versionamento/banco_edicao', desde), 'pediu o banco com nome fora do padrão'
        assert textos('critical', inicio), 'o nome fora do padrão não foi avisado'
        w.nomeLe.setText('')
        # "Automática" com o lote de duas bases: o 400 do servidor aparece.
        inicio = len(MENSAGENS)
        desde = len(ESTADO.chamadas)
        w.okBtn.click()
        recusado = chamadas('POST', '/api/versionamento/banco_edicao', desde)
        assert recusado and 'dado_producao_id_extracao' not in recusado[-1]['corpo'], recusado
        assert any('dado_producao_id_extracao' in t for t in textos('critical', inicio)), textos(None, inicio)
        assert not chamadas('GET', '/api/versionamento/banco_edicao/job/', desde), 'acompanhou tarefa recusada'
        # A base 4 escolhida: o pedido vai e a tarefa é acompanhada até 100%.
        w.extracaoCb.setCurrentIndex(w.extracaoCb.findData(4))
        desde = len(ESTADO.chamadas)
        w.okBtn.click()
        posts = chamadas('POST', '/api/versionamento/banco_edicao', desde)
        assert posts, 'não pediu o banco de edição'
        assert posts[-1]['corpo'] == {'lote_id': 10, 'mi': ['2965-2-NE', '2965-2-NO'], 'srid': 31982,
                                      'dado_producao_id_extracao': 4}, posts[-1]['corpo']
        assert esperar(lambda: 'succeeded' in w.statusLb.text(), 20), 'a tarefa não terminou: {0!r}'.format(
            w.statusLb.text())
        assert '(100%)' in w.statusLb.text(), 'o progresso não saiu percentual: {0!r}'.format(w.statusLb.text())
        leituras = chamadas('GET', '/api/versionamento/banco_edicao/job/' + servidor_falso.JOB_BANCO_1, desde)
        assert len(leituras) >= 3, 'leu a tarefa {0} vezes'.format(len(leituras))
        contagens = [[w.contagensTb.item(i, c).text() for c in range(4)] for i in range(w.contagensTb.rowCount())]
        assert ['elemnat_curva_nivel_l', 'elemnat_curva_nivel_l', '900', '900'] in contagens, contagens
        assert ['cobter_area_construida_a', 'cobter_area_construida_a', '120', '118'] in contagens, contagens
        # Todos os MI do lote com o SRID escolhido à mão (`mi` nulo); a origem
        # termina com perda, e o aviso traz o relatório por classe.
        w.todosCkb.setChecked(True)
        w.sridCb.setCurrentIndex(w.sridCb.findData(31983))
        inicio = len(MENSAGENS)
        desde = len(ESTADO.chamadas)
        w.okBtn.click()
        corpo = chamadas('POST', '/api/versionamento/banco_edicao', desde)[-1]['corpo']
        assert corpo['mi'] is None and corpo['srid'] == 31983, corpo
        assert 'modelo' not in corpo and 'produto' not in corpo, corpo
        assert esperar(lambda: any('COM PERDA' in t for t in textos('critical', inicio)), 20), \
            'a perda não foi avisada: {0}'.format(textos(None, inicio))
        aviso = [t for t in textos('critical', inicio) if 'COM PERDA' in t][-1]
        assert 'infra_obstaculo_vertical_p: 12' in aviso and 'Aceitar perda' in aviso, aviso
        w.close()
    finally:
        cenario_falso(loteDuasBases=False, segundaBase=False)
    return 'corpo {0}; {1} classes contadas; perda avisada'.format(posts[-1]['corpo'], len(contagens))


@cenario
def item6_importar_banco_como_base_e_excluir_origem():
    """"Importar Banco como Base", contra as formas do servidor 3.56.0: lista as origens (`GET /versionamento/origens_importacao`) sem a removida, com o estado, a perda e as bases; a origem `com_perda` mostra o relatório por classe (lido da tarefa dela), não se importa (o botão fica desligado e o pedido direto é recusado sem ir ao servidor) e se libera por "Aceitar perda", com motivo obrigatório (`POST /origens_importacao/:id/aceitar_perda {motivo}`); a pronta se importa por `POST /versionamento/base {origem_importacao_id, nome}`, com a tarefa `import` acompanhada e a base nova aberta em "Bases versionadas"; a origem sem base se exclui por `DELETE /origens_importacao/:id`. Reprova a 2.5.0 sem esta função (a ação não existe no painel) e a primeira versão dela (sem estado de perda, sem relatório e sem "Aceitar perda")."""
    if moduloVersionamento is not None:
        moduloVersionamento.VersionamentoJobTask.INTERVALO = 0.3
    textoAntes = RESPOSTA_INPUT['texto']
    try:
        w = abrir('Importar Banco como Base')
        cabecalhos = [w.tabela.horizontalHeaderItem(i).text() for i in range(w.tabela.columnCount())]
        colEstado, colPerda = cabecalhos.index('Estado'), cabecalhos.index('Perda')

        def linhas():
            return [(w.tabela.item(i, 0).text(), w.tabela.item(i, colEstado).text(), w.tabela.item(i, colPerda).text())
                    for i in range(w.tabela.rowCount())]
        assert linhas() == [('9', 'com_perda', 'pendente'), ('8', 'pronta', ''), ('7', 'pronta', '')], linhas()
        # A origem com perda: relatório por classe, sem importação.
        desde = len(ESTADO.chamadas)
        w.tabela.selectRow(0)
        APP.processEvents()
        assert chamadas('GET', '/api/versionamento/banco_edicao/job/' + servidor_falso.JOB_ORIGEM_9, desde), \
            'não leu o relatório da tarefa da origem'
        relatorio = w.perdaTe.toPlainText()
        assert 'infra_obstaculo_vertical_p: 12' in relatorio and 'cobter_massa_dagua_a: 3' in relatorio, relatorio
        assert not w.importarBtn.isEnabled() and w.aceitarPerdaBtn.isEnabled(), 'botões da origem com perda'
        inicio = len(MENSAGENS)
        desde = len(ESTADO.chamadas)
        w.importar()
        assert not chamadas('POST', '/api/versionamento/base', desde), 'pediu a base de origem com perda'
        assert any('aceite a perda' in t for t in textos('critical', inicio)), textos(None, inicio)
        # Aceitar a perda: o motivo é obrigatório.
        RESPOSTA_INPUT['texto'] = '  '
        inicio = len(MENSAGENS)
        w.aceitarPerdaBtn.click()
        assert not chamadas('POST', '/api/versionamento/origens_importacao/', desde), 'aceitou sem motivo'
        assert textos('critical', inicio), 'a falta do motivo não foi avisada'
        RESPOSTA_INPUT['texto'] = textoAntes
        w.aceitarPerdaBtn.click()
        aceites = chamadas('POST', '/api/versionamento/origens_importacao/', desde)
        assert aceites and aceites[-1]['caminho'] == '/api/versionamento/origens_importacao/9/aceitar_perda', aceites
        assert aceites[-1]['corpo'] == {'motivo': textoAntes}, aceites[-1]['corpo']
        assert linhas()[0] == ('9', 'pronta', 'aceita'), 'a lista não foi relida: {0}'.format(linhas())
        # A origem 7, pronta: importada.
        w.tabela.selectRow(2)
        APP.processEvents()
        assert w.importarBtn.isEnabled() and not w.aceitarPerdaBtn.isEnabled(), 'botões da origem pronta'
        assert w.nomeLe.text() == 'edicao_lote_10_31982', 'nome sugerido: {0!r}'.format(w.nomeLe.text())
        w.nomeLe.setText('Base de edição do lote 10')
        desde = len(ESTADO.chamadas)
        w.importarBtn.click()
        posts = chamadas('POST', '/api/versionamento/base', desde)
        assert posts and posts[-1]['corpo'] == {'origem_importacao_id': 7, 'nome': 'Base de edição do lote 10'}, posts
        assert esperar(lambda: w.baseDlg is not None, 20), 'a base nova não foi mostrada: {0!r}'.format(
            w.statusLb.text())
        assert chamadas('GET', '/api/versionamento/servico/jobs/job-import-7', desde), 'não acompanhou a importação'
        assert chamadas('GET', '/api/versionamento/repositorios', desde), 'não leu a lista onde o dado tipo 4 nasce'
        bases = [w.baseDlg.getRowData(i) for i in range(w.baseDlg.tableWidget.rowCount())]
        assert 40 in [b['id'] for b in bases], 'a base 40 não está em "Bases versionadas": {0}'.format(bases)
        selecionadas = w.baseDlg.tableWidget.selectionModel().selectedRows()
        assert selecionadas and w.baseDlg.getRowData(selecionadas[0].row())['id'] == 40, 'a base nova não ficou selecionada'
        w.baseDlg.close()
        # Excluir a origem sem base: ela some da lista (fica 'removida').
        w.tabela.selectRow([l[0] for l in linhas()].index('8'))
        desde = len(ESTADO.chamadas)
        w.excluirBtn.click()
        apagadas = chamadas('DELETE', '/api/versionamento/origens_importacao/', desde)
        assert apagadas and apagadas[-1]['caminho'] == '/api/versionamento/origens_importacao/8', apagadas
        assert [l[0] for l in linhas()] == ['9', '7'], 'a lista não foi relida: {0}'.format(linhas())
        w.close()
    finally:
        RESPOSTA_INPUT['texto'] = textoAntes
        cenario_falso(baseImportada=False, origens=[dict(o) for o in servidor_falso.ORIGENS_IMPORTACAO])
    return 'perda da origem 9 aceita com motivo; origem 7 importada como dado de produção 40; origem 8 excluída'


@cenario
def item7_codigo_morto_fora():
    """O código morto saiu: os 18 widgets sem referência, as telas .ui sem uso, os mapas de ferramenta sem uso, os stubs do grupo de regras no `sapHttp.py`, os métodos do controlador que pediam widget que a fábrica não conhece, e a revogação que o servidor não manda desde a 3.38.0; e toda tela .ui pedida pelo nome existe com a caixa exata (o `addAliasProfileLot.ui` pedido em minúsculas não abre fora do Windows). O `subphasesSelector` FICA: é widget promovido do `associateLotInputs.ui` (o de insumos do lote, desde a 2.6.0). Reprova a 2.5.0 sem esta limpeza."""
    import re as _re
    mortos = ['addRuleForm', 'mLastCompletedActivities', 'mRunningActivities', 'openMMenu', 'openMMenuProfile',
              'openMModelProfiles', 'openMModels', 'openMRules', 'openMRuleProfiles', 'openMStyleGroups',
              'openMStyleProfiles', 'openMStyles', 'openAssociateUserToProfiles', 'importLayers', 'setupLayers',
              'mRuleSet', 'addRuleSetForm', 'addRulesCsvForm']
    sobram = [w for w in mortos if os.path.exists(os.path.join(PLUGIN, 'widgets', w + '.py'))]
    uisMortas = ['addAtividadeGeral', 'addAtividadePeriodo', 'blocPage', 'inputsPage', 'productionDataPage',
                 'selectField', 'setupLayers', 'workUnitPage', 'openManagement', 'mRulesGroup']
    sobram += ['uis/{0}.ui'.format(u) for u in uisMortas if os.path.exists(os.path.join(PLUGIN, 'uis', u + '.ui'))]
    sobram += ['mapTools/' + m for m in ('filterBySelection.py', 'spatialFilter.py')
               if os.path.exists(os.path.join(PLUGIN, 'modules', 'qgis', 'mapTools', m))]
    assert not sobram, 'código morto ainda no plugin: {0}'.format(sobram)
    assert os.path.exists(os.path.join(PLUGIN, 'widgets', 'subphasesSelector.py')), 'o widget promovido saiu'
    with open(os.path.join(PLUGIN, 'modules', 'sap', 'api', 'sapHttp.py'), encoding='utf-8') as f:
        fonteSap = f.read()
    stubs = [n for n in ('getRuleSet', 'createRuleSet', 'updateRuleSet', 'deleteRuleSet')
             if _re.search(r'def {0}\('.format(n), fonteSap)]
    assert not stubs, 'stubs do grupo de regras: {0}'.format(stubs)
    with open(os.path.join(PLUGIN, 'controllers', 'mToolCtrl.py'), encoding='utf-8') as f:
        fonteCtrl = f.read()
    with open(os.path.join(PLUGIN, 'factories', 'widgetFactory.py'), encoding='utf-8') as f:
        conhecidas = set(_re.findall(r"'(\w+)': lambda", f.read()))
    pedidas = set(_re.findall(r"widgetFactory\.create\(\s*'(\w+)'", fonteCtrl))
    assert pedidas <= conhecidas, 'o controlador pede widget que a fábrica não conhece: {0}'.format(
        sorted(pedidas - conhecidas))
    assert 'revogacao' not in fonteCtrl and 'Revogacao' not in fonteCtrl, 'o controlador ainda lê a revogação'
    existentes = set(os.listdir(os.path.join(PLUGIN, 'uis')))
    erradas = []
    for pasta, _, arquivos in os.walk(os.path.join(PLUGIN, 'widgets')):
        for arquivo in arquivos:
            if arquivo.endswith('.py'):
                with open(os.path.join(pasta, arquivo), encoding='utf-8') as f:
                    for ui in _re.findall(r"['\"](\w+\.ui)['\"]", f.read()):
                        if ui not in existentes:
                            erradas.append('{0}: {1}'.format(arquivo, ui))
    assert not erradas, 'tela .ui pedida com nome que não existe (caixa exata): {0}'.format(erradas)
    return 'sem os {0} widgets, as telas e os stubs mortos; {1} widgets pedidos, todos conhecidos'.format(
        len(mortos), len(pedidas))


def _nomesPlugins(w):
    return sorted(w.getRowData(i)['nome'] for i in range(w.tableWidget.rowCount()))


@cenario
def plugins_exigidos_por_cliente():
    """"Gerenciador Plugins" mostra e edita a lista de plugins exigidos no login POR CLIENTE (decisão do chefe, 2026-12-03): o combo escolhe SAP Operador (`sap_fp`, padrão; a linha sem `cliente` é dele) ou Ferramentas de Edição (`ferramentas_edicao`), a lista mostra só as linhas do cliente, e o plugin novo ou editado vai com `cliente` no corpo. Reprova a 2.5.0 sem esta mudança: não há o combo, a lista mistura os clientes e o corpo vai sem `cliente` (o servidor falso recusa com 400)."""
    w = abrir('Gerenciador Plugins')
    assert w.clienteCb.itemData(w.clienteCb.currentIndex()) == 'sap_fp', 'o cliente padrão não é o SAP Operador'
    assert _nomesPlugins(w) == ['DsgTools', 'SAP_Operador'], 'lista do sap_fp: {0}'.format(_nomesPlugins(w))
    w.clienteCb.setCurrentIndex(w.clienteCb.findData('ferramentas_edicao'))
    APP.processEvents()
    assert _nomesPlugins(w) == ['ferramentas_edicao'], 'lista do ferramentas_edicao: {0}'.format(_nomesPlugins(w))
    inicio = len(MENSAGENS)
    desde = len(ESTADO.chamadas)
    w.on_addFormBtn_clicked()
    form = w.addForm
    form.nameLe.setText('DsgTools')
    form.versionLe.setText('4.11.0')
    form.okBtn.click()
    APP.processEvents()
    posts = chamadas('POST', '/api/gerencia_producao/plugins', desde)
    assert posts and posts[-1]['corpo'] == {'plugins': [
        {'nome': 'DsgTools', 'versao_minima': '4.11.0', 'cliente': 'ferramentas_edicao'}]}, posts
    assert not textos('critical', inicio), textos('critical', inicio)
    assert _nomesPlugins(w) == ['DsgTools', 'ferramentas_edicao'], 'lista relida: {0}'.format(_nomesPlugins(w))
    linha = [w.getRowData(i)['nome'] for i in range(w.tableWidget.rowCount())].index('ferramentas_edicao')
    desde = len(ESTADO.chamadas)
    w.handleEditBtn(w.tableWidget.model().index(linha, 2))
    w.addForm.versionLe.setText('2.2.0')
    w.addForm.okBtn.click()
    APP.processEvents()
    puts = chamadas('PUT', '/api/gerencia_producao/plugins', desde)
    assert puts and puts[-1]['corpo'] == {'plugins': [
        {'id': 3, 'nome': 'ferramentas_edicao', 'versao_minima': '2.2.0', 'cliente': 'ferramentas_edicao'}]}, puts
    w.clienteCb.setCurrentIndex(w.clienteCb.findData('sap_fp'))
    APP.processEvents()
    assert _nomesPlugins(w) == ['DsgTools', 'SAP_Operador'], 'o plugin novo vazou para o sap_fp: {0}'.format(
        _nomesPlugins(w))
    w.close()
    return 'sap_fp {0}; ferramentas_edicao gravado e editado com cliente'.format(_nomesPlugins(w))


def _responder(resposta):
    # Como `_caixa`, mas com a resposta escolhida: a pergunta fica registrada.
    def mostrar(parent, title, text, *args, **kwargs):
        MENSAGENS.append({'tipo': 'question', 'titulo': title, 'texto': text})
        return resposta
    return staticmethod(mostrar)


NAO = QtWidgets.QMessageBox.StandardButton.No
TELA_WEB = '#/producao/versoes_minimas'


def _versaoAberta():
    # A versão deste Gerente, lida do `config.py` do plugin testado: o texto da pergunta
    # cita a versão aberta, e a fumaça fixava a 2.6.0, que reprovava a partir da 2.7.0.
    with open(os.path.join(PLUGIN, 'config.py'), encoding='utf-8') as f:
        return re.search(r"VERSION = '([^']+)'", f.read()).group(1)


@cenario
def piso_do_sap_fg_no_gerenciador_com_confirmacao():
    """"Gerenciador Plugins" mostra e edita a lista do SAP Gerente (`sap_fg`) e pede confirmação explícita antes de gravar um piso acima da versão deste Gerente (decisão do chefe, 2026-12-05): o SAP 3.0 cobra do Gerente a lista dele, e o piso alto demais o tranca fora do QGIS. A pergunta diz que o gerente pode se trancar fora e que a correção é pela tela web (`#/producao/versoes_minimas`); negada, nada vai ao servidor; o piso na versão aberta grava sem pergunta. Reprova a 2.5.0 sem esta mudança: o combo não tem o `sap_fg`."""
    w = abrir('Gerenciador Plugins')
    clientes = [d for _, d in itens(w.clienteCb)]
    assert clientes == ['sap_fp', 'sap_fg', 'ferramentas_edicao'], 'clientes do combo: {0}'.format(clientes)
    w.clienteCb.setCurrentIndex(w.clienteCb.findData('sap_fg'))
    APP.processEvents()
    assert _nomesPlugins(w) == ['SAP_Gerente'], 'lista do sap_fg: {0}'.format(_nomesPlugins(w))
    vistos = []
    rota = '/api/gerencia_producao/plugins'

    # 1. O piso na versão aberta (a 2.6.0 deste Gerente): grava sem pergunta.
    inicio, desde = len(MENSAGENS), len(ESTADO.chamadas)
    w.handleEditBtn(w.tableWidget.model().index(0, 2))
    w.addForm.versionLe.setText('2.6.0')
    w.addForm.okBtn.click()
    APP.processEvents()
    assert not textos('question', inicio), textos('question', inicio)
    puts = chamadas('PUT', rota, desde)
    assert puts and puts[-1]['corpo'] == {'plugins': [
        {'id': 4, 'nome': 'SAP_Gerente', 'versao_minima': '2.6.0', 'cliente': 'sap_fg'}]}, puts
    vistos.append('2.6.0 sem pergunta')

    # 2. Acima da versão aberta, confirmação NEGADA: nada vai ao servidor.
    inicio, desde = len(MENSAGENS), len(ESTADO.chamadas)
    with mock.patch.object(QtWidgets.QMessageBox, 'question', _responder(NAO)):
        w.handleEditBtn(w.tableWidget.model().index(0, 2))
        w.addForm.versionLe.setText('9.0.0')
        w.addForm.okBtn.click()
        APP.processEvents()
    assert not chamadas('PUT', rota, desde), 'gravou com a confirmação negada'
    perguntas = textos('question', inicio)
    assert perguntas, 'gravou o piso acima da versão aberta sem perguntar'
    for trecho in ('SAP_Gerente 9.0.0', 'versão aberta nesta máquina é a ' + _versaoAberta(), 'se trancar fora do QGIS', TELA_WEB):
        assert trecho in perguntas[-1], (trecho, perguntas[-1])
    vistos.append('9.0.0 negado')

    # 3. Confirmada: grava.
    inicio, desde = len(MENSAGENS), len(ESTADO.chamadas)
    w.handleEditBtn(w.tableWidget.model().index(0, 2))
    w.addForm.versionLe.setText('9.0.0')
    w.addForm.okBtn.click()
    APP.processEvents()
    assert textos('question', inicio), 'não perguntou'
    puts = chamadas('PUT', rota, desde)
    assert puts and puts[-1]['corpo']['plugins'][0]['versao_minima'] == '9.0.0', puts
    vistos.append('9.0.0 confirmado')

    # 4. Plugin novo no sap_fg que este Gerente nem tem habilitado: pergunta, e
    # negada não cria.
    inicio, desde = len(MENSAGENS), len(ESTADO.chamadas)
    with mock.patch.object(QtWidgets.QMessageBox, 'question', _responder(NAO)):
        w.on_addFormBtn_clicked()
        w.addForm.nameLe.setText('PluginQueNaoExisteAqui')
        w.addForm.versionLe.setText('1.0')
        w.addForm.okBtn.click()
        APP.processEvents()
    assert not chamadas('POST', rota, desde), 'criou com a confirmação negada'
    assert 'não está habilitado nesta máquina' in textos('question', inicio)[-1], textos('question', inicio)
    vistos.append('plugin ausente negado')

    # 5. Fora do sap_fg não há pergunta: o piso do operador não tranca o gerente.
    w.clienteCb.setCurrentIndex(w.clienteCb.findData('sap_fp'))
    APP.processEvents()
    inicio, desde = len(MENSAGENS), len(ESTADO.chamadas)
    w.on_addFormBtn_clicked()
    w.addForm.nameLe.setText('PluginDoOperador')
    w.addForm.versionLe.setText('99.0')
    w.addForm.okBtn.click()
    APP.processEvents()
    assert not textos('question', inicio), textos('question', inicio)
    posts = chamadas('POST', rota, desde)
    assert posts and posts[-1]['corpo'] == {'plugins': [
        {'nome': 'PluginDoOperador', 'versao_minima': '99.0', 'cliente': 'sap_fp'}]}, posts
    vistos.append('sap_fp sem pergunta')
    w.close()
    with ESTADO.lock:
        ESTADO.plugins = [p for p in ESTADO.plugins if p['nome'] != 'PluginDoOperador']
        for p in ESTADO.plugins:
            if p['id'] == 4:
                p['versao_minima'] = '2.6.0'
    return '; '.join(vistos)


@cenario
def qgis_minimo_acima_do_qgis_em_uso_pede_confirmacao():
    """"Definir Versão Mínima do QGIS" pede confirmação explícita antes de gravar um QGIS mínimo acima do QGIS em uso (decisão do chefe, 2026-12-05): o SAP 3.0 passou a cobrar o QGIS mínimo também do SAP Gerente. A pergunta diz que o gerente pode se trancar fora e aponta a tela web; negada, nada vai ao servidor; o mínimo igual ou abaixo do QGIS em uso grava sem pergunta. Reprova a 2.5.0 sem esta mudança: grava sem perguntar."""
    rota = '/api/gerencia_producao/versao_qgis'
    emUso = qgisCtrl.getVersion()
    vistos = []
    inicio, desde = len(MENSAGENS), len(ESTADO.chamadas)
    with mock.patch.object(QtWidgets.QMessageBox, 'question', _responder(NAO)):
        w = abrir('Definir Versão Mínima do QGIS')
        w.qgisVersionLe.setText('99.0')
        w.saveBtn.click()
        APP.processEvents()
    assert not chamadas('PUT', rota, desde), 'gravou o QGIS mínimo com a confirmação negada'
    perguntas = textos('question', inicio)
    assert perguntas, 'gravou o QGIS mínimo acima do QGIS em uso sem perguntar'
    for trecho in ('QGIS mínimo 99.0', emUso, 'se trancar fora do QGIS', TELA_WEB):
        assert trecho in perguntas[-1], (trecho, perguntas[-1])
    w.close()
    vistos.append('99.0 negado')

    inicio, desde = len(MENSAGENS), len(ESTADO.chamadas)
    w = abrir('Definir Versão Mínima do QGIS')
    w.qgisVersionLe.setText('99.0')
    w.saveBtn.click()
    APP.processEvents()
    assert textos('question', inicio), 'não perguntou'
    puts = chamadas('PUT', rota, desde)
    assert puts and puts[-1]['corpo'] == {'versao_minima': '99.0'}, puts
    vistos.append('99.0 confirmado')

    inicio, desde = len(MENSAGENS), len(ESTADO.chamadas)
    w = abrir('Definir Versão Mínima do QGIS')
    w.qgisVersionLe.setText(emUso)
    w.saveBtn.click()
    APP.processEvents()
    assert not textos('question', inicio), textos('question', inicio)
    puts = chamadas('PUT', rota, desde)
    assert puts and puts[-1]['corpo'] == {'versao_minima': emUso}, puts
    vistos.append('{0} (o em uso) sem pergunta'.format(emUso))
    with ESTADO.lock:
        ESTADO.versaoQgis = '4.0.0'
    return '; '.join(vistos)


@cenario
def login_manda_a_versao_do_proprio_gerente():
    """O login do SAP Gerente manda a versão dos plugins habilitados (`qgisApi.getPluginsVersions`), e o SAP 3.0 cobra dela o piso do `sap_fg` (SAP_Gerente 2.5.0, decisão do chefe de 2026-12-05). Reprova a 2.5.0 sem esta mudança: o `ConfigParser.readfp` saiu no Python 3.12 do QGIS 4.2.1, o AttributeError era engolido e a lista ia VAZIA, com o login recusado pelo piso."""
    class PluginFalso:
        plugin_dir = PLUGIN
    with mock.patch.dict(qgis.utils.plugins, {'SAP_Gerente': PluginFalso()}, clear=True):
        versoes = qgisCtrl.getPluginsVersions()
    with open(os.path.join(PLUGIN, 'metadata.txt'), encoding='utf-8') as f:
        esperada = re.search(r'^version=(\S+)', f.read(), re.M).group(1).split('-')[0]
    assert versoes == [{'nome': 'SAP_Gerente', 'versao': esperada}], versoes
    return 'SAP_Gerente {0}'.format(esperada)


@cenario
def item6_remover_feicoes_nao_depende_de_postgres():
    """Remover Feições em Área: as ferramentas editam pelo buffer da camada, sem `postgres`."""
    pasta = os.path.join(PLUGIN, 'modules', 'qgis', 'mapTools')
    achados = []
    for arquivo in ('removeByClip.py', 'removeByIntersect.py'):
        with open(os.path.join(pasta, arquivo), encoding='utf-8') as f:
            conteudo = f.read().lower()
        for termo in ('postgres', 'psycopg2', 'dataprovider().uri', 'providertype'):
            if termo in conteudo:
                achados.append((arquivo, termo))
    assert not achados, achados
    return 'sem dependência de provedor'


# --- O bloco sai do SAP 3.0 (2.6.0, SAP 3.57.0, decisão do chefe, 2026-12-07) --
#
# Tudo o que pendurava no bloco pendura no lote. Os três diálogos novos falam as
# rotas do lote contra o servidor falso, que recusa o corpo como o Joi estrito
# do servidor (chave a mais, tipo errado ou lista vazia dá 400). Cada cenário
# reprova a 2.5.0: as ações não existem no painel e as rotas do bloco saíram.

ACOES_DO_BLOCO = ['Criar Bloco', 'Alterar Bloco de Unidade de Trabalho', 'Versionar Bloco',
                  'Criar Integração do Bloco', 'Associar Insumos ao Bloco', 'Associar Usuários à Blocos']
ACOES_DO_LOTE = ['Prioridade dos Lotes', 'Associar Usuários a Lotes', 'Associar Insumos ao Lote']


def _dadosDaTabela(tabela, colunas):
    return [[tabela.model().index(i, c).data() for c in colunas] for i in range(tabela.rowCount())]


def _linhaPorId(tabela, coluna, valor):
    for i in range(tabela.rowCount()):
        if str(tabela.model().index(i, coluna).data()) == str(valor):
            return i
    raise AssertionError('{0} não está na coluna {1}: {2}'.format(valor, coluna, _dadosDaTabela(tabela, [coluna])))


@cenario
def g0_bloco_fora_do_painel_e_das_telas():
    """O bloco saiu do painel: nenhuma das seis ações do bloco, as três do lote presentes; "Gerar Unidades de Trabalho" (simples e avançado) sem o combo de blocos, "Carregar Unidades de Trabalho" sem o campo `bloco_id`, "Gerenciar Fila Prioritária" e "Status dos Operadores" sem a coluna Bloco; e nenhuma chamada da fumaça inteira a rota de bloco nem a `habilitacao_bloco`. Reprova a 2.5.0, que tem as ações, o combo, o campo e as colunas."""
    sobram = [n for n in ACOES_DO_BLOCO if n in dock.widgets]
    assert not sobram, 'ações do bloco no painel: {0}'.format(sobram)
    faltam = [n for n in ACOES_DO_LOTE if n not in dock.widgets]
    assert not faltam, 'ações do lote fora do painel: {0}'.format(faltam)
    for nome in ('Gerar Unidades de Trabalho', 'Gerar Unidades de Trabalho Avançado'):
        w = abrir(nome)
        assert not hasattr(w, 'blocksCb'), '{0} ainda tem o combo de blocos'.format(nome)
        w.close()
    w = abrir('Carregar Unidades de Trabalho')
    assert not hasattr(w, 'blockIdFieldCb'), 'Carregar Unidades de Trabalho ainda mapeia o bloco_id'
    w.close()
    for nome in ('Gerenciar Fila Prioritária', 'Status dos Operadores'):
        w = abrir(nome)
        cabecalhos = [w.tableWidget.horizontalHeaderItem(i).text() for i in range(w.tableWidget.columnCount())]
        assert 'Bloco' not in cabecalhos and 'Lote' in cabecalhos, '{0}: {1}'.format(nome, cabecalhos)
        w.close()
    with ESTADO.lock:
        doBloco = sorted({c['caminho'] for c in ESTADO.chamadas
                          if '/bloco' in c['caminho'] or 'habilitacao_bloco' in c['caminho']})
    assert not doBloco, 'chamadas a rotas do bloco: {0}'.format(doBloco)
    return 'sem as {0} ações do bloco; com as {1} do lote'.format(len(ACOES_DO_BLOCO), len(ACOES_DO_LOTE))


@cenario
def g1_prioridade_dos_lotes():
    """"Prioridade dos Lotes" (no lugar de "Criar Bloco"): lista `GET /producao/prioridade_lote?status=execucao` na ordem da fila (o lote 10 com prioridade 1, o 11 "sem prioridade (fim da fila)", o 12 concluído fora), e "Exibir lotes encerrados" pede a lista sem filtro; editar o lote sem prioridade recusa na tela o texto e o número fora de 32 bits sem ir ao servidor e grava `PUT {prioridades: [{lote_id: 11, prioridade: 2}]}` com a prioridade INTEIRA; excluir devolve o lote ao fim da fila por `DELETE {lote_ids: [10]}`, e no lote já sem prioridade só avisa. Reprova a 2.5.0 (a ação não existe) e um formulário que mandasse a prioridade como texto, que o validador estrito do servidor recusa."""
    rota = '/api/producao/prioridade_lote'
    with ESTADO.lock:
        ESTADO.prioridadesLote = {10: 1, 12: 3}
    desde = len(ESTADO.chamadas)
    w = abrir('Prioridade dos Lotes')
    leituras = chamadas('GET', rota, desde)
    assert leituras and leituras[-1]['query'] == 'status=execucao', leituras
    linhas = _dadosDaTabela(w.tableWidget, [0, 2, 4, 5])
    assert linhas == [[10, 'Lote 10', 1, 'Em execução'], [11, 'Lote 11', 'sem prioridade (fim da fila)', 'Pausado']], linhas
    desde = len(ESTADO.chamadas)
    w.showFinishedCheckBox.setChecked(True)
    APP.processEvents()
    leituras = chamadas('GET', rota, desde)
    assert leituras and leituras[-1]['query'] == '', leituras
    assert [l[0] for l in _dadosDaTabela(w.tableWidget, [0])] == [10, 12, 11], _dadosDaTabela(w.tableWidget, [0])
    w.showFinishedCheckBox.setChecked(False)
    APP.processEvents()

    # Editar o lote 11, que não tem linha: o combo fica preso no lote da linha.
    w.handleEditBtn(w.tableWidget.model().index(_linhaPorId(w.tableWidget, 0, 11), 1))
    form = w.lotPriorityFormDlg
    assert form.lotsCb.itemData(form.lotsCb.currentIndex()) == 11 and not form.lotsCb.isEnabled(), itens(form.lotsCb)
    assert form.priorityLe.text() == '', form.priorityLe.text()
    for recusado in ('dois', '2147483648', ''):
        inicio, desde = len(MENSAGENS), len(ESTADO.chamadas)
        form.priorityLe.setText(recusado)
        form.okBtn.click()
        APP.processEvents()
        assert not chamadas('PUT', rota, desde), 'gravou a prioridade {0!r}'.format(recusado)
        assert textos('critical', inicio), 'aceitou a prioridade {0!r} sem aviso'.format(recusado)
    inicio, desde = len(MENSAGENS), len(ESTADO.chamadas)
    form.priorityLe.setText(' 2 ')
    form.okBtn.click()
    APP.processEvents()
    puts = chamadas('PUT', rota, desde)
    assert puts and puts[-1]['status'] == 200, puts
    assert puts[-1]['corpo'] == {'prioridades': [{'lote_id': 11, 'prioridade': 2}]}, puts[-1]['corpo']
    assert isinstance(puts[-1]['corpo']['prioridades'][0]['prioridade'], int)
    assert 'Prioridades dos lotes gravadas com sucesso' in textos('information', inicio), textos(None, inicio)
    assert _dadosDaTabela(w.tableWidget, [0, 4]) == [[10, 1], [11, 2]], _dadosDaTabela(w.tableWidget, [0, 4])

    # "Adicionar": o combo traz os lotes do acervo (`GET /gerencia_producao/lotes`).
    w.on_addFormBtn_clicked()
    novo = w.lotPriorityFormDlg
    assert novo.lotsCb.isEnabled() and novo.lotsCb.findData(10) > 0, itens(novo.lotsCb)
    novo.close()

    # Excluir o lote 10: volta ao fim da fila. A confirmação responde sim
    # direto: a comparação do `QuestionMessageBox` com o número cru do botão
    # não é o que este cenário mede.
    desde = len(ESTADO.chamadas)
    with mock.patch.object(w, 'showQuestion', lambda *a: True):
        w.handleDeleteBtn(w.tableWidget.model().index(_linhaPorId(w.tableWidget, 0, 10), 1))
    APP.processEvents()
    apagados = chamadas('DELETE', rota, desde)
    assert apagados and apagados[-1]['corpo'] == {'lote_ids': [10]} and apagados[-1]['status'] == 200, apagados
    linha10 = _dadosDaTabela(w.tableWidget, [0, 4])
    assert [11, 2] == linha10[0] and [10, 'sem prioridade (fim da fila)'] == linha10[1], linha10

    # O lote já sem prioridade só avisa.
    inicio, desde = len(MENSAGENS), len(ESTADO.chamadas)
    w.handleDeleteBtn(w.tableWidget.model().index(_linhaPorId(w.tableWidget, 0, 10), 1))
    APP.processEvents()
    assert not chamadas('DELETE', rota, desde), 'apagou a prioridade que não existe'
    assert any('fim da fila' in t for t in textos('information', inicio)), textos(None, inicio)
    w.close()
    with ESTADO.lock:
        ESTADO.prioridadesLote = {10: 1, 12: 3}
    return 'PUT {0}; DELETE {1}'.format(puts[-1]['corpo'], apagados[-1]['corpo'])


@cenario
def g2_associar_usuarios_a_lotes():
    """"Associar Usuários a Lotes" (no lugar de "Associar Usuários à Blocos"): a pessoa vê os lotes dela com a prioridade (`GET /gerencia_producao/habilitacao_lote`, o nome e a prioridade do lote na própria linha); "Adicionar Múltiplos" não oferece quem já está habilitado no lote e grava `POST {habilitacao_lote: [{usuario_uuid, lote_id}]}`; editar grava `PUT` com o `id`; excluir, `DELETE {habilitacao_lote_ids}`. Reprova a 2.5.0 (fala `habilitacao_bloco`, com `bloco_id`) e uma tela que oferecesse a pessoa já habilitada, que o servidor recusa pela dupla única."""
    rota = '/api/gerencia_producao/habilitacao_lote'
    executor = servidor_falso.EXECUTOR_CAMPO
    operador = servidor_falso.OPERADOR_HABILITADO
    with ESTADO.lock:
        ESTADO.habilitacoesLote = [{'id': 1, 'usuario_uuid': operador, 'lote_id': 10}]
        ESTADO.seqHabilitacaoLote = 1
        ESTADO.prioridadesLote = {10: 1, 12: 3}
    w = abrir('Associar Usuários a Lotes')
    w.userCb.setCurrentIndex(w.userCb.findData(operador))
    APP.processEvents()
    assert _dadosDaTabela(w.tableWidget, [0, 1, 2, 3]) == [['1', '10', 'Lote 10', '1']], \
        _dadosDaTabela(w.tableWidget, [0, 1, 2, 3])

    # Adicionar Múltiplos no lote 10: o operador já está nele e não aparece.
    w.on_addMultiBtn_clicked()
    multi = w.addUsersToLot
    multi.lotsCb.setCurrentIndex(multi.lotsCb.findData(10))
    APP.processEvents()
    oferecidos = sorted(c.objectName() for c in multi.getAllCheckBox())
    assert oferecidos == [executor], 'oferecidos no lote 10: {0}'.format(oferecidos)
    multi.getAllCheckBox()[0].setChecked(True)
    desde = len(ESTADO.chamadas)
    multi.saveBtn.click()
    APP.processEvents()
    posts = chamadas('POST', rota, desde)
    assert posts and posts[-1]['status'] == 201, posts
    assert posts[-1]['corpo'] == {'habilitacao_lote': [{'usuario_uuid': executor, 'lote_id': 10}]}, posts[-1]['corpo']

    # Editar a habilitação do operador: PUT com o id.
    desde = len(ESTADO.chamadas)
    w.handleEditBtn(w.tableWidget.model().index(0, 4))
    edicao = w.addUserLot
    assert edicao.lotsCb.itemData(edicao.lotsCb.currentIndex()) == 10, itens(edicao.lotsCb)
    assert edicao.priorityLb.text() == '<b>1</b>', edicao.priorityLb.text()
    edicao.saveBtn.click()
    APP.processEvents()
    puts = chamadas('PUT', rota, desde)
    assert puts and puts[-1]['status'] == 200, puts
    assert puts[-1]['corpo'] == {'habilitacao_lote': [{'id': 1, 'usuario_uuid': operador, 'lote_id': 10}]}, \
        puts[-1]['corpo']

    # Adicionar para o operador: o lote 10, onde ele já está, sai da escolha.
    w.on_addBtn_clicked()
    assert w.addUserLot.lotsCb.findData(10) < 0, itens(w.addUserLot.lotsCb)
    w.addUserLot.close()

    # Excluir a habilitação do executor.
    w.userCb.setCurrentIndex(w.userCb.findData(executor))
    APP.processEvents()
    linhas = _dadosDaTabela(w.tableWidget, [0, 1])
    assert len(linhas) == 1 and linhas[0][1] == '10', linhas
    desde = len(ESTADO.chamadas)
    with mock.patch.object(w, 'showQuestion', lambda *a: True):
        w.handleDeleteBtn(w.tableWidget.model().index(0, 4))
    APP.processEvents()
    apagados = chamadas('DELETE', rota, desde)
    assert apagados and apagados[-1]['corpo'] == {'habilitacao_lote_ids': [int(linhas[0][0])]}, apagados
    assert w.tableWidget.rowCount() == 0, _dadosDaTabela(w.tableWidget, [0, 1])
    w.close()
    with ESTADO.lock:
        ESTADO.habilitacoesLote = [{'id': 1, 'usuario_uuid': operador, 'lote_id': 10}]
        ESTADO.seqHabilitacaoLote = 1
    return 'POST {0}; PUT {1}; DELETE {2}'.format(posts[-1]['corpo'], puts[-1]['corpo'], apagados[-1]['corpo'])


@cenario
def g3_associar_insumos_ao_lote():
    """"Associar Insumos ao Lote" (no lugar de "Associar Insumos ao Bloco"): o combo é de LOTE e o pedido é `POST /producao/lote/insumos {lote_id, subfase_ids, grupo_insumo_id, estrategia_id, caminho_padrao}`, com as subfases do lote marcadas no seletor; sem o lote, recusa na tela sem ir ao servidor. Reprova a 2.5.0 (`POST /producao/bloco/insumos` com `bloco_id`, que o servidor 3.57.0 não tem)."""
    rota = '/api/producao/lote/insumos'
    with ESTADO.lock:
        ESTADO.insumosLote = []
    w = abrir('Associar Insumos ao Lote')
    assert not hasattr(w, 'blocksCb'), 'o diálogo ainda tem o combo de bloco'
    assert w.lotsCb.findData(10) > 0, itens(w.lotsCb)
    w.inputGroupsCb.setCurrentIndex(w.inputGroupsCb.findData(3))
    w.associationStrategyCb.setCurrentIndex(w.associationStrategyCb.findData(1))
    w.subphasesSelector.loadSteps(10)
    APP.processEvents()
    caixas = {c.objectName(): c for c in w.subphasesSelector.getAllCheckBox()}
    assert sorted(caixas) == ['31', '32'], sorted(caixas)
    caixas['31'].setChecked(True)
    w.defaultPathLe.setText('insumos/lote_10')
    inicio, desde = len(MENSAGENS), len(ESTADO.chamadas)
    w.okBtn.click()
    APP.processEvents()
    assert not chamadas('POST', rota, desde), 'associou sem o lote'
    assert textos('critical', inicio), 'sem aviso do lote faltando'
    w.lotsCb.setCurrentIndex(w.lotsCb.findData(10))
    inicio, desde = len(MENSAGENS), len(ESTADO.chamadas)
    w.okBtn.click()
    APP.processEvents()
    posts = chamadas('POST', rota, desde)
    assert posts and posts[-1]['status'] == 201, posts
    assert posts[-1]['corpo'] == {'lote_id': 10, 'subfase_ids': [31], 'grupo_insumo_id': 3, 'estrategia_id': 1,
                                  'caminho_padrao': 'insumos/lote_10'}, posts[-1]['corpo']
    assert 'Insumos associados com sucesso' in textos('information', inicio), textos(None, inicio)
    w.close()
    return 'POST {0}'.format(posts[-1]['corpo'])


# --- Camadas de acompanhamento pelo provedor `sapacompanhamento` (2.5.0) ------
#
# Decisão do chefe, 2026-12-03: as camadas de acompanhamento vêm das rotas
# `/api/camadas_acompanhamento` por um provedor próprio, só leitura, e não mais
# das views do PostgreSQL com a credencial do banco. Cada cenário diz, na
# docstring, a degradação do provedor que ele reprova.

from qgis.core import (  # noqa: E402
    Qgis, QgsDataSourceUri, QgsFeatureRequest, QgsProject, QgsRectangle
)
from qgis.PyQt.QtCore import QMetaType  # noqa: E402

NOMES_ACOMPANHAMENTO = ['lote', 'lote_10_linha_1', 'lote_10_subfase_31', 'lote_10_subfase_32']
ROTA_ACOMPANHAMENTO = '/api/camadas_acompanhamento'


def _acompanhamento():
    if moduloAcompanhamento is None or AGENDADOR is None:
        raise AssertionError('o plugin não tem o provedor de acompanhamento (modules/acompanhamento)')
    from SAP_Gerente.modules.acompanhamento import camadas, provedor, cliente
    return camadas, provedor, cliente


def _limparProjeto():
    QgsProject.instance().removeAllMapLayers()
    QgsProject.instance().layerTreeRoot().removeAllChildren()
    APP.processEvents()


def _abrirCamada(nome, rotulo=None, noProjeto=False):
    camadas, _, _ = _acompanhamento()
    camada = camadas.abrirCamada(sap.getServer(), nome, rotulo or nome)
    assert camada.isValid(), 'camada {0} inválida: {1}'.format(nome, camadas.erroDaCamada(camada))
    if noProjeto:
        QgsProject.instance().addMapLayer(camada)
    return camada


def _tique(camada):
    n = len(TRATADOS)
    AGENDADOR.tique()
    assert esperar(lambda: any(i == camada.id() for i, _ in TRATADOS[n:])), 'o delta da camada não voltou'
    return [s for i, s in TRATADOS[n:] if i == camada.id()][-1]


def _carregarPeloPainel():
    _limparProjeto()
    w = abrir('Carregar Camadas de Acompanhamento')
    w.runFunction()
    APP.processEvents()
    return {c.dataProvider().uri().table(): c for c in QgsProject.instance().mapLayers().values()}


def _caminhoExato(caminho):
    return [c for c in ESTADO.chamadas if c['caminho'] == caminho]


@cenario
def acompanhamento_carregar_pelo_provedor_sem_postgres():
    """Carregar Camadas de Acompanhamento abre as quatro camadas do catálogo pelo provedor `sapacompanhamento`, sem camada `postgres`, sem `/gerencia_producao/banco_dados` e sem `/view_acompanhamento`. Reprova a 2.4.x (que abre `postgres` com a credencial do banco) e um carregador que caia de volta na view."""
    _acompanhamento()
    desde = len(ESTADO.chamadas)
    inicio = len(MENSAGENS)
    porNome = _carregarPeloPainel()
    provedores = sorted({c.providerType() for c in porNome.values()})
    assert provedores == ['sapacompanhamento'], 'provedores no projeto: {0}'.format(provedores)
    assert sorted(porNome) == NOMES_ACOMPANHAMENTO, sorted(porNome)
    assert all(c.isValid() for c in porNome.values()), [n for n, c in porNome.items() if not c.isValid()]
    proibidas = [c for c in chamadas(desde=desde)
                 if c['caminho'] in ('/api/gerencia_producao/banco_dados', '/api/gerencia_producao/view_acompanhamento')]
    assert not proibidas, 'chamou a credencial do banco ou a view: {0}'.format(proibidas)
    catalogos = [c for c in chamadas('GET', desde=desde) if c['caminho'] == ROTA_ACOMPANHAMENTO]
    assert len(catalogos) == 1, catalogos
    filtros = set(catalogos[0]['query'].split('&'))
    assert {'em_andamento_projeto=true', 'em_andamento_lote=true'} <= filtros, catalogos[0]['query']
    assert not textos('critical', inicio), textos('critical', inicio)
    # Pela CHAVE do parâmetro: o texto 'lote=' casa também com o
    # `em_andamento_lote=true`, que é o filtro certo.
    assert not any(f.split('=', 1)[0] == 'lote' for f in filtros), 'filtrou o lote sem escolha: {0}'.format(catalogos[0]['query'])
    # A camada de lotes (2.6.0, era a de blocos), no grupo "Lotes": sem lote
    # escolhido, o filtro do painel (lote não concluído) vale sobre o provedor.
    lote = porNome['lote']
    assert lote.subsetString().startswith('lote_status NOT IN'), lote.subsetString()
    assert sorted(f['id'] for f in lote.getFeatures()) == [10], 'o filtro do lote não valeu'
    grupo = QgsProject.instance().layerTreeRoot().findLayer(lote.id()).parent()
    assert grupo.name() == 'Lotes', grupo.name()
    return 'camadas: {0}; catálogo ?{1}'.format(sorted(porNome), catalogos[0]['query'])


@cenario
def acompanhamento_filtro_por_lote():
    """"Carregar Camadas de Acompanhamento" com um lote escolhido no combo "Lote:" (2.6.0, era o combo de bloco): o catálogo vem com `?lote=<id>`, a camada `lote` filtra a feição pelo `"id"` do lote e as camadas de linha e de subfase do lote abrem todas (o servidor já as recorta; não há coluna de bloco a filtrar). Reprova a 2.5.0, que pedia `?bloco=` (400 no servidor 3.57.0), filtrava a subfase por `"bloco"` e escondia as camadas de linha com bloco escolhido."""
    _limparProjeto()
    w = abrir('Carregar Camadas de Acompanhamento')
    assert not hasattr(w, 'blockCb'), 'o painel ainda tem o combo de bloco'
    assert w.lotCb.itemText(0) == 'Todos os lotes' and w.lotCb.itemData(0) is None, itens(w.lotCb)
    idx = next(i for i in range(w.lotCb.count()) if (w.lotCb.itemData(i) or {}).get('id') == 10)
    w.lotCb.setCurrentIndex(idx)
    desde = len(ESTADO.chamadas)
    w.runFunction()
    APP.processEvents()
    porNome = {c.dataProvider().uri().table(): c for c in QgsProject.instance().mapLayers().values()}
    catalogos = [c for c in chamadas('GET', desde=desde) if c['caminho'] == ROTA_ACOMPANHAMENTO]
    assert len(catalogos) == 1 and 'lote=10' in catalogos[0]['query'].split('&'), catalogos
    assert sorted(porNome) == NOMES_ACOMPANHAMENTO, sorted(porNome)
    lote = porNome['lote']
    assert lote.subsetString().replace(' ', '') == '"id"=10', lote.subsetString()
    assert sorted(f['id'] for f in lote.getFeatures()) == [10], 'o filtro do lote não valeu'
    semFiltro = [n for n, c in porNome.items() if n != 'lote' and c.subsetString()]
    assert not semFiltro, 'camada de linha ou de subfase filtrada: {0}'.format(
        {n: porNome[n].subsetString() for n in semFiltro})
    return 'catálogo ?{0}; lote filtrado por {1}'.format(catalogos[0]['query'], lote.subsetString())


@cenario
def acompanhamento_nome_da_camada_preservado():
    """O nome no servidor é o `uri().table()` (esquema `acompanhamento`), o rótulo é o de antes, e as ferramentas que acham a camada pelo nome seguem achando: `getValuesFromLayer` (id da seleção), `getScreenLayers`, `CreateNewMapView.getLayersByName` e `findVectorLayer`. Reprova um endereço sem `table` (forma urlencoded) e um rótulo trocado pelo nome técnico."""
    porNome = _carregarPeloPainel()
    rotulos = {n: c.name() for n, c in porNome.items()}
    assert rotulos == {
        'lote_10_subfase_31': 'Edição da base', 'lote_10_subfase_32': 'Integração na base',
        'lote_10_linha_1': 'Lote 10 - Carta topográfica', 'lote': 'lote'}, rotulos
    esquemas = {c.dataProvider().uri().schema() for c in porNome.values()}
    assert esquemas == {'acompanhamento'}, esquemas
    sub = porNome['lote_10_subfase_31']
    lote = porNome['lote']
    sub.selectByIds([1, 2])
    qgis.utils.iface.activeLayer = lambda: sub
    try:
        # "Alterar Bloco" saiu na 2.6.0; a mesma extração de ids pela UT.
        valores = controller.getValuesFromLayer('deleteWorkUnits', 'workUnit', raiseOnError=True)
    finally:
        del qgis.utils.iface.activeLayer
    assert sorted(valores.split(',')) == ['1', '2'], 'ids da seleção: {0!r}'.format(valores)

    class Arvore:
        def selectedLayers(self):
            return [sub, lote]

        def selectAll(self):
            pass

        def clearSelection(self):
            pass
    arvore = Arvore()
    qgis.utils.iface.layerTreeView = lambda: arvore
    try:
        telas = controller.getScreenLayers('createScreens', 'primary')
        from SAP_Gerente.modules.qgis.mapFunctions.createNewMapView import CreateNewMapView
        achadas = CreateNewMapView().getLayersByName(['lote_10_subfase_31'])
    finally:
        del qgis.utils.iface.layerTreeView
    assert telas == 'lote_10_subfase_31,lote', telas
    assert achadas == [sub], achadas
    from SAP_Gerente.modules.qgis.api.qgisApi import QgisApi
    assert QgisApi().findVectorLayer('acompanhamento', 'lote_10_subfase_31') == [sub]
    return 'rótulos {0}; seleção -> {1}; telas -> {2}'.format(rotulos, valores, telas)


@cenario
def acompanhamento_extensao_na_abertura_e_contagem():
    """A abertura lê só o descritor (extensão do servidor, nenhuma página de feição); a leitura inteira traz as 12 UTs com os tipos do esquema (integer, bigint, boolean, texto) e sem `dado_producao` e `configuracao_producao`. Reprova um provedor que tipe tudo como texto, que leia só a primeira página ou que leia as feições já na abertura."""
    camada = _abrirCamada('lote_10_subfase_31')
    fonte = camada.dataProvider()
    leituras = dict(fonte.carregador.leituras)
    assert leituras['paginas'] == 0, 'a abertura leu feições: {0}'.format(leituras)
    esperada = ESTADO.acompanhamento.camadas['lote_10_subfase_31'].extensao()
    e = camada.extent()
    lida = [e.xMinimum(), e.yMinimum(), e.xMaximum(), e.yMaximum()]
    assert all(abs(a - b) < 1e-9 for a, b in zip(lida, esperada)), (lida, esperada)
    assert camada.featureCount() == -1, 'contagem antes da leitura: {0}'.format(camada.featureCount())
    feicoes = list(camada.getFeatures())
    ids = sorted(f['id'] for f in feicoes)
    assert ids == list(range(1, 13)), ids
    assert camada.featureCount() == 12, camada.featureCount()
    campos = camada.fields()
    tipos = {n: campos.field(n).type() for n in ('id', 'lote_id', 'disponivel', 's_1_execucao_situacao')}
    assert tipos == {'id': QMetaType.Type.Int, 'lote_id': QMetaType.Type.LongLong,
                     'disponivel': QMetaType.Type.Bool, 's_1_execucao_situacao': QMetaType.Type.QString}, tipos
    assert not {'dado_producao', 'configuracao_producao'} & set(campos.names()), campos.names()
    um = next(f for f in feicoes if f['id'] == 1)
    assert um['disponivel'] is True and um['lote_id'] == 10, um.attributes()
    assert 'bloco' not in campos.names(), 'a subfase ainda tem a coluna bloco: {0}'.format(campos.names())
    assert camada.wkbType() == Qgis.WkbType.Polygon and camada.crs().authid() == 'EPSG:4674'
    assert um.id() == 1, 'o fid não é o id: {0}'.format(um.id())
    lote = _abrirCamada('lote')
    assert lote.wkbType() == Qgis.WkbType.MultiPolygon, lote.wkbType()
    # O lote sem linha em `producao.prioridade_lote` vem com a prioridade nula.
    from qgis.core import NULL
    semPrioridade = next(f for f in lote.getFeatures() if f['id'] == 11)
    assert semPrioridade['prioridade'] is None or semPrioridade['prioridade'] == NULL, semPrioridade['prioridade']
    return 'extensão {0}; 12 feições; tipos {1}'.format(lida, sorted(tipos))


@cenario
def acompanhamento_bbox_pagina_por_pagina():
    """Um retângulo que não cobre a camada lê a região pelo `bbox`, página a página pelo `proximo` (teto do servidor baixado para 4: 9 UTs em 3 páginas), e um retângulo dentro da região já lida não volta ao servidor. Reprova um carregador que ignore `proximo` (só 4 UTs), que leia a camada inteira sem `bbox`, ou que releia a região."""
    ESTADO.acompanhamento.limiteMaximo = 4
    try:
        camada = _abrirCamada('lote_10_subfase_31')
        desde = len(ESTADO.chamadas)
        retangulo = QgsRectangle(-50.99, -29.99, -50.71, -29.71)
        ids = sorted(f['id'] for f in camada.getFeatures(QgsFeatureRequest().setFilterRect(retangulo)))
        assert ids == [1, 2, 3, 5, 6, 7, 9, 10, 11], ids
        pedidos = [c for c in chamadas('GET', desde=desde)
                   if c['caminho'] == ROTA_ACOMPANHAMENTO + '/lote_10_subfase_31/feicoes']
        assert len(pedidos) == 3, [c['query'] for c in pedidos]
        assert all('bbox=' in c['query'] for c in pedidos), [c['query'] for c in pedidos]
        apos = [dict(p.split('=', 1) for p in c['query'].split('&')).get('apos') for c in pedidos]
        assert apos[0] is None and apos[1] is not None and int(apos[2]) > int(apos[1]), apos
        assert not camada.dataProvider().carregador.inteira
        antes = len(ESTADO.chamadas)
        dentro = QgsRectangle(-50.98, -29.98, -50.9, -29.9)
        list(camada.getFeatures(QgsFeatureRequest().setFilterRect(dentro)))
        assert len(ESTADO.chamadas) == antes, 'releu a região já lida'
    finally:
        ESTADO.acompanhamento.limiteMaximo = 5000
    return '9 UTs em 3 páginas; apos {0}'.format(apos)


@cenario
def acompanhamento_delta_altera_insere_e_remove():
    """Com a camada lida e no projeto, o servidor muda a situação da UT 3, cria a 13 e apaga a 5; UM tique do agendador pede `/delta?cursor=` e o cache passa a mostrar as três mudanças, sem reler as feições. Reprova um delta que ignore `removidos` (a 5 fica), que ignore `alterados` (a 3 não muda, a 13 não aparece) ou que releia a camada inteira."""
    _limparProjeto()
    camada = _abrirCamada('lote_10_subfase_31', noProjeto=True)
    assert camada.id() in AGENDADOR.camadas(), 'o agendador não pegou a camada'
    list(camada.getFeatures())
    assert camada.dataProvider().carregador.cursor, 'sem cursor depois da leitura'
    acomp = ESTADO.acompanhamento
    acomp.alterar('lote_10_subfase_31', 3, s_1_execucao_situacao='Finalizada')
    acomp.inserir('lote_10_subfase_31', 13, 0, 3)
    acomp.remover('lote_10_subfase_31', 5)
    desde = len(ESTADO.chamadas)
    saida = _tique(camada)
    deltas = [c for c in chamadas('GET', desde=desde) if c['caminho'] == ROTA_ACOMPANHAMENTO + '/lote_10_subfase_31/delta']
    assert len(deltas) == 1 and deltas[0]['query'].startswith('cursor='), deltas
    assert saida.get('removidos') == 1 and saida.get('alterados', 0) >= 2, saida
    porId = {f['id']: f for f in camada.getFeatures()}
    assert porId[3]['s_1_execucao_situacao'] == 'Finalizada', porId[3]['s_1_execucao_situacao']
    assert 13 in porId, 'a UT 13 criada no servidor não apareceu'
    assert 5 not in porId, 'a UT 5 apagada no servidor continua na camada'
    relidas = [c for c in chamadas('GET', desde=desde) if c['caminho'].endswith('/feicoes')]
    assert not relidas, 'o delta releu feições: {0}'.format(relidas)
    return 'delta {0}; ids {1}'.format(saida, sorted(porId))


@cenario
def acompanhamento_recarregar_quando_o_esquema_muda():
    """Etapa nova na subfase (coluna nova): o delta responde `recarregar`, e o agendador relê o descritor, zera o cache, atualiza os campos da camada e reaplica o estilo. Reprova um agendador que trate `recarregar` como delta vazio (o campo novo não aparece)."""
    camada = _abrirCamada('lote_10_subfase_32', 'Integração na base', noProjeto=True)
    _acompanhamento()[0].aplicarEstilo(camada)
    list(camada.getFeatures())
    carregador = camada.dataProvider().carregador
    geracao = carregador.geracao
    ESTADO.acompanhamento.novaEtapa('lote_10_subfase_32')
    saida = _tique(camada)
    assert saida.get('recarregar') == 'esquema', saida
    assert 's_2_revisao_situacao' in camada.fields().names(), camada.fields().names()
    assert carregador.geracao == geracao + 1, (geracao, carregador.geracao)
    valores = {f['id']: f['s_2_revisao_situacao'] for f in camada.getFeatures()}
    assert valores and set(valores.values()) == {'Não iniciada'}, valores
    assert camada.renderer().type() == 'RuleRenderer', camada.renderer().type()
    return 'recarregou; campos {0}'.format(len(camada.fields()))


@cenario
def acompanhamento_estilo_do_servidor():
    """O QML de `/:nome/estilo` é aplicado na carga (regras do servidor); a camada de lotes, de estilo `null`, abre com o estilo padrão e sem erro. Reprova um carregamento que não peça o estilo."""
    _limparProjeto()
    desde = len(ESTADO.chamadas)
    inicio = len(MENSAGENS)
    sub = qgisCtrl.loadAcompanhamentoLayer(sap.getServer(), 'lote_10_subfase_31', 'Edição da base')
    lote = qgisCtrl.loadAcompanhamentoLayer(sap.getServer(), 'lote', 'lote')
    assert sub.renderer().type() == 'RuleRenderer', sub.renderer().type()
    rotulos = [r.label() for r in sub.renderer().rootRule().children()]
    import servidor_falso_acompanhamento
    assert servidor_falso_acompanhamento.ROTULO_DA_REGRA in rotulos, rotulos
    assert lote.renderer().type() != 'RuleRenderer', lote.renderer().type()
    estilos = [c['caminho'] for c in chamadas('GET', desde=desde) if c['caminho'].endswith('/estilo')]
    assert sorted(estilos) == [ROTA_ACOMPANHAMENTO + '/lote/estilo',
                               ROTA_ACOMPANHAMENTO + '/lote_10_subfase_31/estilo'], estilos
    assert not textos('critical', inicio), textos('critical', inicio)
    return 'regras {0}'.format(rotulos)


@cenario
def acompanhamento_token_so_na_sessao():
    """O token nunca vai para o endereço da camada nem para o projeto salvo; todo pedido leva `Bearer` da sessão; e a camada de OUTRO servidor (um segundo servidor falso) é pedida SEM token, e só abre depois que a sessão passa a ser a dele. Reprova um endereço com o token, um cliente sem `Authorization` e um cliente que mande o token a qualquer servidor."""
    porNome = _carregarPeloPainel()
    token = sap.getToken()
    for nome, camada in porNome.items():
        assert token not in camada.source(), nome
        assert token not in camada.dataProvider().dataSourceUri(), nome
        assert not QgsDataSourceUri(camada.source()).param('token'), nome
    arquivo = os.path.join(tempfile.mkdtemp(prefix='fumaca_projeto_'), 'acompanhamento.qgs')
    assert QgsProject.instance().write(arquivo), 'projeto não gravado'
    with open(arquivo, encoding='utf-8') as f:
        conteudo = f.read()
    assert token not in conteudo, 'o token foi gravado no projeto'
    assert 'sapacompanhamento' in conteudo
    # O provedor pede com `Bearer` da sessão; o catálogo vem pelo sapHttp, com o
    # token cru como toda rota do SAP (o validateToken do servidor aceita as
    # duas formas), e tem de levá-lo.
    pedidos = [c for c in ESTADO.chamadas if c['caminho'].startswith(ROTA_ACOMPANHAMENTO + '/')]
    semBearer = [c['caminho'] for c in pedidos if not c['bearer']]
    assert pedidos and not semBearer, 'pedidos sem Bearer: {0}'.format(semBearer)
    catalogos = [c for c in ESTADO.chamadas if c['caminho'] == ROTA_ACOMPANHAMENTO]
    assert catalogos and all(c['autorizacao'] for c in catalogos), 'catálogo sem o token: {0}'.format(catalogos)

    camadas, provedor, cliente = _acompanhamento()
    servidorB, estadoB, baseB = servidor_falso.iniciar()
    try:
        camadaB = camadas.abrirCamada(baseB + '/api', 'lote_10_subfase_31', 'Outro servidor')
        assert not camadaB.isValid(), 'abriu a camada de outro servidor sem a sessão dele'
        pedidosB = [c for c in estadoB.chamadas if c['caminho'].startswith(ROTA_ACOMPANHAMENTO)]
        assert pedidosB and not any(c['autorizacao'] for c in pedidosB), \
            'o token da sessão foi mandado a outro servidor: {0}'.format(pedidosB)
        cliente.registrarSessao(lambda: baseB + '/api', sap.getToken, lambda: False)
        camadaB.setDataSource(camadaB.source(), camadaB.name(), provedor.CHAVE_PROVEDOR)
        assert camadaB.isValid(), 'a camada não reabriu com a sessão do servidor dela'
    finally:
        cliente.registrarSessao(sap.getServer, sap.getToken, lambda: False)
        servidorB.shutdown()
    return '{0} pedidos com Bearer; outro servidor recusado sem token e aberto com a sessão dele'.format(len(pedidos))


@cenario
def acompanhamento_so_leitura():
    """A camada não entra em edição e o provedor não declara escrita. Reprova um provedor com AddFeatures, DeleteFeatures, ChangeAttributeValues ou ChangeGeometries."""
    camada = _abrirCamada('lote_10_subfase_31')
    assert not camada.startEditing(), 'a camada de acompanhamento entrou em edição'
    capacidades = camada.dataProvider().capabilities()
    c = Qgis.VectorProviderCapability
    escrita = [nome for nome, flag in (('AddFeatures', c.AddFeatures), ('DeleteFeatures', c.DeleteFeatures),
                                        ('ChangeAttributeValues', c.ChangeAttributeValues),
                                        ('ChangeGeometries', c.ChangeGeometries)) if capacidades & flag]
    assert not escrita, escrita
    return 'só leitura'


@cenario
def acompanhamento_agendador_10s_recuo_e_parada():
    """O temporizador é de 10 s, liga com a primeira camada e para com a última; erro do servidor no delta não abre caixa e faz o agendador esperar (o tique seguinte não pede de novo). Reprova um agendador sem recuo, que mostre caixa a cada falha, ou que siga ligado sem camadas."""
    assert INTERVALO_INICIAL == 10 * 1000, INTERVALO_INICIAL
    _limparProjeto()
    assert not AGENDADOR.ativo(), 'agendador ligado sem camada'
    camada = _abrirCamada('lote_10_subfase_31', noProjeto=True)
    assert AGENDADOR.ativo() and camada.id() in AGENDADOR.camadas()
    list(camada.getFeatures())
    ESTADO.acompanhamento.falhaDelta = 500
    inicio = len(MENSAGENS)
    try:
        desde = len(ESTADO.chamadas)
        saida = _tique(camada)
        assert saida.get('status') == 500, saida
        AGENDADOR.tique()
        time.sleep(0.3)
        APP.processEvents()
        deltas = [c for c in chamadas('GET', desde=desde) if c['caminho'].endswith('/delta')]
        assert len(deltas) == 1, 'sem recuo: {0} pedidos de delta'.format(len(deltas))
        assert len(MENSAGENS) == inicio, 'caixa de mensagem na falha do delta: {0}'.format(MENSAGENS[inicio:])
    finally:
        ESTADO.acompanhamento.falhaDelta = None
    QgsProject.instance().removeMapLayer(camada.id())
    APP.processEvents()
    assert not AGENDADOR.ativo(), 'o agendador seguiu ligado sem camada'
    return 'intervalo {0} ms; falha 500 com recuo e sem caixa'.format(INTERVALO_INICIAL)


# Ações que saíram do painel, e o que no código as denunciaria de volta.
ACOES_REMOVIDAS = ('Atualizar Camadas de Acompanhamento', 'Configurar SAP Local', 'Finalizar SAP Local')
TERMOS_REMOVIDOS = ('refresh_views', 'view_acompanhamento', 'gerencia_producao/banco_dados',
                    'loadPostgresLayer', 'updateLayersQgisProject', 'postgres')


def _textosDoCodigo(caminho):
    """As constantes de texto de um .py que não são docstring (o comentário não
    entra no ast): é onde mora uma rota ou um nome de provedor."""
    import ast
    with open(caminho, encoding='utf-8') as f:
        arvore = ast.parse(f.read())
    docstrings = set()
    for no in ast.walk(arvore):
        if isinstance(no, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and no.body:
            primeiro = no.body[0]
            if isinstance(primeiro, ast.Expr) and isinstance(getattr(primeiro, 'value', None), ast.Constant):
                docstrings.add(id(primeiro.value))
    return [no.value for no in ast.walk(arvore)
            if isinstance(no, ast.Constant) and isinstance(no.value, str) and id(no) not in docstrings]


@cenario
def acoes_obsoletas_fora_do_painel_e_do_codigo():
    """Saíram do painel "Atualizar Camadas de Acompanhamento" (`PUT /refresh_views`: o delta de 10 s substitui) e as do SAP Local; nenhum texto de código do plugin (fora de tests/ e da cópia do versionamento) cita `refresh_views`, `view_acompanhamento`, `/banco_dados` ou o provedor `postgres`, e a fumaça inteira não chamou essas rotas. Reprova a volta de qualquer entrada ou chamada."""
    voltaram = [n for n in ACOES_REMOVIDAS if n in dock.widgets]
    assert not voltaram, 'ações removidas de volta ao painel: {0}'.format(voltaram)
    achados = []
    for pasta, _, arquivos in os.walk(PLUGIN):
        relativa = os.path.relpath(pasta, PLUGIN).replace(os.sep, '/')
        if relativa.startswith(('tests', '.git', '.dev', 'modules/versionamento')):
            continue
        for arquivo in arquivos:
            if arquivo == 'updateLayersQgisProject.ui':
                achados.append('{0}/{1}'.format(relativa, arquivo))
            if not arquivo.endswith('.py'):
                continue
            for texto in _textosDoCodigo(os.path.join(pasta, arquivo)):
                for termo in TERMOS_REMOVIDOS:
                    if (termo == 'postgres' and texto.strip().lower() == 'postgres') or \
                            (termo != 'postgres' and termo in texto):
                        achados.append('{0}/{1}: {2!r}'.format(relativa, arquivo, texto[:80]))
    assert not achados, 'o código ainda cita o que saiu: {0}'.format(achados)
    with ESTADO.lock:
        todas = list(ESTADO.chamadas)
    vistas = sorted({c['caminho'] for c in todas if any(
        c['caminho'].endswith(r) for r in ('/refresh_views', '/view_acompanhamento', '/gerencia_producao/banco_dados'))})
    assert not vistas, vistas
    return 'painel e código sem as ações e rotas removidas'


class _OperadorNovo:
    def __init__(self):
        self.chamadas = []

    def startPluginExternally(self, activityData, sessao=None):
        self.chamadas.append((activityData, sessao))


class _OperadorAntigo:
    def __init__(self):
        self.chamadas = []

    def startPluginExternally(self, activityData):
        self.chamadas.append(activityData)


@cenario
def abrir_atividade_do_operador_so_para_ver():
    """"Abrir Atividade do Operador" e "Abrir Atividade" entregam ao SAP Operador o servidor, o token do GERENTE como função (lida a cada pedido), o re-login e `somente_leitura: True` (decisão do chefe, 2026-12-03); o Operador que não aceita `sessao` não abre e o aviso pede a 4.5.0. Reprova o token como texto fixo, a falta de `somente_leitura` e a abertura no Operador antigo."""
    novo = _OperadorNovo()
    with mock.patch.dict(qgis.utils.plugins, {'SAP_Operador': novo}):
        inicio = len(MENSAGENS)
        assert controller.openSapNextActivityByUser(EXECUTOR, False), textos(None, inicio)
        controller.openSapActivity(77)
    assert len(novo.chamadas) == 2, novo.chamadas
    for dados, sessao in novo.chamadas:
        assert isinstance(sessao, dict), 'sem sessão: {0!r}'.format(sessao)
        assert sessao.get('somente_leitura') is True, sessao
        assert callable(sessao.get('token')), 'token não é função: {0!r}'.format(sessao.get('token'))
        assert callable(sessao.get('reautenticar')), sessao
        assert sessao.get('servidor') == BASE, sessao.get('servidor')
        tokenAntes = sap.getToken()
        sap.setToken('token-renovado-falso')
        try:
            assert sessao['token']() == 'token-renovado-falso', 'o token não é lido a cada pedido'
        finally:
            sap.setToken(tokenAntes)
    assert novo.chamadas[0][0]['dados']['atividade']['id'] == 79
    antigo = _OperadorAntigo()
    with mock.patch.dict(qgis.utils.plugins, {'SAP_Operador': antigo}):
        inicio = len(MENSAGENS)
        controller.openSapNextActivityByUser(EXECUTOR, False)
    assert antigo.chamadas == [], 'abriu no Operador antigo'
    assert any('4.5.0' in t for t in textos(None, inicio)), textos(None, inicio)
    return 'sessão {0}'.format(sorted(novo.chamadas[0][1]))


@cenario
def acompanhamento_desligar_no_unload():
    """O `unload` (desregistrar) para o temporizador e esquece a sessão: a camada aberta depois disso não leva token. Reprova um desregistrar que deixe o temporizador ligado. Roda por último entre os do acompanhamento e registra de novo."""
    global AGENDADOR
    _limparProjeto()
    camada = _abrirCamada('lote_10_subfase_31', noProjeto=True)
    temporizador = AGENDADOR._temporizador
    assert temporizador.isActive()
    moduloAcompanhamento.desregistrar()
    assert not temporizador.isActive(), 'o temporizador seguiu ligado depois do unload'
    from SAP_Gerente.modules.acompanhamento import camadas as modCamadas
    desde = len(ESTADO.chamadas)
    depois = modCamadas.abrirCamada(sap.getServer(), 'lote_10_subfase_31', 'sem sessão')
    pedidos = [c for c in chamadas(desde=desde) if c['caminho'].startswith(ROTA_ACOMPANHAMENTO)]
    AGENDADOR, _ = _registrarAcompanhamento()
    _limparProjeto()
    assert pedidos and not any(c['autorizacao'] for c in pedidos), 'pedido com token depois do unload'
    assert not depois.isValid()
    return 'temporizador parado e sessão esquecida'


# As rotas que só existem por causa dos tipos 1 a 3 do dado de produção
# (PostGIS e não controlado): o domínio de tipos, a lista e o login do banco de
# produção, e a permissão no banco de produção.
ROTAS_DOS_TIPOS_1_A_3 = [
    ('GET', '/api/producao/tipo_dado_producao'),
    ('GET', '/api/producao/banco_dados'),
    ('GET', '/api/producao/login'),
    ('PUT', '/api/gerencia_producao/atividades/permissoes'),
    ('POST', '/api/gerencia_producao/banco_dados/revogar_permissoes'),
    ('POST', '/api/gerencia_producao/banco_dados/revogar_permissoes_usuario'),
]
ACOES_DOS_TIPOS_1_A_3 = ('Redefinir Permissões', 'Revogar Permissões', 'Revogar Permissões Usuários')


# --- Conflitos do versionamento para o Gerente (obra F3 e F4, 2026-12-03) ----
# Contra a forma ASSUMIDA das rotas do servidor (servidor_falso.py), que nascem
# em paralelo. Todos reprovam a 2.5.0 anterior a esta obra: a ação "Conflitos
# do Versionamento" não existe no painel e "Acompanhar Versionamento" não tem
# os botões da sessão.

def _conflitos(alvo=10):
    # O painel é só por lote desde a 2.6.0 (o bloco saiu do SAP 3.0).
    w = abrir('Conflitos do Versionamento')
    w.alvoCb.setCurrentIndex(w.alvoCb.findData(alvo))
    APP.processEvents()
    return w


def _linhaDaSessao(w, sessaoId):
    for i in range(w.sessoesTb.rowCount()):
        if w.sessoesTb.item(i, 0).text() == sessaoId:
            return i
    raise AssertionError('a sessão {0} não está na tabela'.format(sessaoId))


def _tabelaTexto(tabela, colunas):
    return [[tabela.item(i, c).text() for c in range(colunas)] for i in range(tabela.rowCount())]


def _escritasDoVersionamento(desde):
    return ['{0} {1}'.format(c['metodo'], c['caminho']) for c in chamadas(None, '/api/versionamento/', desde)
            if c['metodo'] != 'GET']


@cenario
def f3_conflitos_por_lote_ordenados_pela_idade():
    """"Conflitos do Versionamento", contra a forma de `conflitos.resumo` do servidor 3.56.0: por lote (`GET /versionamento/lote/:id/conflitos`, o único nível desde a 2.6.0, sem a escolha de nível), a contagem por tipo com o rótulo em português dos tipos REAIS do serviço (`concurrent_update`, `concurrent_insert`, `delete_update`), por operador (com o LOGIN quando o SAP não conhece a pessoa e `operador_nome` vem nulo) e as sessões abertas da MAIS VELHA para a mais nova (o servidor falso manda a nova primeiro), com a parada há mais de 2 dias destacada em cor e marcada "(parada)", a nova sem destaque e a sessão `truncado` marcada "(lista truncada)" também no resumo; "Presença no lote" ligada. Reprova a 2.5.0 sem esta obra (a ação não existe no painel), a primeira versão desta tela (rótulos inventados, `both_changed`, que deixavam a chave crua, e operador vazio com o nome nulo) e uma tela que mostrasse as sessões na ordem do servidor ou sem o destaque."""
    desde = len(ESTADO.chamadas)
    w = _conflitos(10)
    assert not hasattr(w, 'nivelCb'), 'o painel ainda tem a escolha de nível'
    assert w.nivel() == 'lote', w.nivel()
    assert chamadas('GET', '/api/versionamento/lote/10/conflitos', desde), 'não leu os conflitos do lote 10'
    assert not [c for c in chamadas('GET', '/api/versionamento/', desde) if '/bloco/' in c['caminho']], \
        'pediu rota de bloco'
    tipos = {linha[0]: linha[1] for linha in _tabelaTexto(w.tiposTb, 2)}
    assert tipos == {'edição concorrente do mesmo campo': '3', 'inclusão concorrente': '1',
                     'exclusão contra edição': '1'}, tipos
    operadores = _tabelaTexto(w.operadoresTb, 3)
    assert operadores == [['Sgt Fulano', '1', '3'], [servidor_falso.LOGIN_SEM_NOME, '1', '2']], operadores
    sessoes = [w.sessoesTb.item(i, 0).text() for i in range(w.sessoesTb.rowCount())]
    assert sessoes == [servidor_falso.SESSAO_VELHA, servidor_falso.SESSAO_NOVA], 'ordem: {0}'.format(sessoes)
    assert w.sessoesTb.item(1, 1).text() == servidor_falso.LOGIN_SEM_NOME, 'operador sem nome: {0!r}'.format(
        w.sessoesTb.item(1, 1).text())
    assert w.sessoesTb.item(0, 7).text() == 'edição concorrente do mesmo campo: 3', w.sessoesTb.item(0, 7).text()
    assert w.sessoesTb.item(1, 6).text() == '2 (lista truncada)', w.sessoesTb.item(1, 6).text()
    assert 'lista truncada' in w.resumoLb.text() and servidor_falso.SESSAO_NOVA in w.resumoLb.text(), \
        w.resumoLb.text()
    idadeVelha, idadeNova = w.sessoesTb.item(0, 5).text(), w.sessoesTb.item(1, 5).text()
    assert idadeVelha.startswith('3 d') and '(parada)' in idadeVelha, idadeVelha
    assert '(parada)' not in idadeNova, idadeNova
    cor = moduloVersionamento.COR_SESSAO_PARADA
    fundos = [w.sessoesTb.item(i, 1).background().color().name() for i in range(2)]
    assert fundos[0] == cor and fundos[1] != cor, 'destaque: {0}'.format(fundos)
    assert '1 parada(s) há mais de 2 dias' in w.resumoLb.text() and '5 conflito(s)' in w.resumoLb.text(), \
        w.resumoLb.text()
    import re as _re
    assert _re.fullmatch(r'\d{2}/\d{2}/\d{4} \d{2}:\d{2}', w.sessoesTb.item(0, 4).text()), w.sessoesTb.item(0, 4).text()
    assert w.presencaBtn.isEnabled() and w.presencaBtn.text() == 'Presença no lote', w.presencaBtn.text()
    assert not _escritasDoVersionamento(desde), 'o painel escreveu: {0}'.format(_escritasDoVersionamento(desde))
    w.close()
    return 'sessões {0}; destaque {1}'.format(sessoes, fundos)


@cenario
def f3_sessao_so_para_ver_sem_decisao_e_com_autor_em_brasilia():
    """"Abrir sessão só para ver": localiza a sessão no repositório onde ela mora (`GET .../sessions/:sid`), lista os itens (`GET .../items`, com o `nome` que o repasse põe ao lado de cada login) com o tipo do conflito em português (o `kind`), e, no item, os campos em Original, as duas edições com o AUTOR (o login quando o `nome` vem nulo) e a DATA em Brasília (01/12/2026 13:05 UTC sai 10:05) e o Resultado "(a decidir)", mais a revisão com a nota; sem nenhum botão de decisão nem campo de justificativa, e sem NENHUMA escrita no versionamento; o histórico da feição sai de `GET .../features/:classe/:dsg_id/decisions`. Quando a cópia da tela de conflito do Operador aceitar `somenteLeitura`, é ela que abre, com o sinal ligado. Reprova a 2.5.0 sem esta obra e uma tela que mostrasse "ours/theirs", a chave crua do tipo, a hora em UTC ou botões de decisão."""
    w = _conflitos(10)
    w.sessoesTb.selectRow(_linhaDaSessao(w, servidor_falso.SESSAO_VELHA))
    desde = len(ESTADO.chamadas)
    # O visualizador deste arquivo é o caminho de quando a cópia da tela do
    # Operador não tem o sinal só leitura; a cópia de dezembro tem, e sem forçar
    # o caminho a tela real abria modal e a fumaça travava (2026-12-05).
    with mock.patch.object(moduloVersionamento, '_flagSomenteLeitura', lambda classe: None), \
            mock.patch.object(moduloVersionamento.SessaoSomenteLeitura, 'exec', lambda self: 0):
        w.verSessao()
    v = w.ultimoDialogo
    assert isinstance(v, moduloVersionamento.SessaoSomenteLeitura), type(v)
    assert chamadas('GET', '/api/versionamento/servico/repos/lote-10/sessions/sessao-velha-1', desde), \
        'não localizou a sessão'
    assert chamadas('GET', '/api/versionamento/servico/repos/lote-10/sessions/sessao-velha-1/items', desde), \
        'não leu os itens da sessão'
    assert v.itensTb.rowCount() == 2, v.itensTb.rowCount()
    situacoes = [v.itensTb.item(i, 2).text() for i in range(2)]
    assert situacoes == ['conflito: nome: edição concorrente do mesmo campo',
                         'conflito: Feição: inclusão concorrente'], situacoes
    botoes = [b.text() for b in v.findChildren(QtWidgets.QPushButton)]
    decisao = [t for t in botoes if any(p in t for p in ('Manter', 'Editar', 'Resolver', 'Aceitar', 'Finalizar',
                                                          'Aplicar', 'Revisado', 'Ficar'))]
    assert not decisao, 'botões de decisão na tela só para ver: {0}'.format(decisao)
    editaveis = [e.objectName() for e in v.findChildren(QtWidgets.QLineEdit) if not e.isReadOnly()]
    assert not editaveis, 'campo editável na tela só para ver: {0}'.format(editaveis)
    v.itensTb.selectRow(0)
    APP.processEvents()
    cabecalho = [v.camposTb.horizontalHeaderItem(i).text() for i in range(5)]
    assert cabecalho[2] == 'Edição de {0} em 01/12/2026 10:05 (destino)'.format(servidor_falso.LOGIN_SEM_NOME), \
        cabecalho
    assert cabecalho[3] == 'Edição de Sgt Fulano em 02/12/2026 15:30 (origem)', cabecalho
    campos = {linha[0]: linha[1:] for linha in _tabelaTexto(v.camposTb, 5)}
    assert campos.get('nome') == ['Original', 'Do lote', 'Do operador', '(a decidir)'], campos
    detalhes = v.detalhesTe.toPlainText()
    assert 'Revisado por Sgt Fulano em 02/12/2026 16:00: Conferir com a imagem de 2025' in detalhes, detalhes
    v.itensTb.selectRow(1)
    APP.processEvents()
    cabecalho2 = [v.camposTb.horizontalHeaderItem(i).text() for i in range(5)]
    assert cabecalho2[2] == 'Edição do destino', cabecalho2
    assert {linha[0]: linha[1] for linha in _tabelaTexto(v.camposTb, 5)}.get('nome') == '(feição ausente)'
    assert 'Não revisado.' in v.detalhesTe.toPlainText(), v.detalhesTe.toPlainText()
    v.soPendentesCkb.setChecked(False)
    APP.processEvents()
    assert v.itensTb.rowCount() == 3, 'sem o filtro: {0} itens'.format(v.itensTb.rowCount())
    assert any('conflicts=false' in c['query'] for c in chamadas(
        'GET', '/api/versionamento/servico/repos/lote-10/sessions/sessao-velha-1/items', desde))
    linhaF11 = [v.itensTb.item(i, 0).text() for i in range(v.itensTb.rowCount())].index('f-11')
    v.itensTb.selectRow(linhaF11)
    with mock.patch.object(moduloVersionamento.HistoricoDecisoes, 'exec', lambda self: 0):
        v.historicoFeicaoBtn.click()
    h = v.ultimoDialogo
    assert isinstance(h, moduloVersionamento.HistoricoDecisoes), type(h)
    assert chamadas('GET', '/api/versionamento/servico/repos/lote-10/features/{0}/f-11/decisions'.format(
        servidor_falso.CLASSE_CONFLITO), desde), 'não leu o histórico da feição'
    assert h.tabela.rowCount() == 1 and h.tabela.item(0, 1).text() == 'f-11', _tabelaTexto(h.tabela, 8)
    assert not _escritasDoVersionamento(desde), 'a tela só para ver escreveu: {0}'.format(
        _escritasDoVersionamento(desde))
    # A cópia da tela do Operador com o sinal só leitura: é ela que abre.
    from SAP_Gerente.modules.versionamento import painel

    class TelaComSinal:
        visto = None

        # A assinatura do construtor real (SAP_Operador `conflitos/dialogo.py`).
        def __init__(self, parent, resolver, payload=None, retryLabel='Finalizar de novo', iface=None,
                     somenteLeitura=False):
            TelaComSinal.visto = (resolver.repo, resolver.session, somenteLeitura)
            TelaComSinal.iface = iface

        def exec(self):
            return 0
    with mock.patch.object(painel, 'ConflictDialog', TelaComSinal):
        w.verSessao()
    assert TelaComSinal.visto == ('lote-10', servidor_falso.SESSAO_VELHA, True), TelaComSinal.visto
    assert TelaComSinal.iface is qgis.utils.iface, 'a tela do Operador abriu sem o iface (sem mapa)'
    w.close()
    return 'cabeçalho {0}; tela do Operador com o sinal: {1}'.format(cabecalho[2:4], TelaComSinal.visto)


@cenario
def f3_sessao_so_para_ver_no_painel_encaixado():
    """"Abrir sessão só para ver" com a cópia do painel do Operador de 2026-12-11 (um `QgsDockWidget` que não trava o QGIS): a tela REAL abre com `somenteLeitura`, lê os itens da sessão, não mostra botão de decisão nem o final, recusa aceitar, e o `exec()` do Gerente volta quando o painel fecha, sem nenhuma escrita no versionamento. Reprova uma cópia que quebrasse a construção só para ver, que deixasse decidir ou cujo `exec()` não voltasse."""
    from SAP_Gerente.modules.versionamento import painel
    w = _conflitos(10)
    w.sessoesTb.selectRow(_linhaDaSessao(w, servidor_falso.SESSAO_VELHA))
    desde = len(ESTADO.chamadas)
    visto = {}
    abrirReal = painel.ConflictDialog.open

    def abrir(dialogo):
        abrirReal(dialogo)
        visto['so_ver'] = dialogo.somenteLeitura
        visto['itens'] = len(dialogo.items)
        visto['visiveis'] = [b.text() for b in tuple(dialogo.use_buttons()) + (dialogo.edit, dialogo.retry, dialogo.change)
                             if b.isVisibleTo(dialogo)]
        visto['aceito'] = dialogo.accept()
        QtCore.QTimer.singleShot(0, dialogo.reject)
        return dialogo
    with mock.patch.object(painel.ConflictDialog, 'open', abrir):
        w.verSessao()
    d = w.ultimoDialogo
    assert isinstance(d, painel.ConflictDialog), type(d)
    assert visto.get('so_ver') is True and visto.get('itens', 0) >= 1, visto
    assert not visto.get('visiveis') and visto.get('aceito') is False, visto
    assert not d.is_open(), 'o exec() voltou com o painel aberto'
    assert not _escritasDoVersionamento(desde), 'o painel só para ver escreveu: {0}'.format(_escritasDoVersionamento(desde))
    w.close()
    return 'só para ver: {0} itens, nenhum botão de decisão, aceitar recusado'.format(visto['itens'])


@cenario
def f3_historico_de_decisoes_da_sessao_com_nome_hora_de_brasilia_e_renumeracao():
    """"Histórico de decisões" de uma sessão, contra a forma `{decisions, truncated}` do serviço (`decision_brief`): a da atividade pelo SAP (`GET /versionamento/atividade/:id/sessao/decisoes`, com o NOME), a da integração pelo repasse (`GET .../sessions/:sid/decisions`, com o login quando o `nome` vem nulo); quem, quando em Brasília (20:15 UTC sai 17:15), a escolha pelo `result_kind` em português, a justificativa, a renumeração de "ficar com as duas" (`renumbered {from, to}`) e o tipo do conflito; no detalhe, a revisão que publicou (ou "Ainda não publicada"); a lista `truncated` avisa. Reprova a 2.5.0 sem esta obra, a primeira versão desta tela (lia `class`/`dsg_id`, que o serviço não manda, e calava `truncated`) e uma tela que mostrasse a hora em UTC ou calasse a renumeração."""
    w = _conflitos(10)
    w.sessoesTb.selectRow(_linhaDaSessao(w, servidor_falso.SESSAO_VELHA))
    desde = len(ESTADO.chamadas)
    with mock.patch.object(moduloVersionamento.HistoricoDecisoes, 'exec', lambda self: 0):
        w.historico()
    assert chamadas('GET', '/api/versionamento/atividade/90/sessao/decisoes', desde), 'não leu pelo SAP'
    h = w.ultimoDialogo
    linhas = _tabelaTexto(h.tabela, 8)
    assert linhas[0] == [servidor_falso.CLASSE_CONFLITO, 'f-10', 'Sgt Fulano', '02/12/2026 17:15',
                         'Manter a edição da origem', 'A edição do lote é a da imagem nova', '',
                         'edição concorrente do mesmo campo'], linhas[0]
    assert linhas[1][3] == '02/12/2026 18:00' and linhas[1][4] == 'Ficar com as duas', linhas[1]
    assert linhas[1][6] == 'f-13 -> ' + servidor_falso.UUID_RENUMERADA, linhas[1]
    assert 'truncada' not in h.resumoLb.text(), h.resumoLb.text()
    assert all(c['query'] == 'estados=1' for c in chamadas(
        'GET', '/api/versionamento/atividade/90/sessao/decisoes', desde)), 'pediu sem os estados'
    h.tabela.selectRow(0)
    APP.processEvents()
    assert 'Ainda não publicada' in h.detalhesTe.toPlainText(), h.detalhesTe.toPlainText()
    # Os campos lado a lado, com a diferença ao Original destacada.
    cabecalho = [h.camposTb.horizontalHeaderItem(i).text() for i in range(5)]
    assert cabecalho == ['Campo', 'Original', 'Minha (destino)', 'Outra (origem)', 'Resultado'], cabecalho
    campos = {linha[0]: linha[1:] for linha in _tabelaTexto(h.camposTb, 5)}
    assert campos.get('nome') == ['A', 'B', 'C', 'C'] and campos.get('tipo') == ['1', '1', '1', '1'], campos
    assert 'Geometria' in campos, campos
    cor = moduloVersionamento.COR_DIFERENCA

    def destacadas(campo):
        i = [h.camposTb.item(r, 0).text() for r in range(h.camposTb.rowCount())].index(campo)
        return [h.camposTb.item(i, j).background().color().name() == cor for j in range(1, 5)]
    assert destacadas('nome') == [False, True, True, True], destacadas('nome')
    assert destacadas('tipo') == [False, False, False, False], destacadas('tipo')
    assert h.verNoMapaBtn.isEnabled(), '"Ver no mapa" desligado com geometria'
    # "Ver no mapa": quatro bandas, do SRID da classe (4674, lido do
    # `datasets` do repositório da sessão) para o CRS do projeto (3857 aqui).
    from qgis.core import QgsCoordinateReferenceSystem, QgsProject
    crsAntes = QgsProject.instance().crs()
    QgsProject.instance().setCrs(QgsCoordinateReferenceSystem('EPSG:3857'))
    try:
        desdeMapa = len(ESTADO.chamadas)
        h.verNoMapaBtn.click()
        assert chamadas('GET', '/api/versionamento/servico/repos/lote-10/datasets', desdeMapa), \
            'não leu o SRID da classe'
        assert len(h.bandas) == 4, 'bandas: {0}'.format(len(h.bandas))
        centro = h.bandas[0].asGeometry().centroid().asPoint()
        assert -5680000 < centro.x() < -5670000 and -2890000 < centro.y() < -2870000, \
            'a banda não foi para o CRS do projeto: {0}'.format(centro.toString())
        h.done(0)
        assert h.bandas == [], 'as bandas ficaram no mapa depois de fechar'
    finally:
        QgsProject.instance().setCrs(crsAntes)
    h.tabela.selectRow(1)
    APP.processEvents()
    assert 'Publicada na revisão rev-77.' in h.detalhesTe.toPlainText(), h.detalhesTe.toPlainText()
    campos2 = {linha[0]: linha[1:] for linha in _tabelaTexto(h.camposTb, 5)}
    assert campos2.get('nome') == ['(feição ausente)', 'Casa', 'Galpão', 'Galpão'], campos2
    w.sessoesTb.selectRow(_linhaDaSessao(w, servidor_falso.SESSAO_NOVA))
    desde = len(ESTADO.chamadas)
    with mock.patch.object(moduloVersionamento.HistoricoDecisoes, 'exec', lambda self: 0):
        w.historico()
    assert chamadas('GET', '/api/versionamento/servico/repos/lote-10/sessions/sessao-nova-2/decisions', desde), \
        'não leu a sessão sem atividade pelo repasse'
    h2 = w.ultimoDialogo
    assert h2.tabela.item(0, 2).text() == 'sgt.fulano', _tabelaTexto(h2.tabela, 8)
    assert 'Lista truncada' in h2.resumoLb.text(), h2.resumoLb.text()
    w.close()
    return 'linhas {0}'.format(linhas)


@cenario
def f3_exportar_conflitos_em_geojson_e_csv():
    """"Exportar conflitos": `GET /versionamento/lote/:id/exportar_conflitos?formato=geojson|csv` gravado no arquivo que o gerente escolheu (com a extensão do formato), byte a byte igual ao que o servidor mandou e sem sobrar `.part`; cancelar a escolha não chama o servidor. Reprova a 2.5.0 sem esta obra e uma exportação que gravasse o envelope, outro formato ou outro nível."""
    w = _conflitos(10)
    pasta = tempfile.mkdtemp(prefix='fumaca_exportar_')
    base = os.path.join(pasta, 'reuniao')
    desde = len(ESTADO.chamadas)
    with mock.patch.object(QtWidgets.QFileDialog, 'getSaveFileName', staticmethod(lambda *a, **k: ('', ''))):
        w.exportar()
    assert not chamadas('GET', '/api/versionamento/lote/10/exportar_conflitos', desde), 'exportou sem destino'
    gravados = []
    for nivel, alvo in (('lote', 10),):
        for formato in ('geojson', 'csv'):
            w.formatoCb.setCurrentIndex(w.formatoCb.findData(formato))
            destino = '{0}_{1}'.format(base, nivel)
            desde = len(ESTADO.chamadas)
            with mock.patch.object(QtWidgets.QFileDialog, 'getSaveFileName',
                                   staticmethod(lambda *a, **k: (destino, ''))):
                w.exportar()
            pedidos = chamadas('GET', '/api/versionamento/{0}/{1}/exportar_conflitos'.format(nivel, alvo), desde)
            assert pedidos and pedidos[-1]['query'] == 'formato=' + formato, pedidos
            arquivo = destino + '.' + formato
            with open(arquivo, 'rb') as f:
                dados = f.read()
            esperado, _ = servidor_falso.exportacaoFalsa(nivel, alvo, formato)
            assert dados == esperado, '{0}: {1!r}'.format(arquivo, dados[:120])
            assert not os.path.exists(arquivo + '.part'), 'sobrou o .part'
            gravados.append(os.path.basename(arquivo))
    w.close()
    return 'gravados {0}'.format(gravados)


@cenario
def f4_presenca_no_lote_como_camada_de_memoria():
    """"Presença no lote", contra a forma de `conflitos.presenca` do servidor 3.57.0 (era por bloco até a 3.56.0): `GET /versionamento/lote/:id/presenca` vira UMA camada de memória em EPSG:4326, "Presença no lote <nome>", com as UTs (polígono e multipolígono), o nome do operador no rótulo (o login quando o nome vem nulo), `operador_login`, `repo_id` e o último salvamento em Brasília (18:30 UTC sai 15:30); `nao_lidos` do topo aparece na tela; pedir de novo substitui a camada. Reprova a 2.5.0 sem esta obra, a primeira versão desta camada (sem login nem `repo_id`, operador vazio com o nome nulo, `nao_lidos` calado) e uma camada que duplicasse a cada pedido ou mostrasse a hora em UTC."""
    from qgis.core import QgsProject
    w = _conflitos(10)
    desde = len(ESTADO.chamadas)
    w.presenca()
    assert chamadas('GET', '/api/versionamento/lote/10/presenca', desde), 'não leu a presença'
    nome = 'Presença no lote Lote 10'
    camadas = QgsProject.instance().mapLayersByName(nome)
    assert len(camadas) == 1, 'camadas: {0}'.format(len(camadas))
    camada = camadas[0]
    assert camada.providerType() == 'memory' and camada.crs().authid() == 'EPSG:4326', \
        (camada.providerType(), camada.crs().authid())
    atributos = sorted([f['ut_id'], f['operador'], f['atividade_id'], f['n_salvamentos'], f['ultimo_salvamento'],
                        f['operador_login'], f['repo_id']] for f in camada.getFeatures())
    login = servidor_falso.LOGIN_SEM_NOME
    assert atributos == [[801, 'Sgt Fulano', 90, 4, '02/12/2026 15:30', 'sgt.fulano', 'atividade-90'],
                         [802, login, 91, 1, '03/12/2026 08:00', login, 'atividade-91']], atributos
    assert '1 clone(s) não lido(s)' in w.statusLb.text(), w.statusLb.text()
    assert all(not f.geometry().isNull() for f in camada.getFeatures()), 'feição sem geometria'
    assert camada.labelsEnabled(), 'sem rótulo do operador'
    w.presenca()
    assert len(QgsProject.instance().mapLayersByName(nome)) == 1, 'a camada duplicou'
    for antiga in QgsProject.instance().mapLayersByName(nome):
        QgsProject.instance().removeMapLayer(antiga.id())
    w.close()
    return '{0} UT(s): {1}'.format(len(atributos), atributos)


@cenario
def f3_acompanhar_abre_sessao_historico_e_painel_de_conflitos():
    """"Acompanhar Versionamento" ganha "Abrir sessão só para ver" e "Histórico de decisões" na linha com sessão (a do merge da atividade 90, gravada na linha dela e que MORA no pai, o lote: o serviço não a acha no clone e ela é procurada no pai) e "Conflitos por lote", que abre o painel no lote do filtro; a linha sem sessão avisa e não chama o serviço. Reprova a 2.5.0 sem esta obra (os botões não existem) e uma procura que parasse no clone."""
    cenario_falso(repositoriosComPendencia=True)
    try:
        w = abrir('Acompanhar Versionamento')
        repos = [w.tabela.item(i, 2).text() for i in range(w.tabela.rowCount())]
        w.tabela.selectRow(repos.index('lote-10'))
        inicio = len(MENSAGENS)
        desde = len(ESTADO.chamadas)
        w.verSessaoBtn.click()
        assert any('não tem sessão' in t for t in textos(None, inicio)), textos(None, inicio)
        assert not chamadas('GET', '/api/versionamento/servico/', desde), 'chamou o serviço sem sessão'
        w.tabela.selectRow(repos.index('atividade-90'))
        desde = len(ESTADO.chamadas)
        sessao = servidor_falso.SESSAO_DA_ATIVIDADE
        # O visualizador deste arquivo, como no cenário da sessão só para ver.
        with mock.patch.object(moduloVersionamento, '_flagSomenteLeitura', lambda classe: None), \
                mock.patch.object(moduloVersionamento.SessaoSomenteLeitura, 'exec', lambda self: 0):
            w.verSessaoBtn.click()
        v = w.ultimoDialogo
        assert isinstance(v, moduloVersionamento.SessaoSomenteLeitura), type(v)
        assert (v.repoId, v.sessaoId) == ('lote-10', sessao), (v.repoId, v.sessaoId)
        assert chamadas('GET', '/api/versionamento/servico/repos/atividade-90/sessions/' + sessao, desde), \
            'não procurou a sessão no clone da atividade antes do pai'
        assert chamadas('GET', '/api/versionamento/servico/repos/lote-10/sessions/{0}/items'.format(sessao), desde)
        desde = len(ESTADO.chamadas)
        with mock.patch.object(moduloVersionamento.HistoricoDecisoes, 'exec', lambda self: 0):
            w.historicoBtn.click()
        # A sessão da atividade: o histórico vem pela rota do SAP, que diz
        # onde ela mora (`repo_id` do lote).
        assert chamadas('GET', '/api/versionamento/atividade/90/sessao/decisoes', desde), \
            'não leu o histórico da sessão da atividade'
        assert isinstance(w.ultimoDialogo, moduloVersionamento.HistoricoDecisoes), type(w.ultimoDialogo)
        w.lotesCb.setCurrentIndex(w.lotesCb.findData(10))
        APP.processEvents()
        w.conflitosBtn.click()
        APP.processEvents()
        painelConflitos = w.conflitosDlg
        assert painelConflitos.nivel() == 'lote' and painelConflitos.alvo() == 10, \
            (painelConflitos.nivel(), painelConflitos.alvo())
        painelConflitos.close()
        w.close()
    finally:
        cenario_falso(repositoriosComPendencia=False)
    return 'sessão {0} no {1}'.format(v.sessaoId, v.repoId)


@cenario
def tipos_1_a_3_fora_do_painel_e_das_rotas():
    """Toda produção é base versionada (2026-10-15): nenhuma ação de permissão de banco no painel, nenhuma chamada (na fumaça inteira) nem referência no código às rotas dos tipos 1 a 3, e todo dado de produção gravado é do tipo 4. Roda por último, sobre o registro de tudo."""
    acoes = [n for n in ACOES_DOS_TIPOS_1_A_3 if n in dock.widgets]
    assert not acoes, 'ações dos tipos 1 a 3 no painel: {0}'.format(acoes)
    with ESTADO.lock:
        todas = list(ESTADO.chamadas)
    vistas = sorted({
        '{0} {1}'.format(c['metodo'], c['caminho']) for c in todas
        if (c['metodo'], c['caminho']) in ROTAS_DOS_TIPOS_1_A_3
    })
    assert not vistas, 'chamadas às rotas dos tipos 1 a 3: {0}'.format(vistas)
    gravados = [
        item for c in todas
        if c['metodo'] in ('POST', 'PUT') and c['caminho'] == '/api/producao/dado_producao'
        for item in ((c['corpo'] or {}).get('dado_producao') or [])
    ]
    assert gravados and all('tipo_dado_producao_id' not in i for i in gravados), \
        'dado de produção gravado com a chave do tipo: {0}'.format(gravados)
    referencias = []
    for pasta, _, arquivos in os.walk(PLUGIN):
        relativa = os.path.relpath(pasta, PLUGIN).replace(os.sep, '/')
        if relativa.startswith(('tests', '.git', 'modules/versionamento')):
            continue
        for arquivo in arquivos:
            if not arquivo.endswith('.py'):
                continue
            with open(os.path.join(pasta, arquivo), encoding='utf-8') as f:
                conteudo = f.read()
            for _, rota in ROTAS_DOS_TIPOS_1_A_3:
                # A rota inteira, não o pedaço: `producao/banco_dados` não casa
                # dentro de `gerencia_producao/banco_dados`, que a docstring do
                # modules/acompanhamento cita como a rota que a 2.5.0 deixou.
                if re.search(r'(?<!\w)' + re.escape(rota[len('/api/'):]), conteudo):
                    referencias.append('{0}/{1}: {2}'.format(relativa, arquivo, rota))
    assert not referencias, 'o código ainda chama as rotas dos tipos 1 a 3: {0}'.format(referencias)
    return '{0} chamadas conferidas, {1} dado(s) de produção gravado(s), todos do tipo 4'.format(
        len(todas), len(gravados))


for funcao in CENARIOS:
    # O nome no stderr antes de rodar: se o QGIS cair (a entrega que trava), a saída diz onde.
    sys.stderr.write('cenário: {0}\n'.format(funcao.__name__))
    sys.stderr.flush()
    inicio = len(MENSAGENS)
    try:
        detalhe = funcao()
        RESULTADO['cenarios'].append({'nome': funcao.__name__, 'ok': True, 'detalhe': detalhe,
                                      'descricao': funcao.__doc__})
    except Exception as e:
        RESULTADO['cenarios'].append({
            'nome': funcao.__name__, 'ok': False, 'descricao': funcao.__doc__,
            'detalhe': '{0}: {1}'.format(type(e).__name__, e),
            'traceback': traceback.format_exc(limit=3),
        })
    for w in QtWidgets.QApplication.topLevelWidgets():
        if isinstance(w, QtWidgets.QDialog) and w.isVisible():
            w.close()
    QtWidgets.QApplication.restoreOverrideCursor()
    APP.processEvents()

RESULTADO['chamadas'] = ESTADO.chamadas
RESULTADO['plugin'] = 'worktree' if PLUGIN != PLUGIN_PADRAO else 'atual'
falhasAcoes = {k: v for k, v in RESULTADO['acoes'].items() if v != 'ok'}
falhasCenarios = [c['nome'] for c in RESULTADO['cenarios'] if not c['ok']]
RESULTADO['resumo'] = {
    'acoes_total': len(RESULTADO['acoes']),
    'acoes_com_excecao': sorted(falhasAcoes),
    'cenarios_total': len(RESULTADO['cenarios']),
    'cenarios_reprovados': falhasCenarios,
    'chamadas': len(ESTADO.chamadas),
    'chamadas_rota_padrao_do_falso': sorted({
        '{0} {1}'.format(c['metodo'], c['caminho']) for c in ESTADO.chamadas if c['padrao']
    }),
}
with open(ARGS.saida, 'w', encoding='utf-8') as f:
    json.dump(RESULTADO, f, ensure_ascii=False, indent=1, default=str)

print(json.dumps(RESULTADO['resumo'], ensure_ascii=False, indent=1))
for c in RESULTADO['cenarios']:
    print('{0} {1}: {2}'.format('OK  ' if c['ok'] else 'FALHA', c['nome'], c['detalhe']))
SERVIDOR.shutdown()
APP.exitQgis()
sys.exit(1 if (falhasAcoes or falhasCenarios) else 0)
