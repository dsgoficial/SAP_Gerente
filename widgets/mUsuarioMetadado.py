# -*- coding: utf-8 -*-
from qgis.PyQt import QtWidgets
import logging

logger = logging.getLogger(__name__)


class MUsuarioMetadado(QtWidgets.QDialog):
    """Cadastro de metadado.usuario: o registro de pessoas (nome, funcao,
    organizacao) usado como responsavel nos metadados. Liga-se a um usuario do
    SAP (dgeo.usuario)."""

    def __init__(self, controller, qgis, sap, parent=None):
        super(MUsuarioMetadado, self).__init__(parent)
        self.controller = controller
        self.qgis = qgis
        self.sap = sap
        self.usuariosSap = []
        self.organizacoes = []
        self.registros = []
        self.editandoId = None
        self.setWindowTitle('Usuários de Metadado')
        self.setMinimumWidth(640)
        self._loadAux()
        self._buildUi()
        self._fetch()

    def _loadAux(self):
        try:
            self.usuariosSap = self.sap.getUsers() or []
        except Exception:
            logger.warning('Falha ignorada em MUsuarioMetadado._loadAux', exc_info=True)
            self.usuariosSap = []
        try:
            self.organizacoes = self.sap.getMetadadoOrganizacao() or []
        except Exception:
            logger.warning('Falha ignorada em MUsuarioMetadado._loadAux', exc_info=True)
            self.organizacoes = []

    def _buildUi(self):
        layout = QtWidgets.QVBoxLayout(self)

        self.tabela = QtWidgets.QTableWidget(0, 4)
        self.tabela.setHorizontalHeaderLabels(['id', 'nome', 'função', 'organização'])
        self.tabela.setColumnHidden(0, True)
        self.tabela.setEditTriggers(QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers)
        self.tabela.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectionBehavior.SelectRows)
        self.tabela.doubleClicked.connect(lambda *args: self._editar())
        layout.addWidget(self.tabela)

        form = QtWidgets.QFormLayout()
        self.usuarioSapCombo = QtWidgets.QComboBox()
        for u in self.usuariosSap:
            self.usuarioSapCombo.addItem(str(u.get('nome') or u.get('id')), u.get('id'))
        form.addRow('Usuário SAP:', self.usuarioSapCombo)
        self.nomeLe = QtWidgets.QLineEdit()
        form.addRow('Nome (metadado):', self.nomeLe)
        self.funcaoLe = QtWidgets.QLineEdit()
        form.addRow('Função:', self.funcaoLe)
        self.organizacaoCombo = QtWidgets.QComboBox()
        for o in self.organizacoes:
            self.organizacaoCombo.addItem(str(o.get('nome') or o.get('code')), o.get('code'))
        form.addRow('Organização:', self.organizacaoCombo)
        layout.addLayout(form)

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

    def _fetch(self):
        self.tabela.setRowCount(0)
        try:
            self.registros = self.sap.getMetadadoUsuarios() or []
        except Exception:
            logger.warning('Falha ignorada em MUsuarioMetadado._fetch', exc_info=True)
            self.registros = []
        for r in self.registros:
            row = self.tabela.rowCount()
            self.tabela.insertRow(row)
            valores = [r.get('id'), r.get('nome'), r.get('funcao'), r.get('organizacao')]
            for col, v in enumerate(valores):
                self.tabela.setItem(row, col, QtWidgets.QTableWidgetItem('' if v is None else str(v)))
        self.tabela.resizeColumnsToContents()

    def _adicionar(self):
        usuarioSapId = self.usuarioSapCombo.currentData()
        organizacaoId = self.organizacaoCombo.currentData()
        nome = self.nomeLe.text().strip()
        funcao = self.funcaoLe.text().strip()
        if usuarioSapId is None or organizacaoId is None or not nome or not funcao:
            QtWidgets.QMessageBox.warning(self, 'Aviso', 'Preencha usuário, nome, função e organização.')
            return
        data = [{
            'usuario_sap_id': usuarioSapId,
            'nome': nome,
            'funcao': funcao,
            'organizacao_id': organizacaoId
        }]
        try:
            if self.editandoId is not None:
                data[0]['id'] = self.editandoId
                message = self.sap.atualizaMetadadoUsuarios(data)
            else:
                message = self.sap.criaMetadadoUsuarios(data)
            if message:
                QtWidgets.QMessageBox.information(self, 'Aviso', message)
            self._limparFormulario()
            self._sairEdicao()
            self._fetch()
        except Exception as e:
            logger.exception('Falha em MUsuarioMetadado._adicionar')
            QtWidgets.QMessageBox.critical(self, 'Erro', str(e))

    def _limparFormulario(self):
        self.nomeLe.clear()
        self.funcaoLe.clear()

    def _editar(self):
        row = self.tabela.currentRow()
        if row < 0:
            QtWidgets.QMessageBox.warning(self, 'Aviso', 'Selecione um usuário na tabela.')
            return
        item = self.tabela.item(row, 0)
        if not item or not item.text():
            return
        registroId = int(item.text())
        registro = next((r for r in self.registros if r.get('id') == registroId), None)
        if registro is None:
            return
        idxUsuario = self.usuarioSapCombo.findData(registro.get('usuario_sap_id'))
        if idxUsuario >= 0:
            self.usuarioSapCombo.setCurrentIndex(idxUsuario)
        idxOrg = self.organizacaoCombo.findData(registro.get('organizacao_id'))
        if idxOrg >= 0:
            self.organizacaoCombo.setCurrentIndex(idxOrg)
        self.nomeLe.setText(registro.get('nome') or '')
        self.funcaoLe.setText(registro.get('funcao') or '')
        self.editandoId = registroId
        self.adicionarBtn.setText('Salvar alterações')
        self.cancelarEdicaoBtn.setVisible(True)
        self.editarBtn.setEnabled(False)
        self.removerBtn.setEnabled(False)

    def _sairEdicao(self):
        self.editandoId = None
        self.adicionarBtn.setText('Adicionar')
        self.cancelarEdicaoBtn.setVisible(False)
        self.editarBtn.setEnabled(True)
        self.removerBtn.setEnabled(True)

    def _cancelarEdicao(self):
        self._limparFormulario()
        self._sairEdicao()

    def _remover(self):
        row = self.tabela.currentRow()
        if row < 0:
            QtWidgets.QMessageBox.warning(self, 'Aviso', 'Selecione um usuário na tabela.')
            return
        item = self.tabela.item(row, 0)
        if not item or not item.text():
            return
        if QtWidgets.QMessageBox.question(self, 'Atenção', 'Remover o usuário selecionado?') != QtWidgets.QMessageBox.StandardButton.Yes:
            return
        try:
            message = self.sap.deletaMetadadoUsuarios([int(item.text())])
            if message:
                QtWidgets.QMessageBox.information(self, 'Aviso', message)
            self._fetch()
        except Exception as e:
            logger.exception('Falha em MUsuarioMetadado._remover')
            QtWidgets.QMessageBox.critical(self, 'Erro', str(e))
