# -*- coding: utf-8 -*-
"""Telas de perfil com tabela editável: cada linha tem combos de lote, subfase e do item
do perfil (colunas ocultas, tema, menu), e o botão Salvar grava todas as linhas.

`MProfileTableBase` concentra a tabela, o Salvar, o Remover e o Copiar. Cada tela declara
o `.ui`, os formulários, os métodos do SAP e a chave do item. Ganchos opcionais: coluna
extra (Menu, Workflow), filtro de lotes finalizados, formulários com outra assinatura,
tamanho do combo e rótulo da subfase (Regras).
"""
import os
import json
import logging
from qgis.PyQt import QtCore, QtWidgets
from SAP_Gerente.widgets.mDialog import MDialog
import textwrap
from .profileForms import (
    AddHiddenColumnsProfileForm, AddMenuProfileForm, AddThemesProfileForm, AddWorkflowProfileForm
)
from .profileLotForms import (
    AddHiddenColumnsProfileLotForm, AddMenuProfileLotForm, AddThemesProfileLotForm,
    AddRuleProfileLotForm, AddStyleProfileLotForm, AddWorkflowProfileLotForm
)
from .addRuleProfileForm import AddRuleProfileForm
from .addStyleProfileForm import AddStyleProfileForm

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
    # Coluna oculta com os dados completos (None: a tela não tem essa coluna).
    COL_DUMP = 4
    # Colunas consultadas pela busca por texto.
    COLS_BUSCA = [0, 1]
    # Com o checkbox "Mostrar lotes finalizados" (só lotes em execução, status_id = 1, por padrão).
    FILTRA_FINALIZADOS = False
    # Tamanho (largura, altura) do combo das células; None mantém o padrão da MDialog.
    TAMANHO_COMBO = None
    AJUSTA_LINHAS = False
    # Sinal do formulário de adição/cópia que recarrega a tabela.
    SINAL_FORM = 'accepted'

    def __init__(self, controller, qgis, sap):
        super(MProfileTableBase, self).__init__(controller=controller)
        if self.COL_DUMP is not None:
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
        """Preparação antes de carregar os dados (ex.: o filtro de finalizados)."""
        if self.FILTRA_FINALIZADOS:
            self.showFinishedCheckBox.setChecked(False)
            self.showFinishedCheckBox.stateChanged.connect(self.updateTable)

    def getItensSap(self):
        raise NotImplementedError()

    def carregar(self):
        if self.FILTRA_FINALIZADOS:
            self.updateLotsAndTable()
            return
        self.setLots(self.sap.getAllLots())
        self.fetchData()

    def updateLotsAndTable(self):
        self.setLots(self.sap.getAllLots())
        self.updateTable()

    def updateTable(self):
        profiles = getattr(self.sap, self.GET)()
        if not self.showFinishedCheckBox.isChecked():
            # Só os perfis de lotes em execução (status_id = 1).
            lot_status = {lot['id']: lot['status_id'] for lot in self.lots}
            profiles = [profile for profile in profiles if lot_status.get(profile['lote_id']) == 1]
        self.addRows(profiles)

    def rotuloSubfase(self, s):
        """Texto da subfase no combo (por padrão, o nome da subfase)."""
        return s['subfase']

    def criarForm(self):
        return self.FORM(self.sap, self)

    def criarFormLote(self, selecionadas):
        return self.FORM_LOTE(self.sap, selecionadas, self)

    def addCelulasExtras(self, idx, d):
        """Células depois dos três combos (por padrão, os dados completos, ocultos)."""
        if self.COL_DUMP is not None:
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
        return list(self.COLS_BUSCA)

    def setSubphases(self, subphases):
        self.subphases = subphases

    def setLots(self, lots):
        if self.FILTRA_FINALIZADOS and not self.showFinishedCheckBox.isChecked():
            # Sem o checkbox marcado, só os lotes em execução (status_id = 1).
            self.lots = [lot for lot in lots if lot['status_id'] == 1]
        else:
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

    def createCombobox(self, row, col, mapValues, currentValue, handle=None):
        wd = super(MProfileTableBase, self).createCombobox(row, col, mapValues, currentValue, handle)
        if self.TAMANHO_COMBO:
            wd.layout().itemAt(0).widget().setFixedSize(QtCore.QSize(*self.TAMANHO_COMBO))
        return wd

    def fetchData(self):
        if self.FILTRA_FINALIZADOS:
            self.updateLotsAndTable()
            return
        self.addRows(getattr(self.sap, self.GET)())

    def addRows(self, data):
        self.clearAllItems()
        for d in data:
            self.addRow(d)
        if self.AJUSTA_LINHAS:
            self.adjustRows()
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
            [{'name': self.rotuloSubfase(s), 'value': s['subfase_id'], 'data': s} for s in subphases],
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
        self.openAddForm()

    def openAddForm(self):
        # (a MDialog liga o botão addFormBtn das telas de Regras, Estilos e Workflows a este método)
        self.formDlg = self.criarForm()
        getattr(self.formDlg, self.SINAL_FORM).connect(self.fetchData)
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
        self.formLoteDlg = self.criarFormLote(self.getSelected())
        getattr(self.formLoteDlg, self.SINAL_FORM).connect(self.fetchData)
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

    FILTRA_FINALIZADOS = True

    def getItensSap(self):
        return self.sap.getMenus()

    def addCelulasExtras(self, idx, d):
        self.tableWidget.setCellWidget(idx, 4, self.createCheckBox(d['menu_revisao']))
        self.tableWidget.setItem(idx, 5, self.createNotEditableItem(d['menu_id']))

    def getRowDataExtras(self, rowIndex):
        return {'menu_revisao': self.tableWidget.cellWidget(rowIndex, 4).layout().itemAt(0).widget().isChecked()}

    def getUpdatedRowExtras(self, row):
        return {'menu_revisao': row['menu_revisao']}



