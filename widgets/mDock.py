from SAP_Gerente.modules.utils.factories.utilsFactory import UtilsFactory

import os
from qgis.PyQt import QtCore, uic, QtWidgets, QtGui
import logging

from SAP_Gerente.factories.dockOrganizacao import GERENCIA, CRIACAO, PERIGO, CAMPOS, METADADOS, posicao

logger = logging.getLogger(__name__)

class MDock(QtWidgets.QDockWidget):

    # Papéis dos itens da árvore: posição de exibição e título do grupo.
    ORDER_ROLE = QtCore.Qt.ItemDataRole.UserRole
    GROUP_ROLE = QtCore.Qt.ItemDataRole.UserRole + 1

    dialog_path = os.path.join(
        os.path.abspath(os.path.dirname(__file__)), 
        '..',
        'uis',
        'mDock.ui'
    )

    tab_icon_path = os.path.join(
        os.path.abspath(os.path.dirname(__file__)),
        '..',
        'icons',
        'DSG.svg'
    )

    item_icon_path = os.path.join(
        os.path.abspath(os.path.dirname(__file__)),
        '..',
        'icons',
        'config.png'
    )

    def __init__(self,
            messageFactory=UtilsFactory().createMessageFactory()
        ):
        super(MDock, self).__init__()
        uic.loadUi(self.dialog_path, self)
        self.messageFactory = messageFactory
        self.tabWidget.setTabIcon(0, QtGui.QIcon(self.tab_icon_path))
        self.tabWidget.setTabIcon(1, QtGui.QIcon(self.tab_icon_path))
        self.tabWidget.setTabIcon(2, QtGui.QIcon(self.tab_icon_path))
        self.tabWidget.setTabIcon(3, QtGui.QIcon(self.tab_icon_path))
        self.tabWidget.setTabIcon(4, QtGui.QIcon(self.tab_icon_path))

        self.treeWidgetManagement = QtWidgets.QTreeWidget()
        self.treeWidgetManagement.setSelectionMode(QtWidgets.QAbstractItemView.SelectionMode.NoSelection)
        self.treeWidgetManagement.setColumnCount(1)
        self.treeWidgetManagement.header().hide()
        self.treeWidgetManagement.itemDoubleClicked.connect(self.onItemClicked)

        self.connectQtreeWidgetSignals(self.treeWidgetManagement)
        self.projectTab.layout().addWidget(self.treeWidgetManagement)

        self.treeWidgetCreation = QtWidgets.QTreeWidget()
        self.treeWidgetCreation.setSelectionMode(QtWidgets.QAbstractItemView.SelectionMode.NoSelection)
        self.treeWidgetCreation.setColumnCount(1)
        self.treeWidgetCreation.header().hide()
        self.treeWidgetCreation.itemDoubleClicked.connect(self.onItemClicked)
        self.connectQtreeWidgetSignals(self.treeWidgetCreation)
        self.creationTab.layout().addWidget(self.treeWidgetCreation)

        self.treeWidgetDanger = QtWidgets.QTreeWidget()
        self.treeWidgetDanger.setSelectionMode(QtWidgets.QAbstractItemView.SelectionMode.NoSelection)
        self.treeWidgetDanger.setColumnCount(1)
        self.treeWidgetDanger.header().hide()
        self.treeWidgetDanger.itemDoubleClicked.connect(self.onItemClicked)
        self.connectQtreeWidgetSignals(self.treeWidgetDanger)
        self.dangerZoneTab.layout().addWidget(self.treeWidgetDanger)
        
        self.treeWidgetFields = QtWidgets.QTreeWidget()
        self.treeWidgetFields.setSelectionMode(QtWidgets.QAbstractItemView.SelectionMode.NoSelection)
        self.treeWidgetFields.setColumnCount(1)
        self.treeWidgetFields.header().hide()
        self.treeWidgetFields.itemDoubleClicked.connect(self.onItemClicked)
        self.connectQtreeWidgetSignals(self.treeWidgetFields)
        self.fieldsTab.layout().addWidget(self.treeWidgetFields)

        self.treeWidgetMetadata = QtWidgets.QTreeWidget()
        self.treeWidgetMetadata.setSelectionMode(QtWidgets.QAbstractItemView.SelectionMode.NoSelection)
        self.treeWidgetMetadata.setColumnCount(1)
        self.treeWidgetMetadata.header().hide()
        self.treeWidgetMetadata.itemDoubleClicked.connect(self.onItemClicked)
        self.connectQtreeWidgetSignals(self.treeWidgetMetadata)
        self.metadataTab.layout().addWidget(self.treeWidgetMetadata)

        self.widgets = {}
        self.active = None

    def onItemClicked(self, it, col):
        try:
            self.active.close() if self.active else None
            if it.text(col) not in self.widgets:
                return  # título de grupo: o próprio Qt abre/fecha
            self.active = self.widgets[it.text(col)]()
            self.active.show()
        except Exception as e:
            logger.exception('Falha em MDock.onItemClicked')
            self.showError('Aviso', str(e))

    def setController(self, controller):
        self.controller = controller

    def getController(self):
        return self.controller

    def closeEvent(self, e):
        self.getController().disableMenuBar(True)
        self.closeChildren(QtWidgets.QDialog)
        # O widget ativo pode não ser um QDialog nem filho deste dock: o wizard
        # "Novo Lote" é um QDockWidget que o iface reparenteia para a janela
        # principal. Sem isto, ele fica órfão na tela ao fechar o painel do plugin.
        if self.active:
            self.active.close()
        super().closeEvent(e)
        
    def closeChildren(self, typeWidget):
        [ d.close() for d in self.findChildren(typeWidget) ]

    def connectQtreeWidgetSignals(self, treeWidget):
        treeWidget.itemExpanded.connect(
            self.handleItemExpanded
        )

    def disconnectQtreeWidgetSignals(self, treeWidget):
        treeWidget.itemExpanded.disconnect(
            self.handleItemExpanded
        )

    def handleItemExpanded(self, item):
        """Acordeão: ao expandir um grupo, recolhe os outros do mesmo nível."""
        parent = item.parent()
        tree = item.treeWidget()
        count = parent.childCount() if parent else tree.topLevelItemCount()
        for idx in range(count):
            other = parent.child(idx) if parent else tree.topLevelItem(idx)
            if other is not item:
                other.setExpanded(False)

    def addProjectManagementWidget(self, name, widget):
        self._addTool(GERENCIA, self.treeWidgetManagement, name, widget)

    def addProjectCreationWidget(self, name, widget):
        self._addTool(CRIACAO, self.treeWidgetCreation, name, widget)

    def addDangerZoneWidget(self, name, widget):
        self._addTool(PERIGO, self.treeWidgetDanger, name, widget)

    def addFieldsWidget(self, name, widget):
        self._addTool(CAMPOS, self.treeWidgetFields, name, widget)

    def addMetadataWidget(self, name, widget):
        self._addTool(METADADOS, self.treeWidgetMetadata, name, widget)

    def _addTool(self, tab, tree, name, widget):
        """Registra a ferramenta no grupo e na posição definidos em dockOrganizacao."""
        self.widgets[name] = widget
        titulo, grupoIdx, itemIdx = posicao(tab, name)
        toolItem = QtWidgets.QTreeWidgetItem([name])
        toolItem.setIcon(0, QtGui.QIcon(self.item_icon_path))
        if titulo is None:
            toolItem.setData(0, self.ORDER_ROLE, grupoIdx * 1000 + itemIdx)
            self._insertOrdered(tree.invisibleRootItem(), toolItem)
            return
        toolItem.setData(0, self.ORDER_ROLE, itemIdx)
        self._insertOrdered(self._groupItem(tree, titulo, grupoIdx), toolItem)

    def _groupItem(self, tree, titulo, grupoIdx):
        root = tree.invisibleRootItem()
        for idx in range(root.childCount()):
            if root.child(idx).data(0, self.GROUP_ROLE) == titulo:
                return root.child(idx)
        groupItem = QtWidgets.QTreeWidgetItem([titulo])
        font = groupItem.font(0)
        font.setBold(True)
        groupItem.setFont(0, font)
        groupItem.setData(0, self.GROUP_ROLE, titulo)
        groupItem.setData(0, self.ORDER_ROLE, grupoIdx)
        self._insertOrdered(root, groupItem)
        return groupItem

    def _insertOrdered(self, parent, item):
        order = item.data(0, self.ORDER_ROLE)
        pos = parent.childCount()
        for idx in range(parent.childCount()):
            if parent.child(idx).data(0, self.ORDER_ROLE) > order:
                pos = idx
                break
        parent.insertChild(pos, item)

    def showError(self, title, text):
        errorMessageBox = self.messageFactory.createMessage('ErrorMessageBox')
        errorMessageBox.show(self, title, text)

    def showInfo(self, title, text):
        infoMessageBox = self.messageFactory.createMessage('InfoMessageBox')
        infoMessageBox.show(self, title, text)

    @QtCore.pyqtSlot(str)
    def on_searchProjectManagementLe_textEdited(self, text):
        self.searchItems(text, self.treeWidgetManagement)

    @QtCore.pyqtSlot(str)
    def on_searchProjectCreationLe_textEdited(self, text):
        self.searchItems(text, self.treeWidgetCreation)

    @QtCore.pyqtSlot(str)
    def on_searchDangerZoneLe_textEdited(self, text):
        self.searchItems(text, self.treeWidgetDanger)
        
    @QtCore.pyqtSlot(str)
    def on_searchFieldsLe_textEdited(self, text):
        self.searchItems(text, self.treeWidgetFields)

    @QtCore.pyqtSlot(str)
    def on_searchMetadataLe_textEdited(self, text):
        self.searchItems(text, self.treeWidgetMetadata)

    def searchItems(self, text, tree):
        needle = (text or '').lower()
        for idx in range(tree.topLevelItemCount()):
            item = tree.topLevelItem(idx)
            if item.childCount() == 0:
                item.setHidden(bool(needle) and needle not in item.text(0).lower())
                continue
            matches = [not needle or needle in item.child(c).text(0).lower() for c in range(item.childCount())]
            # Se alguma ferramenta combina, mostra só elas; se só o título combina, mostra o grupo inteiro.
            if needle and not any(matches) and needle in item.text(0).lower():
                matches = [True] * len(matches)
            for cidx, visible in enumerate(matches):
                item.child(cidx).setHidden(not visible)
            anyChild = any(matches)
            item.setHidden(not anyChild)
            if needle and anyChild:
                tree.blockSignals(True)  # sem o acordeão: a busca pode abrir vários grupos
                item.setExpanded(True)
                tree.blockSignals(False)
