# -*- coding: utf-8 -*-
"""Teste de fumaça da base de diálogos do SAP_Gerente.

Cobre: ordenação de colunas com widget (checkbox/combo/label), busca em células
com widget, filtro extra reaplicado após ordenar, contador de linhas e
persistência de largura/ordenação.

Uso (fora do QGIS):
    set QT_QPA_PLATFORM=offscreen
    "C:\\Program Files\\QGIS 4.2.0\\bin\\python-qgis.bat" smoke_ui.py [--debug]
Uso (console Python do QGIS):
    exec(open(r'<caminho>/tests/smoke_ui.py').read())
"""
import os
import sys
import tempfile
import logging

PLUGINS_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
if PLUGINS_DIR not in sys.path:
    sys.path.insert(0, PLUGINS_DIR)

PLUGIN_DIR = os.path.join(PLUGINS_DIR, 'SAP_Gerente')
if 'SAP_Gerente' not in sys.modules:
    # Fora do QGIS: evita executar o __init__ do plugin (que importa o app inteiro).
    import types
    _pkg = types.ModuleType('SAP_Gerente')
    _pkg.__path__ = [PLUGIN_DIR]
    sys.modules['SAP_Gerente'] = _pkg

DEBUG = '--debug' in sys.argv
logging.basicConfig(level=logging.DEBUG if DEBUG else logging.WARNING)
log = logging.getLogger('smoke_ui')

from qgis.PyQt import QtCore, QtWidgets
from qgis.PyQt.QtWidgets import QApplication

UI_XML = """<?xml version="1.0" encoding="UTF-8"?>
<ui version="4.0"><class>Dialog</class>
<widget class="QDialog" name="Dialog">
 <layout class="QVBoxLayout" name="v">
  <item><widget class="QLineEdit" name="searchLe"/></item>
  <item><widget class="QTableWidget" name="tableWidget">
   <column><property name="text"><string>Id</string></property></column>
   <column><property name="text"><string>Nome</string></property></column>
   <column><property name="text"><string>Admin</string></property></column>
   <column><property name="text"><string>Ativo</string></property></column>
   <column><property name="text"><string>Papel</string></property></column>
  </widget></item>
 </layout>
</widget></ui>"""

FAILURES = []


def check(cond, msg):
    log.info('%s: %s', 'OK ' if cond else 'FALHA', msg)
    print(('OK    ' if cond else 'FALHA ') + msg)
    if not cond:
        FAILURES.append(msg)


