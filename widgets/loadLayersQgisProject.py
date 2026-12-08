import os, sys, copy
from qgis.PyQt import QtCore, uic, QtWidgets, QtGui
from SAP_Gerente.widgets.dockWidget  import DockWidget
 
class LoadLayersQgisProject(DockWidget):

    def __init__(self, controller, sap):
        super(LoadLayersQgisProject, self).__init__(controller=controller)
        self.sap = sap
        self.setWindowTitle('Carregar Camadas de Acompanhamento')
        self.projectInProgressCkb.setChecked(True)
        self.lotInProgressCkb.setChecked(True)
        self.updateCheckboxes()

        # O filtro é o LOTE (2.6.0; era o bloco, que saiu do SAP 3.0): os lotes
        # não encerrados, pelo nome. O dado do item é a linha do lote inteira
        # (o controlador lê o `id`).
        self.loadCombo(
            self.lotCb,
            [
                {'id': i, 'value': i['nome']}
                for i in sorted(self.sap.getLots(), key=lambda l: l['nome'])
            ]
        )

    def updateCheckboxes(self):
        # Se projetos em andamento estiver desmarcado, desabilitar e desmarcar lotes
        if not self.projectInProgressCkb.isChecked():
            self.lotInProgressCkb.setEnabled(False)
            self.lotInProgressCkb.setChecked(False)
        else:
            self.lotInProgressCkb.setEnabled(True)

    @QtCore.pyqtSlot(int)
    def on_projectInProgressCkb_stateChanged(self, state):
        self.updateCheckboxes()

    def loadCombo(self, combo, data):
        combo.clear()
        combo.addItem('Todos os lotes', None)
        for row in data:
            combo.addItem(row['value'], row['id'])

    def getUiPath(self):
        return os.path.join(
            os.path.abspath(os.path.dirname(__file__)),
            '..',
            'uis', 
            "loadLayersQgisProject.ui"
        )

    def clearInput(self):
        pass

    def validInput(self):
        return True

    def runFunction(self):
        QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.CursorShape.WaitCursor)
        try:
            self.controller.loadLayersQgisProject(
                self.projectInProgressCkb.isChecked(),
                self.lotCb.itemData(self.lotCb.currentIndex()),
                self.lotInProgressCkb.isChecked()
            )
        finally:
            QtWidgets.QApplication.restoreOverrideCursor()
        self.close()