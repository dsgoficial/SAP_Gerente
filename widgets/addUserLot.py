# -*- coding: utf-8 -*-
# Habilita UMA pessoa num lote, ou troca o lote de uma habilitação (2.6.0; era
# o "Adicionar Bloco" do usuário, `addUserBlock.py`). Grava por
# `POST /gerencia_producao/habilitacao_lote {habilitacao_lote: [{usuario_uuid,
# lote_id}]}` ou, na edição, pelo `PUT` com o `id`.
import os
from qgis.PyQt import QtCore, uic, QtWidgets, QtGui
from SAP_Gerente.widgets.inputDialogV2  import InputDialogV2


class AddUserLot(InputDialogV2):

    def __init__(self, userId, lots, controller, sap, parent):
        super(AddUserLot, self).__init__(
            controller=controller,
            parent=parent
        )
        self.sap = sap
        self.setUserId(userId)
        self.lots = lots
        self.loadLots(self.lots)

    def getUiPath(self):
        return os.path.join(
            os.path.abspath(os.path.dirname(__file__)),
            '..',
            'uis',
            'addUserLot.ui'
        )

    def validInput(self):
        return self.lotsCb.itemData(self.lotsCb.currentIndex())

    def loadLots(self, data):
        self.lotsCb.clear()
        self.lotsCb.addItem('...', None)
        for d in data:
            self.lotsCb.addItem(d['nome'], d['id'])

    @QtCore.pyqtSlot(int)
    def on_lotsCb_currentIndexChanged(self, idx):
        lotId = self.lotsCb.itemData(idx)
        self.priorityLb.setText('')
        if not lotId:
            return
        lot = next(filter(lambda item: item['id'] == lotId, self.lots), None)
        if lot is None:
            return
        prioridade = lot.get('prioridade')
        self.priorityLb.setText('<b>{}</b>'.format('sem prioridade (fim da fila)' if prioridade is None else prioridade))

    def setUserId(self, userId):
        self.userId = userId

    def getUserId(self):
        return self.userId

    def getData(self):
        data = {
            'usuario_uuid': self.getUserId(),
            'lote_id' : self.lotsCb.itemData(
                self.lotsCb.currentIndex()
            )
        }
        if self.isEditMode():
            data['id'] = self.getCurrentId()
        return data

    def setData(self, data):
        self.lotsCb.setCurrentIndex(self.lotsCb.findData(data['lote_id']))

    @QtCore.pyqtSlot(bool)
    def on_saveBtn_clicked(self):
        if not self.validInput():
            self.showError('Aviso', 'Preencha todos os campos!')
            return
        data = [self.getData()]
        if self.isEditMode():
            message = self.sap.updateUserLotProduction(
                data
            )
        else:
            message = self.sap.createUserLotProduction(
                data
            )
        self.accept()
        message and self.showInfo('Aviso', message)