def run():
    app = QApplication.instance() or QApplication(sys.argv)
    if not QtCore.QCoreApplication.organizationName():
        # Sem organização o QSettings não persiste nada (no QGIS já vem definida).
        QtCore.QCoreApplication.setOrganizationName('SAP_Gerente_smoke')
        QtCore.QCoreApplication.setApplicationName('smoke_ui')
    from SAP_Gerente.widgets.mDialog import MDialog

    uiPath = os.path.join(tempfile.mkdtemp(prefix='smoke_ui_'), 'smoke.ui')
    with open(uiPath, 'w', encoding='utf-8') as f:
        f.write(UI_XML)

    class Dlg(MDialog):
        def getUiPath(self):
            return uiPath

        def getColumnsIndexToSearch(self):
            return [1, 4]

        def hasExtraFilters(self):
            return self.onlyActive

        def rowPassesExtraFilters(self, rowIdx):
            return not self.onlyActive or self.cell(rowIdx, 3).isChecked()

        def cell(self, row, col):
            return self.tableWidget.cellWidget(row, col).layout().itemAt(0).widget()

        def fill(self, rows):
            self.onlyActive = False
            self.tableWidget.setSortingEnabled(False)
            for i, (name, admin, active, role) in enumerate(rows):
                self.tableWidget.insertRow(i)
                self.tableWidget.setItem(i, 0, self.createNotEditableItemNumber(i))
                self.tableWidget.setItem(i, 1, self.createNotEditableItem(name))
                for col, state in ((2, admin), (3, active)):
                    wd = QtWidgets.QWidget()
                    lay = QtWidgets.QHBoxLayout(wd)
                    cb = QtWidgets.QCheckBox('', self.tableWidget)
                    cb.setChecked(state)
                    lay.addWidget(cb)
                    self.tableWidget.setCellWidget(i, col, wd)
                self.tableWidget.setCellWidget(
                    i, 4, self.createCombobox(
                        i, 4,
                        [{'name': 'Zeta', 'value': 1}, {'name': 'Alfa', 'value': 2}],
                        role
                    )
                )
            self.tableWidget.setSortingEnabled(True)

        def names(self):
            return [self.tableWidget.model().index(r, 1).data()
                    for r in range(self.tableWidget.rowCount())]

        def visibleNames(self):
            return [self.tableWidget.model().index(r, 1).data()
                    for r in range(self.tableWidget.rowCount())
                    if not self.tableWidget.isRowHidden(r)]

    QtCore.QSettings().remove('SAP_Gerente/ui/Dlg')
    dlg = Dlg(controller=None)
    dlg.fill([
        ('Bravo', False, True, 1),
        ('Alfa', True, False, 2),
        ('Delta', True, True, 2),
        ('Charlie', False, False, 1),
    ])
    dlg.show()
    app.processEvents()

    # Ordenação por checkbox (Admin): desmarcados primeiro, depois marcados
    dlg.tableWidget.sortByColumn(2, QtCore.Qt.SortOrder.AscendingOrder)
    admins = [dlg.cell(r, 2).isChecked() for r in range(4)]
    check(admins == [False, False, True, True], 'ordena por Admin crescente: %s' % admins)
    dlg.tableWidget.sortByColumn(2, QtCore.Qt.SortOrder.DescendingOrder)
    admins = [dlg.cell(r, 2).isChecked() for r in range(4)]
    check(admins == [True, True, False, False], 'ordena por Admin decrescente: %s' % admins)

    # Ordenação por checkbox (Ativo)
    dlg.tableWidget.sortByColumn(3, QtCore.Qt.SortOrder.AscendingOrder)
    ativos = [dlg.cell(r, 3).isChecked() for r in range(4)]
    check(ativos == [False, False, True, True], 'ordena por Ativo crescente: %s' % ativos)

    # Ordenação por combo (Papel): Alfa antes de Zeta
    dlg.tableWidget.sortByColumn(4, QtCore.Qt.SortOrder.AscendingOrder)
    papeis = [dlg.cell(r, 4).currentText() for r in range(4)]
    check(papeis == sorted(papeis, key=str.casefold), 'ordena por Papel: %s' % papeis)

    # Integridade: widget continua na mesma linha do nome após ordenar
    dlg.tableWidget.sortByColumn(3, QtCore.Qt.SortOrder.AscendingOrder)
    esperado = {'Bravo': True, 'Alfa': False, 'Delta': True, 'Charlie': False}
    ok = all(dlg.cell(r, 3).isChecked() == esperado[dlg.names()[r]] for r in range(4))
    check(ok, 'checkbox acompanha a linha após ordenar')

    # Ordenação por nome ainda funciona
    dlg.tableWidget.sortByColumn(1, QtCore.Qt.SortOrder.AscendingOrder)
    check(dlg.names() == ['Alfa', 'Bravo', 'Charlie', 'Delta'], 'ordena por Nome: %s' % dlg.names())

    # Busca por texto da linha e por texto de combo
    dlg.searchLe.setText('bra')
    dlg.searchRows('bra')
    check(dlg.visibleNames() == ['Bravo'], 'busca por nome: %s' % dlg.visibleNames())
    dlg.searchLe.setText('zeta')
    dlg.searchRows('zeta')
    check(len(dlg.visibleNames()) == 2, 'busca em texto de combo: %s' % dlg.visibleNames())

    # Busca persiste após reordenar
    dlg.tableWidget.sortByColumn(1, QtCore.Qt.SortOrder.DescendingOrder)
    check(len(dlg.visibleNames()) == 2, 'filtro mantido após ordenar: %s' % dlg.visibleNames())
    dlg.searchLe.setText('')
    dlg.searchRows('')
    check(len(dlg.visibleNames()) == 4, 'limpar busca mostra todos')

    # Filtro extra (somente ativos) reaplicado após ordenar
    dlg.onlyActive = True
    dlg.applyFilters()
    check(sorted(dlg.visibleNames()) == ['Bravo', 'Delta'],
          'filtro extra: %s' % dlg.visibleNames())
    dlg.tableWidget.sortByColumn(2, QtCore.Qt.SortOrder.AscendingOrder)
    check(sorted(dlg.visibleNames()) == ['Bravo', 'Delta'],
          'filtro extra mantido após ordenar: %s' % dlg.visibleNames())

    # Contador
    dlg.updateRowCounter()
    check(dlg.searchLe.placeholderText() == 'Pesquisar (2 de 4)',
          'contador: %s' % dlg.searchLe.placeholderText())

    # Persistência
    dlg.tableWidget.setColumnWidth(1, 222)
    dlg.tableWidget.sortByColumn(1, QtCore.Qt.SortOrder.DescendingOrder)
    dlg.close()
    dlg2 = Dlg(controller=None)
    dlg2.fill([('Alfa', True, False, 2), ('Bravo', False, True, 1)])
    dlg2.show()
    app.processEvents()
    check(dlg2.tableWidget.columnWidth(1) == 222,
          'largura restaurada: %s' % dlg2.tableWidget.columnWidth(1))
    check(dlg2.names() == ['Bravo', 'Alfa'], 'ordenação restaurada: %s' % dlg2.names())
    dlg2.close()
    QtCore.QSettings().remove('SAP_Gerente/ui/Dlg')

    print('\n%d falha(s)' % len(FAILURES))
    return 1 if FAILURES else 0


if __name__ == '__main__' or 'qgis.utils' in sys.modules:
    code = run()
    if __name__ == '__main__':
        sys.exit(code)
