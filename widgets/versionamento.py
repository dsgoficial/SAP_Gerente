# -*- coding: utf-8 -*-
# Ações do versionamento no SAP Gerente (contrato do versionamento no SAP 3.0,
# seção 5): versionar o lote, criar a integração do lote na base e acompanhar
# os repositórios. O bloco saiu do SAP 3.0 na 3.57.0 (SAP Gerente 2.6.0): o
# clone da atividade é filho do clone do lote, e não há mais "Versionar Bloco"
# nem "Criar Integração do Bloco".
#
# O clone é tarefa longa no serviço. O SAP responde 202 com o `job_id`, e o
# progresso é lido por `GET /api/versionamento/servico/jobs/:id` numa QgsTask,
# fora da linha da interface: a tarefa só lê HTTP e emite sinais; quem mexe nos
# widgets é a linha principal, nos slots.
#
# A camada versionada (provedor `dsgversioning`) NÃO é aberta aqui. Quando o
# Gerente precisar abrir uma, o provedor vem de `modules/versionamento/`, copiado
# do SAP Operador (contrato, seção 7). PONTO MARCADO: abrir camada versionada.

import time

from qgis.PyQt import QtCore, QtGui, QtWidgets
from qgis.core import QgsApplication, QgsTask

from SAP_Gerente.modules.utils.factories.utilsFactory import UtilsFactory
from SAP_Gerente.modules.sap.api.contrato import (
    JOB_TERMINAIS, NOME_BANCO_EDICAO, TEXTO_TIPO_BANCO_EDICAO, ORIGEM_COM_PERDA, ORIGEM_IMPORTAVEL,
    ORIGEM_REMOVIDA, SIRGAS_UTM_EDICAO, contagensBancoEdicao, ehBaseVersionada, estadoOrigemDoJob,
    fusoDoInom, integracaoDoLote, jobBancoEdicao, jobIdDaResposta, origemComPerdaPendente,
    repositorioComPendencia, resumoIntegracao, resumoJob, resumoPerda, rotuloDadoProducao, rotuloFuso,
    sugestaoSrid,
    IDADE_ALERTA_DIAS, decisoesDaResposta, horaBrasilia, linhaDecisao, nomeOperador, resumoConflitos,
    rotuloIdade, rotuloLadoDaEdicao, rotuloTipoConflito, tipoDoConflito
)
# A revisão do modelo de cada repositório (cópia do SAP Operador; obra "o motor de
# versionamento versiona o modelo", fase 1, SAP 3.63.0).
from SAP_Gerente.modules.versionamento import evolucao

try:
    from qgis.PyQt import sip
except ImportError:
    import sip


class VersionamentoJobTask(QgsTask):
    # Lê a tarefa do serviço até ela terminar. `run` roda em outra linha: nada
    # de widget aqui, só o sinal `atualizado` com o JSON da tarefa.

    atualizado = QtCore.pyqtSignal(dict)

    INTERVALO = 2.0
    TETO_FALHAS = 5

    def __init__(self, sap, jobId, ler=None, normalizar=None):
        super(VersionamentoJobTask, self).__init__(
            'Versionamento: tarefa {0}'.format(jobId),
            QgsTask.Flag.CanCancel
        )
        self.sap = sap
        self.jobId = jobId
        # `ler` troca a fonte da tarefa (a do banco de edição é do SAP, e não
        # do serviço), e `normalizar` a traz para a forma do serviço.
        self.ler = ler or sap.getVersionamentoJob
        self.normalizar = normalizar
        self.job = None
        self.erro = None

    def run(self):
        falhas = 0
        while not self.isCanceled():
            try:
                job = self.ler(self.jobId)
                if self.normalizar:
                    job = self.normalizar(job)
                falhas = 0
            except Exception as e:
                # Uma leitura que falha não encerra o acompanhamento; várias
                # seguidas, sim, com o motivo.
                falhas += 1
                if falhas >= self.TETO_FALHAS:
                    self.erro = str(e)
                    return False
                time.sleep(self.INTERVALO)
                continue
            if isinstance(job, dict):
                self.job = job
                self.atualizado.emit(job)
                if job.get('state') in JOB_TERMINAIS:
                    return job.get('state') == 'succeeded'
            time.sleep(self.INTERVALO)
        return False


class AcompanhadorJob(QtCore.QObject):
    # Liga uma QgsTask de acompanhamento a um rótulo e a uma barra. A barra fica
    # indeterminada: o `completed` do serviço é contagem, não porcentagem.

    terminou = QtCore.pyqtSignal(dict)
    # Cada leitura da tarefa em curso, já na linha principal.
    atualizado = QtCore.pyqtSignal(dict)

    def __init__(self, sap, rotulo, barra, parent=None):
        super(AcompanhadorJob, self).__init__(parent)
        self.sap = sap
        self.rotulo = rotulo
        self.barra = barra
        self.task = None

    def emAndamento(self):
        return self.task is not None

    def iniciar(self, jobId, ler=None, normalizar=None):
        self.cancelar()
        task = VersionamentoJobTask(self.sap, jobId, ler, normalizar)
        self.task = task
        task.atualizado.connect(lambda job, task=task: self._atualizar(task, job))
        task.taskCompleted.connect(lambda task=task: self._fim(task))
        task.taskTerminated.connect(lambda task=task: self._fim(task))
        self.barra.setRange(0, 0)
        self.barra.setVisible(True)
        self.rotulo.setText('Tarefa {0}: aguardando o serviço...'.format(jobId))
        QgsApplication.taskManager().addTask(self.task)

    def cancelar(self):
        if self.task is not None:
            try:
                self.task.cancel()
            except RuntimeError:
                pass
        self.task = None

    def _vivo(self):
        return not ( sip.isdeleted(self.rotulo) or sip.isdeleted(self.barra) )

    def _atualizar(self, task, job):
        # Sinal de uma tarefa já trocada por outra (ou cancelada) é ignorado.
        if task is self.task and self._vivo():
            self.rotulo.setText('Tarefa {0}: {1}'.format(job.get('id') or task.jobId, resumoJob(job)))
            self.atualizado.emit(job)

    def _fim(self, task):
        if task is not self.task:
            return
        self.task = None
        if not self._vivo():
            return
        self.barra.setRange(0, 1)
        self.barra.setValue(1)
        job = task.job or {}
        if task.erro:
            self.rotulo.setText('Tarefa {0}: sem resposta do serviço ({1})'.format(task.jobId, task.erro))
        elif job:
            self.rotulo.setText('Tarefa {0}: {1}'.format(task.jobId, resumoJob(job)))
        self.terminou.emit(dict(job, erro_leitura=task.erro) if task.erro else job)


class DialogoVersionamento(QtWidgets.QDialog):

    def __init__(self, controller, sap, messageFactory=None):
        super(DialogoVersionamento, self).__init__()
        self.controller = controller
        self.sap = sap
        self.messageFactory = messageFactory or UtilsFactory().createMessageFactory()
        self.layoutPrincipal = QtWidgets.QVBoxLayout(self)
        self.setMinimumWidth(480)

    def criarStatus(self):
        self.statusLb = QtWidgets.QLabel('', self)
        self.statusLb.setWordWrap(True)
        self.progressoPb = QtWidgets.QProgressBar(self)
        self.progressoPb.setTextVisible(False)
        self.progressoPb.setVisible(False)
        self.layoutPrincipal.addWidget(self.statusLb)
        self.layoutPrincipal.addWidget(self.progressoPb)
        self.acompanhador = AcompanhadorJob(self.sap, self.statusLb, self.progressoPb, self)
        self.acompanhador.terminou.connect(self.tarefaTerminou)

    def linha(self, texto, widget):
        layout = QtWidgets.QHBoxLayout()
        rotulo = QtWidgets.QLabel(texto, self)
        rotulo.setMinimumWidth(130)
        layout.addWidget(rotulo)
        layout.addWidget(widget, 1)
        self.layoutPrincipal.addLayout(layout)
        return widget

    def showError(self, title, message):
        self.messageFactory.createMessage('ErrorMessageBox').show(self, title, message)

    def showInfo(self, title, message):
        self.messageFactory.createMessage('InfoMessageBox').show(self, title, message)

    def showQuestion(self, title, message):
        return self.messageFactory.createMessage('QuestionMessageBox').show(self, title, message)

    def iniciarTarefa(self, resposta, ler=None, normalizar=None):
        if not resposta:
            return None
        jobId = jobIdDaResposta(resposta)
        if not jobId:
            self.showInfo('Aviso', resposta.get('message') or 'Pedido aceito.')
            return None
        self.statusLb.setText(resposta.get('message') or '')
        self.acompanhador.iniciar(jobId, ler, normalizar)
        return jobId

    def tarefaTerminou(self, job):
        if job.get('erro_leitura'):
            self.showError('Aviso', 'O acompanhamento parou: {0}'.format(job['erro_leitura']))
        elif job.get('state') and job.get('state') != 'succeeded':
            self.showError('Aviso', 'A tarefa terminou em {0}.'.format(resumoJob(job)))

    def closeEvent(self, e):
        # Fechar a janela para o acompanhamento; a tarefa no serviço continua e
        # aparece em "Acompanhar Versionamento".
        self.acompanhador.cancelar()
        super(DialogoVersionamento, self).closeEvent(e)


class VersionarLote(DialogoVersionamento):
    # `POST /api/versionamento/lote/:lote_id {dado_producao_id}`: clona a base do
    # dado de produção para o lote (área = UTs do lote com aquele dado).

    def __init__(self, controller, sap):
        super(VersionarLote, self).__init__(controller, sap)
        self.setWindowTitle('Versionar Lote')
        self.lotesCb = self.linha('Lote:', QtWidgets.QComboBox(self))
        self.basesCb = self.linha('Base versionada:', QtWidgets.QComboBox(self))
        self.okBtn = QtWidgets.QPushButton('Versionar', self)
        self.okBtn.clicked.connect(self.versionar)
        self.layoutPrincipal.addWidget(self.okBtn)
        self.criarStatus()
        self.carregar()

    def carregar(self):
        self.lotesCb.clear()
        self.lotesCb.addItem('...', None)
        for lote in sorted(self.sap.getLots(), key=lambda l: (str(l.get('projeto') or ''), str(l.get('nome')))):
            projeto = lote.get('projeto')
            texto = '{0} - {1}'.format(projeto, lote['nome']) if projeto else lote['nome']
            self.lotesCb.addItem(texto, lote['id'])
        self.basesCb.clear()
        self.basesCb.addItem('...', None)
        for dado in self.controller.getSapProductionData():
            if ehBaseVersionada(dado):
                self.basesCb.addItem(rotuloDadoProducao(dado), dado['id'])

    def versionar(self):
        loteId = self.lotesCb.itemData(self.lotesCb.currentIndex())
        dadoId = self.basesCb.itemData(self.basesCb.currentIndex())
        if not ( loteId and dadoId ):
            self.showError('Aviso', 'Escolha o lote e a base versionada!')
            return
        if not self.showQuestion(
                'Atenção',
                'Clonar a base para o lote "{0}"? A tarefa pode levar minutos.'.format(
                    self.lotesCb.currentText()
                )
            ):
            return
        self.iniciarTarefa(self.sap.versionarLote(loteId, dadoId))


