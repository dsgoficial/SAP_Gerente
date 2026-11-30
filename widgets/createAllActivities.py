import os
from qgis.PyQt import QtCore
from .inputDialog  import InputDialog 
import logging

logger = logging.getLogger(__name__)

class CreateAllActivities(InputDialog):

    def __init__(self, sapCtrl, sap):
        super(CreateAllActivities, self).__init__(controller=sapCtrl)
        self.loadProjects(self.controller.getSapProjects())
        self.setWindowTitle('Criar Todas as Atividades')
        self.sap = sap

    def getUiPath(self):
        return os.path.join(
            os.path.abspath(os.path.dirname(__file__)),
            '..',
            'uis', 
            "createAllActivities.ui"
        )

    def loadProjects(self, data):
        self.projectsCb.clear()
        self.projectsCb.addItem('...', None)
        for d in data:
            self.projectsCb.addItem(d['nome'], d['id'])

    @QtCore.pyqtSlot(int)
    def on_projectsCb_currentIndexChanged(self, currentIndex):
        if currentIndex < 1:
            self.lotsCb.clear()
            return
        self.loadLots(self.projectsCb.currentText())

    def loadLots(self, projectName):
        steps = self.controller.getSapStepsByTag(tag='lote', sortByTag='lote', tagFilter=('projeto', projectName))
        self.lotsCb.clear()
        self.lotsCb.addItem('...', None)
        for step in steps:
            self.lotsCb.addItem(step['lote'], step['lote_id'])

    @QtCore.pyqtSlot(bool)
    def on_okBtn_clicked(self):
        if not (
                self.projectsCb.itemData(self.projectsCb.currentIndex())
                and
                self.lotsCb.itemData(self.lotsCb.currentIndex())
            ):
            self.showError('Erro', 'Preencha todos os dados!')
            return
        try:
            message = self.sap.createAllActivities({
                'lote_id': self.lotsCb.itemData(self.lotsCb.currentIndex()),
                'atividades_revisao': self.createRevisionCbx.isChecked(),
                'atividades_revisao_correcao': self.createRevisionCorrectionCbx.isChecked(),
                'atividades_revisao_final': self.createRevisionFinalCbx.isChecked()
            })
            message and self.showInfo('Aviso', message)
            self.accept()
        except Exception as e:
            logger.exception('Falha em CreateAllActivities.on_okBtn_clicked')
            self.showError('Aviso', str(e))