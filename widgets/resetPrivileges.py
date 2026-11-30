import os
from qgis.PyQt import QtCore, QtWidgets
from SAP_Gerente.widgets.dockWidget  import DockWidget
import logging

logger = logging.getLogger(__name__)
 
class  ResetPrivileges(DockWidget):

    def __init__(self, sapCtrl):
        super(ResetPrivileges, self).__init__(controller=sapCtrl)
        self.setWindowTitle('Redefinir Permissões')

    def getUiPath(self):
        return os.path.join(
            os.path.abspath(os.path.dirname(__file__)),
            '..',
            'uis', 
            "resetPrivileges.ui"
        )

    def clearInput(self):
        pass

    def validInput(self):
        return  True

    def runFunction(self):
        QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.CursorShape.WaitCursor)
        try:
            result = self.controller.resetSapPrivileges()
            QtWidgets.QApplication.restoreOverrideCursor()
            if result:
                self.showInfo('Sucesso', result)
            else:
                self.showError('Erro', 'Não foi possível redefinir as permissões.')
        except Exception as e:
            logger.exception('Falha em ResetPrivileges.runFunction')
            QtWidgets.QApplication.restoreOverrideCursor()
            self.showError('Erro', str(e))
        