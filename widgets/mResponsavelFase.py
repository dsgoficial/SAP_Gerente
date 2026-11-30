# -*- coding: utf-8 -*-
from qgis.PyQt import QtWidgets
from SAP_Gerente.widgets.mMetadadoBase import MMetadadoLoteAlvo
import logging

logger = logging.getLogger(__name__)


class MResponsavelFase(MMetadadoLoteAlvo):
    """Associa um usuario de metadado como responsavel por uma fase, por LOTE
    (recomendado) ou por PRODUTO (excecao)."""

    def __init__(self, controller, qgis, sap, parent=None):
        super(MResponsavelFase, self).__init__(parent)
        self.controller = controller
        self.qgis = qgis
        self.sap = sap
        self.usuarios = []
        self.fases = []
        self.lotesById = {}
        self.registros = []
        self.editandoId = None
        self.setWindowTitle('Responsável por Fase (por lote ou produto)')
        self.setMinimumWidth(700)
        self._loadAux()
        self._buildUi()
        self._loadLotes()

    def _loadAux(self):
        try:
            self.usuarios = self.sap.getMetadadoUsuarios() or []
        except Exception:
            logger.warning('Falha ignorada em MResponsavelFase._loadAux', exc_info=True)
            self.usuarios = []
        try:
            self.fases = self.sap.getPhases() or []
        except Exception:
            logger.warning('Falha ignorada em MResponsavelFase._loadAux', exc_info=True)
            self.fases = []
        # mapa lote_id -> linha_producao_id, usado para filtrar as fases do lote
        try:
            self.lotesById = {
                lote.get('id'): lote.get('linha_producao_id')
                for lote in (self.sap.getAllLots() or [])
            }
        except Exception:
            logger.warning('Falha ignorada em MResponsavelFase._loadAux', exc_info=True)
            self.lotesById = {}

    def _faseLabel(self, f):
        partes = [f.get('fase'), f.get('tipo_fase'), f.get('nome')]
        label = next((p for p in partes if p), None) or 'Fase {0}'.format(f.get('fase_id'))
        lp = f.get('linha_producao')
        return '{0} - {1}'.format(label, lp) if lp else str(label)

    def _buildUi(self):
        layout = QtWidgets.QVBoxLayout(self)
        form = QtWidgets.QFormLayout()

        self.loteCombo = QtWidgets.QComboBox()
        self.loteCombo.currentIndexChanged.connect(self._loadAlvos)
        self.loteCombo.currentIndexChanged.connect(self._filterFases)
        form.addRow('Lote:', self.loteCombo)

        self.showFinishedCheckBox = QtWidgets.QCheckBox('Mostrar lotes finalizados')
        self.showFinishedCheckBox.toggled.connect(self._loadLotes)
        form.addRow('', self.showFinishedCheckBox)

        self.destinoCombo = QtWidgets.QComboBox()
        self.destinoCombo.addItem('Lote (recomendado)', 'lote')
        self.destinoCombo.addItem('Produto (exceção)', 'produto')
        self.destinoCombo.currentIndexChanged.connect(self._loadAlvos)
        form.addRow('Cadastrar por:', self.destinoCombo)

        self.alvoCombo = QtWidgets.QComboBox()
        self.alvoCombo.currentIndexChanged.connect(self._fetch)
        form.addRow('Alvo:', self.alvoCombo)
        layout.addLayout(form)

        self.tabela = QtWidgets.QTableWidget(0, 3)
        self.tabela.setHorizontalHeaderLabels(['id', 'usuário', 'fase'])
        self.tabela.setColumnHidden(0, True)
        self.tabela.setEditTriggers(QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers)
        self.tabela.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectionBehavior.SelectRows)
        self.tabela.doubleClicked.connect(lambda *args: self._editar())
        layout.addWidget(self.tabela)

        addForm = QtWidgets.QFormLayout()
        self.usuarioCombo = QtWidgets.QComboBox()
        for u in self.usuarios:
            self.usuarioCombo.addItem(str(u.get('nome') or u.get('id')), u.get('id'))
        addForm.addRow('Usuário (metadado):', self.usuarioCombo)
        self.faseCombo = QtWidgets.QComboBox()
        addForm.addRow('Fase:', self.faseCombo)
        self._filterFases()
        layout.addLayout(addForm)

        btnLayout = QtWidgets.QHBoxLayout()
        self.adicionarBtn = QtWidgets.QPushButton('Adicionar')
        self.adicionarBtn.clicked.connect(self._adicionar)
        self.editarBtn = QtWidgets.QPushButton('Editar selecionado')
        self.editarBtn.clicked.connect(self._editar)
        self.cancelarEdicaoBtn = QtWidgets.QPushButton('Cancelar edição')
        self.cancelarEdicaoBtn.clicked.connect(self._cancelarEdicao)
        self.cancelarEdicaoBtn.setVisible(False)
        self.removerBtn = QtWidgets.QPushButton('Remover selecionado')
        self.removerBtn.clicked.connect(self._remover)
        btnLayout.addWidget(self.adicionarBtn)
        btnLayout.addWidget(self.editarBtn)
        btnLayout.addWidget(self.cancelarEdicaoBtn)
        btnLayout.addWidget(self.removerBtn)
        btnLayout.addStretch()
        self.fecharBtn = QtWidgets.QPushButton('Fechar')
        self.fecharBtn.clicked.connect(self.close)
        btnLayout.addWidget(self.fecharBtn)
        layout.addLayout(btnLayout)

    def _filterFases(self):
        """Mostra no combo de fases apenas as fases da linha de producao do lote
        selecionado (todo lote tem uma linha de producao definida)."""
        if not hasattr(self, 'faseCombo'):
            return
        loteId = self.loteCombo.currentData()
        linhaProducaoId = self.lotesById.get(loteId)
        self.faseCombo.clear()
        if linhaProducaoId is None:
            return
        for f in self.fases:
            if f.get('linha_producao_id') == linhaProducaoId:
                self.faseCombo.addItem(self._faseLabel(f), f.get('fase_id'))

    def _fetch(self):
        alvoId = self.alvoCombo.currentData()
        self.tabela.setRowCount(0)
        if not alvoId:
            return
        chave = 'produto_id' if self._destino() == 'produto' else 'lote_id'
        try:
            todos = self.sap.getResponsavelFaseProduto() or []
        except Exception:
            logger.warning('Falha ignorada em MResponsavelFase._fetch', exc_info=True)
            todos = []
        self.registros = [r for r in todos if r.get(chave) == alvoId]
        for r in self.registros:
            row = self.tabela.rowCount()
            self.tabela.insertRow(row)
            valores = [r.get('id'), r.get('nome'), r.get('tipo_fase')]
            for col, v in enumerate(valores):
                self.tabela.setItem(row, col, QtWidgets.QTableWidgetItem('' if v is None else str(v)))
        self.tabela.resizeColumnsToContents()

    def _adicionar(self):
        alvoId = self.alvoCombo.currentData()
        if not alvoId:
            QtWidgets.QMessageBox.warning(self, 'Aviso', 'Selecione um alvo (lote ou produto).')
            return
        usuarioId = self.usuarioCombo.currentData()
        faseId = self.faseCombo.currentData()
        if usuarioId is None or faseId is None:
            QtWidgets.QMessageBox.warning(self, 'Aviso', 'Selecione usuário e fase (cadastre usuário de metadado antes).')
            return
        campos = {'usuario_id': usuarioId, 'fase_id': faseId}
        if self._destino() == 'produto':
            campos['produto_id'] = alvoId
        else:
            campos['lote_id'] = alvoId
        try:
            if self.editandoId is not None:
                campos['id'] = self.editandoId
                message = self.sap.updateResponsavelFaseProduto([campos])
            else:
                message = self.sap.criaResponsavelFaseProduto([campos])
            if message:
                QtWidgets.QMessageBox.information(self, 'Aviso', message)
            self._limparFormulario()
            self._sairEdicao()
            self._fetch()
        except Exception as e:
            logger.exception('Falha em MResponsavelFase._adicionar')
            QtWidgets.QMessageBox.critical(self, 'Erro', str(e))

    def _limparFormulario(self):
        pass

    def _editar(self):
        row = self.tabela.currentRow()
        if row < 0:
            QtWidgets.QMessageBox.warning(self, 'Aviso', 'Selecione um responsável na tabela.')
            return
        item = self.tabela.item(row, 0)
        if not item or not item.text():
            return
        registroId = int(item.text())
        registro = next((r for r in self.registros if r.get('id') == registroId), None)
        if registro is None:
            return
        idx = self.usuarioCombo.findData(registro.get('usuario_id'))
        if idx >= 0:
            self.usuarioCombo.setCurrentIndex(idx)
        idx = self.faseCombo.findData(registro.get('fase_id'))
        if idx >= 0:
            self.faseCombo.setCurrentIndex(idx)
        self._entrarEdicao(registroId)

    def _entrarEdicao(self, registroId):
        self.editandoId = registroId
        self.adicionarBtn.setText('Salvar alterações')
        self.cancelarEdicaoBtn.setVisible(True)
        self._travarSelecao(True)

    def _sairEdicao(self):
        self.editandoId = None
        self.adicionarBtn.setText('Adicionar')
        self.cancelarEdicaoBtn.setVisible(False)
        self._travarSelecao(False)

    def _cancelarEdicao(self):
        self._limparFormulario()
        self._sairEdicao()

    def _travarSelecao(self, travar):
        # Durante a edição o alvo não pode mudar: o registro pertence ao alvo exibido.
        for w in (self.loteCombo, self.showFinishedCheckBox, self.destinoCombo,
                  self.alvoCombo, self.editarBtn, self.removerBtn):
            w.setEnabled(not travar)

    def _remover(self):
        row = self.tabela.currentRow()
        if row < 0:
            QtWidgets.QMessageBox.warning(self, 'Aviso', 'Selecione um responsável na tabela.')
            return
        item = self.tabela.item(row, 0)
        if not item or not item.text():
            return
        if QtWidgets.QMessageBox.question(self, 'Atenção', 'Remover o responsável selecionado?') != QtWidgets.QMessageBox.StandardButton.Yes:
            return
        try:
            message = self.sap.deletaResponsavelFaseProduto([int(item.text())])
            if message:
                QtWidgets.QMessageBox.information(self, 'Aviso', message)
            self._fetch()
        except Exception as e:
            logger.exception('Falha em MResponsavelFase._remover')
            QtWidgets.QMessageBox.critical(self, 'Erro', str(e))
