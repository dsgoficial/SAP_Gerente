# -*- coding: utf-8 -*-
"""Telas de perfil com tabela editável: cada linha tem combos de lote, subfase e do item
do perfil (colunas ocultas, tema, menu), e o botão Salvar grava todas as linhas.

`MProfileTableBase` concentra a tabela, o Salvar, o Remover e o Copiar. Cada tela declara
o `.ui`, os formulários, os métodos do SAP e a chave do item; Menu acrescenta a coluna
"revisão" e o filtro de lotes finalizados por ganchos.
"""
import os
import json
import logging
from qgis.PyQt import QtCore, QtWidgets
from SAP_Gerente.widgets.mDialog import MDialog
from .profileForms import AddHiddenColumnsProfileForm, AddMenuProfileForm, AddThemesProfileForm
from .profileLotForms import AddHiddenColumnsProfileLotForm, AddMenuProfileLotForm, AddThemesProfileLotForm

logger = logging.getLogger(__name__)


class MProfileTableBase(MDialog):
    UI = ''
    FORM = None
    FORM_LOTE = None
    GET = ''
    UPDATE = ''
    DELETE = ''
    # Chave (nos dados do perfil) do item escolhido no combo da 4ª coluna.
    CHAVE = ''
    # Coluna oculta com os dados completos.
    COL_DUMP = 4

    def __init__(self, controller, qgis, sap):
        super(MProfileTableBase, self).__init__(controller=controller)
        self.tableWidget.setColumnHidden(self.COL_DUMP, True)
        self.groupData = {}
        self.sap = sap
        self.lots = []
        self.subphases = []
        self.itens = []
        self.formDlg = None
        self.formLoteDlg = None
        self.iniciar()
        self.setSubphases(self.sap.getSubphases())
        self.setItens(self.getItensSap())
        self.carregar()

    # Ganchos das telas -----------------------------------------------------
    def iniciar(self):
        """Preparação antes de carregar os dados (ex.: o filtro de finalizados do Menu)."""

    def getItensSap(self):
        raise NotImplementedError()

    def carregar(self):
        self.setLots(self.sap.getAllLots())
        self.fetchData()

    def addCelulasExtras(self, idx, d):
        """Células depois dos três combos (por padrão, os dados completos, ocultos)."""
        self.tableWidget.setItem(idx, self.COL_DUMP, self.createNotEditableItem(json.dumps(d)))

    def getRowDataExtras(self, rowIndex):
        return {}

    def getUpdatedRowExtras(self, row):
        return {}

    # -----------------------------------------------------------------------
    def getUiPath(self):
        return os.path.join(
            os.path.abspath(os.path.dirname(__file__)),
            '..',
            'uis',
            self.UI
        )

    def getColumnsIndexToSearch(self):
        return [0, 1]

    def setSubphases(self, subphases):
        self.subphases = subphases

    def setLots(self, lots):
        self.lots = lots

    def getLots(self):
        return [{'name': d['nome'], 'value': d['id'], 'data': d} for d in self.lots]

    def setItens(self, itens):
        self.itens = itens

    def getItens(self):
        return [{'name': d['nome'], 'value': d['id'], 'data': d} for d in self.itens]

    def createCheckBox(self, isChecked):
        wd = QtWidgets.QWidget()
        layout = QtWidgets.QHBoxLayout(wd)
        checkbox = QtWidgets.QCheckBox('', self.tableWidget)
        checkbox.setChecked(isChecked)
        checkbox.setFixedSize(QtCore.QSize(30, 30))
        checkbox.setIconSize(QtCore.QSize(20, 20))
        layout.addWidget(checkbox)
        layout.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        layout.setContentsMargins(0, 0, 0, 0)
        return wd

    def fetchData(self):
        self.addRows(getattr(self.sap, self.GET)())

    def addRows(self, data):
        self.clearAllItems()
        for d in data:
            self.addRow(d)
        self.adjustColumns()

    def addRow(self, d):
        relId = str(d['id'])
        idx = self.getRowIndex(relId)
        if idx < 0:
            idx = self.tableWidget.rowCount()
            self.tableWidget.insertRow(idx)
        self.tableWidget.setItem(idx, 0, self.createNotEditableItemNumber(relId))
        self.tableWidget.setCellWidget(idx, 1, self.createCombobox(idx, 1, self.getLots(), d['lote_id']))

        subphases = [s for s in self.subphases if s['lote_id'] == d['lote_id']]
        subphases.sort(key=lambda item: int(item['subfase_id']), reverse=True)
        self.tableWidget.setCellWidget(idx, 2, self.createCombobox(
            idx,
            2,
            [{'name': s['subfase'], 'value': s['subfase_id'], 'data': s} for s in subphases],
            d['subfase_id']
        ))
        self.tableWidget.setCellWidget(idx, 3, self.createCombobox(idx, 3, self.getItens(), d[self.CHAVE]))
        self.addCelulasExtras(idx, d)

    def getRowIndex(self, ruleId):
        if not ruleId:
            return -1
        for idx in range(self.tableWidget.rowCount()):
            if not (ruleId == self.tableWidget.model().index(idx, 0).data()):
                continue
            return idx
        return -1

    def _combo(self, rowIndex, col):
        return self.tableWidget.cellWidget(rowIndex, col).layout().itemAt(0).widget()

    def getRowData(self, rowIndex):
        data = {
            'id': int(self.tableWidget.model().index(rowIndex, 0).data()),
            self.CHAVE: self._combo(rowIndex, 3).itemData(self._combo(rowIndex, 3).currentIndex()),
            'lote_id': self._combo(rowIndex, 1).itemData(self._combo(rowIndex, 1).currentIndex()),
            'subfase_id': self._combo(rowIndex, 2).itemData(self._combo(rowIndex, 2).currentIndex())
        }
        data.update(self.getRowDataExtras(rowIndex))
        return data

    @QtCore.pyqtSlot(bool)
    def on_addBtn_clicked(self):
        self.formDlg = self.FORM(self.sap, self)
        self.formDlg.accepted.connect(self.fetchData)
        self.formDlg.show()

    def getUpdatedRows(self):
        rows = []
        for row in self.getAllTableData():
            if not row['id']:
                continue
            item = {
                'id': int(row['id']),
                self.CHAVE: int(row[self.CHAVE]),
                'lote_id': int(row['lote_id']),
                'subfase_id': int(row['subfase_id'])
            }
            item.update(self.getUpdatedRowExtras(row))
            rows.append(item)
        return rows

    def saveTable(self):
        updateData = self.getUpdatedRows()
        if not updateData:
            return
        try:
            message = getattr(self.sap, self.UPDATE)(updateData)
            message and self.showInfo('Aviso', message)
        except Exception as e:
            logger.exception('Falha em MProfileTableBase.saveTable')
            self.showError('Aviso', str(e))
        self.fetchData()

    def removeSelected(self):
        rowsIds = []
        while self.tableWidget.selectionModel().selectedRows():
            qModelIndex = self.tableWidget.selectionModel().selectedRows()[0]
            if self.getRowData(qModelIndex.row())['id']:
                rowsIds.append(int(self.getRowData(qModelIndex.row())['id']))
            self.tableWidget.removeRow(qModelIndex.row())
        if not rowsIds:
            return
        try:
            message = getattr(self.sap, self.DELETE)(rowsIds)
            message and self.showInfo('Aviso', message)
        except Exception as e:
            logger.exception('Falha em MProfileTableBase.removeSelected')
            self.showError('Aviso', str(e))

    @QtCore.pyqtSlot(bool)
    def on_copyBtn_clicked(self):
        if not self.getSelected():
            self.showInfo('Aviso', 'Selecione as linhas!')
            return
        self.formLoteDlg = self.FORM_LOTE(self.sap, self.getSelected(), self)
        self.formLoteDlg.accepted.connect(self.fetchData)
        self.formLoteDlg.show()

    def getSelected(self):
        rows = []
        for qModelIndex in self.tableWidget.selectionModel().selectedRows():
            if self.getRowData(qModelIndex.row())['id']:
                rows.append(self.getRowData(qModelIndex.row()))
        return rows


