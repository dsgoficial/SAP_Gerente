# -*- coding: utf-8 -*-
import os
import logging
from qgis.PyQt import QtCore, QtWidgets
from SAP_Gerente.widgets.mDialog  import MDialog

logger = logging.getLogger(__name__)

COL_LOGIN = 4
COL_PERFIL = 5

class MUsersPrivileges(MDialog):
    
    def __init__(self, controller, qgis, sap):
        super(MUsersPrivileges, self).__init__(controller=controller)
        self.tableWidget.setColumnHidden(0, True)
        self.groupData = {}
        self.sap = sap
        self.ultimosLogin = {}
        self.semPerfil = {}
        self.fetchData()

    def fetchData(self):
        self.loadExtras()
        self.addRows( self.sap.getUsers() )

    def loadExtras(self):
        """Último login e situação do perfil. São informações de apoio: se o servidor falhar,
        a tela continua funcionando só com as permissões."""
        try:
            self.ultimosLogin = {r['usuario_id']: r.get('data_login') for r in (self.sap.getUltimosLogin() or [])}
        except Exception:
            logger.warning('Falha ignorada em MUsersPrivileges.loadExtras (último login)', exc_info=True)
            self.ultimosLogin = {}
        try:
            self.semPerfil = {r['usuario_id']: r.get('situacao') for r in (self.sap.getUsuariosSemPerfil() or [])}
        except Exception:
            logger.warning('Falha ignorada em MUsersPrivileges.loadExtras (sem perfil)', exc_info=True)
            self.semPerfil = {}

    @staticmethod
    def formatLogin(value):
        """Data do login no horário local, no formato aaaa-mm-dd hh:mm (que ordena como texto)."""
        if not value:
            return ''
        dt = QtCore.QDateTime.fromString(str(value), QtCore.Qt.DateFormat.ISODate)
        if not dt.isValid():
            return str(value)
        return dt.toLocalTime().toString('yyyy-MM-dd HH:mm')

    def getUiPath(self):
        return os.path.join(
            os.path.abspath(os.path.dirname(__file__)),
            '..',
            'uis',
            'mUsersPrivileges.ui'
        )

    def getColumnsIndexToSearch(self):
        return list(range(2))

    def createCheckBox(self, isChecked):
        wd = QtWidgets.QWidget()
        layout = QtWidgets.QHBoxLayout(wd)
        checkbox = QtWidgets.QCheckBox('', self.tableWidget)
        checkbox.setChecked(isChecked)
        checkbox.setFixedSize(QtCore.QSize(30, 30))
        checkbox.setIconSize(QtCore.QSize(20, 20))
        layout.addWidget(checkbox)
        layout.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        layout.setContentsMargins(0,0,0,0)
        return wd

    def addRow(self, 
            userId, 
            userName,
            userIsAdmin,
            userIsActive,
            lastLogin='',
            profileSituation=''
        ):
        idx = self.getRowIndex(userId)
        if idx < 0:
            idx = self.tableWidget.rowCount()
            self.tableWidget.insertRow(idx)
        self.tableWidget.setItem(idx, 0, self.createNotEditableItemNumber(userId))
        self.tableWidget.setItem(idx, 1, self.createNotEditableItem(userName))
        self.tableWidget.setCellWidget(idx, 2, self.createCheckBox(userIsAdmin))
        self.tableWidget.setCellWidget(idx, 3, self.createCheckBox(userIsActive))
        self.tableWidget.setItem(idx, COL_LOGIN, self.createNotEditableItem(lastLogin))
        self.tableWidget.setItem(idx, COL_PERFIL, self.createNotEditableItem(profileSituation))

    def addRows(self, users):
        self.clearAllItems()
        # Ordenação desligada durante o preenchimento para não reordenar linhas incompletas.
        header = self.tableWidget.horizontalHeader()
        sortColumn = header.sortIndicatorSection()
        sortOrder = header.sortIndicatorOrder()
        self.tableWidget.setSortingEnabled(False)
        try:
            for userData in users:
                self.addRow(
                    userData['uuid'],
                    '{} {}'.format(userData['tipo_posto_grad'], userData['nome_guerra']),
                    userData['administrador'],
                    userData['ativo'],
                    self.formatLogin(self.ultimosLogin.get(userData.get('id'))),
                    self.semPerfil.get(userData.get('id'), 'Completo')
                )
        finally:
            self.tableWidget.setSortingEnabled(True)
            if sortColumn >= 0:
                self.tableWidget.sortByColumn(sortColumn, sortOrder)
        self.adjustColumns()
        self.applyFilters()

    def isRowActive(self, rowIndex):
        cell = self.tableWidget.cellWidget(rowIndex, 3)
        if cell is None:
            return True
        return cell.layout().itemAt(0).widget().isChecked()

    def hasExtraFilters(self):
        return self.hideInactiveCb.isChecked() or self.semPerfilCb.isChecked()

    def rowPassesExtraFilters(self, rowIdx):
        if self.hideInactiveCb.isChecked() and not self.isRowActive(rowIdx):
            return False
        if self.semPerfilCb.isChecked():
            item = self.tableWidget.item(rowIdx, COL_PERFIL)
            return item is not None and item.text() != 'Completo'
        return True

    @QtCore.pyqtSlot(bool)
    def on_semPerfilCb_toggled(self, checked):
        self.applyFilters()

    @QtCore.pyqtSlot(bool)
    def on_hideInactiveCb_toggled(self, checked):
        self.applyFilters()

    def getRowIndex(self, userId):
        if not userId:
            return -1
        for idx in range(self.tableWidget.rowCount()):
            if not (
                    userId == self.tableWidget.model().index(idx, 0).data()
                ):
                continue
            return idx
        return -1

    def getRowData(self, rowIndex):
        return {
            'uuid': self.tableWidget.model().index(rowIndex, 0).data(),
            'administrador': self.tableWidget.cellWidget(rowIndex, 2).layout().itemAt(0).widget().isChecked(),
            'ativo': self.tableWidget.cellWidget(rowIndex, 3).layout().itemAt(0).widget().isChecked()
        }

    def saveTable(self):
        message = self.sap.updateUsersPrivileges(
            self.getAllTableData()
        )
        message and self.showInfo('Aviso', message)

    """ def removeSelected(self):
        rowsIds = []
        for qModelIndex in self.tableWidget.selectionModel().selectedRows():
            if self.getRowData(qModelIndex.row())['id']:
                rowsIds.append(int(self.getRowData(qModelIndex.row())['id']))
            self.tableWidget.removeRow(qModelIndex.row())
        if not rowsIds:
            return
        self.controller.deleteSapStyleProfiles(rowsIds) """