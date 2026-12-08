# -*- coding: utf-8 -*-
# "Prioridade dos Lotes" (2.6.0, SAP 3.57.0): a primeira chave da fila de
# distribuição, que era a prioridade do bloco. O bloco saiu do SAP 3.0 e a
# prioridade passou ao lote, numa tabela da produção (`producao.prioridade_lote`,
# 1:1 com o lote do acervo); o diálogo nasceu do "Criar Bloco" (`mBlocks.py`).
#
# A lista é a de `GET /producao/prioridade_lote` (com `?status=execucao` sem
# "Exibir lotes encerrados"): os lotes com etapa, unidade de trabalho ou
# prioridade gravada, na ordem da fila. O lote sem linha vai para o FIM da fila
# (decisão do chefe da DGEO de 2026-12-07) e aparece sem número. Editar grava
# pelo `PUT` (que cria a linha que falta); o botão de excluir devolve o lote ao
# fim da fila pelo `DELETE`; "Adicionar" dá prioridade a um lote que ainda não
# está na lista (sem unidade de trabalho nem etapa).
import os
import json
from qgis.PyQt import QtCore, uic, QtWidgets, QtGui
from SAP_Gerente.widgets.mDialogV3  import MDialogV3
from .lotPriorityForm import LotPriorityForm

SEM_PRIORIDADE = 'sem prioridade (fim da fila)'


class MLotPriorities(MDialogV3):

    COLUNA_DUMP = 6

    def __init__(self,
                controller,
                qgis,
                sap,
                lotPriorityForm=LotPriorityForm
            ):
        super(MLotPriorities, self).__init__(controller=controller)
        self.lotPriorityForm = lotPriorityForm
        self.qgis = qgis
        self.sap = sap
        self.setWindowTitle('Prioridade dos Lotes')
        self.lotPriorityFormDlg = None
        self.tableWidget.setColumnHidden(self.COLUNA_DUMP, True)
        self.showFinishedCheckBox.setChecked(False)
        self.showFinishedCheckBox.stateChanged.connect(self.fetchData)
        self.fetchData()

    def getUiPath(self):
        return os.path.join(
            os.path.abspath(os.path.dirname(__file__)),
            '..',
            'uis',
            'mLotPriorities.ui'
        )

    def getColumnsIndexToSearch(self):
        return [2, 3, 5]

    def fetchData(self):
        data = self.sap.getPrioridadeLotes(emExecucao=not self.showFinishedCheckBox.isChecked()) or []
        self.addRows(data)

    def addRows(self, data):
        self.clearAllItems()
        for row in data:
            self.addRow(
                row['lote_id'],
                row.get('lote'),
                row.get('pit'),
                row.get('prioridade'),
                row.get('status_execucao'),
                json.dumps(row)
            )
        self.adjustColumns()

    def addRow(self,
            primaryKey,
            lotName,
            pit,
            priority,
            status,
            dump
        ):
        idx = self.getRowIndex(primaryKey)
        if idx < 0:
            idx = self.tableWidget.rowCount()
            self.tableWidget.insertRow(idx)
        self.tableWidget.setItem(idx, 0, self.createNotEditableItemNumber(primaryKey))
        self.tableWidget.setItem(idx, 2, self.createNotEditableItem(lotName))
        self.tableWidget.setItem(idx, 3, self.createNotEditableItem(pit))
        self.tableWidget.setItem(
            idx, 4,
            self.createNotEditableItem(SEM_PRIORIDADE) if priority is None else self.createNotEditableItemNumber(priority)
        )
        self.tableWidget.setItem(idx, 5, self.createNotEditableItem(status))
        self.tableWidget.setItem(idx, self.COLUNA_DUMP, self.createNotEditableItem(dump))
        optionColumn = 1
        self.tableWidget.setCellWidget(
            idx,
            optionColumn,
            self.createRowEditWidget(
                self.tableWidget,
                idx,
                optionColumn,
                self.handleEditBtn,
                self.handleDeleteBtn
            )
        )

    def openForm(self, data=None):
        self.lotPriorityFormDlg.close() if self.lotPriorityFormDlg else None
        self.lotPriorityFormDlg = self.lotPriorityForm(
            self.controller,
            self.sap,
            self.qgis,
            self
        )
        if data is not None:
            self.lotPriorityFormDlg.activeEditMode(True)
            self.lotPriorityFormDlg.setData(data)
        self.lotPriorityFormDlg.save.connect(self.fetchData)
        self.lotPriorityFormDlg.show()
        return self.lotPriorityFormDlg

    def handleEditBtn(self, index):
        self.openForm(self.getRowData(index.row()))

    def handleDeleteBtn(self, index):
        data = self.getRowData(index.row())
        if data.get('prioridade') is None:
            self.showInfo('Aviso', 'O lote já está sem prioridade: ele vai para o fim da fila.')
            return
        result = self.showQuestion(
            'Atenção',
            'Tirar a prioridade do lote "{0}"? Ele vai para o fim da fila de distribuição.'.format(data.get('lote'))
        )
        if not result:
            return
        message = self.sap.deletePrioridadeLotes([data['lote_id']])
        message and self.showInfo('Aviso', message)
        self.fetchData()

    def getRowIndex(self, primaryKey):
        for idx in range(self.tableWidget.rowCount()):
            if not (
                    primaryKey == self.tableWidget.model().index(idx, 0).data()
                ):
                continue
            return idx
        return -1

    def getRowData(self, rowIndex):
        return json.loads(self.tableWidget.model().index(rowIndex, self.COLUNA_DUMP).data())

    @QtCore.pyqtSlot(bool)
    def on_addFormBtn_clicked(self):
        self.openForm()
