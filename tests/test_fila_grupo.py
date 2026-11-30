# -*- coding: utf-8 -*-
"""Testa a tela Gerenciar Fila Prioritaria de Grupo com um SAP simulado.

Uso (Python do QGIS, offscreen): python-qgis.bat test_fila_grupo.py [--debug]
"""
import os
import sys
import types
import logging
import faulthandler

faulthandler.dump_traceback_later(80, exit=True)
logging.basicConfig(level=logging.DEBUG if '--debug' in sys.argv else logging.WARNING)

P = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
sys.path.insert(0, P)
if 'SAP_Gerente' not in sys.modules:
    pkg = types.ModuleType('SAP_Gerente')
    pkg.__path__ = [os.path.join(P, 'SAP_Gerente')]
    sys.modules['SAP_Gerente'] = pkg

from qgis.PyQt import QtWidgets, QtCore
app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
QMB = QtWidgets.QMessageBox
QMB.question = staticmethod(lambda *a, **k: QMB.StandardButton.Yes)
for n in ('warning', 'information', 'critical'):
    setattr(QMB, n, staticmethod(lambda *a, **k: QMB.StandardButton.Ok))

FALHAS = []


def check(cond, msg):
    print(('OK    ' if cond else 'FALHA ') + msg)
    if not cond:
        FALHAS.append(msg)


class Sap:
    def __init__(self):
        self.calls = []
        self.fila = [
            {'id': 1, 'atividade_id': 100, 'perfil_producao_id': 10, 'prioridade': 5, 'perfil_producao': 'Edição A',
             'subfase': 'Extração', 'lote': 'Lote 1', 'bloco': 'B1'},
            {'id': 2, 'atividade_id': 101, 'perfil_producao_id': 11, 'prioridade': 2, 'perfil_producao': 'Edição B',
             'subfase': 'Revisão', 'lote': 'Lote 1', 'bloco': 'B2'},
            {'id': 3, 'atividade_id': 102, 'perfil_producao_id': 10, 'prioridade': 9, 'perfil_producao': 'Edição A',
             'subfase': 'Extração', 'lote': 'Lote 2', 'bloco': 'B3'},
        ]

    def getFilaPrioritariaGrupo(self):
        return [dict(x) for x in self.fila]

    def getProductionProfiles(self):
        return [{'id': 10, 'nome': 'Edição A'}, {'id': 11, 'nome': 'Edição B'}]

    def updateFilaPrioritariaGrupo(self, data):
        self.calls.append(('update', data))
        return 'Atualizado'

    def deleteFilaPrioritariaGrupo(self, ids):
        self.calls.append(('delete', list(ids)))
        self.fila = [x for x in self.fila if x['id'] not in ids]
        return 'Removido'


def run():
    from SAP_Gerente.widgets import mFilaPrioritariaGrupo as M
    sap = Sap()
    w = M.MFilaPrioritariaGrupo(None, None, sap)
    w.show()
    app.processEvents()
    t = w.tableWidget

    check(t.rowCount() == 3, 'carrega as 3 entradas')
    check(t.isColumnHidden(0) and t.isColumnHidden(8), 'colunas Id e DUMP ocultas')
    check(w.getRowData(0)['atividade_id'] == 100, 'getRowData devolve a entrada completa')

    # ordenação por coluna de label (Prioridade, col 7): texto, mas deve ordenar sem erro
    t.sortByColumn(7, QtCore.Qt.SortOrder.AscendingOrder)
    ids = [w.getRowData(r)['id'] for r in range(t.rowCount())]
    check(ids == [2, 1, 3], 'ordenar por Prioridade (numérico, 2<5<9): %s' % ids)

    # busca por lote
    w.searchLe.setText('Lote 2')
    w.searchRows('Lote 2')
    visiveis = [w.getRowData(r)['id'] for r in range(t.rowCount()) if not t.isRowHidden(r)]
    check(visiveis == [3], 'busca por lote: %s' % visiveis)
    w.searchLe.setText('')
    w.searchRows('')

    # editar: simula o diálogo
    orig = M.EditarFilaGrupoDialog.exec

    def fake_exec(self):
        self.perfilCb.setCurrentIndex(self.perfilCb.findData(11))
        self.prioridadeSb.setValue(7)
        return True

    M.EditarFilaGrupoDialog.exec = fake_exec
    row_de_1 = next(r for r in range(t.rowCount()) if w.getRowData(r)['id'] == 1)
    w.handleEditBtn(QtCore.QPersistentModelIndex(t.model().index(row_de_1, 1)))
    M.EditarFilaGrupoDialog.exec = orig
    up = [c for c in sap.calls if c[0] == 'update']
    check(len(up) == 1 and up[0][1] == [{'id': 1, 'atividade_id': 100, 'perfil_producao_id': 11, 'prioridade': 7}],
          'editar envia id, atividade, perfil e prioridade novos: %s' % (up[0][1] if up else None))

    # excluir uma
    row_de_2 = next(r for r in range(t.rowCount()) if w.getRowData(r)['id'] == 2)
    w.handleDeleteBtn(QtCore.QPersistentModelIndex(t.model().index(row_de_2, 1)))
    check(('delete', [2]) in sap.calls and t.rowCount() == 2, 'excluir uma remove pelo id e recarrega')

    # excluir selecionadas
    t.selectAll()
    w.on_removeSelectedBtn_clicked()
    check(('delete', sorted(x for x in [1, 3])) in [(c[0], sorted(c[1])) for c in sap.calls if c[0] == 'delete'] and t.rowCount() == 0,
          'remover selecionadas envia todos os ids')

    # diálogo de edição: valores iniciais
    d = M.EditarFilaGrupoDialog({'id': 9, 'atividade_id': 5, 'perfil_producao_id': 11, 'prioridade': 3,
                                 'lote': 'L', 'bloco': 'B', 'subfase': 'S'}, sap.getProductionProfiles())
    check(d.perfilCb.currentData() == 11 and d.prioridadeSb.value() == 3, 'diálogo abre com perfil e prioridade atuais')
    w.close()
    print('\n%d falha(s)' % len(FALHAS))
    return 1 if FALHAS else 0


if __name__ == '__main__':
    sys.exit(run())
