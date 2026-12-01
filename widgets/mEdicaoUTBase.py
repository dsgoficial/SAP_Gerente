# -*- coding: utf-8 -*-
"""Base das telas de edição de geometria de unidade de trabalho (Redesenhar, Cortar e Unir).

As três telas têm o mesmo fluxo: extrair o(s) id(s) da(s) unidade(s) de trabalho da camada
`editUT`, extrair o EWKT das feições selecionadas na camada ativa e chamar uma rota do SAP.
Cada tela concreta só declara o título, o arquivo .ui, a rota do SAP e quantas unidades
de trabalho / feições aceita.
"""
import os
import logging
from qgis.PyQt import QtCore, uic, QtWidgets, QtGui
from SAP_Gerente.modules.utils.factories.utilsFactory import UtilsFactory
from qgis import core
from qgis.utils import iface

logger = logging.getLogger(__name__)


class MEdicaoUTBase(QtWidgets.QDialog):
    TITULO = ''
    UI = ''
    METODO_SAP = ''
    # Quantas unidades de trabalho e feições de reshape a tela aceita (várias ou exatamente uma).
    VARIAS_UT = False
    VARIAS_FEICOES = False
    MSG_UT = 'Selecione apenas uma unidade de trabalho!'
    MSG_FEICAO = ''

    def __init__(self, controller, qgis, sap, messageFactory=None):
        super(MEdicaoUTBase, self).__init__()
        uic.loadUi(self.getUiPath(), self)
        self.controller = controller
        self.qgis = qgis
        self.sap = sap
        self.messageFactory = messageFactory or UtilsFactory().createMessageFactory()
        self.loadIconBtn(self.extractFieldBtn, self.getExtractIconPath(), 'Extrair valores mediante seleções')
        self.loadIconBtn(self.extractEWKTBtn, self.getExtractIconPath(), 'Extrair valores mediante seleções')
        self.setWindowTitle(self.TITULO)

    def getUiPath(self):
        return os.path.join(os.path.abspath(os.path.dirname(__file__)), '..', 'uis', self.UI)

    def loadIconBtn(self, button, pathIcon, toolTip):
        button.setIcon(QtGui.QIcon(pathIcon))
        button.setIconSize(QtCore.QSize(24, 24))
        button.setToolTip(toolTip)

    def getExtractIconPath(self):
        return os.path.join(os.path.abspath(os.path.dirname(__file__)), '..', 'icons', 'extract.png')

    def showError(self, title, message):
        errorMessageBox = self.messageFactory.createMessage('ErrorMessageBox')
        errorMessageBox.show(self, title, message)

    def showInfo(self, title, message):
        infoMessageBox = self.messageFactory.createMessage('InfoMessageBox')
        infoMessageBox.show(self, title, message)

    @QtCore.pyqtSlot(bool)
    def on_extractEWKTBtn_clicked(self):
        layer = iface.activeLayer()
        selectedFeatures = layer.selectedFeatures()
        quantidadeValida = len(selectedFeatures) > 1 if self.VARIAS_FEICOES else len(selectedFeatures) == 1
        if not quantidadeValida:
            self.showError('Aviso', self.MSG_FEICAO)
            return
        ewkts = [
            self.qgis.geometryToEwkt(feat.geometry(), layer.crs().authid(), 'EPSG:4326')
            for feat in selectedFeatures
        ]
        self.ewktLe.setText('|'.join(ewkts))

    @QtCore.pyqtSlot(bool)
    def on_extractFieldBtn_clicked(self):
        values = self.controller.getValuesFromLayer('editUT', 'workUnit')
        quantidade = len(values.split(','))
        quantidadeValida = quantidade > 1 if self.VARIAS_UT else quantidade == 1
        if not quantidadeValida:
            self.showError('Aviso', self.MSG_UT)
            return
        self.workspacesIdLe.setText(values)

    @QtCore.pyqtSlot(bool)
    def on_okBtn_clicked(self):
        if not self.validInput():
            self.showError('Aviso', "<p>Preencha todas as entradas ou entrada inválida!</p>")
            return
        getattr(self.sap, self.METODO_SAP)(self.getWorkspaces(), self.getEWKT())
        self.showInfo('Aviso', 'Executado com sucesso!')

    def validInput(self):
        return bool(self.workspacesIdLe.text() and self.isValidEWKT())

    def getWorkspaces(self):
        """Id (ou lista de ids, nas telas que aceitam várias) das unidades de trabalho."""
        if self.VARIAS_UT:
            return [int(d) for d in self.workspacesIdLe.text().split(',') if d]
        return int(self.workspacesIdLe.text())

    def getEWKTs(self):
        return [d for d in self.ewktLe.text().split('|') if d]

    def getEWKT(self):
        """Lista de EWKT (nas telas que aceitam várias feições) ou o texto único."""
        return self.getEWKTs() if self.VARIAS_FEICOES else self.ewktLe.text()

    def isValidEWKT(self):
        ewkts = self.getEWKTs() if self.VARIAS_FEICOES else [self.ewktLe.text()]
        if not ewkts or not all(ewkts):
            return False
        return all(core.QgsGeometry().fromWkt(ewkt.split(';')[1]).isGeosValid() for ewkt in ewkts)
