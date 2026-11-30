# -*- coding: utf-8 -*-
import logging
from qgis.PyQt import QtCore, QtWidgets

logger = logging.getLogger(__name__)

# Ordem entre tipos diferentes de widget na mesma coluna (caso raro).
_RANK_EMPTY = 0
_RANK_CHECK = 1
_RANK_NUMBER = 2
_RANK_TEXT = 3


def getInnerWidget(cell):
    """Devolve o widget útil de uma célula (desembrulha o container com layout)."""
    if cell is None:
        return None
    layout = cell.layout()
    if layout is not None and layout.count() > 0:
        inner = layout.itemAt(0).widget()
        if inner is not None:
            return inner
    return cell


def widgetSortKey(widget):
    """Chave comparável (rank, valor) para o widget de uma célula."""
    if widget is None:
        return (_RANK_EMPTY, 0)
    try:
        if isinstance(widget, QtWidgets.QCheckBox):
            return (_RANK_CHECK, 1 if widget.isChecked() else 0)
        if isinstance(widget, (QtWidgets.QSpinBox, QtWidgets.QDoubleSpinBox)):
            return (_RANK_NUMBER, float(widget.value()))
        if isinstance(widget, QtWidgets.QComboBox):
            return (_RANK_TEXT, widget.currentText().casefold())
        if isinstance(widget, QtWidgets.QLineEdit):
            return (_RANK_TEXT, widget.text().casefold())
        if isinstance(widget, (QtWidgets.QLabel, QtWidgets.QAbstractButton)):
            return (_RANK_TEXT, widget.text().casefold())
        if isinstance(widget, QtWidgets.QDateTimeEdit):
            return (_RANK_TEXT, widget.dateTime().toString(QtCore.Qt.DateFormat.ISODate))
    except Exception:
        logger.exception('Falha ao obter a chave de ordenação do widget')
    return (_RANK_EMPTY, 0)


def cellDisplayText(table, row, col):
    """Texto visível da célula: do item e, se vazio, do widget (combo, label, etc.)."""
    text = table.model().index(row, col).data()
    if text not in (None, ''):
        return str(text)
    widget = getInnerWidget(table.cellWidget(row, col))
    if widget is None or isinstance(widget, QtWidgets.QCheckBox):
        return ''
    try:
        if isinstance(widget, QtWidgets.QComboBox):
            return widget.currentText()
        if hasattr(widget, 'text'):
            return str(widget.text())
    except Exception:
        logger.exception('Falha ao ler o texto do widget da célula')
    return ''


class SortWidgetTableWidgetItem(QtWidgets.QTableWidgetItem):
    """Item de ordenação para células que exibem um widget (checkbox, combo, etc.)."""

    def __init__(self):
        super(SortWidgetTableWidgetItem, self).__init__()
        self.setFlags(
            QtCore.Qt.ItemFlag.ItemIsEnabled | QtCore.Qt.ItemFlag.ItemIsSelectable
        )

    @staticmethod
    def _key(item):
        try:
            table = item.tableWidget()
            if table is None:
                return (_RANK_EMPTY, 0)
            return widgetSortKey(
                getInnerWidget(table.cellWidget(item.row(), item.column()))
            )
        except Exception:
            logger.exception('Falha ao comparar células com widget')
            return (_RANK_EMPTY, 0)

    def __lt__(self, other):
        return self._key(self) < self._key(other)


def installWidgetSorting(table):
    """Faz toda célula que receber um widget ganhar um item que sabe ordenar por ele.

    Só cria o item quando a célula ainda não tem um, preservando itens já definidos.
    """
    if table is None or getattr(table, '_widgetSortInstalled', False):
        return
    original = table.setCellWidget

    def setCellWidget(row, col, widget):
        try:
            if widget is not None and table.item(row, col) is None:
                table.setItem(row, col, SortWidgetTableWidgetItem())
        except Exception:
            logger.exception('Falha ao criar item de ordenação (%s, %s)', row, col)
        original(row, col, widget)

    table.setCellWidget = setCellWidget
    table._widgetSortInstalled = True
