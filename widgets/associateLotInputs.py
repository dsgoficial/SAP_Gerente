# -*- coding: utf-8 -*-
# "Associar Insumos ao Lote" (2.6.0, SAP 3.57.0): associa um grupo de insumo às
# unidades de trabalho do lote nas subfases escolhidas, por
# `POST /producao/lote/insumos {lote_id, subfase_ids, grupo_insumo_id,
# estrategia_id, caminho_padrao}`. É o "Associar Insumos ao Bloco"
# (`associateBlockInputs.py`) com o combo de lote no lugar do de bloco; o `.ui`
# (`associateLotInputs.ui`) é o único que promove o `SubphasesSelector`.
import os
from qgis.PyQt import QtCore, uic, QtWidgets, QtGui
from SAP_Gerente.widgets.inputDialogV2  import InputDialogV2


class AssociateLotInputs(InputDialogV2):

    def __init__(self, inputGroups, controller, qgis, sap):
        super(AssociateLotInputs, self).__init__(controller=controller)
        self.sap = sap
        self.loadCombo(
            self.inputGroupsCb,
            [ {'id': d['id'], 'value': d['nome']} for d in inputGroups]
        )
        self.loadCombo(
            self.associationStrategyCb,
            [ {'id': d['code'], 'value': d['nome']} for d in self.controller.getSapAssociationStrategies()]
        )
        self.loadCombo(
            self.lotsCb,
            [ {'id': d['id'], 'value': d['nome']} for d in sorted(self.sap.getLots(), key=lambda l: l['nome'])]
        )
        self.subphasesSelector.setup(
            self.sap.getProjects(),
            self.sap.getSubphases()
        )
        self.setWindowTitle('Associar Insumos ao Lote')

    def getUiPath(self):
        return os.path.join(
            os.path.abspath(os.path.dirname(__file__)),
            '..',
            'uis',
            "associateLotInputs.ui"
        )

    def loadCombo(self, combo, data):
        combo.clear()
        combo.addItem('...', None)
        for row in data:
            combo.addItem(row['value'], row['id'])

    @QtCore.pyqtSlot(bool)
    def on_okBtn_clicked(self):
        data = self.getData()
        if not (
            data['lote_id'] and data['grupo_insumo_id'] and data['estrategia_id'] and data['subfase_ids']
        ):
            self.showError('Aviso', 'Preencha os dados!')
            return
        message = self.sap.createLotInputs(data)
        message and self.showInfo('Aviso', message)

    def getData(self):
        return {
            'lote_id': self.lotsCb.itemData(self.lotsCb.currentIndex()),
            'grupo_insumo_id': self.inputGroupsCb.itemData(self.inputGroupsCb.currentIndex()),
            'estrategia_id': self.associationStrategyCb.itemData(self.associationStrategyCb.currentIndex()),
            'caminho_padrao': self.defaultPathLe.text(),
            'subfase_ids': self.subphasesSelector.getStepsIds()
        }