class CriarIntegracaoLote(DialogoVersionamento):
    # `POST /api/versionamento/lote/:lote_id/integracao {subfase_id,
    # dado_producao_id?}` (contrato 9.2): a atividade de integração do lote na
    # base, uma atividade comum da fila numa UT com a geometria do lote. A
    # subfase é a que tem (ou vai ter) a etapa 6 'Integração' no lote.

    def __init__(self, controller, sap):
        super(CriarIntegracaoLote, self).__init__(controller, sap)
        self.setWindowTitle('Criar Integração do Lote')
        self.lotesCb = self.linha('Lote:', QtWidgets.QComboBox(self))
        self.subfasesCb = self.linha('Subfase:', QtWidgets.QComboBox(self))
        self.basesCb = self.linha('Base versionada:', QtWidgets.QComboBox(self))
        self.okBtn = QtWidgets.QPushButton('Criar', self)
        self.okBtn.clicked.connect(self.criar)
        self.layoutPrincipal.addWidget(self.okBtn)
        self.criarStatus()
        self.subfases = []
        self.carregar()
        self.lotesCb.currentIndexChanged.connect(self.carregarSubfases)

    def carregar(self):
        self.lotesCb.clear()
        self.lotesCb.addItem('...', None)
        for lote in sorted(self.sap.getLots(), key=lambda l: (str(l.get('projeto') or ''), str(l.get('nome')))):
            projeto = lote.get('projeto')
            texto = '{0} - {1}'.format(projeto, lote['nome']) if projeto else lote['nome']
            self.lotesCb.addItem(texto, lote['id'])
        self.subfases = self.sap.getSubphases() or []
        self.carregarSubfases()
        # Sem escolha, o servidor acha a base do lote; com mais de uma, ele
        # recusa pedindo o dado de produção.
        self.basesCb.clear()
        self.basesCb.addItem('(a única base versionada do lote)', None)
        for dado in self.controller.getSapProductionData():
            if ehBaseVersionada(dado):
                self.basesCb.addItem(rotuloDadoProducao(dado), dado['id'])

    def carregarSubfases(self, *args):
        loteId = self.lotesCb.itemData(self.lotesCb.currentIndex())
        self.subfasesCb.clear()
        self.subfasesCb.addItem('...', None)
        vistas = set()
        for subfase in self.subfases:
            if not loteId or subfase.get('lote_id') != loteId or subfase['subfase_id'] in vistas:
                continue
            vistas.add(subfase['subfase_id'])
            fase = subfase.get('fase')
            texto = '{0} - {1}'.format(fase, subfase['subfase']) if fase else subfase['subfase']
            self.subfasesCb.addItem(texto, subfase['subfase_id'])

    def criar(self):
        loteId = self.lotesCb.itemData(self.lotesCb.currentIndex())
        subfaseId = self.subfasesCb.itemData(self.subfasesCb.currentIndex())
        dadoId = self.basesCb.itemData(self.basesCb.currentIndex())
        if not ( loteId and subfaseId ):
            self.showError('Aviso', 'Escolha o lote e a subfase!')
            return
        if not self.showQuestion(
                'Atenção',
                'Criar a atividade de integração do lote "{0}" na base, na subfase "{1}"?'.format(
                    self.lotesCb.currentText(), self.subfasesCb.currentText()
                )
            ):
            return
        resposta = self.sap.criarIntegracaoLote(loteId, subfaseId, dadoId)
        if not resposta:
            return
        dados = resposta.get('dados') if isinstance(resposta.get('dados'), dict) else {}
        atividade = dados.get('atividade_id') or (dados.get('atividade') or {}).get('id')
        mensagem = resposta.get('message') or 'Atividade de integração do lote criada.'
        if atividade:
            mensagem = '{0} (atividade {1})'.format(mensagem, atividade)
        self.showInfo('Aviso', mensagem)


