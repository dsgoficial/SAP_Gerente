import os
from qgis.PyQt import QtCore, QtWidgets
from SAP_Gerente.widgets.dockWidget import DockWidget
import logging

logger = logging.getLogger(__name__)


class LimparLogsServidor(DockWidget):

    CONFIRMACAO = 'Apagar do servidor do SAP o log com mais de 3 dias?'

    def __init__(self, sapCtrl, sap):
        super(LimparLogsServidor, self).__init__(controller=sapCtrl)
        self.sap = sap
        self.setWindowTitle('Limpar Logs do Servidor')

    def getUiPath(self):
        return os.path.join(
            os.path.abspath(os.path.dirname(__file__)),
            '..',
            'uis',
            "limparLogsServidor.ui"
        )

    def clearInput(self):
        pass

    def validInput(self):
        return True

    def runFunction(self):
        QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.CursorShape.WaitCursor)
        try:
            message = self.sap.deleteLogsAntigos()
            self.showInfo('Sucesso', message or 'Log antigo removido com sucesso!')
        except Exception as e:
            logger.exception('Falha em LimparLogsServidor.runFunction')
            self.showError('Erro', f'Ocorreu um erro ao limpar o log: {str(e)}')
        finally:
            QtWidgets.QApplication.restoreOverrideCursor()
