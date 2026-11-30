import os
from qgis.PyQt import QtCore, QtWidgets
from SAP_Gerente.widgets.dockWidget  import DockWidget
import logging

logger = logging.getLogger(__name__)
 
class  DeleteLoteWithoutProduct(DockWidget):

    CONFIRMACAO = (
        'Apagar TODOS os lotes que não têm nenhum produto, junto com as unidades de trabalho, '
        'etapas, blocos e o PIT deles?'
    )

    def __init__(self, sapCtrl):
        super(DeleteLoteWithoutProduct, self).__init__(controller=sapCtrl)
        self.setWindowTitle('Deletar Lote sem Produto')

    def getUiPath(self):
        return os.path.join(
            os.path.abspath(os.path.dirname(__file__)),
            '..',
            'uis', 
            "deleteLoteWithoutProduct.ui"
        )

    def clearInput(self):
        pass

    def validInput(self):
        return  True

    def runFunction(self):
        QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.CursorShape.WaitCursor)
        try:
            success, message = self.controller.deleteSAPLoteWithoutProduct()
            if success:
                self.showInfo('Sucesso', message or 'Lotes sem produtos removidos com sucesso!')
            else:
                self.showError('Erro', message or 'Ocorreu um erro ao remover lotes sem produtos.')
        except Exception as e:
            logger.exception('Falha em DeleteLoteWithoutProduct.runFunction')
            self.showError('Erro', f'Ocorreu um erro inesperado: {str(e)}')
        finally:
            QtWidgets.QApplication.restoreOverrideCursor()