class AcompanharVersionamento(DialogoVersionamento):
    # `GET /api/versionamento/repositorios`, com a tarefa de cada um, e o
    # descarte com motivo (`POST /api/versionamento/repositorio/:id/descartar`).

    # As duas últimas colunas (2.5.0): a sessão de conflito aberta no
    # repositório (`sessao_id`) e, na linha do lote, a integração dele na base
    # (`GET /versionamento/integracoes_base`, a trilha do portão). A coluna
    # Bloco e o filtro por bloco saíram na 2.6.0 (o bloco saiu do SAP 3.0).
    # A coluna Modelo (2.11.0, obra "o motor de versionamento versiona o modelo"):
    # a revisão do modelo de cada repositório e, no atrasado, a do pai, com a
    # frase do que fazer na dica.
    COLUNAS = ['Id', 'Papel', 'Repositório', 'Lote', 'Atividade', 'Estado', 'Tarefa',
               'Sessão de conflito', 'Integração na base', 'Modelo', 'Classes novas', 'Perda aceita']
    COLUNA_SESSAO = 7
    COLUNA_INTEGRACAO = 8
    COLUNA_MODELO = 9
    # 2.12.0 (P10 e P12): na linha da base e do lote, a classe nova sem camada de subfase
    # e a cadastrada que o lote ainda não recebeu, enquanto durar o estado.
    COLUNA_CLASSES = 10
    # 2.13.0 (fase 3, P2): a perda de edição não integrada que o operador (ou o gerente,
    # no lote) aceitou na subida do modelo, com quem, o motivo e o recibo na dica.
    COLUNA_PERDA = 11
    COR_ATRASADO = QtGui.QColor('#a23434')

    def __init__(self, controller, sap):
        super(AcompanharVersionamento, self).__init__(controller, sap)
        self.setWindowTitle('Acompanhar Versionamento')
        self.setMinimumWidth(820)
        self.lotesCb = self.linha('Lote:', QtWidgets.QComboBox(self))
        self.pendenciaCkb = QtWidgets.QCheckBox('Só com pendência (conflito, integração aberta ou malsucedida, tarefa com erro)', self)
        self.layoutPrincipal.addWidget(self.pendenciaCkb)
        self.integracoes = []
        self.erroIntegracoes = None
        self.visiveis = []
        self.tabela = QtWidgets.QTableWidget(0, len(self.COLUNAS), self)
        self.tabela.setHorizontalHeaderLabels(self.COLUNAS)
        self.tabela.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectionBehavior.SelectRows)
        self.tabela.setSelectionMode(QtWidgets.QAbstractItemView.SelectionMode.SingleSelection)
        self.tabela.setEditTriggers(QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers)
        self.layoutPrincipal.addWidget(self.tabela)
        botoes = QtWidgets.QHBoxLayout()
        self.atualizarBtn = QtWidgets.QPushButton('Atualizar', self)
        self.acompanharBtn = QtWidgets.QPushButton('Acompanhar tarefa', self)
        self.descartarBtn = QtWidgets.QPushButton('Descartar', self)
        for botao in (self.atualizarBtn, self.acompanharBtn, self.descartarBtn):
            botoes.addWidget(botao)
        self.layoutPrincipal.addLayout(botoes)
        # Conflitos (obra F3, 2026-12-03): a sessão da linha só para ver, o
        # histórico de decisões dela e o painel por lote.
        conflitos = QtWidgets.QHBoxLayout()
        self.verSessaoBtn = QtWidgets.QPushButton('Abrir sessão só para ver', self)
        self.historicoBtn = QtWidgets.QPushButton('Histórico de decisões', self)
        self.conflitosBtn = QtWidgets.QPushButton('Conflitos por lote', self)
        for botao in (self.verSessaoBtn, self.historicoBtn, self.conflitosBtn):
            conflitos.addWidget(botao)
        self.layoutPrincipal.addLayout(conflitos)
        # O modelo (2.11.0): subir o lote à revisão da base, por ordem do gerente,
        # com simulação e confirmação; a última publicação na base só para ver
        # (publicar revisão nova é só no SAP web).
        modelo = QtWidgets.QHBoxLayout()
        self.atualizarModeloBtn = QtWidgets.QPushButton('Atualizar modelo do lote', self)
        self.atualizarModeloBtn.setToolTip('Simula a subida do lote à revisão do modelo da base, mostra o que muda '
                                           'e as perdas, e só aplica com a sua confirmação. Com o lote em dia, recebe '
                                           'as classes cadastradas que o clone dele não tem, também com simulação.')
        modelo.addWidget(self.atualizarModeloBtn)
        modelo.addStretch(1)
        self.layoutPrincipal.addLayout(modelo)
        self.modeloLb = QtWidgets.QLabel('', self)
        self.modeloLb.setObjectName('acompanharModelo')
        self.modeloLb.setWordWrap(True)
        self.layoutPrincipal.addWidget(self.modeloLb)
        self.modeloPedido = None
        self.atualizarModeloBtn.clicked.connect(self.atualizarModeloLote)
        self.ultimoDialogo = None
        self.atualizarBtn.clicked.connect(self.atualizar)
        self.acompanharBtn.clicked.connect(self.acompanhar)
        self.descartarBtn.clicked.connect(self.descartar)
        self.verSessaoBtn.clicked.connect(self.verSessao)
        self.historicoBtn.clicked.connect(self.historico)
        self.conflitosBtn.clicked.connect(self.abrirConflitos)
        self.criarStatus()
        self.repositorios = []
        self.carregarFiltros()
        self.atualizar()

    def carregarFiltros(self):
        self.lotesCb.clear()
        self.lotesCb.addItem('Todos', None)
        for lote in sorted(self.sap.getLots(), key=lambda l: str(l.get('nome'))):
            self.lotesCb.addItem(lote['nome'], lote['id'])
        self.lotesCb.currentIndexChanged.connect(self.atualizar)
        self.pendenciaCkb.toggled.connect(self.preencher)

    @staticmethod
    def tarefaDaLinha(repo):
        # `versionamento_ctrl.listar` põe `tarefa: {id, estado, progresso,
        # erro}` só na linha viva ainda sem `repo_id` (o clone em curso); nas
        # outras, `tarefa` é nulo e sobra o `job_id`.
        if isinstance(repo.get('tarefa'), dict):
            return resumoJob(repo['tarefa'])
        if repo.get('job_id'):
            return str(repo['job_id'])
        return ''

    def atualizar(self, *args):
        loteId = self.lotesCb.itemData(self.lotesCb.currentIndex())
        self.repositorios = self.sap.getRepositoriosVersionamento(loteId) or []
        # A integração é leitura opcional: falhou, a coluna diz que não leu, e
        # a lista dos repositórios segue.
        try:
            self.integracoes = self.sap.getIntegracoesBase(loteId) or []
            self.erroIntegracoes = None
        except Exception as e:
            self.integracoes = []
            self.erroIntegracoes = str(e) or 'falha na leitura'
        self.lerModeloDasBases()
        self.preencher()

    def lerModeloDasBases(self):
        # A revisão de cada base dos repositórios listados e a última publicação
        # nela (`GET /modelo/base/:dado_producao_id`), só para ver. Leitura
        # opcional: o SAP anterior à 3.63.0 não tem a rota, e a linha diz isso.
        linhas = []
        for dado in sorted({r.get('dado_producao_id') for r in self.repositorios if r.get('dado_producao_id')}):
            try:
                texto = evolucao.texto_publicacao(self.sap.getModeloBase(dado))
            except Exception as e:
                texto = 'revisão do modelo não lida ({0}).'.format(str(e) or 'falha na leitura')
            linhas.append('Base do dado de produção {0}: {1}'.format(dado, texto))
        atrasados = [r for r in self.repositorios if evolucao.linha_atrasada(r)]
        if atrasados:
            linhas.append('{0}: {1}.'.format(
                evolucao.SELO_ATRASADO,
                '; '.join('{0} ({1}): {2}'.format(r.get('repo_id') or r.get('id'), r.get('papel'),
                                                 evolucao.o_que_fazer(r).rstrip('.')) for r in atrasados)))
        self.modeloLb.setText('\n'.join(linhas))
        self.modeloLb.setStyleSheet('color: #a23434;' if atrasados else '')

    def integracaoDaLinha(self, repo):
        if repo.get('papel') != 'lote':
            return None
        return integracaoDoLote(self.integracoes, repo.get('id'))

    def preencher(self, *args):
        soPendencia = self.pendenciaCkb.isChecked()
        self.visiveis = [
            repo for repo in self.repositorios
            if not soPendencia or repositorioComPendencia(repo, self.integracaoDaLinha(repo))
        ]
        self.tabela.setRowCount(0)
        for repo in self.visiveis:
            idx = self.tabela.rowCount()
            self.tabela.insertRow(idx)
            integracao = self.integracaoDaLinha(repo)
            if repo.get('papel') == 'lote' and self.erroIntegracoes:
                textoIntegracao = 'não lida: {0}'.format(self.erroIntegracoes)
            else:
                textoIntegracao = resumoIntegracao(integracao)
            valores = [
                repo.get('id'), repo.get('papel'), repo.get('repo_id'),
                repo.get('lote_id'), repo.get('atividade_id'),
                repo.get('estado'), self.tarefaDaLinha(repo),
                repo.get('sessao_id'), textoIntegracao, evolucao.coluna_modelo(repo, self.paiDaLinha(repo)),
                evolucao.coluna_classes(repo), evolucao.coluna_perda(repo)
            ]
            for col, valor in enumerate(valores):
                self.tabela.setItem(idx, col, QtWidgets.QTableWidgetItem('' if valor is None else str(valor)))
            dicaPerda = evolucao.dica_perda(repo)
            if dicaPerda:
                self.tabela.item(idx, self.COLUNA_PERDA).setToolTip(dicaPerda)
            dica = evolucao.dica_classes(repo)
            if dica:
                self.tabela.item(idx, self.COLUNA_CLASSES).setToolTip(dica)
            if evolucao.linha_com_classe_pendente(repo):
                self.tabela.item(idx, self.COLUNA_CLASSES).setForeground(QtGui.QBrush(self.COR_ATRASADO))
            if evolucao.linha_atrasada(repo):
                item = self.tabela.item(idx, self.COLUNA_MODELO)
                item.setForeground(QtGui.QBrush(self.COR_ATRASADO))
                item.setToolTip(evolucao.o_que_fazer(repo))
            else:
                # Em dia com o lote, e o lote atrás da base (P7): só a nota, sem cor de alerta.
                nota = evolucao.nota_do_lote(repo, self.paiDaLinha(repo))
                if nota:
                    self.tabela.item(idx, self.COLUNA_MODELO).setToolTip(nota)
        self.tabela.resizeColumnsToContents()

    def paiDaLinha(self, repo):
        return next((r for r in self.repositorios if r.get('id') == repo.get('pai_id')), None)

    def selecionado(self):
        linhas = self.tabela.selectionModel().selectedRows()
        if not linhas:
            self.showError('Aviso', 'Selecione um repositório!')
            return None
        return self.visiveis[linhas[0].row()]

    def acompanhar(self):
        repo = self.selecionado()
        if not repo:
            return
        if not repo.get('job_id'):
            self.showInfo('Aviso', 'O repositório não tem tarefa registrada.')
            return
        self.acompanhador.iniciar(repo['job_id'])

    def tarefaTerminou(self, job):
        pedido = self.modeloPedido
        self.modeloPedido = None
        if pedido is not None:
            return self.modeloTerminou(pedido, job)
        super(AcompanharVersionamento, self).tarefaTerminou(job)
        self.atualizar()

    # "Atualizar modelo do lote" (2.11.0) ------------------------------------------

    def loteDaLinha(self):
        # O lote da linha escolhida: a própria linha do lote, ou o pai da linha da
        # atividade (o lote é quem sobe; a atividade acompanha depois).
        repo = self.selecionado()
        if not repo:
            return None
        if repo.get('papel') != 'lote':
            repo = next((r for r in self.repositorios if r.get('id') == repo.get('pai_id')
                         and r.get('papel') == 'lote'), None)
            if repo is None:
                self.showError('Aviso', 'Escolha a linha de um lote (ou de uma atividade dele).')
                return None
        if not repo.get('lote_id'):
            self.showError('Aviso', 'A linha do lote não traz o lote_id.')
            return None
        return repo

    def atualizarModeloLote(self):
        # 1) simula (nada muda), 2) mostra o que muda e as perdas, 3) com a
        # confirmação (e o motivo, havendo perda), aplica; cada passo é tarefa
        # longa no serviço, lida por `GET /modelo/atualizacao/:id`.
        repo = self.loteDaLinha()
        if not repo:
            return None
        # P12 (2.12.0): o lote em dia com classe cadastrada que o clone dele não tem só
        # recebe as classes ("receber classes"), com a mesma simulação e confirmação; o
        # lote atrasado sobe e recebe numa só atualização.
        if not evolucao.linha_atrasada(repo) and evolucao._classes_da_linha(repo, 'classes_a_receber'):
            return self.pedirRecepcao(repo, simular=True)
        return self.pedirAtualizacaoModelo(repo, simular=True)

    def pedirRecepcao(self, repo, simular):
        resposta = self.sap.receberClassesLote(repo['lote_id'], simular, repo.get('dado_producao_id'))
        if not resposta:
            return None
        dados = resposta.get('dados') if isinstance(resposta.get('dados'), dict) else {}
        atualizacaoId = dados.get('atualizacao_id')
        if not atualizacaoId:
            self.showInfo('Aviso', resposta.get('message') or 'Pedido aceito.')
            self.atualizar()
            return None
        self.modeloPedido = {'repo': repo, 'simular': simular, 'atualizacao_id': atualizacaoId, 'receber': True}
        self.statusLb.setText('{0} das classes no lote {1}...'.format('Simulação do recebimento' if simular else 'Recebimento',
                                                                     repo.get('repo_id')))
        self.acompanhador.iniciar(atualizacaoId, ler=self.sap.getAtualizacaoModelo,
                                  normalizar=evolucao.job_da_atualizacao)
        return atualizacaoId

    def pedirAtualizacaoModelo(self, repo, simular, motivo=None):
        resposta = self.sap.atualizarModeloLote(repo['lote_id'], simular, motivo, repo.get('dado_producao_id'))
        if not resposta:
            return None
        dados = resposta.get('dados') if isinstance(resposta.get('dados'), dict) else {}
        atualizacaoId = dados.get('atualizacao_id')
        if not atualizacaoId:
            self.showInfo('Aviso', resposta.get('message') or 'Pedido aceito.')
            self.atualizar()
            return None
        self.modeloPedido = {'repo': repo, 'simular': simular, 'atualizacao_id': atualizacaoId}
        self.statusLb.setText('{0} do modelo do lote {1}...'.format('Simulação' if simular else 'Atualização',
                                                                    repo.get('repo_id')))
        self.acompanhador.iniciar(atualizacaoId, ler=self.sap.getAtualizacaoModelo,
                                  normalizar=evolucao.job_da_atualizacao)
        return atualizacaoId

    def modeloTerminou(self, pedido, job):
        repo = pedido['repo']
        linha = job.get('linha') if isinstance(job.get('linha'), dict) else {}
        if job.get('erro_leitura'):
            self.showError('Aviso', 'O acompanhamento parou: {0}'.format(job['erro_leitura']))
            return None
        if job.get('state') != 'succeeded':
            # Com o código da recusa na linha (`codigo`, pedido da WEB nos Desvios), a
            # frase dele; sem, o `erro` como o SAP gravou.
            erro = (evolucao.frase_da_recusa(linha.get('codigo'), linha.get('erro'),
                                             linha.get('detalhe') if isinstance(linha.get('detalhe'), dict) else None)
                    or linha.get('erro') or job.get('error') or resumoJob(job))
            self.showError('Aviso', 'A {0} {1} terminou em {2}: {3}'.format(
                'simulação' if pedido['simular'] else ('recepção' if pedido.get('receber') else 'atualização'),
                'das classes no lote' if pedido.get('receber') else 'do modelo do lote',
                linha.get('estado') or job.get('state'), erro))
            self.atualizar()
            return None
        if pedido.get('receber'):
            return self.recepcaoTerminou(pedido, linha)
        relatorio = linha.get('relatorio') if isinstance(linha.get('relatorio'), dict) else {}
        if not pedido['simular']:
            # Com perda (2.13.0), o que se perdeu por classe, o motivo e o recibo (a linha da trilha).
            frase = evolucao.frase_subida(linha.get('modelo_rev_de'), linha.get('modelo_rev_para'), None,
                                          relatorio, 'lote', recibo=linha.get('id'),
                                          motivo=linha.get('aceite_perda_motivo'),
                                          avisos=linha.get('avisos_de_regra')) or 'O modelo do lote já estava na revisão da base.'
            # Fase 2: a classe nova chega aos operadores pela subfase, que o gerente configura.
            classes = evolucao.texto_classes_novas(evolucao.classes_novas(relatorio), gerente=True)
            # P12: a subida que pediu classes as recebe em seguida (etapa da ampliação).
            pedidas, _, _ = evolucao.classes_da_atualizacao(linha)
            recepcao = evolucao.texto_recepcao(linha, False, repo.get('repo_id')) if pedidas else ''
            texto = '{0} As atividades do lote sobem sozinhas no próximo Atualizar ou Finalizar.{1}{2}'.format(
                frase, ' ' + recepcao if recepcao else '', ' ' + classes if classes else '')
            # 2.14.0 (fase 4): as classes renomeadas e retiradas, e o que ficou para o gerente.
            mexidas = evolucao.texto_classes_para_o_gerente(linha)
            if mexidas:
                texto = '{0} {1}'.format(texto, mexidas)
            if linha.get('erro'):
                # A revisão subiu e a ampliação falhou: aviso, com o que o SAP gravou.
                self.showError('Aviso', '{0}\n\n{1}'.format(texto, linha['erro']))
            else:
                self.showInfo('Aviso', texto)
            self.atualizar()
            return linha
        resumo = '\n'.join(evolucao.resumo_relatorio(relatorio, linha.get('modelo_rev_de'), linha.get('modelo_rev_para'),
                                                     linha.get('avisos_de_regra')))
        pedidas, _, _ = evolucao.classes_da_atualizacao(linha)
        if pedidas:
            resumo += '\nDepois de subir, o lote recebe {0}: {1}.'.format(
                'a classe cadastrada' if len(pedidas) == 1 else 'as classes cadastradas', ', '.join(pedidas))
        if evolucao.rev_int(linha.get('modelo_rev_de')) == evolucao.rev_int(linha.get('modelo_rev_para')):
            self.showInfo('Aviso', 'O lote {0} já está na revisão do modelo da base.\n{1}'.format(repo.get('repo_id'), resumo))
            return linha
        # 2.13.0, rodada 2 (achado 3 da revisão cruzada): o aceite e o motivo só se pedem pela
        # perda NÃO integrada do lote (`losses.unintegrated`, a régua do motor na subida de
        # clone); a perda que veio da base já foi aceita na publicação e vai só no resumo.
        # Rodada 3: quem decide é o SAP (`exige_aceite` da linha); a medida, só sem a chave.
        motivo = None
        if evolucao.exige_aceite(linha, relatorio):
            # 2.13.0 (fase 3, roteiro declarado): a perda MEDIDA na simulação, por classe,
            # no diálogo do Operador (cópia em `modules/versionamento`), com o motivo do
            # aceite; "Não aceitar" não muda nada e o lote fica na revisão em que está.
            motivo = self.aceitarPerdaDoLote(repo, linha, relatorio, resumo)
            if not motivo:
                return linha
        elif not self.showQuestion('Atualizar modelo do lote', '{0}\n\nAplicar no lote {1}?'.format(resumo, repo.get('repo_id'))):
            return linha
        self.pedirAtualizacaoModelo(repo, simular=False, motivo=motivo)
        return linha

    def aceitarPerdaDoLote(self, repo, linha, relatorio, resumo):
        # O motivo do aceite, ou None (não aceitou: nada muda, e o aviso diz isso).
        from SAP_Gerente.modules.versionamento import painel
        # O relatório da simulação inteiro: o diálogo separa a perda do aceite (não integrada)
        # da já aceita na base, e a amostra (`losses.sample`) fica só com as linhas do aceite.
        # A linha da trilha do SAP 3.65.0 traz a perda já partida, com quem aceitou na base.
        dados = evolucao.perda_da_linha(linha) or dict(relatorio, atualizacao_id=linha.get('id'))
        motivo = painel.ask_loss_acceptance(self, dados, 'Atualizar modelo do lote', gerente=True, detalhe=resumo)
        if not motivo:
            self.showInfo('Aviso', 'Perda não aceita: nada mudou, e o lote {0} continua em r{1}. Para seguir, '
                          'atualize de novo e aceite a perda com o motivo.\n\n{2}'.format(
                              repo.get('repo_id'), evolucao.rev_int(linha.get('modelo_rev_de')), resumo))
            return None
        try:
            return evolucao.corpo_aceite(motivo)['motivo']
        except ValueError as e:
            self.showError('Aviso', str(e))
            return None

    def recepcaoTerminou(self, pedido, linha):
        # O "receber classes" (P12): simulada, mostra o que o lote recebe e pede a
        # confirmação; aplicada, diz o que recebeu.
        repo = pedido['repo']
        texto = evolucao.texto_recepcao(linha, pedido['simular'], repo.get('repo_id'))
        if not pedido['simular']:
            self.showInfo('Aviso', texto)
            self.atualizar()
            return linha
        if not self.showQuestion('Receber classes no lote', '{0}\n\nAplicar no lote {1}?'.format(texto, repo.get('repo_id'))):
            return linha
        self.pedirRecepcao(repo, simular=False)
        return linha

    def descartar(self):
        repo = self.selecionado()
        if not repo:
            return
        motivo, ok = QtWidgets.QInputDialog.getMultiLineText(
            self, 'Descartar repositório',
            'Motivo do descarte de {0} ({1}):'.format(repo.get('repo_id'), repo.get('papel'))
        )
        motivo = (motivo or '').strip()
        if not ok:
            return
        if not motivo:
            self.showError('Aviso', 'O motivo é obrigatório.')
            return
        mensagem = self.sap.descartarRepositorio(repo['id'], motivo)
        if mensagem:
            self.showInfo('Aviso', mensagem)
        self.atualizar()

    def sessaoDaLinha(self):
        # A sessão de conflito do repositório escolhido e onde procurá-la: no
        # próprio repositório (pull) e no pai (merge, onde ela mora).
        repo = self.selecionado()
        if not repo:
            return None, []
        if not repo.get('sessao_id'):
            self.showInfo('Aviso', 'O repositório não tem sessão de conflito aberta.')
            return None, []
        pai = next((r for r in self.repositorios if r.get('id') == repo.get('pai_id')), None) or {}
        return repo, [repo.get('repo_id'), pai.get('repo_id')]

    def verSessao(self):
        repo, candidatos = self.sessaoDaLinha()
        if not repo:
            return
        try:
            abrirSessaoSoParaVer(self, self.sap, repo['sessao_id'], candidatos, repo.get('atividade_id'))
        except Exception as e:
            self.showError('Aviso', str(e))

    def historico(self):
        repo, candidatos = self.sessaoDaLinha()
        if not repo:
            return
        try:
            repoSessao = localizarSessao(self.sap, repo['sessao_id'], candidatos)
            historico = decisoesDaSessao(self.sap, repo['sessao_id'], repoSessao, repo.get('atividade_id'))
        except Exception as e:
            self.showError('Aviso', 'Histórico da sessão não lido: {0}'.format(e))
            return
        mostrarHistorico(self, 'Histórico de decisões da sessão {0}'.format(repo['sessao_id']), historico,
                         self.sap, repoSessao)

    def abrirConflitos(self):
        # O painel é por lote (2.6.0): abre no lote do filtro, ou sem escolha.
        loteId = self.lotesCb.itemData(self.lotesCb.currentIndex())
        self.conflitosDlg = ConflitosVersionamento(self.controller, self.sap, loteId)
        self.conflitosDlg.show()


