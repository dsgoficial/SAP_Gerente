# -*- coding: utf-8 -*-
import os
import datetime
import logging

from qgis.PyQt import QtCore, QtGui, QtWidgets
from qgis import core
from qgis.utils import iface

from SAP_Gerente.modules.sap.wizard import novoLoteRapidoState as W
from SAP_Gerente.modules.sap.wizard.novoLoteProcesso import NovoLoteProcesso, Pedido
from SAP_Gerente.widgets.testDatabase import TestDatabase

logger = logging.getLogger(__name__)

NOVO = 'novo'  # valor do combo de projeto para "criar um novo"



class NovoLoteRapido(QtWidgets.QDockWidget):
    """Cadastro de um lote novo em uma tela só.

    O gerente informa os produtos (lista de MI, digitada ou puxada das feições selecionadas no
    QGIS, e daí sai a escala), a linha de produção, o banco de edição e o EPSG das unidades de
    trabalho; quando o SAP ainda não tem projeto, o projeto novo leva o nome do lote. O resto (bloco,
    perfis, etapas, produtos, unidades de trabalho em 1/9 da folha e atividades) usa padrões, que
    ficam em "Opções avançadas". `NovoLoteProcesso` faz a criação; se algum passo falhar,
    "Tentar de novo" continua dele, sem repetir o que já foi criado.

    Fica ancorado à direita e não é modal, como as demais ferramentas do painel.
    """

    def __init__(self, controller, qgis, sap, parent=None):
        super(NovoLoteRapido, self).__init__(parent)
        self.controller = controller
        self.qgis = qgis
        self.sap = sap
        self.processo = None
        self.analise = W.analisaIndices('')
        self.lotes = []
        self.nomeEditado = False
        self.abreviacaoEditada = False
        self.bancoDoModelo = {}

        self.setWindowTitle('Novo Lote (rápido)')
        self.setupUi()
        self.loadDomains()
        self.onIndicesChanged()
        self.qgis.addDockWidget(self)

    # ---- interface ----------------------------------------------------------

    def setupUi(self):
        root = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(root)

        intro = QtWidgets.QLabel(
            'Informe as folhas e a linha de produção. A escala sai do MI; o resto usa padrões que '
            'você pode mudar em "Opções avançadas".')
        intro.setWordWrap(True)
        intro.setStyleSheet('color: #555;')
        layout.addWidget(intro)

        self.form = QtWidgets.QWidget()
        formLayout = QtWidgets.QVBoxLayout(self.form)
        formLayout.setContentsMargins(0, 0, 0, 0)

        form = QtWidgets.QFormLayout()
        self.productionLineCb = QtWidgets.QComboBox()
        self.productionLineCb.currentIndexChanged.connect(self.onLineChanged)
        form.addRow('Linha de produção', self.productionLineCb)

        self.miListTe = QtWidgets.QPlainTextEdit()
        self.miListTe.setPlaceholderText(
            'ex.: 2965-1, 2965-2, 2966-3\n(1:25.000: 2965-1-NE · 1:250.000: 534 · INOM: SF-23-Z-A)')
        self.miListTe.setMaximumHeight(80)
        self.miListTe.textChanged.connect(self.onIndicesChanged)
        self.pullBtn = QtWidgets.QPushButton(' Puxar dos selecionados no QGIS')
        self.pullBtn.setIcon(QtGui.QIcon(os.path.join(
            os.path.abspath(os.path.dirname(__file__)), '..', 'icons', 'extract.png')))
        self.pullBtn.setToolTip('Lê o MI (ou INOM) das feições selecionadas na camada ativa do QGIS')
        self.pullBtn.clicked.connect(self.onPullSelected)
        miBox = QtWidgets.QVBoxLayout()
        miBox.addWidget(self.miListTe)
        miBox.addWidget(self.pullBtn)
        form.addRow('Folhas (MI)', miBox)
        self.scaleLb = QtWidgets.QLabel()
        self.scaleLb.setWordWrap(True)
        form.addRow('', self.scaleLb)

        self.lotNameLe = QtWidgets.QLineEdit()
        self.lotNameLe.textEdited.connect(self.onNameEdited)
        form.addRow('Nome do lote', self.lotNameLe)

        self.projectCb = QtWidgets.QComboBox()
        form.addRow('Projeto', self.projectCb)
        formLayout.addLayout(form)

        # --- banco de edição: escolher uma conexão ou cadastrar uma nova, as duas à vista
        self.dbGb = QtWidgets.QGroupBox('Banco de edição')
        dbLayout = QtWidgets.QVBoxLayout(self.dbGb)
        self.dbExistingRb = QtWidgets.QRadioButton('Usar uma conexão já cadastrada')
        self.dbExistingCb = QtWidgets.QComboBox()
        self.dbNewRb = QtWidgets.QRadioButton('Cadastrar nova conexão')
        self.dbHostLe = QtWidgets.QLineEdit()
        self.dbHostLe.setPlaceholderText('endereço do servidor')
        self.dbPortLe = QtWidgets.QLineEdit('5432')
        self.dbNameLe = QtWidgets.QLineEdit()
        self.dbNameLe.setPlaceholderText('minúsculo, sem acento nem espaço')
        self.dbNewBody = QtWidgets.QWidget()
        newForm = QtWidgets.QFormLayout(self.dbNewBody)
        newForm.setContentsMargins(20, 0, 0, 0)
        newForm.addRow('Endereço', self.dbHostLe)
        newForm.addRow('Porta', self.dbPortLe)
        newForm.addRow('Nome do banco', self.dbNameLe)
        dbLayout.addWidget(self.dbExistingRb)
        dbLayout.addWidget(self.dbExistingCb)
        dbLayout.addWidget(self.dbNewRb)
        dbLayout.addWidget(self.dbNewBody)
        self.dbExistingRb.toggled.connect(self.updateDbFields)
        formLayout.addWidget(self.dbGb)

        # --- EPSG: o que o gerente escolhe e o que o SAP grava
        self.epsgGb = QtWidgets.QGroupBox('EPSG')
        epsgLayout = QtWidgets.QFormLayout(self.epsgGb)
        self.epsgCb = QtWidgets.QComboBox()
        self.epsgCb.setEditable(True)
        for code, label in W.EPSG_OPCOES:
            self.epsgCb.addItem('{0} - {1}'.format(code, label), code)
        self.epsgCb.setCurrentIndex(self.epsgCb.findData(W.DEFAULT_WORK_UNIT_EPSG))
        self.epsgCb.setToolTip('EPSG do banco de produção das unidades de trabalho (4674 na extração; '
                               'UTM na edição). Pode digitar outro código.')
        epsgLayout.addRow('Unidades de trabalho', self.epsgCb)
        self.epsgProductLb = QtWidgets.QLabel(
            'Produtos: EPSG:{0}. O SAP grava a geometria dos produtos (e das unidades) sempre em '
            '{0}; as molduras nascem em 4674 e são convertidas.'.format(W.EPSG_GEOMETRIA))
        self.epsgProductLb.setWordWrap(True)
        self.epsgProductLb.setStyleSheet('color: #06c;')
        epsgLayout.addRow(self.epsgProductLb)
        formLayout.addWidget(self.epsgGb)
        layout.addWidget(self.form)

        # --- opções avançadas (padrões que raramente mudam)
        self.advancedGb = QtWidgets.QGroupBox('Opções avançadas')
        self.advancedGb.setCheckable(True)
        self.advancedGb.setChecked(False)
        self.advancedBody = QtWidgets.QWidget()
        advanced = QtWidgets.QFormLayout(self.advancedBody)
        advanced.setContentsMargins(0, 0, 0, 0)
        self.lotAliasLe = QtWidgets.QLineEdit()
        self.lotAliasLe.textEdited.connect(lambda *_: setattr(self, 'abreviacaoEditada', True))
        advanced.addRow('Abreviação do lote', self.lotAliasLe)
        self.blockNameLe = QtWidgets.QLineEdit(W.DEFAULT_BLOCK_NAME)
        advanced.addRow('Nome do bloco', self.blockNameLe)
        self.blockPriorityLe = QtWidgets.QLineEdit(str(W.DEFAULT_BLOCK_PRIORITY))
        advanced.addRow('Prioridade do bloco', self.blockPriorityLe)
        self.modelLotCb = QtWidgets.QComboBox()
        advanced.addRow('Copiar perfis do lote', self.modelLotCb)
        self.cqCb = QtWidgets.QComboBox()
        for code in (W.CQ_REVISAO_CORRECAO, W.CQ_REVISAO, W.CQ_SEM_REVISAO):
            self.cqCb.addItem(W.CQ_NAMES[code], code)
        advanced.addRow('Controle de qualidade', self.cqCb)
        self.splitCb = QtWidgets.QComboBox()
        for label, value in W.SPLIT_OPTIONS:
            self.splitCb.addItem(label, value)
        self.splitCb.setCurrentIndex(self.splitCb.findData(W.DEFAULT_SPLIT_PARAM))
        advanced.addRow('Divisão da folha em UT', self.splitCb)
        self.overlapLe = QtWidgets.QLineEdit(str(W.DEFAULT_OVERLAP))
        advanced.addRow('Sobreposição das UT', self.overlapLe)
        advancedLayout = QtWidgets.QVBoxLayout(self.advancedGb)
        advancedLayout.addWidget(self.advancedBody)
        self.advancedBody.setVisible(False)
        self.advancedGb.toggled.connect(self.advancedBody.setVisible)
        layout.addWidget(self.advancedGb)

        self.createBtn = QtWidgets.QPushButton('Criar lote')
        self.createBtn.clicked.connect(self.onCreate)
        layout.addWidget(self.createBtn)
        self.newBtn = QtWidgets.QPushButton('Novo lote')
        self.newBtn.clicked.connect(self.onReset)
        self.newBtn.setVisible(False)
        layout.addWidget(self.newBtn)

        self.logTe = QtWidgets.QPlainTextEdit()
        self.logTe.setReadOnly(True)
        self.logTe.setMinimumHeight(110)
        layout.addWidget(self.logTe)
        self.summaryLb = QtWidgets.QLabel()
        self.summaryLb.setWordWrap(True)
        layout.addWidget(self.summaryLb)
        layout.addStretch()

        scroll = QtWidgets.QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(root)
        self.setWidget(scroll)

    # ---- domínios -----------------------------------------------------------

    def loadDomains(self):
        try:
            self.lotes = self.sap.getAllLots() or []
            for line in self.sap.getActiveProductionLines():
                self.productionLineCb.addItem(line['linha_producao'], line['linha_producao_id'])
            self.reloadProjects()
            self.reloadDatabases()
        except Exception as e:
            logger.warning('Falha ignorada em NovoLoteRapido.loadDomains', exc_info=True)
            self.showMessage('Não foi possível carregar as listas do SAP: {0}'.format(e), True)
        self.updateDbFields()
        self.onLineChanged()

    def reloadProjects(self):
        self.projectCb.clear()
        for project in self.sap.getProjects() or []:
            if project.get('status_id') == W.STATUS_EM_EXECUCAO:
                self.projectCb.addItem(project['nome'], project['id'])
        # Num SAP limpo não há projeto: o novo já vem escolhido. Com projetos, o primeiro.
        self.projectCb.addItem('Novo projeto (com o nome do lote)', NOVO)

    def reloadDatabases(self):
        self.dbExistingCb.clear()
        for data in self.sap.getProductionData() or []:
            self.dbExistingCb.addItem(data['configuracao_producao'], data['id'])
        tem = self.dbExistingCb.count() > 0
        self.dbExistingRb.setEnabled(tem)
        # Sem conexão cadastrada, o cadastro de uma nova é o único caminho e já vem escolhido.
        (self.dbExistingRb if tem else self.dbNewRb).setChecked(True)

    def usaBancoExistente(self):
        return self.dbExistingRb.isChecked() and self.dbExistingCb.count() > 0

    def updateDbFields(self, *args):
        existente = self.usaBancoExistente()
        self.dbExistingCb.setEnabled(existente)
        self.dbNewBody.setVisible(not existente)

    # ---- reações da tela ----------------------------------------------------

    def onLineChanged(self, *args):
        lineId = self.productionLineCb.currentData()
        self.modelLotCb.clear()
        modelos = W.modelLotCandidates(self.lotes, lineId)
        for lot in modelos:
            self.modelLotCb.addItem(lot['nome'], lot['id'])
        self.modelLotCb.addItem('Não copiar (configurar depois)', None)
        # O banco do lote-modelo (o mais novo da linha) é o padrão da conexão.
        if modelos:
            bancoId = self.modelDatabase(modelos[0]['id'])
            index = self.dbExistingCb.findData(bancoId) if bancoId else -1
            if index >= 0:
                self.dbExistingCb.setCurrentIndex(index)
                self.dbExistingRb.setChecked(True)
        self.suggestNames()

    def modelDatabase(self, lotId):
        if lotId not in self.bancoDoModelo:
            try:
                unidades = self.sap.getWorkUnitsByLot(lotId) or []
                self.bancoDoModelo[lotId] = next((u['dado_producao_id'] for u in unidades if u.get('dado_producao_id')), None)
            except Exception:
                logger.warning('Falha ignorada em NovoLoteRapido.modelDatabase', exc_info=True)
                self.bancoDoModelo[lotId] = None
        return self.bancoDoModelo[lotId]

    def onIndicesChanged(self):
        texto = self.miListTe.toPlainText()
        self.analise = W.analisaIndices(texto)
        if not texto.strip():
            self.scaleLb.setText('')
        elif self.analise['erros']:
            self.scaleLb.setStyleSheet('color: #a00;')
            self.scaleLb.setText(' '.join(self.analise['erros']))
        else:
            self.scaleLb.setStyleSheet('color: #060;')
            self.scaleLb.setText('Escala {0} · {1} folha(s)'.format(self.analise['rotulo'], len(self.analise['indices'])))
        self.suggestNames()

    def chooseField(self, names):
        """Pergunta qual campo tem o MI/INOM quando a camada não tem mi, inom ou mir."""
        nome, ok = QtWidgets.QInputDialog.getItem(
            self, 'Campo do MI', 'Qual campo da camada tem o MI (ou INOM)?', list(names), 0, False)
        return nome if ok else None

    def onPullSelected(self):
        """Lê o MI das feições selecionadas na camada ativa do QGIS (como as outras ferramentas
        que puxam os dados da seleção)."""
        layer = iface.activeLayer()
        if not isinstance(layer, core.QgsVectorLayer):
            self.showMessage('Ative, no painel de camadas, a camada que tem os MI.', True)
            return
        features = layer.selectedFeatures()
        if not features:
            self.showMessage('Nenhuma feição selecionada na camada "{0}". Selecione as folhas no mapa.'.format(layer.name()), True)
            return
        names = [field.name() for field in layer.fields()]
        field = W.campoDeIndice(names) or self.chooseField(names)
        if not field:
            return
        indices = W.valoresDeIndice([feature[field] for feature in features])
        if not indices:
            self.showMessage('O campo "{0}" está vazio nas feições selecionadas.'.format(field), True)
            return
        self.miListTe.setPlainText(', '.join(indices))
        self.showMessage('{0} folha(s) lidas do campo "{1}" da camada "{2}".'.format(len(indices), field, layer.name()))

    def onNameEdited(self, *args):
        self.nomeEditado = True
        self.suggestAlias()

    def suggestNames(self):
        if not self.nomeEditado:
            self.lotNameLe.setText(W.sugereNomeLote(
                self.productionLineCb.currentText(), self.analise['rotulo'], datetime.date.today().year))
        self.suggestAlias()

    def suggestAlias(self):
        if not self.abreviacaoEditada:
            self.lotAliasLe.setText(W.sugereAbreviacao(self.lotNameLe.text()))

    def showMessage(self, text, isError=False):
        self.logTe.appendPlainText(('[erro] ' if isError else '') + text)

    # ---- criação ------------------------------------------------------------

    def readEpsg(self):
        """EPSG escolhido (ou digitado) para as unidades de trabalho, ou None se inválido."""
        code = W.parseEpsg(self.epsgCb.currentText())
        if code is None or not core.QgsCoordinateReferenceSystem('EPSG:{0}'.format(code)).isValid():
            return None
        return code

    def readRequest(self):
        """Valida a tela e devolve (pedido, erros)."""
        bancoExistente = self.dbExistingCb.currentData() if self.usaBancoExistente() else None
        bancoNovo = (self.dbHostLe.text(), self.dbPortLe.text(), self.dbNameLe.text())
        nomes = [lot.get('nome') for lot in self.lotes]
        erros = W.validaPedido(
            self.lotNameLe.text(), self.lotAliasLe.text(), self.productionLineCb.currentData(), self.analise,
            self.projectCb.currentData() == NOVO, bancoExistente, bancoNovo,
            self.blockNameLe.text(), self.blockPriorityLe.text(), nomes)
        epsg = self.readEpsg()
        if epsg is None:
            erros.append('O EPSG das unidades de trabalho não é válido. Escolha um da lista ou digite o código (ex.: 4674).')
        try:
            sobreposicao = float(self.overlapLe.text().strip().replace(',', '.'))
        except ValueError:
            sobreposicao = None
            erros.append('A sobreposição deve ser um número (ex.: 0.0).')
        if erros:
            return None, erros
        projeto = self.projectCb.currentData()
        pedido = Pedido(
            self.lotNameLe.text(), self.productionLineCb.currentData(), self.analise,
            projetoId=None if projeto == NOVO else projeto,
            abreviacao=self.lotAliasLe.text(),
            bancoId=bancoExistente,
            bancoNovo=None if bancoExistente else bancoNovo + (W.TIPO_DADO_PRODUCAO_PADRAO,),
            blocoNome=self.blockNameLe.text(), blocoPrioridade=self.blockPriorityLe.text(),
            cq=self.cqCb.currentData(), modeloId=self.modelLotCb.currentData(),
            divisao=self.splitCb.currentData(), epsg=epsg, sobreposicao=sobreposicao)
        return pedido, []

    def testDatabase(self, host, port, name):
        """Testa a nova conexão pedindo login e senha. As credenciais servem só ao teste: o SAP
        guarda apenas endereço, porta e nome do banco."""
        result = TestDatabase(host, port, name, self).exec()
        return QtWidgets.QDialog.DialogCode.Accepted == result

    def onCreate(self):
        if self.processo is None:
            pedido, erros = self.readRequest()
            if erros:
                self.showMessage(' '.join(erros), True)
                return
            self.logTe.clear()
            self.showMessage('EPSG das unidades de trabalho: {0}; geometria dos produtos e das unidades: {1}.'.format(
                pedido.epsg, W.EPSG_GEOMETRIA))
            self.processo = NovoLoteProcesso(
                self.sap, self.controller, self.qgis, pedido,
                log=lambda texto, erro=False: self.showMessage(texto, erro), testarBanco=self.testDatabase)
            self.form.setEnabled(False)
            self.advancedGb.setEnabled(False)
        self.createBtn.setEnabled(False)
        QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.CursorShape.WaitCursor)
        try:
            terminou = self.processo.executar()
        finally:
            QtWidgets.QApplication.restoreOverrideCursor()
        if terminou:
            self.createBtn.setVisible(False)
            self.newBtn.setText('Novo lote')
            self.newBtn.setVisible(True)
            self.summaryLb.setText(self.processo.resumo() + '\nConfira no acompanhamento antes de distribuir.')
            return
        self.createBtn.setText('Tentar de novo')
        self.createBtn.setEnabled(True)
        self.newBtn.setVisible(True)
        self.newBtn.setText('Voltar ao formulário (o que já foi criado fica no SAP)')

    def onReset(self):
        """Volta ao formulário. O que já foi criado no SAP continua lá. Depois de um lote concluído
        o formulário limpa as folhas; depois de uma falha, mantém o que foi digitado."""
        concluido = self.processo is not None and self.processo.concluido()
        self.processo = None
        self.form.setEnabled(True)
        self.advancedGb.setEnabled(True)
        self.createBtn.setVisible(True)
        self.createBtn.setEnabled(True)
        self.createBtn.setText('Criar lote')
        self.newBtn.setVisible(False)
        self.summaryLb.setText('')
        if concluido:
            self.nomeEditado = False
            self.abreviacaoEditada = False
            self.miListTe.clear()
        try:
            self.lotes = self.sap.getAllLots() or []
            self.reloadProjects()
            self.reloadDatabases()
        except Exception as e:
            logger.warning('Falha ignorada em NovoLoteRapido.onReset', exc_info=True)
            self.showMessage('Não foi possível recarregar as listas do SAP: {0}'.format(e), True)
        self.updateDbFields()
        self.onLineChanged()
        self.onIndicesChanged()

    # ---- ciclo de vida ------------------------------------------------------

    def closeEvent(self, event):
        self.qgis.removeDockWidget(self)
        super(NovoLoteRapido, self).closeEvent(event)
