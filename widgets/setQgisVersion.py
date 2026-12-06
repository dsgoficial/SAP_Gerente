import os, sys
from qgis.PyQt import QtCore, uic, QtWidgets
from SAP_Gerente.widgets.inputDialogV2  import InputDialogV2
from SAP_Gerente.modules.sap.api.contrato import avisoQgisMinimo

class SetQgisVersion(InputDialogV2):

    def __init__(self, sap, parent=None):
        super(SetQgisVersion, self).__init__(parent=parent)
        self.sap = sap
        data = self.sap.getQgisVersion()
        self.qgisVersionLe.setText(data['versao_minima'])

    def getUiPath(self):
        return os.path.join(
            os.path.abspath(os.path.dirname(__file__)),
            '..',
            'uis',
            'setQgisVersion.ui'
        )

    def confirmaQgisMinimo(self, versaoMinima):
        # O SAP Gerente também é cobrado pelo QGIS mínimo (decisão do chefe,
        # 2026-12-05): acima do QGIS em uso, ele se tranca fora, e só grava com
        # confirmação explícita.
        try:
            versaoQgis = self.sap.qgis.getVersion()
        except Exception:
            versaoQgis = None
        aviso = avisoQgisMinimo(versaoMinima, versaoQgis)
        if not aviso:
            return True
        resposta = QtWidgets.QMessageBox.question(
            self,
            'Atenção: você pode se trancar fora',
            aviso,
            QtWidgets.QMessageBox.StandardButton.Yes | QtWidgets.QMessageBox.StandardButton.No,
            QtWidgets.QMessageBox.StandardButton.No
        )
        return resposta == QtWidgets.QMessageBox.StandardButton.Yes

    @QtCore.pyqtSlot(bool)
    def on_saveBtn_clicked(self):
        version = {
            "versao_minima": self.qgisVersionLe.text()
        }
        if not self.qgisVersionLe.text():
            self.showError('Aviso', 'Preencha todos os campos!')
            return
        if not self.confirmaQgisMinimo(version['versao_minima']):
            return
        try:
            message = self.sap.updateQgisVersion(version)
            message and self.showInfo('Aviso', message)
            self.accept()
        except Exception as e:
            self.showError('Aviso', str(e))
