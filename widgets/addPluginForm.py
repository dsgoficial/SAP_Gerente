import os, sys
from qgis.PyQt import QtCore, uic, QtWidgets, QtGui
from SAP_Gerente.widgets.inputDialogV2  import InputDialogV2
from SAP_Gerente.modules.sap.api.contrato import CLIENTES_PLUGIN, CLIENTE_PLUGIN_PADRAO
import re

class AddPluginForm(InputDialogV2):

    save = QtCore.pyqtSignal()

    def __init__(self, sap, parent=None, cliente=CLIENTE_PLUGIN_PADRAO):
        super(AddPluginForm, self).__init__(parent=parent)
        self.sap = sap
        # O cliente cuja lista de plugins exigidos recebe este (a escolha da
        # lista em "Gerenciador Plugins"); vai no corpo como `cliente`.
        self.cliente = cliente
        rotulo = dict((c, r) for r, c in CLIENTES_PLUGIN).get(cliente, cliente)
        self.setWindowTitle('{0} ({1})'.format(self.windowTitle(), rotulo))

    def getUiPath(self):
        return os.path.join(
            os.path.abspath(os.path.dirname(__file__)),
            '..',
            'uis',
            'addPluginForm.ui'
        )
    
    def validInput(self):
        if not self.nameLe.text():
            self.showError('Aviso', 'Preencha todos os campos!')
            return False
        if not  re.search(r'^\d+(\.\d+){0,2}$', self.versionLe.text()):
            self.showError('Aviso', 'Versão mínima incorreta!')
            return False
        return True

    def getData(self):
        data = {
            'nome' : self.nameLe.text(),
            'versao_minima' : self.versionLe.text(),
            'cliente' : self.cliente
        }
        if self.isEditMode():
            data['id'] = int(self.getCurrentId())
        return data

    def setData(self, data):
        self.cliente = data.get('cliente') or self.cliente
        self.setCurrentId(data['id'])
        self.nameLe.setText(data['nome'])
        self.versionLe.setText(data['versao_minima'])

    @QtCore.pyqtSlot(bool)
    def on_okBtn_clicked(self):
        try:
            if not self.validInput():
                return
            data = self.getData()
            if self.isEditMode():
                message = self.sap.updatePlugins([data])
            else:
                message = self.sap.createPlugins([data])
            message and self.showInfo('Aviso', message)
            self.accept()
        except Exception as e:
            self.showError('Aviso', str(e))