class CriarBancoEdicao(DialogoVersionamento):
    # Preparo da base de edição, passo 1 (decisão do chefe, 2026-12-03):
    # `POST /api/versionamento/banco_edicao {lote_id, mi, srid, nome?}`.
    # O modelo é sempre a EDGV Topo 2.0, e o tipo do banco sai do LOTE (decisão
    # do chefe, 2026-12-12, SAP 3.61.0): lote de Carta Ortoimagem leva o corte
    # do produto, lote de Carta Topográfica não. O plugin não manda `modelo`,
    # e o servidor recusa a chave.
    # O SERVIDOR cria o banco PostGIS UTM, converte a extração nos MI escolhidos
    # (dsgoficial/modelagens, segment_clip e reproject_to) e o registra como
    # origem de importação; a credencial fica no servidor. A tarefa é do SAP:
    # `GET /api/versionamento/banco_edicao/job/:id`, com as contagens por classe.
    #
    # O SRID é sugerido pelo fuso do INOM das folhas; folhas em mais de um fuso
    # exigem a escolha, porque é uma base de edição por lote.

    COLUNAS_CONTAGEM = ['Classe na extração', 'Classe no banco de edição', 'Feições na extração', 'Feições no banco']

    def __init__(self, controller, sap):
        super(CriarBancoEdicao, self).__init__(controller, sap)
        self.setWindowTitle('Criar Banco de Edição')
        self.setMinimumWidth(640)
        self.lotesCb = self.linha('Lote:', QtWidgets.QComboBox(self))
        self.todosCkb = QtWidgets.QCheckBox('Todos os MI do lote', self)
        self.todosCkb.setChecked(True)
        self.layoutPrincipal.addWidget(self.todosCkb)
        self.misLw = self.linha('MI:', QtWidgets.QListWidget(self))
        self.tipoLb = QtWidgets.QLabel(TEXTO_TIPO_BANCO_EDICAO, self)
        self.tipoLb.setWordWrap(True)
        self.layoutPrincipal.addWidget(self.tipoLb)
        self.sridCb = self.linha('SRID (SIRGAS 2000 UTM):', QtWidgets.QComboBox(self))
        self.sugestaoLb = QtWidgets.QLabel('', self)
        self.sugestaoLb.setWordWrap(True)
        self.layoutPrincipal.addWidget(self.sugestaoLb)
        # A base de extração: "Automática" é a única base versionada das UTs
        # do lote (o servidor a acha); o lote com duas ou nenhuma exige a
        # escolha, e o servidor responde 400 dizendo quais são.
        self.extracaoCb = self.linha('Base de extração:', QtWidgets.QComboBox(self))
        self.nomeLe = self.linha('Nome (opcional):', QtWidgets.QLineEdit(self))
        self.nomeLe.setPlaceholderText('minúsculas, dígitos e _, começando por letra')
        self.okBtn = QtWidgets.QPushButton('Criar banco de edição', self)
        self.okBtn.clicked.connect(self.criar)
        self.layoutPrincipal.addWidget(self.okBtn)
        self.criarStatus()
        self.contagensTb = QtWidgets.QTableWidget(0, len(self.COLUNAS_CONTAGEM), self)
        self.contagensTb.setHorizontalHeaderLabels(self.COLUNAS_CONTAGEM)
        self.contagensTb.setEditTriggers(QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers)
        self.layoutPrincipal.addWidget(self.contagensTb)
        self.acompanhador.atualizado.connect(self.mostrarContagens)
        self.produtos = []
        self.fusosVistos = []
        self.origemId = None
        self.carregar()
        self.lotesCb.currentIndexChanged.connect(self.carregarProdutos)
        self.todosCkb.toggled.connect(self.trocarTodos)
        self.misLw.itemChanged.connect(self.sugerirSrid)

    def carregar(self):
        self.lotesCb.clear()
        self.lotesCb.addItem('...', None)
        for lote in sorted(self.sap.getLots(), key=lambda l: (str(l.get('projeto') or ''), str(l.get('nome')))):
            projeto = lote.get('projeto')
            texto = '{0} - {1}'.format(projeto, lote['nome']) if projeto else lote['nome']
            self.lotesCb.addItem(texto, lote['id'])
        self.sridCb.clear()
        self.sridCb.addItem('...', None)
        for (hemisferio, fuso), srid in sorted(SIRGAS_UTM_EDICAO.items(), key=lambda par: (par[0][0] != 'S', par[0][1])):
            self.sridCb.addItem('EPSG:{0} (fuso {1}{2})'.format(srid, fuso, hemisferio), srid)
        self.extracaoCb.clear()
        self.extracaoCb.addItem('Automática (a única base versionada das UTs do lote)', None)
        for dado in self.sap.getProductionData() or []:
            if ehBaseVersionada(dado):
                self.extracaoCb.addItem(rotuloDadoProducao(dado), dado['id'])
        self.carregarProdutos()

    def carregarProdutos(self, *args):
        loteId = self.lotesCb.itemData(self.lotesCb.currentIndex())
        self.produtos = []
        vistos = set()
        for versao in (self.sap.getProdutosDoLote(loteId) or []) if loteId else []:
            chave = versao.get('produto_id') or versao.get('mi') or versao.get('inom')
            if chave in vistos or not versao.get('mi'):
                continue
            vistos.add(chave)
            self.produtos.append(versao)
        self.produtos.sort(key=lambda p: (str(p.get('inom') or ''), str(p.get('mi'))))
        self.misLw.blockSignals(True)
        self.misLw.clear()
        for produto in self.produtos:
            item = QtWidgets.QListWidgetItem('{0} ({1})'.format(produto['mi'], produto.get('inom') or 'sem INOM'))
            item.setData(QtCore.Qt.ItemDataRole.UserRole, produto['mi'])
            item.setFlags(item.flags() | QtCore.Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(QtCore.Qt.CheckState.Unchecked)
            self.misLw.addItem(item)
        self.misLw.blockSignals(False)
        self.trocarTodos(self.todosCkb.isChecked())

    def trocarTodos(self, todos):
        self.misLw.setEnabled(not todos)
        self.sugerirSrid()

    def misEscolhidos(self):
        # None é "todos os MI do lote" (o servidor usa os do lote).
        if self.todosCkb.isChecked():
            return None
        return [
            self.misLw.item(i).data(QtCore.Qt.ItemDataRole.UserRole)
            for i in range(self.misLw.count())
            if self.misLw.item(i).checkState() == QtCore.Qt.CheckState.Checked
        ]

    def produtosEscolhidos(self):
        mis = self.misEscolhidos()
        if mis is None:
            return list(self.produtos)
        return [p for p in self.produtos if p['mi'] in mis]

    def sugerirSrid(self, *args):
        produtos = self.produtosEscolhidos()
        srid, self.fusosVistos = sugestaoSrid([p.get('inom') for p in produtos])
        semFuso = [p['mi'] for p in produtos if not fusoDoInom(p.get('inom'))]
        if len(self.fusosVistos) > 1:
            self.sridCb.setCurrentIndex(0)
            self.sugestaoLb.setText(
                'ATENÇÃO: as folhas escolhidas estão em {0} fusos ({1}). É uma base de edição por lote: '
                'escolha o SRID.'.format(len(self.fusosVistos), ', '.join(rotuloFuso(f) for f in self.fusosVistos))
            )
        elif srid and self.sridCb.findData(srid) < 0:
            self.sridCb.setCurrentIndex(0)
            self.sugestaoLb.setText(
                'O fuso {0} das folhas (EPSG:{1}) está fora da faixa que o servidor aceita no banco de '
                'edição (EPSG:31965 a 31985): escolha o SRID.'.format(rotuloFuso(self.fusosVistos[0]), srid)
            )
        elif srid:
            self.sridCb.setCurrentIndex(self.sridCb.findData(srid))
            self.sugestaoLb.setText('SRID sugerido pelo fuso {0} das folhas (INOM).'.format(rotuloFuso(self.fusosVistos[0])))
        else:
            self.sridCb.setCurrentIndex(0)
            self.sugestaoLb.setText('Escolha o SRID: o fuso não sai do INOM das folhas escolhidas.')
        if semFuso:
            self.sugestaoLb.setText('{0} Sem INOM legível: {1}.'.format(self.sugestaoLb.text(), ', '.join(semFuso)))

    def criar(self):
        loteId = self.lotesCb.itemData(self.lotesCb.currentIndex())
        srid = self.sridCb.itemData(self.sridCb.currentIndex())
        mis = self.misEscolhidos()
        if not loteId:
            self.showError('Aviso', 'Escolha o lote!')
            return
        if mis is not None and not mis:
            self.showError('Aviso', 'Marque ao menos um MI, ou "Todos os MI do lote".')
            return
        if not srid:
            self.showError('Aviso', 'Escolha o SRID do banco de edição!')
            return
        nome = self.nomeLe.text().strip() or None
        if nome and not NOME_BANCO_EDICAO.match(nome):
            self.showError(
                'Aviso',
                'O nome do banco usa só minúsculas, dígitos e sublinhado, começa por letra e tem de 3 a 63 '
                'caracteres (ou fica vazio, e o servidor o compõe).'
            )
            return
        extracao = self.extracaoCb.itemData(self.extracaoCb.currentIndex())
        if not self.showQuestion(
                'Atenção',
                'Criar o banco de edição (EDGV Topo 2.0, EPSG:{0}) do lote "{1}" com {2}? O tipo de carta sai do lote, '
                'e a conversão pode levar minutos.'.format(
                    srid, self.lotesCb.currentText(),
                    'todos os MI do lote' if mis is None else '{0} MI'.format(len(mis))
                )
            ):
            return
        resposta = self.sap.criarBancoEdicao(loteId, mis, srid, nome, extracao)
        if not resposta:
            return
        dados = resposta.get('dados') if isinstance(resposta.get('dados'), dict) else {}
        self.origemId = dados.get('origem_id')
        self.contagensTb.setRowCount(0)
        self.iniciarTarefa(resposta, ler=self.sap.getBancoEdicaoJob, normalizar=jobBancoEdicao)

    def mostrarContagens(self, job):
        linhas = contagensBancoEdicao(job)
        self.contagensTb.setRowCount(0)
        for valores in linhas:
            idx = self.contagensTb.rowCount()
            self.contagensTb.insertRow(idx)
            for col, valor in enumerate(valores):
                self.contagensTb.setItem(idx, col, QtWidgets.QTableWidgetItem('' if valor is None else str(valor)))
        self.contagensTb.resizeColumnsToContents()

    def tarefaTerminou(self, job):
        super(CriarBancoEdicao, self).tarefaTerminou(job)
        if job.get('state') != 'succeeded':
            return
        self.mostrarContagens(job)
        origem = ' (origem de importação {0})'.format(self.origemId) if self.origemId else ''
        if estadoOrigemDoJob(job) == ORIGEM_COM_PERDA:
            # O conversor relatou perda: a origem não se importa até um gerente
            # aceitar a perda com motivo (decisão do chefe, 2026-12-03).
            perda = resumoPerda((job.get('_bruto') or {}).get('perda'))
            self.showError(
                'Aviso',
                'Banco de edição criado COM PERDA{0}: o conversor não levou tudo da extração.\n\n{1}\n\n'
                'A origem fica "com_perda" e não se importa até a perda ser aceita, com motivo, em '
                '"Importar Banco como Base" (botão "Aceitar perda").'.format(origem, perda or 'Sem relatório.')
            )
            return
        self.showInfo(
            'Aviso',
            'Banco de edição criado{0}. Importe-o como base em "Importar Banco como Base".'.format(origem)
        )


class ImportarBancoComoBase(DialogoVersionamento):
    # Preparo da base de edição, passo 2 (decisão do chefe, 2026-12-03): lista
    # `GET /api/versionamento/origens_importacao`, importa a escolhida por
    # `POST /api/versionamento/base {origem_importacao_id, nome}` (tarefa
    # `import` do serviço) e, no fim, mostra a base nova em "Bases
    # versionadas". A origem sem base importada pode ser excluída
    # (`DELETE /origens_importacao/:id`; o servidor recusa a que tem base).

    # O estado da origem (`pronta`, `com_perda`, `criando`, `falhou`) e se o
    # conversor relatou perda; a removida não aparece. Só a 'pronta' se importa;
    # a 'com_perda' mostra o relatório por classe e se libera por "Aceitar
    # perda", com motivo (decisão do chefe, 2026-12-03).
    COLUNAS = ['Id', 'Nome', 'Lote', 'SRID', 'Modelo', 'Criado em', 'Estado', 'Perda', 'Bases']

    def __init__(self, controller, sap):
        super(ImportarBancoComoBase, self).__init__(controller, sap)
        self.setWindowTitle('Importar Banco como Base')
        self.setMinimumWidth(820)
        self.tabela = QtWidgets.QTableWidget(0, len(self.COLUNAS), self)
        self.tabela.setHorizontalHeaderLabels(self.COLUNAS)
        self.tabela.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectionBehavior.SelectRows)
        self.tabela.setSelectionMode(QtWidgets.QAbstractItemView.SelectionMode.SingleSelection)
        self.tabela.setEditTriggers(QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers)
        self.layoutPrincipal.addWidget(self.tabela)
        self.perdaTe = QtWidgets.QPlainTextEdit(self)
        self.perdaTe.setReadOnly(True)
        self.perdaTe.setPlaceholderText('Relatório de perda do conversor da origem selecionada')
        self.perdaTe.setMaximumHeight(160)
        self.linha('Perda:', self.perdaTe)
        self.nomeLe = self.linha('Nome da base:', QtWidgets.QLineEdit(self))
        botoes = QtWidgets.QHBoxLayout()
        self.atualizarBtn = QtWidgets.QPushButton('Atualizar', self)
        self.importarBtn = QtWidgets.QPushButton('Importar como base', self)
        self.aceitarPerdaBtn = QtWidgets.QPushButton('Aceitar perda', self)
        self.excluirBtn = QtWidgets.QPushButton('Excluir origem', self)
        for botao in (self.atualizarBtn, self.importarBtn, self.aceitarPerdaBtn, self.excluirBtn):
            botoes.addWidget(botao)
        self.layoutPrincipal.addLayout(botoes)
        self.atualizarBtn.clicked.connect(self.atualizar)
        self.importarBtn.clicked.connect(self.importar)
        self.aceitarPerdaBtn.clicked.connect(self.aceitarPerda)
        self.excluirBtn.clicked.connect(self.excluir)
        self.tabela.itemSelectionChanged.connect(self.selecaoMudou)
        self.criarStatus()
        self.origens = []
        self.repositorioId = None
        self.baseDlg = None
        self.atualizar()

    @staticmethod
    def textoPerda(origem):
        if origemComPerdaPendente(origem):
            return 'pendente'
        return 'aceita' if origem.get('com_perda') else ''

    @staticmethod
    def textoBases(origem):
        bases = origem.get('bases') or []
        return ', '.join('{0} ({1})'.format(b.get('repo_id') or b.get('repositorio_id'), b.get('estado'))
                         for b in bases if isinstance(b, dict))

    def atualizar(self, *args):
        self.origens = [
            o for o in (self.sap.getOrigensImportacao() or []) if o.get('estado') != ORIGEM_REMOVIDA
        ]
        self.tabela.setRowCount(0)
        for origem in self.origens:
            idx = self.tabela.rowCount()
            self.tabela.insertRow(idx)
            valores = [origem.get('id'), origem.get('nome'), origem.get('lote_id'), origem.get('srid'),
                       origem.get('modelo'), origem.get('criado_em'), origem.get('estado'),
                       self.textoPerda(origem), self.textoBases(origem)]
            for col, valor in enumerate(valores):
                self.tabela.setItem(idx, col, QtWidgets.QTableWidgetItem('' if valor is None else str(valor)))
        self.tabela.resizeColumnsToContents()
        self.selecaoMudou()

    def selecaoMudou(self):
        origem = self.selecionada(avisar=False)
        self.importarBtn.setEnabled(bool(origem) and origem.get('estado') == ORIGEM_IMPORTAVEL)
        self.aceitarPerdaBtn.setEnabled(origemComPerdaPendente(origem))
        self.perdaTe.setPlainText(self.relatorioDePerda(origem) if origem else '')
        self.preencherNome()

    def relatorioDePerda(self, origem):
        # A lista diz só SE houve perda (`com_perda`); o relatório por classe
        # está na tarefa da origem (`GET /banco_edicao/job/:job_id`, `perda`).
        if not (origem.get('com_perda') or origemComPerdaPendente(origem)):
            return ''
        if not origem.get('job_id'):
            return 'A origem não tem tarefa registrada: o relatório não pôde ser lido.'
        try:
            job = self.sap.getBancoEdicaoJob(origem['job_id'])
        except Exception as e:
            return 'O relatório não pôde ser lido: {0}'.format(e)
        return resumoPerda((job or {}).get('perda')) or 'O servidor não mandou o relatório de perda.'

    def aceitarPerda(self):
        origem = self.selecionada()
        if not origem:
            return
        if not origemComPerdaPendente(origem):
            self.showError('Aviso', 'Só a origem "com_perda" tem perda a aceitar.')
            return
        motivo, ok = QtWidgets.QInputDialog.getMultiLineText(
            self, 'Aceitar perda',
            'Motivo para aceitar a perda da origem "{0}" (fica na auditoria):'.format(origem.get('nome') or origem['id'])
        )
        if not ok:
            return
        motivo = (motivo or '').strip()
        if len(motivo) < 3:
            self.showError('Aviso', 'O motivo é obrigatório.')
            return
        resposta = self.sap.aceitarPerdaOrigem(origem['id'], motivo)
        if not resposta:
            return
        self.showInfo('Aviso', resposta.get('message') or 'Perda aceita.')
        self.atualizar()

    def selecionada(self, avisar=True):
        linhas = self.tabela.selectionModel().selectedRows()
        if not linhas:
            if avisar:
                self.showError('Aviso', 'Selecione uma origem!')
            return None
        return self.origens[linhas[0].row()]

    def preencherNome(self):
        origem = self.selecionada(avisar=False)
        if origem and origem.get('nome'):
            self.nomeLe.setText(str(origem['nome']))

    def importar(self):
        origem = self.selecionada()
        if not origem:
            return
        if origem.get('estado') != ORIGEM_IMPORTAVEL:
            self.showError('Aviso', (
                'A origem está "{0}": aceite a perda antes de importar.' if origemComPerdaPendente(origem)
                else 'A origem está "{0}": só a origem "pronta" vira base.'
            ).format(origem.get('estado')))
            return
        nome = self.nomeLe.text().strip()
        if not nome:
            self.showError('Aviso', 'Dê um nome à base!')
            return
        if not self.showQuestion(
                'Atenção',
                'Importar a origem "{0}" como a base versionada "{1}"? A importação pode levar minutos.'.format(
                    origem.get('nome') or origem.get('id'), nome
                )
            ):
            return
        resposta = self.sap.importarBaseDeOrigem(origem['id'], nome)
        if not resposta:
            return
        dados = resposta.get('dados') if isinstance(resposta.get('dados'), dict) else {}
        self.repositorioId = (dados.get('repositorio') or {}).get('id')
        self.iniciarTarefa(resposta)

    def tarefaTerminou(self, job):
        super(ImportarBancoComoBase, self).tarefaTerminou(job)
        if job.get('state') != 'succeeded':
            return
        # O dado tipo 4 nasce na leitura da lista dos repositórios
        # (`versionamento_ctrl.reconciliar`, que fecha a tarefa terminada).
        linha = next(
            (r for r in (self.sap.getRepositoriosVersionamento() or []) if r.get('id') == self.repositorioId),
            None
        ) or {}
        dadoId = linha.get('dado_producao_id')
        self.atualizar()
        if not dadoId:
            self.showError(
                'Aviso',
                'A importação terminou, mas a base ainda não aparece como dado de produção. '
                'Confira em "Acompanhar Versionamento".'
            )
            return
        self.showInfo('Aviso', 'Base {0} cadastrada (dado de produção {1}).'.format(linha.get('repo_id'), dadoId))
        self.mostrarBase(dadoId)

    def mostrarBase(self, dadoId):
        from SAP_Gerente.widgets.mProductionData import MProductionData
        self.baseDlg = MProductionData(self.controller, getattr(self.controller, 'qgis', None), self.sap)
        # A coluna 0 guarda o id como texto: a linha se acha pelo JSON dela.
        for idx in range(self.baseDlg.tableWidget.rowCount()):
            if self.baseDlg.getRowData(idx).get('id') == dadoId:
                self.baseDlg.tableWidget.selectRow(idx)
                break
        self.baseDlg.show()

    def excluir(self):
        origem = self.selecionada()
        if not origem:
            return
        if not self.showQuestion(
                'Atenção',
                'Excluir a origem de importação "{0}"? Só a origem sem base importada pode ser excluída.'.format(
                    origem.get('nome') or origem.get('id')
                )
            ):
            return
        mensagem = self.sap.deletarOrigemImportacao(origem['id'])
        if mensagem:
            self.showInfo('Aviso', mensagem)
        self.atualizar()