class MHiddenColumnsProfile(MProfileTableBase):
    UI = 'mHiddenColumnsProfile.ui'
    FORM = AddHiddenColumnsProfileForm
    FORM_LOTE = AddHiddenColumnsProfileLotForm
    GET = 'getHiddenColumnsProfile'
    UPDATE = 'updateHiddenColumnsProfile'
    DELETE = 'deleteHiddenColumnsProfile'
    CHAVE = 'colunas_ocultas_id'

    def getItensSap(self):
        return self.sap.getHiddenColumns()


class MThemesProfile(MProfileTableBase):
    UI = 'mThemesProfile.ui'
    FORM = AddThemesProfileForm
    FORM_LOTE = AddThemesProfileLotForm
    GET = 'getThemesProfile'
    UPDATE = 'updateThemesProfile'
    DELETE = 'deleteThemesProfile'
    CHAVE = 'tema_id'

    def getItensSap(self):
        return self.sap.getThemes()


class MMenuProfile(MProfileTableBase):
    UI = 'mMenuProfiles.ui'
    FORM = AddMenuProfileForm
    FORM_LOTE = AddMenuProfileLotForm
    GET = 'getMenuProfiles'
    UPDATE = 'updateMenuProfiles'
    DELETE = 'deleteMenuProfiles'
    CHAVE = 'menu_id'
    # Menu tem a coluna "revisão" (4) e o id do menu (5, oculta).
    COL_DUMP = 5

    def iniciar(self):
        self.showFinishedCheckBox.setChecked(False)
        self.showFinishedCheckBox.stateChanged.connect(self.updateTable)

    def getItensSap(self):
        return self.sap.getMenus()

    def carregar(self):
        self.updateLotsAndTable()

    def fetchData(self):
        self.updateLotsAndTable()

    def updateLotsAndTable(self):
        self.setLots(self.sap.getAllLots())
        self.updateTable()

    def updateTable(self):
        profiles = self.sap.getMenuProfiles()
        if not self.showFinishedCheckBox.isChecked():
            # Só os perfis de lotes em execução (status_id = 1).
            lot_status = {lot['id']: lot['status_id'] for lot in self.lots}
            profiles = [profile for profile in profiles if lot_status.get(profile['lote_id']) == 1]
        self.addRows(profiles)

    def setLots(self, lots):
        # Sem o checkbox marcado, só os lotes em execução (status_id = 1).
        if not self.showFinishedCheckBox.isChecked():
            self.lots = [lot for lot in lots if lot['status_id'] == 1]
        else:
            self.lots = lots

    def addCelulasExtras(self, idx, d):
        self.tableWidget.setCellWidget(idx, 4, self.createCheckBox(d['menu_revisao']))
        self.tableWidget.setItem(idx, 5, self.createNotEditableItem(d['menu_id']))

    def getRowDataExtras(self, rowIndex):
        return {'menu_revisao': self.tableWidget.cellWidget(rowIndex, 4).layout().itemAt(0).widget().isChecked()}

    def getUpdatedRowExtras(self, row):
        return {'menu_revisao': row['menu_revisao']}
