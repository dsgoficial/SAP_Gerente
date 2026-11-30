# -*- coding: utf-8 -*-
"""Telas de gerenciamento de perfil em lista (adicionar, editar, excluir e copiar por lote).

Todas mostram a mesma tabela: Id, colunas específicas do perfil, Lote, Subfase, os
dados completos (coluna oculta) e as opções. `MProfileBase` concentra o comportamento;
cada tela declara o `.ui`, o título, os formulários, os métodos do SAP e como montar as
colunas específicas.
"""
import os
import json
import logging
from qgis.PyQt import QtCore
from SAP_Gerente.widgets.mDialog import MDialog
from .profileForms import (
    AddProfileMonitoring, AddProfileFinalization, AddAliasProfile, AddProfileDifficulty
)
from .profileLotForms import (
    AddProfileMonitoringLot, AddProfileFinalizationLot, AddAliasProfileLot, AddProfileDifficultyLot
)

logger = logging.getLogger(__name__)


class MProfileBase(MDialog):
    UI = ''
    TITULO = ''
    FORM = None
    FORM_LOTE = None
    GET = ''
    DELETE = ''
    # Quantas colunas específicas existem entre o Id e o Lote.
    N_ESPECIFICAS = 1

    def __init__(self, controller, qgis, sap, parent=None):
        super(MProfileBase, self).__init__(controller, parent)
        self.sap = sap
        self.hiddenColumns([self.colDump()])
        self.users = None
        self.profiles = None
        self.profileDlg = None
        self.profileLotDlg = None
        self.setWindowTitle(self.TITULO)
        self.fetchData()

    # Layout das colunas: 0 Id | 1..n específicas | n+1 Lote | n+2 Subfase | n+3 dados | n+4 opções
    def colDump(self):
        return self.N_ESPECIFICAS + 3

    def colOptions(self):
        return self.N_ESPECIFICAS + 4

    def getUiPath(self):
        return os.path.join(
            os.path.abspath(os.path.dirname(__file__)),
            '..',
            'uis',
            self.UI
        )

    def getColumnsIndexToSearch(self):
        return list(range(1, self.N_ESPECIFICAS + 3))

    # Ganchos das telas -----------------------------------------------------
    def prepararLinhas(self):
        """Busca dados auxiliares uma vez por atualização (ex.: lista de usuários)."""

    def valoresEspecificos(self, d):
        """Textos das colunas específicas de um perfil."""
        raise NotImplementedError()

    # -----------------------------------------------------------------------
    def fetchData(self):
        self.tableWidget.setSortingEnabled(False)
        data = getattr(self.sap, self.GET)()
        self.addRows(data)
        self.tableWidget.setSortingEnabled(True)
        self.adjustTable()

    def addRows(self, data):
        self.clearAllTableItems(self.tableWidget)
        subphases = self.sap.getSubphases()
        lots = self.sap.getAllLots()
        self.prepararLinhas()
        for d in data:
            lot = next(filter(lambda item: item['id'] == d['lote_id'], lots), None)
            subphase = next(filter(lambda item: item['subfase_id'] == d['subfase_id'], subphases), None)
            self.addRow(
                str(d['id']),
                self.valoresEspecificos(d),
                '{} - {}'.format(subphase['fase'], subphase['subfase']),
                lot['nome_abrev'],
                d
            )
        self.adjustTable()

    def addRow(self, primaryKey, especificos, subphase, lot, dump):
        idx = self.getRowIndex(str(primaryKey))
        if idx < 0:
            idx = self.tableWidget.rowCount()
            self.tableWidget.insertRow(idx)
        self.tableWidget.setItem(idx, 0, self.createNotEditableItemNumber(primaryKey))
        col = 1
        for valor in especificos:
            self.tableWidget.setItem(idx, col, self.createNotEditableItem(valor))
            col += 1
        self.tableWidget.setItem(idx, col, self.createNotEditableItem(lot))
        self.tableWidget.setItem(idx, col + 1, self.createNotEditableItem(subphase))
        self.tableWidget.setItem(idx, self.colDump(), self.createNotEditableItem(json.dumps(dump)))
        optionColumn = self.colOptions()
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
        self.profileDlg.close() if self.profileDlg else self.profileDlg
        self.profileDlg = self.FORM(self.sap, self)
        self.profileDlg.activeEditMode(True)
        self.profileDlg.setData(data)
        self.profileDlg.accepted.connect(self.fetchData)
        self.profileDlg.show()

    def handleDeleteBtn(self, index):
        data = self.getRowData(index.row())
        message = getattr(self.sap, self.DELETE)([data['id']])
        message and self.showInfo('Aviso', message)
        self.fetchData()

    @QtCore.pyqtSlot(bool)
    def on_addProfileBtn_clicked(self):
        self.profileDlg.close() if self.profileDlg else self.profileDlg
        self.profileDlg = self.FORM(self.sap, self)
        self.profileDlg.accepted.connect(self.fetchData)
        self.profileDlg.show()

    def getRowData(self, rowIndex):
        return json.loads(self.tableWidget.model().index(rowIndex, self.colDump()).data())

    @QtCore.pyqtSlot(bool)
    def on_copyBtn_clicked(self):
        if not self.getSelected():
            self.showInfo('Aviso', 'Selecione as linhas!')
            return
        self.profileLotDlg.close() if self.profileLotDlg else None
        self.profileLotDlg = self.FORM_LOTE(self.sap, self.getSelected(), self)
        self.profileLotDlg.accepted.connect(self.fetchData)
        self.profileLotDlg.show()

    def getSelected(self):
        rows = []
        for qModelIndex in self.tableWidget.selectionModel().selectedRows():
            if self.getRowData(qModelIndex.row())['id']:
                rows.append(self.getRowData(qModelIndex.row()))
        return rows


