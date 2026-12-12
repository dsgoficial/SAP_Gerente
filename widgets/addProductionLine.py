import os, sys
from qgis.PyQt import QtCore, uic, QtWidgets, QtGui
import json
from SAP_Gerente.widgets.inputDialogV2  import InputDialogV2

def normalizeProductionLine(linha):
    """O JSON oficial do configuracoes_producao no contrato do SAP 3.0.

    O arquivo traz `tipo_produto_id` e `versao`, do SAP 2.3.5. No SAP 3.0 o
    campo é `subtipo_produto_id`, com os mesmos códigos (`fluxo_schema.js` do
    servidor), e `versao` não existe: o servidor recusa as duas chaves. A
    conversão evita editar uma cópia do arquivo à mão.
    """
    if not isinstance(linha, dict):
        return linha
    linha = dict(linha)
    if 'tipo_produto_id' in linha:
        tipo = linha.pop('tipo_produto_id')
        linha.setdefault('subtipo_produto_id', tipo)
    linha.pop('versao', None)
    return linha

class AddProductionLine(InputDialogV2):

    def __init__(self, controller, qgis, sap, parent=None):
        super(AddProductionLine, self).__init__(parent=parent)
        self.sap = sap

    def getUiPath(self):
        return os.path.join(
            os.path.abspath(os.path.dirname(__file__)),
            '..',
            'uis',
            'addProductionLine.ui'
        )

    def validInput(self):
        return self.pathFileLe.text() and self.getFileData()

    def getFileData(self):
        filePath = self.pathFileLe.text()
        data = ''
        # UTF-8 explícito: os JSONs do configuracoes_producao têm acento, e o
        # padrão do Windows (cp1252) os lia errado.
        with open(filePath, 'r', encoding='utf-8') as f:
            data = f.read()
        return normalizeProductionLine(json.loads(data))

    def getData(self):
        return {
            'linha_producao' : self.getFileData()
        }

    @QtCore.pyqtSlot(bool)
    def on_fileBtn_clicked(self):
        filePath = QtWidgets.QFileDialog.getOpenFileName(self, 
                                                   '',
                                                   "Desktop",
                                                  '*.json *.JSON')
        self.pathFileLe.setText(filePath[0])

    @QtCore.pyqtSlot(bool)
    def on_okBtn_clicked(self):
        if not self.validInput():
            self.showError('Aviso', 'Preencha todos os campos e selecione um arquivo (.json) com a linha de produção!')
            return
        try:
            message = self.sap.createProductLine(self.getData())
        except Exception as e:
            # A janela fica aberta com o motivo, para corrigir o arquivo.
            self.showError('Aviso', str(e))
            return
        message and self.showInfo('Aviso', message)
        self.accept()

    @QtCore.pyqtSlot(bool)
    def on_cancelBtn_clicked(self):
        self.close()
    
