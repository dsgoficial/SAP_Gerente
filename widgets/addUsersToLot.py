# -*- coding: utf-8 -*-
# Habilita VÁRIAS pessoas num lote de uma vez (2.6.0; era o "Adicionar
# Múltiplos" do bloco, `addUserBlockLot.py`). Grava por
# `POST /gerencia_producao/habilitacao_lote {habilitacao_lote: [{usuario_uuid,
# lote_id}, ...]}`; a pessoa já habilitada no lote faz o servidor recusar a
# lista inteira (a dupla pessoa e lote é única), por isso ela sai da escolha.
import os
from qgis.PyQt import QtCore, uic, QtWidgets, QtGui
from SAP_Gerente.widgets.inputDialogV2  import InputDialogV2


class AddUsersToLot(InputDialogV2):

    def __init__(self, lots, controller, sap, parent):
        super(AddUsersToLot, self).__init__(
            controller=controller,
            parent=parent
        )
        self.sap = sap
        self.lots = lots
        self.enabled = self.sap.getUserLots() or []
        self.loadLots(self.lots)
        self.loadUsers()

    def getUiPath(self):
        return os.path.join(
            os.path.abspath(os.path.dirname(__file__)),
            '..',
            'uis',
            'addUsersToLot.ui'
        )

    def loadLots(self, data):
        self.lotsCb.clear()
        self.lotsCb.addItem('...', None)
        for d in data:
            self.lotsCb.addItem(d['nome'], d['id'])

    @QtCore.pyqtSlot(int)
    def on_lotsCb_currentIndexChanged(self, idx):
        self.loadUsers()

    def loadUsers(self):
        self.clearAllCheckBox()
        lotId = self.lotsCb.itemData(self.lotsCb.currentIndex())
        jaHabilitados = {d['usuario_uuid'] for d in self.enabled if d['lote_id'] == lotId}
        for d in reversed(self.sap.getActiveUsers()):
            if d['uuid'] in jaHabilitados:
                continue
            self.buildCheckBox(
                d['rotulo'],
                d['uuid']
            )

    def clearAllCheckBox(self):
        for checkbox in self.getAllCheckBox():
            self.verticalLayout.removeWidget(checkbox)
            checkbox.deleteLater()

    def getAllCheckBox(self):
        checkboxs = []
        for idx in range(self.verticalLayout.count()):
            widget = self.verticalLayout.itemAt(idx).widget()
            if not self.isCheckbox(widget):
                continue
            checkboxs.append(widget)
        return checkboxs

    def buildCheckBox(self, text, uuid):
        userCkb = QtWidgets.QCheckBox(text, self.scrollAreaWidgetContents)
        userCkb.setObjectName(uuid)
        self.verticalLayout.insertWidget(0, userCkb)

    def isCheckbox(self, widget):
        return type(widget) == QtWidgets.QCheckBox

    @QtCore.pyqtSlot(bool)
    def on_saveBtn_clicked(self):
        if not self.validInput():
            self.showError('Aviso', 'Escolha o lote e ao menos uma pessoa!')
            return
        data = self.getData()
        message = self.sap.createUserLotProduction(
            data
        )
        self.accept()
        message and self.showInfo('Aviso', message)

    def validInput(self):
        return self.lotsCb.itemData(self.lotsCb.currentIndex()) and self.getUserIds()

    def getData(self):
        lotId = self.lotsCb.itemData(
            self.lotsCb.currentIndex()
        )
        return [
            {
                'usuario_uuid': userId,
                'lote_id' : lotId
            }
            for userId in self.getUserIds()
        ]

    def getUserIds(self):
        userIds = []
        for checkbox in self.getAllCheckBox():
            if not checkbox.isChecked():
               continue
            userIds.append(checkbox.objectName())
        return userIds
