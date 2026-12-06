import os, sys
from qgis.PyQt import QtCore, uic, QtWidgets, QtGui
from SAP_Gerente.widgets.inputDialogV2  import InputDialogV2
from SAP_Gerente.config import Config
from SAP_Gerente.modules.sap.api.contrato import (
    CLIENTES_PLUGIN, CLIENTE_PLUGIN_PADRAO, CLIENTE_DO_GERENTE, PLUGIN_DO_GERENTE, avisoPisoDoGerente
)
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

    def versoesInstaladas(self):
        # As versões que o login deste Gerente manda (`getPluginsVersions`, a
        # mesma lista do `authUser`); o próprio Gerente pela `Config` se a lista
        # não o trouxer.
        versoes = {}
        try:
            versoes = dict(
                (p['nome'], p['versao']) for p in (self.sap.qgis.getPluginsVersions() or [])
            )
        except Exception:
            versoes = {}
        versoes.setdefault(PLUGIN_DO_GERENTE, Config.VERSION)
        return versoes

    def confirmaPisoDoGerente(self, data):
        # O piso do `sap_fg` acima do que este Gerente tem o tranca fora do QGIS
        # (decisão do chefe, 2026-12-05): só grava com confirmação explícita.
        if data.get('cliente') != CLIENTE_DO_GERENTE:
            return True
        aviso = avisoPisoDoGerente(data['nome'], data['versao_minima'], self.versoesInstaladas())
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
    def on_okBtn_clicked(self):
        try:
            if not self.validInput():
                return
            data = self.getData()
            if not self.confirmaPisoDoGerente(data):
                return
            if self.isEditMode():
                message = self.sap.updatePlugins([data])
            else:
                message = self.sap.createPlugins([data])
            message and self.showInfo('Aviso', message)
            self.accept()
        except Exception as e:
            self.showError('Aviso', str(e))
