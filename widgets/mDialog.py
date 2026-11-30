# -*- coding: utf-8 -*-
import os
import json
import logging
import textwrap
from qgis.PyQt import QtCore, uic, QtWidgets, QtGui
from .sortLabelTableWidgetItem import SortLabelTableWidgetItem
from .sortComboTableWidgetItem import SortComboTableWidgetItem
from .sortWidgetTableWidgetItem import installWidgetSorting, cellDisplayText
from SAP_Gerente.modules.utils.factories.utilsFactory import UtilsFactory

logger = logging.getLogger(__name__)


class MDialog(QtWidgets.QDialog):
    """Diálogo gerencial único do plugin (substitui MDialog, MDialogV2 e MDialogV3).

    Concentra: carga do .ui, ordenação (inclusive de colunas com widget na célula),
    busca/filtro reaplicados após reordenar, contador de linhas e persistência de
    largura de colunas e ordenação por tela.
    """

    SETTINGS_PREFIX = 'SAP_Gerente/ui'
    COUNTER_DELAY_MS = 60

    def __init__(self,
            controller,
            parent=None,
            messageFactory=UtilsFactory().createMessageFactory()
        ):
        super(MDialog, self).__init__(parent=parent)
        uic.loadUi(self.getUiPath(), self)
        self.controller = controller
        self.messageFactory = messageFactory
        self._layoutRestored = False
        self._counterTimer = QtCore.QTimer(self)
        self._counterTimer.setSingleShot(True)
        self._counterTimer.timeout.connect(self.updateRowCounter)
        for table in self.findChildren(QtWidgets.QTableWidget):
            installWidgetSorting(table)
        self.tableWidget.horizontalHeader().sortIndicatorOrder()
        self.tableWidget.setSortingEnabled(True)
        self.hideIdColumn()
        self.connectTableSignals()

    # ------------------------------------------------------------------ tabela
    def connectTableSignals(self):
        model = self.tableWidget.model()
        # layoutChanged é emitido ao final de cada ordenação.
        model.layoutChanged.connect(self.onTableLayoutChanged)
        model.rowsInserted.connect(self.scheduleRowCounter)
        model.rowsRemoved.connect(self.scheduleRowCounter)
        model.modelReset.connect(self.scheduleRowCounter)

    def hideIdColumn(self):
        # Convenção do plugin: a coluna "Id" (chave primária interna) fica oculta.
        header = self.tableWidget.horizontalHeaderItem(0)
        if header is not None and header.text() == 'Id':
            self.tableWidget.setColumnHidden(0, True)

    def hiddenColumns(self, columns):
        [ self.tableWidget.setColumnHidden(idx, True) for idx in columns ]

    def getController(self):
        return self.controller

    def getSelectedRowData(self):
        rowsData = []
        for item in self.tableWidget.selectionModel().selectedRows():
            rowsData.append( self.getRowData(item.row()) )
        return rowsData

    def getAllTableData(self):
        rowsData = []
        for idx in range(self.tableWidget.rowCount()):
            rowsData.append( self.getRowData(idx) )
        return rowsData

    def getRowData(self, rowIndex):
        raise NotImplementedError()

    def getColumnsIndexToSearch(self):
        raise NotImplementedError()

    def clearAllItems(self):
        self.tableWidget.setRowCount(0)

    def adjustColumns(self):
        self.tableWidget.resizeColumnsToContents()

    def adjustRows(self):
        self.tableWidget.resizeRowsToContents()

    def removeSelected(self):
        while self.tableWidget.selectionModel().selectedRows() :
            self.tableWidget.removeRow(self.tableWidget.selectionModel().selectedRows()[0].row())

    # ------------------------------------------------------------ itens/células
    def validateValue(self, value):
        if value is None:
            return ''
        return str(value)

    def createNotEditableItem(self, value):
        item = QtWidgets.QTableWidgetItem(self.validateValue(value))
        item.setFlags(QtCore.Qt.ItemFlag.ItemIsEnabled | QtCore.Qt.ItemFlag.ItemIsSelectable)
        return item

    def createNotEditableItemNumber(self, value):
        item = QtWidgets.QTableWidgetItem()
        item.setData(QtCore.Qt.ItemDataRole.DisplayRole, value)
        item.setFlags(QtCore.Qt.ItemFlag.ItemIsEnabled | QtCore.Qt.ItemFlag.ItemIsSelectable)
        return item

    def createEditableItem(self, value):
        item = QtWidgets.QTableWidgetItem(self.validateValue(value))
        return item

    def createCombobox(self, row, col, mapValues, currentValue, handle=None ):
        wd = QtWidgets.QWidget()
        layout = QtWidgets.QHBoxLayout(wd)
        combo = QtWidgets.QComboBox(self.tableWidget)
        combo.setFixedSize(QtCore.QSize(200, 30))
        if mapValues:
            for data in mapValues:
                combo.addItem(data['name'], data['value'])
            combo.setCurrentIndex(combo.findData(currentValue))
        if handle:
            index = QtCore.QPersistentModelIndex(self.tableWidget.model().index(row, col))
            combo.currentIndexChanged.connect(
                lambda *args, combo=combo, index=index: handle(combo, index)
            )
        layout.addWidget(combo)
        layout.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        layout.setContentsMargins(0,0,0,0)
        return wd

    def createComboboxV2(self, row, col, mapValues, currentValue, handle=None ):
        self.tableWidget.setItem(row, col, SortComboTableWidgetItem())
        return self.createCombobox(row, col, mapValues, currentValue, handle)

    # ------------------------------------------------------------------ ícones
    def getIconsDir(self):
        return os.path.join(
            os.path.abspath(os.path.dirname(__file__)),
            '..',
            'icons'
        )

    def getEditIconPath(self):
        return os.path.join(self.getIconsDir(), 'edit.png')

    def getDownloadIconPath(self):
        return os.path.join(self.getIconsDir(), 'download.png')

    # ------------------------------------------------------------ busca/filtro
    def getSearchText(self):
        searchLe = getattr(self, 'searchLe', None)
        return searchLe.text() if searchLe is not None else ''

    def hasExtraFilters(self):
        """Filtros adicionais ativos além da busca por texto (sobrescrever na tela)."""
        return False

    def rowPassesExtraFilters(self, rowIdx):
        """Filtros adicionais por linha (sobrescrever na tela)."""
        return True

    def applyFilters(self, text=None):
        if text is None:
            text = self.getSearchText()
        for idx in range(self.tableWidget.rowCount()):
            matchesText = not text or self.hasTextOnRow(idx, text)
            matchesExtra = self.rowPassesExtraFilters(idx)
            self.tableWidget.setRowHidden(idx, not (matchesText and matchesExtra))
        self.scheduleRowCounter()

    def searchRows(self, text):
        self.applyFilters(text)

    def hasTextOnRow(self, rowIdx, text):
        needle = str(text).lower()
        for colIdx in self.getColumnsIndexToSearch():
            cellText = cellDisplayText(self.tableWidget, rowIdx, colIdx)
            if cellText and needle in cellText.lower():
                return True
        return False

    def onTableLayoutChanged(self, *args):
        # O estado "oculto" é por posição de linha: após ordenar, refaz o filtro.
        try:
            if self.getSearchText() or self.hasExtraFilters():
                self.searchRows(self.getSearchText())
            self.scheduleRowCounter()
        except Exception:
            logger.exception('Falha ao reaplicar o filtro após ordenar')

    # ---------------------------------------------------------------- contador
    def scheduleRowCounter(self, *args):
        self._counterTimer.start(self.COUNTER_DELAY_MS)

    def updateRowCounter(self):
        searchLe = getattr(self, 'searchLe', None)
        if searchLe is None:
            return
        total = self.tableWidget.rowCount()
        visible = sum(
            1 for idx in range(total) if not self.tableWidget.isRowHidden(idx)
        )
        searchLe.setPlaceholderText('Pesquisar ({} de {})'.format(visible, total))

    # ------------------------------------------- persistência de colunas/ordem
    def getSettingsKey(self, name):
        return '{}/{}/{}'.format(self.SETTINGS_PREFIX, type(self).__name__, name)

    def saveTableLayout(self):
        try:
            table = self.tableWidget
            header = table.horizontalHeader()
            count = table.columnCount()
            if count == 0:
                return
            settings = QtCore.QSettings()
            settings.setValue(
                self.getSettingsKey('widths'),
                json.dumps([table.columnWidth(c) for c in range(count)])
            )
            settings.setValue(
                self.getSettingsKey('sort'),
                json.dumps([
                    header.sortIndicatorSection(),
                    int(header.sortIndicatorOrder().value)
                ])
            )
        except Exception:
            logger.exception('Falha ao salvar o layout da tabela')

    def restoreTableLayout(self):
        try:
            table = self.tableWidget
            count = table.columnCount()
            settings = QtCore.QSettings()
            widths = settings.value(self.getSettingsKey('widths'))
            if widths:
                widths = json.loads(widths)
                if len(widths) == count:
                    for col, width in enumerate(widths):
                        if width >= 20 and not table.isColumnHidden(col):
                            table.setColumnWidth(col, width)
            sort = settings.value(self.getSettingsKey('sort'))
            if sort:
                section, order = json.loads(sort)
                if 0 <= section < count and not table.isColumnHidden(section):
                    table.sortByColumn(
                        section,
                        QtCore.Qt.SortOrder(order)
                    )
        except Exception:
            logger.exception('Falha ao restaurar o layout da tabela')

    def showEvent(self, e):
        super().showEvent(e)
        if not self._layoutRestored:
            self._layoutRestored = True
            self.restoreTableLayout()
            self.updateRowCounter()

    def hideEvent(self, e):
        self.saveTableLayout()
        super().hideEvent(e)

    # ------------------------------------------------------------------ slots
    @QtCore.pyqtSlot(str)
    def on_searchLe_textEdited(self, text):
        self.searchRows(text)

    @QtCore.pyqtSlot(bool)
    def on_clearSelectionBtn_clicked(self):
        self.tableWidget.clearSelection()

    # --------------------------------------------------------------- mensagens
    def showError(self, title, message):
        errorMessageBox = self.messageFactory.createMessage('ErrorMessageBox')
        errorMessageBox.show(self, title, message)

    def showInfo(self, title, message):
        infoMessageBox = self.messageFactory.createMessage('InfoMessageBox')
        infoMessageBox.show(self, title, message)

    def showQuestion(self, title, message):
        questionMessageBox = self.messageFactory.createMessage('QuestionMessageBox')
        return questionMessageBox.show(self, title, message)

    def closeEvent(self, e):
        self.saveTableLayout()
        self.closeChildren(QtWidgets.QDialog)
        super().closeEvent(e)

    def closeChildren(self, typeWidget):
        [ d.close() for d in self.findChildren(typeWidget) ]

    # ----------------------------------------------- utilitários de tabela
    def getTrashIconPath(self):
        return os.path.join(
            os.path.abspath(os.path.dirname(__file__)),
            '..',
            'icons',
            "trash.png"
        )

    def getUploadIconPath(self):
        return os.path.join(
            os.path.abspath(os.path.dirname(__file__)),
            '..',
            'icons',
            "upload.png"
        )

    def createTableToolButton(self, tooltip, iconPath ):
        button = QtWidgets.QPushButton('', self.tableWidget)
        button.setToolTip( tooltip )
        button.setIcon(QtGui.QIcon( iconPath ))
        button.setFixedSize(QtCore.QSize(30, 30))
        button.setIconSize(QtCore.QSize(20, 20))
        return button

    def toTopLevel(self):
        self.raise_()
        self.activateWindow()

    @QtCore.pyqtSlot(bool)
    def on_addFormBtn_clicked(self):
        self.openAddForm()

    @QtCore.pyqtSlot(bool)
    def on_saveBtn_clicked(self):
        QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.CursorShape.WaitCursor)
        try:
            self.saveTable()
        finally:
            QtWidgets.QApplication.restoreOverrideCursor()

    @QtCore.pyqtSlot(bool)
    def on_delBtn_clicked(self):
        self.removeSelected()

    def getRowIndex(self, rowId):
        if not rowId:
            return -1
        for idx in range(self.tableWidget.rowCount()):
            if not (
                    rowId == self.tableWidget.model().index(idx, 0).data()
                ):
                continue
            return idx
        return -1

    def createToolButton(self, tableWidget, tooltip, iconPath ):
        button = QtWidgets.QPushButton('', tableWidget)
        button.setToolTip( tooltip )
        button.setIcon(QtGui.QIcon( iconPath ))
        button.setFixedSize(QtCore.QSize(25, 25))
        button.setIconSize(QtCore.QSize(20, 20))
        return button

    def getDeleteIconPath(self):
        return os.path.join(
            os.path.abspath(os.path.dirname(__file__)),
            '..',
            'icons',
            'trash.png'
        )

    def createRowEditWidget(self,
            tableWidget,
            row,
            col,
            editCallback,
            deleteCallback
        ):
        wd = QtWidgets.QWidget()
        layout = QtWidgets.QHBoxLayout(wd)
        index = QtCore.QPersistentModelIndex(tableWidget.model().index(row, col))

        editBtn = self.createToolButton( tableWidget, 'Editar', self.getEditIconPath() )
        editBtn.clicked.connect(
            lambda *args, index=index: editCallback(index)
        )
        layout.addWidget(editBtn)

        deleteBtn = self.createToolButton( tableWidget, 'Deletar', self.getDeleteIconPath() )
        deleteBtn.clicked.connect(
            lambda *args, index=index: deleteCallback(index)
        )
        layout.addWidget(deleteBtn)

        layout.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        layout.setContentsMargins(0,0,0,0)
        return wd

    def createLabel(self, text):
        wd = QtWidgets.QWidget()
        layout = QtWidgets.QHBoxLayout(wd)
        wrapper = textwrap.TextWrapper(width=40)
        te = QtWidgets.QLabel()
        # Coluna nula (ex.: lote sem descrição) chegava aqui como None, e
        # TextWrapper.wrap(None) estoura com "'NoneType' object has no attribute
        # 'expandtabs'", derrubando a abertura da tela inteira.
        te.setText('\n'.join(wrapper.wrap(text=self.validateValue(text))))
        layout.addWidget(te)
        layout.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        layout.setContentsMargins(0,0,0,0)
        return wd

    def createLabelV2(self, text, row, col):
        self.tableWidget.setItem(row, col, SortLabelTableWidgetItem())
        return self.createLabel(text)

    def setController(self, controller):
        self.controller = controller

    def clearAllTableItems(self, tableWidget):
        tableWidget.setRowCount(0)

    def adjustTable(self):
        self.adjustColumns()
        self.adjustRows()
