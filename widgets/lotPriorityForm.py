# -*- coding: utf-8 -*-
# A prioridade de UM lote na fila (2.6.0; nasceu do "Adicionar Bloco",
# `addBlockForm.py`, sem o nome e o status, que eram do bloco: o nome e o status
# são os do lote do acervo, e não se editam aqui). Grava por
# `PUT /producao/prioridade_lote {prioridades: [{lote_id, prioridade}]}`, que
# cria a linha do lote que não tem e muda a do que tem. A prioridade é um
# INTEGER do banco (menor sai primeiro), e o servidor a recusa fora do intervalo
# de 32 bits ou como texto.
import os
from qgis.PyQt import QtCore, uic, QtWidgets, QtGui
from SAP_Gerente.widgets.inputDialogV2  import InputDialogV2

INTEIRO_MIN = -2147483648
INTEIRO_MAX = 2147483647


class LotPriorityForm(InputDialogV2):

    save = QtCore.pyqtSignal()

    def __init__(self, controller, sap, qgis, parent=None):
        super(LotPriorityForm, self).__init__(parent=parent)
        self.sap = sap
        self.setWindowTitle('Prioridade do Lote')
        self.loadCombo(
            self.lotsCb,
            [{'id': i['id'], 'value': i['nome']} for i in sorted(self.sap.getLots(), key=lambda l: l['nome'])]
        )

    def getUiPath(self):
        return os.path.join(
            os.path.abspath(os.path.dirname(__file__)),
            '..',
            'uis',
            'lotPriorityForm.ui'
        )

    def parseInt(self, text):
        try:
            valor = int(str(text).strip())
        except (AttributeError, TypeError, ValueError):
            return None
        return valor if INTEIRO_MIN <= valor <= INTEIRO_MAX else None

    def getLotId(self):
        return self.lotsCb.itemData(self.lotsCb.currentIndex())

    def validInput(self):
        return (
            self.getLotId()
            and
            self.parseInt(self.priorityLe.text()) is not None
        )

    def getData(self):
        return {
            'lote_id': self.getLotId(),
            'prioridade': self.parseInt(self.priorityLe.text())
        }

    def setData(self, data):
        # Na edição o lote é fixo: a prioridade é do lote da linha. O lote
        # encerrado (fora do combo dos lotes em andamento) entra com o nome dele.
        self.setCurrentId(data['lote_id'])
        idx = self.lotsCb.findData(data['lote_id'])
        if idx < 0:
            self.lotsCb.addItem(data.get('lote') or str(data['lote_id']), data['lote_id'])
            idx = self.lotsCb.count() - 1
        self.lotsCb.setCurrentIndex(idx)
        self.lotsCb.setEnabled(False)
        prioridade = data.get('prioridade')
        self.priorityLe.setText('' if prioridade is None else str(prioridade))

    def loadCombo(self, combo, data):
        combo.clear()
        combo.addItem('...', None)
        for row in data:
            combo.addItem(row['value'], row['id'])

    @QtCore.pyqtSlot(bool)
    def on_okBtn_clicked(self):
        if not self.validInput():
            self.showError('Aviso', 'Escolha o lote e informe a prioridade como número inteiro (menor sai primeiro).')
            return
        try:
            message = self.sap.updatePrioridadeLotes([self.getData()])
            self.accept()
            message and self.showInfo('Aviso', message)
            self.save.emit()
        except Exception as e:
            self.showError('Erro', str(e))