# --- Conflitos do versionamento para o Gerente (obra F3 e F4, 2026-12-03) ----
#
# O Gerente não resolve o conflito do operador: vê, destrava e audita (plano
# "SAP 3.0: conflitos", seção "O Gerente"). Painel por lote, a sessão aberta só
# para ver, o histórico de decisões de uma sessão e de uma feição, a exportação
# em GeoJSON e CSV e a presença no lote como camada de memória (até a 2.5.0,
# painel e presença eram também por bloco). Toda data chega em ISO UTC e
# aparece no horário de Brasília.

COR_SESSAO_PARADA = '#f8d7da'
SITUACOES_ITEM = {'merged': 'composição automática', 'conflict': 'conflito', 'resolved': 'resolvido'}


def _novaTabela(parent, colunas):
    tabela = QtWidgets.QTableWidget(0, len(colunas), parent)
    tabela.setHorizontalHeaderLabels(colunas)
    tabela.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectionBehavior.SelectRows)
    tabela.setSelectionMode(QtWidgets.QAbstractItemView.SelectionMode.SingleSelection)
    tabela.setEditTriggers(QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers)
    tabela.horizontalHeader().setStretchLastSection(True)
    return tabela


def _preencherTabela(tabela, linhas, cor=None):
    # `cor(indice)` devolve a cor de fundo da linha, ou None.
    from qgis.PyQt import QtGui
    tabela.setRowCount(0)
    for indice, valores in enumerate(linhas):
        tabela.insertRow(indice)
        fundo = cor(indice) if cor else None
        for coluna, valor in enumerate(valores):
            item = QtWidgets.QTableWidgetItem('' if valor is None else str(valor))
            if fundo:
                item.setBackground(QtGui.QBrush(QtGui.QColor(fundo)))
            tabela.setItem(indice, coluna, item)
    tabela.resizeColumnsToContents()


