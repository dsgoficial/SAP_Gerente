import os
from qgis.PyQt import QtCore
from SAP_Gerente.widgets.inputDialog  import InputDialog
import logging

logger = logging.getLogger(__name__)

class AddBlockForm(InputDialog):

    save = QtCore.pyqtSignal()

    def __init__(self, controller, sap, qgis, parent=None):
        super(AddBlockForm, self).__init__(parent=parent)
        self.sap = sap
        self.setWindowTitle('Adicionar Bloco')
        self.loadCombo(self.lotsCb, [{'id': i['id'], 'value': i['nome']} for i in sorted(self.sap.getLots(), key=lambda l: l['nome'])])
        self.loadCombo(
            self.statusCb, 
            [
                {'id': i['code'], 'value': i['nome']} 
                for i in self.sap.getStatusDomain()
            ]
        )

    def getUiPath(self):
        return os.path.join(
            os.path.abspath(os.path.dirname(__file__)),
            '..',
            'uis',
            'addBlockForm.ui'
        )

    def parseInt(self, text):
        try:
            return int(text.strip())
        except (AttributeError, TypeError, ValueError):
            return None

    def validInput(self):
        return (
            self.nameLe.text()
            and
            self.parseInt(self.priorityLe.text()) is not None
            and
            self.lotsCb.itemData(self.lotsCb.currentIndex())
            and
            self.statusCb.itemData(self.statusCb.currentIndex())
        )

    def getData(self):
        data = {
            'nome': self.nameLe.text(),
            'prioridade': self.parseInt(self.priorityLe.text()),
            'lote_id': self.lotsCb.itemData(self.lotsCb.currentIndex()),
            'status_id': self.statusCb.itemData(self.statusCb.currentIndex())
        }
        if self.isEditMode():
            data['id'] = self.getCurrentId()
        return data

    def setData(self, data):
        self.setCurrentId(data['id'])
        self.nameLe.setText(data['nome'])
        self.priorityLe.setText(str(data['prioridade']))
        self.lotsCb.setCurrentIndex(self.lotsCb.findData(data['lote_id']))
        self.statusCb.setCurrentIndex(self.statusCb.findData(data['status_id']))
        
    def loadCombo(self, combo, data):
        combo.clear()
        combo.addItem('...', None)
        for row in data:
            combo.addItem(row['value'], row['id'])

    @QtCore.pyqtSlot(bool)
    def on_okBtn_clicked(self):
        if not self.validInput():
            self.showError('Aviso', 'Preencha todos os campos! A prioridade deve ser um número inteiro.')
            return
        try:
            data = [self.getData()]
            if self.isEditMode():
                message = self.sap.updateBlocks(
                    data
                )
            else:
                message = self.sap.createBlocks(
                    data
                )
            self.accept()
            message and self.showInfo('Aviso', message)
            self.save.emit()
        except Exception as e:
            logger.exception('Falha em AddBlockForm.on_okBtn_clicked')
            self.showError('Erro', str(e))
        