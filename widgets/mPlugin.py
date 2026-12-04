# -*- coding: utf-8 -*-
import os, sys
from qgis.PyQt import QtCore, uic, QtWidgets, QtGui
from SAP_Gerente.config import Config
from SAP_Gerente.widgets.mDialogV2  import MDialogV2
from .addPluginForm import AddPluginForm
from SAP_Gerente.modules.sap.api.contrato import CLIENTES_PLUGIN, CLIENTE_PLUGIN_PADRAO
import json

class MPlugin(MDialogV2):
    
    def __init__(self, controller, qgis, sap):
        super(MPlugin, self).__init__(controller=controller)
        self.sap = sap
        self.addForm = None
        self.tableWidget.setColumnHidden(4, True)
        self.criarCliente()
        self.fetchTableData()

    def criarCliente(self):
        # A lista dos plugins exigidos no login é POR CLIENTE (decisão do
        # chefe, 2026-12-03): o combo escolhe de qual cliente ela é, e o
        # formulário grava o plugin novo nesse cliente.
        self.clienteCb = QtWidgets.QComboBox(self)
        for rotulo, cliente in CLIENTES_PLUGIN:
            self.clienteCb.addItem(rotulo, cliente)
        self.clienteCb.setCurrentIndex(self.clienteCb.findData(CLIENTE_PLUGIN_PADRAO))
        linha = QtWidgets.QHBoxLayout()
        linha.addWidget(QtWidgets.QLabel('Cliente:', self))
        linha.addWidget(self.clienteCb)
        self.gridLayout.removeWidget(self.searchLe)
        linha.addWidget(self.searchLe, 1)
        self.gridLayout.addLayout(linha, 0, 0)
        self.clienteCb.currentIndexChanged.connect(self.fetchTableData)

    def cliente(self):
        return self.clienteCb.itemData(self.clienteCb.currentIndex()) or CLIENTE_PLUGIN_PADRAO

    def fetchTableData(self, *args):
        self.addRows(self.sap.getPlugins(self.cliente()))

    def getColumnsIndexToSearch(self):
        return [2,3]

    def getUiPath(self):
        return os.path.join(
            os.path.abspath(os.path.dirname(__file__)),
            '..',
            'uis',
            'mPlugin.ui'
        )

    def addRows(self, models):
        self.clearAllItems()
        for data in models:
            self.addRow(
                data['id'],
                data['nome'],
                data['versao_minima'],
                json.dumps(data)
            )
        self.adjustColumns()

    def addRow(self, primaryKey, name, version, dump):
        idx = self.getRowIndex(primaryKey)
        if idx < 0:
            idx = self.tableWidget.rowCount()
            self.tableWidget.insertRow(idx)
        self.tableWidget.setItem(idx, 0, self.createNotEditableItemNumber(primaryKey))
        self.tableWidget.setItem(idx, 2, self.createNotEditableItem(name))
        self.tableWidget.setItem(idx, 3, self.createNotEditableItem(version))
        self.tableWidget.setItem(idx, 4, self.createNotEditableItem(dump))

        optionColumn = 1
        self.tableWidget.setCellWidget(
            idx, 
            optionColumn, 
            self.createRowEditWidget(
                self.tableWidget,
                idx, 
                optionColumn, 
                self.handleEditBtn, 
                self.handleDeleteBtn
            )
        )

    def handleEditBtn(self, index):
        data = self.getRowData(index.row())
        self.addForm.close() if self.addForm else None
        self.addForm = AddPluginForm(
            self.sap,
            self,
            cliente=self.cliente()
        )
        self.addForm.activeEditMode(True)
        self.addForm.setData(data)
        self.addForm.accepted.connect(self.fetchTableData)
        self.addForm.show()

    def handleDeleteBtn(self, index):
        data = self.getRowData(index.row())
        message = self.sap.deletePlugins([data['id']])
        message and self.showInfo('Aviso', message)
        self.fetchTableData()

    def getRowIndex(self, primaryKey):
        for idx in range(self.tableWidget.rowCount()):
            if not (
                    primaryKey == self.tableWidget.model().index(idx, 0).data()
                ):
                continue
            return idx
        return -1

    def getRowData(self, rowIndex):
        return {
            'id': int(self.tableWidget.model().index(rowIndex, 0).data()),
            'nome': self.tableWidget.model().index(rowIndex, 2).data(),
            'versao_minima': self.tableWidget.model().index(rowIndex, 3).data(),
            'cliente': self.cliente(),
        }

    @QtCore.pyqtSlot(bool)
    def on_addFormBtn_clicked(self):
        self.addForm.close() if self.addForm else None
        self.addForm = AddPluginForm(
            self.sap,
            self,
            cliente=self.cliente()
        )
        self.addForm.accepted.connect(self.fetchTableData)
        self.addForm.show()