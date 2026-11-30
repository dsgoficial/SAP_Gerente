# -*- coding: utf-8 -*-
from qgis.PyQt import QtCore, uic, QtWidgets
from SAP_Gerente.modules.utils.factories.utilsFactory import UtilsFactory


class InputDialog(QtWidgets.QDialog):
    """Base unica dos formularios de entrada (substitui InputDialog e InputDialogV2).

    - Ao abrir fora do modo de edicao, chama clearInput() para limpar os campos.
    - Em modo de edicao (activeEditMode(True)) os campos preenchidos sao preservados.
    - O botao cancelBtn, quando existe no .ui, fecha o formulario com reject().
    """

    def __init__(self,
            controller=None,
            parent=None,
            messageFactory=UtilsFactory().createMessageFactory()
        ):
        super(InputDialog, self).__init__(parent=parent)
        uic.loadUi(self.getUiPath(), self)
        self.messageFactory = messageFactory
        self.controller = controller
        self.currentId = None
        self.editMode = False

    def clearInput(self):
        pass

    def activeEditMode(self, b):
        self.editMode = b

    def isEditMode(self):
        return self.editMode

    def setCurrentId(self, currentId):
        self.currentId = currentId

    def getCurrentId(self):
        return self.currentId

    def setController(self, controller):
        self.controller = controller

    def getController(self):
        return self.controller

    def showEvent(self, e):
        if not self.isEditMode():
            self.clearInput()
        super().showEvent(e)

    def showError(self, title, message):
        errorMessageBox = self.messageFactory.createMessage('ErrorMessageBox')
        errorMessageBox.show(self, title, message)

    def showInfo(self, title, message):
        infoMessageBox = self.messageFactory.createMessage('InfoMessageBox')
        infoMessageBox.show(self, title, message)

    @QtCore.pyqtSlot(bool)
    def on_cancelBtn_clicked(self):
        self.reject()

    def closeEvent(self, e):
        self.closeChildren(QtWidgets.QDialog)
        super().closeEvent(e)

    def closeChildren(self, typeWidget):
        [ d.close() for d in self.findChildren(typeWidget) ]