CAMPOS_ESPECIAIS = {'$geometry': 'Geometria', '$feature': 'Feição'}


def _textoConflito(conflito):
    # "Campo: tipo em português (detalhe do motivo)": o tipo é o `kind` do
    # serviço; o detalhe é o resto do `reason` depois do primeiro ':' (lado,
    # código e texto da GEOS na geometria inválida, o lado no sentido).
    conflito = conflito if isinstance(conflito, dict) else {}
    campo = CAMPOS_ESPECIAIS.get(conflito.get('field'), conflito.get('field') or 'Feição')
    texto = '{0}: {1}'.format(campo, rotuloTipoConflito(tipoDoConflito(conflito)))
    motivo = str(conflito.get('reason') or '')
    if ':' in motivo:
        texto += ' ({0})'.format(motivo.split(':', 1)[1])
    return texto


def _propriedades(estado):
    # O estado de uma feição no serviço é `{properties, geometry}`; o estado
    # plano (só campos) também se lê.
    if not isinstance(estado, dict):
        return None
    if 'properties' in estado or 'geometry' in estado:
        campos = dict(estado.get('properties') or {})
        if estado.get('geometry') is not None:
            campos['$geometry'] = estado.get('geometry')
        return campos
    return dict(estado)


def _valorCurto(valor, teto=80):
    import json
    if valor is None:
        return '(nulo)'
    texto = valor if isinstance(valor, str) else json.dumps(valor, ensure_ascii=False, sort_keys=True)
    return texto if len(texto) <= teto else texto[:teto - 3] + '...'


def localizarSessao(sap, sessaoId, candidatos):
    # O repositório onde a sessão MORA: o clone, no pull; o pai, no merge.
    # Cada candidato é tentado pela leitura da sessão no repasse.
    erros = []
    for repo in [c for c in candidatos if c]:
        try:
            sap.getSessaoVersionamento(repo, sessaoId)
            return repo
        except Exception as e:
            erros.append('{0}: {1}'.format(repo, e))
    raise Exception('A sessão {0} não foi achada no serviço ({1}).'.format(
        sessaoId, '; '.join(erros) or 'sem repositório para procurar'))


def _flagSomenteLeitura(classe):
    # O nome do parâmetro só leitura da tela de conflito do SAP Operador, se
    # a cópia em `modules/versionamento/` tiver um.
    import inspect
    try:
        parametros = inspect.signature(classe.__init__).parameters
    except (TypeError, ValueError):
        return None
    for nome in ('somenteLeitura', 'somente_leitura', 'readOnly', 'read_only'):
        if nome in parametros:
            return nome
    return None


def abrirSessaoSoParaVer(parent, sap, sessaoId, candidatos, atividadeId=None):
    # A mesma tela do Operador com as decisões desligadas, se a cópia do módulo
    # comum a oferecer; senão, o visualizador só leitura deste arquivo.
    repo = localizarSessao(sap, sessaoId, candidatos)
    dialogo = None
    try:
        from SAP_Gerente.modules.versionamento import client as clienteVersionamento
        from SAP_Gerente.modules.versionamento import painel
        flag = _flagSomenteLeitura(painel.ConflictDialog)
    except Exception:
        flag = None
    if flag:
        # Construtor real (SAP_Operador `conflitos/dialogo.py`, servido por
        # `painel.__getattr__`): `(parent, resolver, payload=None,
        # retryLabel=..., iface=None, somenteLeitura=False)`; o `iface` liga
        # o mapa da tela.
        import inspect
        import qgis.utils
        argumentos = {flag: True}
        try:
            if 'iface' in inspect.signature(painel.ConflictDialog.__init__).parameters:
                argumentos['iface'] = qgis.utils.iface
        except (TypeError, ValueError):
            pass
        cliente = clienteVersionamento.Client(
            clienteVersionamento.service_base(sap.getServer()), token=sap.getToken)
        dialogo = painel.ConflictDialog(
            parent, painel.SessionResolver(cliente, repo, sessaoId), **argumentos)
    else:
        dialogo = SessaoSomenteLeitura(sap, repo, sessaoId, atividadeId, parent)
    parent.ultimoDialogo = dialogo
    dialogo.exec()
    return dialogo


def decisoesDaSessao(sap, sessaoId, repoId=None, atividadeId=None):
    # `(decisões, truncada, repo_id)`, com os estados (`?estados=1`). A
    # sessão da atividade pelo SAP (`atividade/:id/sessao/decisoes`, a sessão
    # PENDENTE dela, que diz o `repo_id` onde mora); a que não é de atividade
    # (a integração do lote na base), ou a que o SAP já não tem como
    # pendente, pelo repasse. Nos dois o SAP põe `nome` ao lado do login.
    if atividadeId:
        resposta = sap.getDecisoesAtividade(atividadeId, estados=True)
        if isinstance(resposta, dict):
            return decisoesDaResposta(resposta) + (resposta.get('repo_id') or repoId,)
    if not repoId:
        raise Exception('Sem o repositório da sessão {0}, o histórico não se lê.'.format(sessaoId))
    return decisoesDaResposta(sap.getDecisoesSessao(repoId, sessaoId, estados=True)) + (repoId,)


def mostrarHistorico(parent, titulo, historico, sap=None, repoId=None):
    # `historico` é `(decisões, truncada)` ou `(decisões, truncada, repo_id)`;
    # o `sap` e o repositório servem ao "Ver no mapa" (o SRID da classe).
    decisoes, truncada = historico[0], historico[1]
    if len(historico) > 2 and historico[2]:
        repoId = historico[2]
    dialogo = HistoricoDecisoes(titulo, decisoes, parent, truncada, sap=sap, repoId=repoId)
    parent.ultimoDialogo = dialogo
    dialogo.exec()
    return dialogo


# Os quatro estados de uma decisão (`?estados=1`), na ordem das colunas e com
# a cor da banda no mapa. "Minha" e "Outra" do ponto de vista de quem decidiu,
# como na tela de conflito do Operador: `ours` é o repositório da sessão
# (destino), `theirs` o que chegou (origem).
LADOS_DECISAO = (
    ('base', 'Original', '#7f7f7f'),
    ('ours', 'Minha (destino)', '#1f5fbf'),
    ('theirs', 'Outra (origem)', '#d9822b'),
    ('result', 'Resultado', '#2e8b3a'),
)
COR_DIFERENCA = '#fff3cd'


def _geometriaDoGeoJson(geometria):
    # GeoJSON -> QgsGeometry (pelo OGR, como a camada de presença); None se
    # não houver ou não se ler.
    import json
    from osgeo import ogr
    from qgis.core import QgsGeometry
    if not isinstance(geometria, dict) or not geometria.get('type'):
        return None
    ogrGeom = ogr.CreateGeometryFromJson(json.dumps(geometria))
    if ogrGeom is None:
        return None
    convertida = QgsGeometry.fromWkt(ogrGeom.ExportToIsoWkt())
    return None if convertida.isNull() else convertida


def camposLadoALado(estados):
    # `estados`: os quatro `{id, properties, geometry}` (ou None) na ordem de
    # LADOS_DECISAO. Devolve `[(campo, [4 textos], [4 difere])]`: difere é o
    # valor que não bate com o Original (ou o lado que existe quando o
    # Original não existe).
    import json
    props = [_propriedades(e) for e in estados]
    campos = []
    for estado in props:
        for nome in (estado or {}):
            if nome not in campos:
                campos.append(nome)
    if '$geometry' in campos:
        campos.remove('$geometry')
        campos.append('$geometry')

    def chave(estado, nome):
        if estado is None:
            return ('ausente',)
        return ('valor', json.dumps(estado.get(nome), sort_keys=True, ensure_ascii=False))
    linhas = []
    for nome in campos:
        textos = [('(feição ausente)' if estado is None else _valorCurto(estado.get(nome))) for estado in props]
        original = chave(props[0], nome)
        difere = [False] + [chave(estado, nome) != original for estado in props[1:]]
        linhas.append(('Geometria' if nome == '$geometry' else nome, textos, difere))
    return linhas


