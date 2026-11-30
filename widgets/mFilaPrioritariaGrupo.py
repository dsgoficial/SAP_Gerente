# -*- coding: utf-8 -*-
import os
import json
import logging
from qgis.PyQt import QtCore, QtWidgets
from SAP_Gerente.widgets.mDialog import MDialog

logger = logging.getLogger(__name__)


class EditarFilaGrupoDialog(QtWidgets.QDialog):
    """Edita o perfil de produção e a prioridade de uma entrada da fila de grupo."""

    def __init__(self, entrada, perfis, parent=None):
        super(EditarFilaGrupoDialog, self).__init__(parent)
        self.entrada = entrada
        self.setWindowTitle('Editar Fila Prioritária de Grupo')
        self.setMinimumWidth(420)
        layout = QtWidgets.QVBoxLayout(self)

        info = QtWidgets.QLabel(
            'Atividade {} · {} · {} · {}'.format(
                entrada.get('atividade_id'), entrada.get('lote') or '-',
                entrada.get('bloco') or '-', entrada.get('subfase') or '-'
            )
        )
        info.setWordWrap(True)
        layout.addWidget(info)

        form = QtWidgets.QFormLayout()
        self.perfilCb = QtWidgets.QComboBox()
        for perfil in perfis:
            self.perfilCb.addItem(str(perfil.get('nome')), perfil.get('id'))
        idx = self.perfilCb.findData(entrada.get('perfil_producao_id'))
        if idx >= 0:
            self.perfilCb.setCurrentIndex(idx)
        form.addRow('Perfil de produção:', self.perfilCb)
        self.prioridadeSb = QtWidgets.QSpinBox()
        self.prioridadeSb.setRange(0, 100000)
        self.prioridadeSb.setValue(int(entrada.get('prioridade') or 0))
        form.addRow('Prioridade:', self.prioridadeSb)
        layout.addLayout(form)

        btns = QtWidgets.QDialogButtonBox(
            QtWidgets.QDialogButtonBox.StandardButton.Ok | QtWidgets.QDialogButtonBox.StandardButton.Cancel
        )
        btns.accepted.connect(self._aceitar)
        btns.rejected.connect(self.reject)
        layout.addWidget(btns)

    def _aceitar(self):
        if self.perfilCb.currentData() is None:
            QtWidgets.QMessageBox.warning(self, 'Aviso', 'Selecione o perfil de produção.')
            return
        self.accept()

    def getData(self):
        return {
            'id': self.entrada.get('id'),
            'atividade_id': self.entrada.get('atividade_id'),
            'perfil_producao_id': self.perfilCb.currentData(),
            'prioridade': self.prioridadeSb.value()
        }


class MFilaPrioritariaGrupo(MDialog):
    """Gerencia a fila prioritária de grupo: as atividades priorizadas por perfil de
    produção (criadas em "Definir Atividades Prioritárias de Grupo"). Permite alterar
    o perfil e a prioridade e remover entradas."""

    COL_ID = 0
    COL_OPCOES = 1
    COL_DUMP = 8

    def __init__(self, controller, qgis, sap, parent=None):
        super(MFilaPrioritariaGrupo, self).__init__(controller=controller, parent=parent)
        self.qgis = qgis
        self.sap = sap
        self.tableWidget.setColumnHidden(self.COL_DUMP, True)
        self.setWindowTitle('Gerenciar Fila Prioritária de Grupo')
        self.fetchData()

    def getUiPath(self):
        return os.path.join(
            os.path.abspath(os.path.dirname(__file__)),
            '..',
            'uis',
            'mFilaPrioritariaGrupo.ui'
        )

    def getColumnsIndexToSearch(self):
        return [2, 3, 4, 6]

    def fetchData(self):
        try:
            data = self.sap.getFilaPrioritariaGrupo() or []
        except Exception as e:
            logger.exception('Falha ao buscar a fila prioritária de grupo')
            self.showError('Aviso', str(e))
            data = []
        self.addRows(data)

    def addRows(self, data):
        self.tableWidget.setSortingEnabled(False)
        try:
            self.clearAllItems()
            for d in data:
                self.addRow(d)
        finally:
            self.tableWidget.setSortingEnabled(True)
        self.adjustTable()
        self.applyFilters()

    def addRow(self, d):
        idx = self.tableWidget.rowCount()
        self.tableWidget.insertRow(idx)
        self.tableWidget.setItem(idx, self.COL_ID, self.createNotEditableItemNumber(d['id']))
        self.tableWidget.setCellWidget(idx, 2, self.createLabel(d.get('lote')))
        self.tableWidget.setCellWidget(idx, 3, self.createLabel(d.get('bloco')))
        self.tableWidget.setCellWidget(idx, 4, self.createLabel(d.get('subfase')))
        # colunas numéricas como item (ordenam como número, não como texto)
        self.tableWidget.setItem(idx, 5, self.createNotEditableItemNumber(d.get('atividade_id')))
        self.tableWidget.setCellWidget(idx, 6, self.createLabel(d.get('perfil_producao')))
        self.tableWidget.setItem(idx, 7, self.createNotEditableItemNumber(d.get('prioridade')))
        self.tableWidget.setItem(idx, self.COL_DUMP, self.createNotEditableItem(json.dumps(d)))
        self.tableWidget.setCellWidget(
            idx, self.COL_OPCOES,
            self.createRowEditWidget(
                self.tableWidget, idx, self.COL_OPCOES, self.handleEditBtn, self.handleDeleteBtn
            )
        )

    def getRowData(self, rowIndex):
        return json.loads(self.tableWidget.model().index(rowIndex, self.COL_DUMP).data())

    def handleEditBtn(self, index):
        entrada = self.getRowData(index.row())
        try:
            perfis = self.sap.getProductionProfiles() or []
        except Exception as e:
            logger.exception('Falha ao buscar os perfis de produção')
            self.showError('Aviso', str(e))
            return
        dlg = EditarFilaGrupoDialog(entrada, perfis, self)
        if not dlg.exec():
            return
        try:
            message = self.sap.updateFilaPrioritariaGrupo([dlg.getData()])
            message and self.showInfo('Aviso', message)
        except Exception as e:
            logger.exception('Falha ao atualizar a fila prioritária de grupo')
            self.showError('Aviso', str(e))
            return
        self.fetchData()

    def handleDeleteBtn(self, index):
        if not self.showQuestion('Atenção', 'Tem certeza que deseja excluir esta entrada da fila de grupo?'):
            return
        self._deleteIds([self.getRowData(index.row())['id']])

    def _deleteIds(self, ids):
        try:
            message = self.sap.deleteFilaPrioritariaGrupo(ids)
            message and self.showInfo('Aviso', message)
        except Exception as e:
            logger.exception('Falha ao excluir da fila prioritária de grupo')
            self.showError('Aviso', str(e))
        self.fetchData()

    @QtCore.pyqtSlot(bool)
    def on_refreshBtn_clicked(self):
        self.fetchData()

    @QtCore.pyqtSlot(bool)
    def on_removeSelectedBtn_clicked(self):
        rows = sorted({i.row() for i in self.tableWidget.selectionModel().selectedRows()})
        if not rows:
            self.showInfo('Aviso', 'Selecione ao menos uma linha.')
            return
        if not self.showQuestion('Atenção', 'Excluir {} entrada(s) da fila de grupo?'.format(len(rows))):
            return
        self._deleteIds([self.getRowData(r)['id'] for r in rows])