class MProfileMonitoring(MProfileBase):
    UI = 'mProfileMonitoring.ui'
    TITULO = 'Configurar Perfis de Monitoramento'
    FORM = AddProfileMonitoring
    FORM_LOTE = AddProfileMonitoringLot
    GET = 'getMonitoringProfiles'
    DELETE = 'deleteMonitoringProfiles'

    def valoresEspecificos(self, d):
        return [d['tipo_monitoramento']]


class MProfileFinalization(MProfileBase):
    UI = 'mProfileFinalization.ui'
    TITULO = 'Configurar Perfis de Finalização'
    FORM = AddProfileFinalization
    FORM_LOTE = AddProfileFinalizationLot
    GET = 'getProfileFinalization'
    DELETE = 'deleteProfileFinalization'
    N_ESPECIFICAS = 2

    def valoresEspecificos(self, d):
        return [d['descricao'], d['ordem']]


class MAliasProfile(MProfileBase):
    UI = 'mAliasProfile.ui'
    TITULO = 'Configurar Perfis de Alias'
    FORM = AddAliasProfile
    FORM_LOTE = AddAliasProfileLot
    GET = 'getAliasProfile'
    DELETE = 'deleteAliasProfile'

    def prepararLinhas(self):
        self.aliases = self.sap.getAlias()

    def valoresEspecificos(self, d):
        alias = next(filter(lambda item: item['id'] == d['alias_id'], self.aliases), None)
        return [alias['nome']]


class MProfileDifficulty(MProfileBase):
    UI = 'mProfileDifficulty.ui'
    TITULO = 'Configurar Perfis de Dificuldade'
    FORM = AddProfileDifficulty
    FORM_LOTE = AddProfileDifficultyLot
    GET = 'getProfileDifficulty'
    DELETE = 'deleteProfileDifficulty'
    N_ESPECIFICAS = 2

    def prepararLinhas(self):
        self.activeUsers = self.sap.getActiveUsers()
        self.difficultyTypes = self.sap.getProfileDifficultyType()

    def valoresEspecificos(self, d):
        user = next(filter(lambda item: item['id'] == d['usuario_id'], self.activeUsers), None)
        difficulty = next(
            filter(lambda item: item['code'] == d['tipo_perfil_dificuldade_id'], self.difficultyTypes), None
        )
        return [
            '{} - {}'.format(user['tipo_posto_grad'], user['nome_guerra']),
            difficulty['tipo_perfil_dificuldade']
        ]