class MRuleProfiles(MProfileTableBase):
    UI = 'mRuleProfiles.ui'
    FORM = AddRuleProfileForm
    FORM_LOTE = AddRuleProfileLotForm
    GET = 'getRuleProfiles'
    UPDATE = 'updateRuleProfiles'
    DELETE = 'deleteRuleProfiles'
    CHAVE = 'layer_rules_id'
    COL_DUMP = None
    COLS_BUSCA = [1, 2, 3]
    FILTRA_FINALIZADOS = True
    # Os nomes de subfase aqui levam a linha de produção e quebram em várias linhas.
    TAMANHO_COMBO = (300, 70)
    AJUSTA_LINHAS = True

    def getItensSap(self):
        return self.sap.getRules()

    def rotuloSubfase(self, s):
        return '\n'.join(textwrap.TextWrapper(width=40).wrap('{} - {}'.format(s['linha_producao'], s['subfase'])))


class MStyleProfiles(MProfileTableBase):
    UI = 'mStyleProfiles.ui'
    FORM = AddStyleProfileForm
    FORM_LOTE = AddStyleProfileLotForm
    GET = 'getStyleProfiles'
    UPDATE = 'updateStyleProfiles'
    DELETE = 'deleteStyleProfiles'
    CHAVE = 'grupo_estilo_id'
    COL_DUMP = None
    COLS_BUSCA = [1, 2, 3]
    FILTRA_FINALIZADOS = True
    SINAL_FORM = 'save'

    def __init__(self, controller, qgis, sap):
        self.qgis = qgis
        super(MStyleProfiles, self).__init__(controller, qgis, sap)

    def getItensSap(self):
        return self.sap.getGroupStyles()

    def criarForm(self):
        return self.FORM(self.controller, self.qgis, self.sap, self)

    def criarFormLote(self, selecionadas):
        return self.FORM_LOTE(self.controller, self.qgis, self.sap, selecionadas, self)


class MWorkflowProfile(MProfileTableBase):
    UI = 'mWorkflowProfiles.ui'
    FORM = AddWorkflowProfileForm
    FORM_LOTE = AddWorkflowProfileLotForm
    GET = 'getWorkflowProfiles'
    UPDATE = 'updateWorkflowProfiles'
    DELETE = 'deleteWorkflowProfiles'
    CHAVE = 'workflow_dsgtools_id'
    # Workflow tem o requisito de finalização (4) e não tem coluna oculta.
    COL_DUMP = None
    COLS_BUSCA = [1, 2, 3]

    def getItensSap(self):
        return self.sap.getWorkflows()

    def addCelulasExtras(self, idx, d):
        self.tableWidget.setCellWidget(idx, 4, self.createCheckBox(d['requisito_finalizacao']))

    def getRowDataExtras(self, rowIndex):
        return {'requisito_finalizacao': self.tableWidget.cellWidget(rowIndex, 4).layout().itemAt(0).widget().isChecked()}

    def getUpdatedRowExtras(self, row):
        return {'requisito_finalizacao': row['requisito_finalizacao']}