class HistoricoDecisoes(QtWidgets.QDialog):
    # O histórico append-only do serviço: quem, quando (Brasília), a escolha,
    # a justificativa, a renumeração de "ficar com as duas" e os tipos de
    # conflito decididos; embaixo, na linha escolhida, os campos lado a lado
    # (Original, Minha, Outra, Resultado, com a diferença ao Original
    # destacada), os conflitos, a revisão que publicou a decisão e de onde ela
    # veio, e "Ver no mapa" com as geometrias em bandas temporárias (do SRID
    # da classe para o CRS do projeto). Os estados vêm com `?estados=1`; o
    # lado nulo é o que não existe ou não está mais no repositório.

    COLUNAS = ['Classe', 'Feição', 'Quem', 'Quando (Brasília)', 'Escolha', 'Justificativa', 'Renumerada',
               'Conflito']

    def __init__(self, titulo, decisoes, parent=None, truncada=False, sap=None, repoId=None):
        super(HistoricoDecisoes, self).__init__(parent)
        self.setWindowTitle(titulo)
        self.setObjectName('historicoDecisoes')
        self.resize(1040, 680)
        self.decisoes = list(decisoes or [])
        self.truncada = bool(truncada)
        self.sap = sap
        self.repoId = repoId
        self.srids = None
        self.bandas = []
        self.linhas = [linhaDecisao(d) for d in self.decisoes]
        layout = QtWidgets.QVBoxLayout(self)
        texto = ('{0} decisão(ões) registrada(s).'.format(len(self.linhas)) if self.linhas
                 else 'Nenhuma decisão registrada.')
        if self.truncada:
            texto += ' Lista truncada pelo serviço: há decisões mais novas que não vieram.'
        self.resumoLb = QtWidgets.QLabel(texto, self)
        self.resumoLb.setWordWrap(True)
        if self.truncada:
            self.resumoLb.setStyleSheet('color: #a23434;')
        layout.addWidget(self.resumoLb)
        self.tabela = _novaTabela(self, self.COLUNAS)
        _preencherTabela(self.tabela, [
            [l['classe'], l['feicao'], l['quem'], l['quando'], l['escolha'], l['justificativa'], l['renumerada'],
             l['tipos']]
            for l in self.linhas
        ])
        self.tabela.itemSelectionChanged.connect(self.detalhar)
        layout.addWidget(self.tabela, 2)
        self.camposTb = _novaTabela(self, ['Campo'] + [rotulo for _, rotulo, _ in LADOS_DECISAO])
        layout.addWidget(self.camposTb, 2)
        self.detalhesTe = QtWidgets.QPlainTextEdit(self)
        self.detalhesTe.setReadOnly(True)
        layout.addWidget(self.detalhesTe, 1)
        botoes = QtWidgets.QHBoxLayout()
        self.verNoMapaBtn = QtWidgets.QPushButton('Ver no mapa', self)
        self.verNoMapaBtn.setEnabled(False)
        self.verNoMapaBtn.clicked.connect(self.verNoMapa)
        self.limparMapaBtn = QtWidgets.QPushButton('Limpar o mapa', self)
        self.limparMapaBtn.clicked.connect(self.limparBandas)
        fechar = QtWidgets.QPushButton('Fechar', self)
        fechar.clicked.connect(self.reject)
        for botao in (self.verNoMapaBtn, self.limparMapaBtn, fechar):
            botoes.addWidget(botao)
        layout.addLayout(botoes)
        self.finished.connect(self.limparBandas)

    def estados(self, decisao):
        return [decisao.get(chave) if isinstance(decisao.get(chave), dict) else None
                for chave, _, _ in LADOS_DECISAO]

    def preencherCampos(self, decisao):
        cor = QtGui.QColor(COR_DIFERENCA)
        linhas = camposLadoALado(self.estados(decisao))
        _preencherTabela(self.camposTb, [[campo] + textos for campo, textos, _ in linhas])
        for i, (_, _, difere) in enumerate(linhas):
            for j, marcada in enumerate(difere):
                item = self.camposTb.item(i, j + 1)
                if marcada and item is not None:
                    item.setBackground(cor)
        temGeometria = any(isinstance(e, dict) and e.get('geometry') for e in self.estados(decisao))
        self.verNoMapaBtn.setEnabled(bool(temGeometria))
        return linhas

    def sridDaClasse(self, classe):
        if self.srids is None:
            if self.sap is None or not self.repoId:
                raise Exception('Sem o repositório da sessão, o SRID da classe não se lê.')
            self.srids = self.sap.getSridsDatasets(self.repoId) or {}
        srid = self.srids.get(classe)
        if not srid:
            raise Exception('O repositório {0} não informa o SRID da classe {1}.'.format(self.repoId, classe))
        return int(srid)

    def limparBandas(self, *args):
        for banda in self.bandas:
            try:
                banda.reset()
                cena = banda.scene()
                if cena is not None:
                    cena.removeItem(banda)
            except RuntimeError:
                pass
        self.bandas = []

    def verNoMapa(self):
        # Uma banda por lado com geometria, na cor do lado; o mapa se ajusta
        # à extensão delas. Temporárias: saem ao fechar o histórico.
        import qgis.utils
        from qgis.core import (QgsCoordinateReferenceSystem, QgsCoordinateTransform, QgsProject,
                               QgsRectangle)
        from qgis.gui import QgsRubberBand
        linha = self.tabela.currentRow()
        if linha < 0 or linha >= len(self.decisoes):
            return
        decisao = self.decisoes[linha]
        try:
            srid = self.sridDaClasse(decisao.get('dataset'))
        except Exception as e:
            QtWidgets.QMessageBox.warning(self, 'Aviso', str(e))
            return
        canvas = qgis.utils.iface.mapCanvas()
        destino = QgsProject.instance().crs()
        if not destino.isValid():
            destino = canvas.mapSettings().destinationCrs()
        transformacao = QgsCoordinateTransform(
            QgsCoordinateReferenceSystem('EPSG:{0}'.format(srid)), destino, QgsProject.instance())
        self.limparBandas()
        extensao = QgsRectangle()
        for (chave, rotulo, corTexto), estado in zip(LADOS_DECISAO, self.estados(decisao)):
            geometria = _geometriaDoGeoJson((estado or {}).get('geometry'))
            if geometria is None:
                continue
            geometria.transform(transformacao)
            banda = QgsRubberBand(canvas, geometria.type())
            cor = QtGui.QColor(corTexto)
            banda.setStrokeColor(cor)
            preenchimento = QtGui.QColor(cor)
            preenchimento.setAlpha(50)
            banda.setFillColor(preenchimento)
            banda.setWidth(3 if chave == 'result' else 2)
            banda.setToGeometry(geometria, None)
            banda.setToolTip(rotulo)
            self.bandas.append(banda)
            extensao.combineExtentWith(geometria.boundingBox())
        if not self.bandas:
            QtWidgets.QMessageBox.information(self, 'Aviso', 'Nenhum lado desta decisão tem geometria.')
            return
        if not extensao.isEmpty():
            extensao.scale(1.2)
            canvas.setExtent(extensao)
        canvas.refresh()

    def detalhar(self):
        linha = self.tabela.currentRow()
        if linha < 0 or linha >= len(self.decisoes):
            return
        decisao = self.decisoes[linha]
        self.preencherCampos(decisao)
        partes = ['Conflito: ' + _textoConflito(c) for c in decisao.get('conflicts') or []]
        if not any(self.estados(decisao)):
            partes.append('O serviço não mandou os estados desta decisão.')
        partes.append('Publicada na revisão {0}.'.format(decisao['revision']) if decisao.get('revision')
                      else 'Ainda não publicada: a sessão não foi aplicada.')
        if decisao.get('received_from'):
            partes.append('Recebida de {0}.'.format(decisao['received_from']))
        if decisao.get('nome') and decisao.get('actor'):
            partes.append('Login de quem decidiu: {0}.'.format(decisao['actor']))
        partes.append('Decisão {0}, sessão {1}.'.format(decisao.get('id') or '?', decisao.get('session_id') or '?'))
        self.detalhesTe.setPlainText('\n'.join(partes))


class SessaoSomenteLeitura(QtWidgets.QDialog):
    # Os itens e os campos de uma sessão, sem nenhum botão de decisão: o
    # gerente entende o caso antes de cobrar ou redistribuir. Lê só pelo
    # repasse (`GET .../sessions/:sid/items`); nada aqui grava.

    COLUNAS = ['Feição', 'Classe', 'Situação', 'Revisado']

    def __init__(self, sap, repoId, sessaoId, atividadeId=None, parent=None):
        super(SessaoSomenteLeitura, self).__init__(parent)
        self.sap = sap
        self.repoId = repoId
        self.sessaoId = sessaoId
        self.atividadeId = atividadeId
        self.itens = []
        self.cursor = None
        self.proximo = None
        self.ultimoDialogo = None
        self.setWindowTitle('Sessão {0} (só para ver)'.format(sessaoId))
        self.setObjectName('sessaoSomenteLeitura')
        self.resize(980, 680)
        layout = QtWidgets.QVBoxLayout(self)
        intro = QtWidgets.QLabel(
            'Sessão {0} no repositório {1}, aberta só para ver: nenhuma decisão se grava daqui. '
            'Quem resolve é o operador da atividade.'.format(sessaoId, repoId), self)
        intro.setWordWrap(True)
        layout.addWidget(intro)
        self.soPendentesCkb = QtWidgets.QCheckBox('Só conflitos pendentes', self)
        self.soPendentesCkb.setChecked(True)
        self.soPendentesCkb.toggled.connect(lambda *_: self.carregar(None))
        layout.addWidget(self.soPendentesCkb)
        self.itensTb = _novaTabela(self, self.COLUNAS)
        self.itensTb.itemSelectionChanged.connect(self.detalhar)
        layout.addWidget(self.itensTb, 2)
        self.camposTb = _novaTabela(self, ['Campo', 'Original', 'Destino', 'Origem', 'Resultado'])
        layout.addWidget(self.camposTb, 2)
        self.detalhesTe = QtWidgets.QPlainTextEdit(self)
        self.detalhesTe.setReadOnly(True)
        self.detalhesTe.setMaximumHeight(110)
        layout.addWidget(self.detalhesTe)
        self.resumoLb = QtWidgets.QLabel('', self)
        self.resumoLb.setWordWrap(True)
        layout.addWidget(self.resumoLb)
        botoes = QtWidgets.QHBoxLayout()
        self.proximaBtn = QtWidgets.QPushButton('Próxima página', self)
        self.historicoSessaoBtn = QtWidgets.QPushButton('Histórico de decisões da sessão', self)
        self.historicoFeicaoBtn = QtWidgets.QPushButton('Histórico da feição', self)
        self.fecharBtn = QtWidgets.QPushButton('Fechar', self)
        for botao in (self.proximaBtn, self.historicoSessaoBtn, self.historicoFeicaoBtn, self.fecharBtn):
            botoes.addWidget(botao)
        layout.addLayout(botoes)
        self.proximaBtn.clicked.connect(lambda: self.carregar(self.proximo))
        self.historicoSessaoBtn.clicked.connect(self.historicoSessao)
        self.historicoFeicaoBtn.clicked.connect(self.historicoFeicao)
        self.fecharBtn.clicked.connect(self.reject)
        self.carregar(None)

    def avisar(self, texto, erro=False):
        self.resumoLb.setText(texto)
        self.resumoLb.setStyleSheet('color: #a23434;' if erro else '')

    def carregar(self, cursor=None):
        try:
            resposta = self.sap.getItensSessaoVersionamento(
                self.repoId, self.sessaoId, self.soPendentesCkb.isChecked(), cursor) or {}
        except Exception as e:
            self.avisar('Itens da sessão não lidos: {0}'.format(e), True)
            return
        self.cursor = cursor
        self.proximo = resposta.get('next')
        self.itens = [i for i in (resposta.get('items') or []) if isinstance(i, dict)]
        linhas = []
        for item in self.itens:
            situacao = SITUACOES_ITEM.get(item.get('status'), item.get('status') or '')
            if item.get('conflicts'):
                situacao += ': ' + '; '.join(_textoConflito(c) for c in item['conflicts'])
            revisao = item.get('review') if isinstance(item.get('review'), dict) else {}
            linhas.append([item.get('feature_id'), item.get('dataset'), situacao,
                           'sim' if revisao.get('reviewed') else 'não'])
        _preencherTabela(self.itensTb, linhas)
        self.camposTb.setRowCount(0)
        self.detalhesTe.clear()
        pendentes = (resposta.get('counts') or {}).get('conflict', 0)
        self.avisar('{0} item(ns) na página; {1} conflito(s) pendente(s) na sessão.'.format(len(self.itens), pendentes))
        self.proximaBtn.setEnabled(self.proximo is not None)

    def atual(self, avisar=True):
        linha = self.itensTb.currentRow()
        if linha < 0 or linha >= len(self.itens):
            if avisar:
                self.avisar('Selecione um item da sessão.', True)
            return None
        return self.itens[linha]

    def detalhar(self):
        item = self.atual(avisar=False)
        if item is None:
            return
        rotulos = ['Campo', 'Original', rotuloLadoDaEdicao(item.get('ours_meta'), 'ours'),
                   rotuloLadoDaEdicao(item.get('theirs_meta'), 'theirs'), 'Resultado']
        self.camposTb.setHorizontalHeaderLabels(rotulos)
        estados = [_propriedades(item.get(chave)) for chave in ('base', 'ours', 'theirs', 'result')]
        campos = []
        for estado in estados:
            for nome in (estado or {}):
                if nome not in campos:
                    campos.append(nome)
        linhas = []
        for nome in campos:
            valores = [('(feição ausente)' if estado is None else _valorCurto(estado.get(nome))) for estado in estados]
            if item.get('status') == 'conflict' and estados[3] is None:
                valores[3] = '(a decidir)'
            linhas.append(['Geometria' if nome == '$geometry' else nome] + valores)
        _preencherTabela(self.camposTb, linhas)
        partes = ['Conflito: ' + _textoConflito(c) for c in item.get('conflicts') or []]
        revisao = item.get('review') if isinstance(item.get('review'), dict) else None
        if revisao and revisao.get('reviewed'):
            partes.append('Revisado por {0} em {1}{2}'.format(
                revisao.get('nome') or revisao.get('by') or '?', horaBrasilia(revisao.get('at')),
                ': ' + revisao['note'] if revisao.get('note') else ''))
        elif revisao and revisao.get('note'):
            partes.append('Nota (não revisado): {0}'.format(revisao['note']))
        else:
            partes.append('Não revisado.')
        self.detalhesTe.setPlainText('\n'.join(partes))

    def historicoSessao(self):
        try:
            historico = decisoesDaSessao(self.sap, self.sessaoId, self.repoId, self.atividadeId)
        except Exception as e:
            self.avisar('Histórico da sessão não lido: {0}'.format(e), True)
            return
        mostrarHistorico(self, 'Histórico de decisões da sessão {0}'.format(self.sessaoId), historico,
                         self.sap, self.repoId)

    def historicoFeicao(self):
        item = self.atual()
        if item is None:
            return
        try:
            historico = decisoesDaResposta(self.sap.getDecisoesFeicao(
                self.repoId, item.get('dataset'), item.get('feature_id'), estados=True))
        except Exception as e:
            self.avisar('Histórico da feição não lido: {0}'.format(e), True)
            return
        mostrarHistorico(self, 'Histórico de decisões da feição {0} ({1})'.format(
            item.get('feature_id'), item.get('dataset')), historico, self.sap, self.repoId)


