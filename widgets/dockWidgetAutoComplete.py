import os
from qgis.PyQt import QtCore, uic, QtWidgets, QtGui

from SAP_Gerente.modules.utils.factories.utilsFactory import UtilsFactory
from .confirmacao import confirmar, AVISO_PADRAO

class DockWidgetAutoComplete(QtWidgets.QDialog):

    # Texto do "tem certeza?" antes de executar (None = executa direto).
    CONFIRMACAO = None
    AVISO_CONFIRMACAO = AVISO_PADRAO

    def __init__(self, 
            controller,
            messageFactory=UtilsFactory().createMessageFactory()
        ):
        super(DockWidgetAutoComplete, self).__init__()
        uic.loadUi(self.getUiPath(), self)
        self.controller = controller
        self.messageFactory = messageFactory
        self.loadIconBtn(self.extractFieldBtn, self.getExtractIconPath(), 'Extrair valores mediante seleções')

    def getConfirmacao(self):
        """Texto do aviso de confirmação; as telas podem sobrescrever para citar os dados escolhidos."""
        return self.CONFIRMACAO

    def loadIconBtn(self, button, pathIcon, toolTip):
        button.setIcon(QtGui.QIcon(pathIcon))
        button.setIconSize(QtCore.QSize(24,24))
        button.setToolTip(toolTip)

    def getExtractIconPath(self):
        return os.path.join(
            os.path.abspath(os.path.dirname(__file__)),
            '..',
            'icons',
            'extract.png'
        )

    def showInfoMessageBox(self, title, message):
        infoMessageBox = self.messageFactory.createMessage('InfoMessageBox')
        infoMessageBox.show(self, title, message)  
        
    def showErrorMessageBox(self, title, message):
        errorMessageBox = self.messageFactory.createMessage('ErrorMessageBox')
        errorMessageBox.show(self, title, message)

    def showError(self, title, message):
        errorMessageBox = self.messageFactory.createMessage('ErrorMessageBox')
        errorMessageBox.show(self, title, message)

    def showInfo(self, title, message):
        infoMessageBox = self.messageFactory.createMessage('InfoMessageBox')
        infoMessageBox.show(self, title, message)

    @QtCore.pyqtSlot(bool)
    def on_extractFieldBtn_clicked(self):
        self.autoCompleteInput()
        
    @QtCore.pyqtSlot(bool)
    def on_okBtn_clicked(self):
        if not self.validInput():
            self.showErrorMessageBox('Aviso', "<p>Preencha todos os campos!</p>")
            return
        texto = self.getConfirmacao()
        if texto and not confirmar(self, texto, self.AVISO_CONFIRMACAO):
            return
        self.runFunction()
        self.showInfo('Aviso', 'Executado com sucesso!')
        self.clearInput()

    