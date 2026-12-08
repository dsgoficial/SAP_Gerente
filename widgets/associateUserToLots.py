# -*- coding: utf-8 -*-
# "Associar Usuários a Lotes" (2.6.0, SAP 3.57.0): quem pode receber trabalho
# de qual lote na fila de distribuição. Era "Associar Usuários à Blocos", sobre
# a `habilitacao_bloco`; o bloco saiu do SAP 3.0 e a habilitação passou ao lote
# (`producao.habilitacao_lote`, com a dupla pessoa e lote única). A forma é a
# mesma: escolhe a pessoa, vê os lotes dela com a prioridade de cada um, e
# adiciona, troca ou tira; "Adicionar Múltiplos" habilita várias pessoas num
# lote de uma vez.
#
# A linha de `GET /gerencia_producao/habilitacao_lote` já traz o nome do lote e
# a prioridade dele (`{id, usuario_uuid, lote_id, usuario, lote, pit,
# prioridade}`): não há mais o cruzamento com a lista dos blocos.
import os
from qgis.PyQt import QtCore, uic, QtWidgets, QtGui
from SAP_Gerente.widgets.mDialogV2  import MDialogV2
from .addUserLot import AddUserLot
from .addUsersToLot import AddUsersToLot


def rotuloPrioridade(prioridade):
    return 'sem prioridade (fim da fila)' if prioridade is None else str(prioridade)


class AssociateUserToLots(MDialogV2):

    save = QtCore.pyqtSignal(dict)

    def __init__(self, controller, qgis, sap, parent=None):
        super(AssociateUserToLots, self).__init__(controller, parent)
        self.sap = sap
        self.userCb.currentIndexChanged.connect(self.updateWidgets)
        self.hiddenColumns([0, 1])
        self.setWindowTitle('Associar Usuários a Lotes')
        self.loadUsers( self.sap.getActiveUsers() )
        self.addUserLot = None
        self.addUsersToLot = None
        self.fetchData()

    def updateWidgets(self, index):
        self.clearAllTableItems(self.tableWidget)
        self.addBtn.setEnabled(False)
        userId = self.getUserId()
        if userId is None:
            return
        self.addBtn.setEnabled(True)
        self.fetchData()

    def getUserId(self):
        return self.userCb.itemData(self.userCb.currentIndex())

    def getUiPath(self):
        return os.path.join(
            os.path.abspath(os.path.dirname(__file__)),
            '..',
            'uis',
            'associateUserToLots.ui'
        )

    def loadUsers(self, data):
        self.userCb.clear()
        self.userCb.addItem('...', None)
        for d in data:
            self.userCb.addItem(
                d['rotulo'],
                d['uuid']
            )

    def getData(self):
        return {}

    def lotsWithPriority(self):
        # Os lotes em andamento com a prioridade de cada um na fila (a do
        # `GET /producao/prioridade_lote`, nula no lote sem linha).
        prioridades = {p['lote_id']: p.get('prioridade') for p in (self.sap.getPrioridadeLotes() or [])}
        return [
            {'id': l['id'], 'nome': l['nome'], 'prioridade': prioridades.get(l['id'])}
            for l in sorted(self.sap.getLots(), key=lambda l: l['nome'])
        ]

    @QtCore.pyqtSlot(bool)
    def on_addBtn_clicked(self):
        data = self.sap.getUserLots()
        userId = self.getUserId()
        currentLotIds = [ d['lote_id'] for d in data if d['usuario_uuid'] == userId]
        self.addUserLot.close() if self.addUserLot else None
        self.addUserLot = AddUserLot(
            self.getUserId(),
            [l for l in self.lotsWithPriority() if l['id'] not in currentLotIds],
            self.getController(),
            self.sap,
            self
        )
        self.addUserLot.setWindowTitle('Adicionar Lote')
        self.addUserLot.accepted.connect(self.fetchData)
        self.addUserLot.show()

    @QtCore.pyqtSlot(bool)
    def on_addMultiBtn_clicked(self):
        self.addUsersToLot.close() if self.addUsersToLot else None
        self.addUsersToLot = AddUsersToLot(
            self.lotsWithPriority(),
            self.getController(),
            self.sap,
            self
        )
        self.addUsersToLot.setWindowTitle('Associar Usuários')
        self.addUsersToLot.accepted.connect(self.fetchData)
        self.addUsersToLot.show()

    def fetchData(self):
        userId = self.getUserId()
        data = self.sap.getUserLots() or []
        self.addRows(d for d in data if d['usuario_uuid'] == userId)

    def getColumnsIndexToSearch(self):
        return []

    def handleEditBtn(self, index):
        rowData = self.getRowData(index.row())
        userId = self.getUserId()
        # Os outros lotes desta pessoa saem da escolha: a dupla é única.
        otherLotIds = [
            d['lote_id'] for d in self.sap.getUserLots()
            if d['usuario_uuid'] == userId and d['lote_id'] != rowData['lote_id']
        ]
        self.addUserLot.close() if self.addUserLot else None
        self.addUserLot = AddUserLot(
            userId,
            [l for l in self.lotsWithPriority() if l['id'] not in otherLotIds],
            self.getController(),
            self.sap,
            self
        )
        self.addUserLot.setWindowTitle('Editar Lote')
        self.addUserLot.activeEditMode(True)
        self.addUserLot.setCurrentId(rowData['id'])
        self.addUserLot.setData(rowData)
        self.addUserLot.accepted.connect(self.fetchData)
        self.addUserLot.show()

    def handleDeleteBtn(self, index):
        result = self.showQuestion('Atenção', 'Tem certeza que deseja excluir associação?')
        if not result:
            return
        data = self.getRowData(index.row())
        self.sap.deleteUserLotProduction([data['id']])
        self.fetchData()

    def addRows(self, data):
        self.clearAllTableItems(self.tableWidget)
        for d in data:
            self.addRow(
                str(d['id']),
                d['lote_id'],
                d.get('lote'),
                rotuloPrioridade(d.get('prioridade'))
            )
        self.adjustTable()

    def addRow(self,
            primaryKey,
            lotId,
            lot,
            priority
        ):
        idx = self.getRowIndex(str(primaryKey))
        if idx < 0:
            idx = self.tableWidget.rowCount()
            self.tableWidget.insertRow(idx)
        self.tableWidget.setItem(idx, 0, self.createNotEditableItem(primaryKey))
        self.tableWidget.setItem(idx, 1, self.createNotEditableItem(lotId))
        self.tableWidget.setItem(idx, 2, self.createNotEditableItem(lot))
        self.tableWidget.setItem(idx, 3, self.createNotEditableItem(priority))
        optionColumn = 4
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

    def getRowData(self, rowIndex):
        return {
            'id': int(self.tableWidget.model().index(rowIndex, 0).data()),
            'lote_id': int(self.tableWidget.model().index(rowIndex, 1).data())
        }