def camadaPresenca(rotuloLote, colecao):
    # A presença no lote (decisão do chefe de 2026-12-03: camada de contexto
    # simples; era por bloco até a 2.5.0): as UTs com clone vivo e salvamento
    # não integrado, em memória, com o nome do operador no rótulo. Reaberta,
    # substitui a anterior.
    import json
    from osgeo import ogr
    from qgis.core import (QgsFeature, QgsGeometry, QgsPalLayerSettings, QgsProject, QgsVectorLayer,
                           QgsVectorLayerSimpleLabeling)
    nome = 'Presença no lote {0}'.format(rotuloLote)
    camada = QgsVectorLayer(
        'MultiPolygon?crs=EPSG:4326&field=ut_id:integer&field=operador:string(255)'
        '&field=atividade_id:integer&field=n_salvamentos:integer'
        '&field=ultimo_salvamento:string(20)&field=ultimo_salvamento_utc:string(40)'
        '&field=operador_login:string(255)&field=repo_id:string(255)',
        nome, 'memory'
    )

    def inteiro(valor):
        try:
            return int(valor) if valor is not None else None
        except (TypeError, ValueError):
            return None

    feicoes = []
    for bruta in (colecao or {}).get('features') or []:
        if not isinstance(bruta, dict) or not bruta.get('geometry'):
            continue
        ogrGeom = ogr.CreateGeometryFromJson(json.dumps(bruta['geometry']))
        if ogrGeom is None:
            continue
        geometria = QgsGeometry.fromWkt(ogrGeom.ExportToIsoWkt())
        if geometria.isNull():
            continue
        if not geometria.isMultipart():
            geometria.convertToMultiType()
        props = bruta.get('properties') or {}
        feicao = QgsFeature(camada.fields())
        feicao.setGeometry(geometria)
        feicao.setAttributes([
            inteiro(props.get('ut_id')), nomeOperador(props), inteiro(props.get('atividade_id')),
            inteiro(props.get('n_salvamentos')), horaBrasilia(props.get('ultimo_salvamento')),
            props.get('ultimo_salvamento'), props.get('operador_login'), props.get('repo_id')
        ])
        feicoes.append(feicao)
    camada.dataProvider().addFeatures(feicoes)
    camada.updateExtents()
    try:
        from qgis.PyQt import QtGui
        simbolo = camada.renderer().symbol()
        simbolo.setColor(QtGui.QColor(230, 120, 30))
        camada.setOpacity(0.5)
        rotulo = QgsPalLayerSettings()
        rotulo.fieldName = 'operador'
        camada.setLabeling(QgsVectorLayerSimpleLabeling(rotulo))
        camada.setLabelsEnabled(True)
    except Exception:
        pass
    projeto = QgsProject.instance()
    for antiga in projeto.mapLayersByName(nome):
        projeto.removeMapLayer(antiga.id())
    projeto.addMapLayer(camada)
    return camada


class ConflitosVersionamento(DialogoVersionamento):
    # Painel de conflitos do lote (2.6.0; até a 2.5.0 o nível era escolhido
    # entre bloco e lote), com a contagem por tipo, por operador e a idade da
    # sessão mais velha, e as sessões abertas da mais velha para a mais nova; a
    # parada há mais de IDADE_ALERTA_DIAS sai destacada (é ela que trava a
    # integração).

    COLUNAS_SESSOES = ['Sessão', 'Operador', 'Atividade', 'Repositório', 'Aberta em (Brasília)', 'Idade',
                       'Conflitos', 'Tipos']

    NIVEL = 'lote'

    def __init__(self, controller, sap, alvoId=None):
        super(ConflitosVersionamento, self).__init__(controller, sap)
        self.setWindowTitle('Conflitos do Versionamento')
        self.setMinimumWidth(900)
        self.ultimoDialogo = None
        self.resumo = {'sessoes': []}
        self.alvoCb = self.linha('Lote:', QtWidgets.QComboBox(self))
        self.resumoLb = QtWidgets.QLabel('', self)
        self.resumoLb.setWordWrap(True)
        self.layoutPrincipal.addWidget(self.resumoLb)
        contagens = QtWidgets.QHBoxLayout()
        self.tiposTb = _novaTabela(self, ['Tipo', 'Conflitos'])
        self.operadoresTb = _novaTabela(self, ['Operador', 'Sessões', 'Conflitos'])
        contagens.addWidget(self.tiposTb)
        contagens.addWidget(self.operadoresTb)
        self.layoutPrincipal.addLayout(contagens)
        self.sessoesTb = _novaTabela(self, self.COLUNAS_SESSOES)
        self.layoutPrincipal.addWidget(self.sessoesTb, 2)
        botoes = QtWidgets.QHBoxLayout()
        self.atualizarBtn = QtWidgets.QPushButton('Atualizar', self)
        self.verSessaoBtn = QtWidgets.QPushButton('Abrir sessão só para ver', self)
        self.historicoBtn = QtWidgets.QPushButton('Histórico de decisões', self)
        self.presencaBtn = QtWidgets.QPushButton('Presença no lote', self)
        for botao in (self.atualizarBtn, self.verSessaoBtn, self.historicoBtn, self.presencaBtn):
            botoes.addWidget(botao)
        self.layoutPrincipal.addLayout(botoes)
        exportar = QtWidgets.QHBoxLayout()
        self.formatoCb = QtWidgets.QComboBox(self)
        self.formatoCb.addItem('GeoJSON', 'geojson')
        self.formatoCb.addItem('CSV', 'csv')
        self.exportarBtn = QtWidgets.QPushButton('Exportar conflitos', self)
        exportar.addWidget(QtWidgets.QLabel('Formato:', self))
        exportar.addWidget(self.formatoCb)
        exportar.addWidget(self.exportarBtn, 1)
        self.layoutPrincipal.addLayout(exportar)
        self.criarStatus()
        self.atualizarBtn.clicked.connect(self.atualizar)
        self.verSessaoBtn.clicked.connect(self.verSessao)
        self.historicoBtn.clicked.connect(self.historico)
        self.presencaBtn.clicked.connect(self.presenca)
        self.exportarBtn.clicked.connect(self.exportar)
        self.carregarAlvos()
        if alvoId is not None and self.alvoCb.findData(alvoId) >= 0:
            self.alvoCb.setCurrentIndex(self.alvoCb.findData(alvoId))
        self.alvoCb.currentIndexChanged.connect(self.atualizar)
        self.atualizar()

    def nivel(self):
        # O nível das rotas de conflito (`versionamento/lote/:id/...`).
        return self.NIVEL

    def alvo(self):
        return self.alvoCb.itemData(self.alvoCb.currentIndex())

    def carregarAlvos(self):
        self.alvoCb.blockSignals(True)
        self.alvoCb.clear()
        for alvo in sorted(self.sap.getLots() or [], key=lambda a: str(a.get('nome'))):
            self.alvoCb.addItem(alvo['nome'], alvo['id'])
        self.alvoCb.blockSignals(False)

    def atualizar(self, *args):
        alvo = self.alvo()
        self.resumo = {'sessoes': []}
        if alvo is None:
            self.statusLb.setText('Escolha o lote.')
            self.preencher()
            return
        try:
            self.resumo = resumoConflitos(self.sap.getConflitosNivel(self.nivel(), alvo))
            self.statusLb.setText('')
        except Exception as e:
            self.statusLb.setText('Conflitos não lidos: {0}'.format(e))
        self.preencher()

    def preencher(self):
        resumo = self.resumo
        sessoes = resumo.get('sessoes') or []
        paradas = [s for s in sessoes if s.get('parada')]
        if resumo.get('total') is None:
            self.resumoLb.setText('')
        else:
            texto = ('{0} conflito(s) pendente(s) em {1} sessão(ões) aberta(s); a mais velha tem {2}; '
                     '{3} parada(s) há mais de {4} dias.'.format(
                         resumo.get('total', 0), len(sessoes),
                         rotuloIdade(resumo.get('mais_velha')) or 'idade desconhecida',
                         len(paradas), IDADE_ALERTA_DIAS))
            if resumo.get('truncadas'):
                # O servidor lê até um teto de itens por sessão: a contagem
                # por tipo dessas sessões é parcial.
                texto += ' Contagem por tipo parcial (lista truncada) em: {0}.'.format(
                    ', '.join(str(s) for s in resumo['truncadas']))
            self.resumoLb.setText(texto)
        _preencherTabela(self.tiposTb, [[t, n] for t, n in resumo.get('por_tipo') or []])
        _preencherTabela(self.operadoresTb, [[nome, s, c] for nome, s, c in resumo.get('por_operador') or []])
        _preencherTabela(self.sessoesTb, [
            [s.get('sessao_id'), s.get('operador_rotulo'), s.get('atividade_id'), s.get('repo_id'),
             horaBrasilia(s.get('aberta_em')),
             rotuloIdade(s.get('idade')) + (' (parada)' if s.get('parada') else ''),
             '{0}{1}'.format(s.get('conflitos'), ' (lista truncada)' if s.get('truncado') else ''),
             ', '.join('{0}: {1}'.format(t, n) for t, n in s.get('tipos') or [])]
            for s in sessoes
        ], cor=lambda i: COR_SESSAO_PARADA if sessoes[i].get('parada') else None)

    def sessaoSelecionada(self):
        linhas = self.sessoesTb.selectionModel().selectedRows()
        sessoes = self.resumo.get('sessoes') or []
        if not linhas or linhas[0].row() >= len(sessoes):
            self.showError('Aviso', 'Selecione uma sessão!')
            return None
        return sessoes[linhas[0].row()]

    def verSessao(self):
        sessao = self.sessaoSelecionada()
        if not sessao:
            return
        try:
            abrirSessaoSoParaVer(self, self.sap, sessao['sessao_id'],
                                 [sessao.get('repo_id'), sessao.get('repo_id_pai')], sessao.get('atividade_id'))
        except Exception as e:
            self.showError('Aviso', str(e))

    def historico(self):
        sessao = self.sessaoSelecionada()
        if not sessao:
            return
        try:
            historico = decisoesDaSessao(self.sap, sessao['sessao_id'], sessao.get('repo_id'),
                                         sessao.get('atividade_id'))
        except Exception as e:
            self.showError('Aviso', 'Histórico da sessão não lido: {0}'.format(e))
            return
        mostrarHistorico(self, 'Histórico de decisões da sessão {0}'.format(sessao['sessao_id']), historico,
                         self.sap, sessao.get('repo_id'))

    def exportar(self):
        alvo = self.alvo()
        if alvo is None:
            self.showError('Aviso', 'Escolha o lote.')
            return
        formato = self.formatoCb.itemData(self.formatoCb.currentIndex())
        sugestao = 'conflitos_{0}_{1}.{2}'.format(self.nivel(), alvo, formato)
        filtro = 'GeoJSON (*.geojson)' if formato == 'geojson' else 'CSV (*.csv)'
        caminho = QtWidgets.QFileDialog.getSaveFileName(self, 'Exportar conflitos', sugestao, filtro)[0]
        if not caminho:
            return
        if not caminho.lower().endswith('.' + formato):
            caminho += '.' + formato
        try:
            tamanho = self.sap.exportarConflitos(self.nivel(), alvo, formato, caminho)
        except Exception as e:
            self.showError('Aviso', 'A exportação falhou: {0}'.format(e))
            return
        self.ultimaExportacao = caminho
        self.showInfo('Aviso', 'Conflitos exportados em {0} ({1} bytes).'.format(caminho, tamanho))

    def presenca(self):
        if self.alvo() is None:
            self.showError('Aviso', 'Escolha o lote.')
            return
        try:
            colecao = self.sap.getPresencaLote(self.alvo())
        except Exception as e:
            self.showError('Aviso', 'Presença no lote não lida: {0}'.format(e))
            return
        # `nao_lidos`: clones que o serviço não respondeu, fora da camada.
        naoLidos = int((colecao or {}).get('nao_lidos') or 0)
        avisoNaoLidos = (' {0} clone(s) não lido(s) pelo serviço ficaram de fora.'.format(naoLidos)
                         if naoLidos else '')
        if not (colecao or {}).get('features'):
            self.showInfo('Aviso', 'Nenhuma unidade de trabalho do lote com edição não integrada.' + avisoNaoLidos)
            return
        self.camadaPresenca = camadaPresenca(self.alvoCb.currentText(), colecao)
        self.statusLb.setText('Camada "{0}" com {1} unidade(s) de trabalho.{2}'.format(
            self.camadaPresenca.name(), self.camadaPresenca.featureCount(), avisoNaoLidos))
