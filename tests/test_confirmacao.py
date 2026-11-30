# -*- coding: utf-8 -*-
"""Testa o "tem certeza?" das telas de ação destrutivas e o texto de explicação das telas só-botão.

Uso (Python do QGIS, offscreen): python-qgis.bat tests/test_confirmacao.py
"""
import os
import sys
import types
import inspect
import faulthandler

faulthandler.enable()
faulthandler.dump_traceback_later(90, exit=True)
P = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
sys.path.insert(0, P)
if 'SAP_Gerente' not in sys.modules:
    pkg = types.ModuleType('SAP_Gerente')
    pkg.__path__ = [os.path.join(P, 'SAP_Gerente')]
    sys.modules['SAP_Gerente'] = pkg

from qgis.PyQt import QtWidgets
app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
QMB = QtWidgets.QMessageBox

RESPOSTA = {'valor': QMB.StandardButton.No}
CAIXAS = []


def _exec(self):
    CAIXAS.append({
        'texto': self.text(),
        'padrao': self.defaultButton().text() if self.defaultButton() else None,
        'botoes': sorted(b.text() for b in self.buttons()),
    })
    return RESPOSTA['valor']


QMB.exec = _exec
for n in ('warning', 'information', 'critical', 'question'):
    setattr(QMB, n, staticmethod(lambda *a, **k: QMB.StandardButton.Ok))

FALHAS = []


def check(cond, msg):
    print(('OK    ' if cond else 'FALHA ') + msg)
    if not cond:
        FALHAS.append(msg)


class Ctrl:
    """Controlador/SAP simulado: registra tudo; get* devolve listas plausíveis."""

    def __init__(self):
        self.calls = []

    def __getattr__(self, name):
        if name.startswith('__'):
            raise AttributeError(name)

        def f(*a, **k):
            self.calls.append(name)
            if name == 'getActiveUsers':
                return [{'id': 1, 'tipo_posto_grad': 'Cap', 'nome_guerra': 'Ana'}]
            if name.startswith('delete') and name.endswith(('Product', 'UT', 'Activity')):
                return True, 'ok'
            return 'ok'
        return f

    def executadas(self):
        return [c for c in self.calls if not c.startswith('get')]


def abrir(modulo, classe, *args):
    mod = __import__('SAP_Gerente.widgets.' + modulo, fromlist=[classe])
    return getattr(mod, classe)(*args)


DBS = [{'nome': 'banco1', 'servidor': 'srv', 'porta': 5432, 'lote_status_id': 1, 'id': 1}]
GRUPOS = [{'nome': 'Grupo A', 'id': 1}]
USUARIOS = [{'id': 1, 'tipo_posto_grad': 'Cap', 'nome_guerra': 'Ana'}]


def cenarios():
    """(modulo, classe, construtor, preparo, método esperado no controlador, trecho do aviso)"""
    def ids(w):
        for nome in ('activityIdLe', 'workspacesIdLe'):
            if hasattr(w, nome):
                getattr(w, nome).setText('10,11,12')

    def banco(w):
        w.databasesCb.setCurrentIndex(1)

    def banco_usuario(w):
        w.databasesCb.setCurrentIndex(1)
        w.usersCb.setCurrentIndex(1)

    return [
        ('deleteLoteWithoutProduct', 'DeleteLoteWithoutProduct', lambda c: (c,), None, 'deleteSAPLoteWithoutProduct', 'lotes que não têm nenhum produto'),
        ('deleteProductsWithoutUT', 'DeleteProductsWithoutUT', lambda c: (c,), None, 'deleteSAPProductsWithoutUT', 'produtos que não estão ligados'),
        ('deleteUTWithoutActivity', 'DeleteUTWithoutActivity', lambda c: (c,), None, 'deleteSAPUTWithoutActivity', 'unidades de trabalho que não têm nenhuma atividade'),
        ('clearUserActivities', 'ClearUserActivities', lambda c: (USUARIOS, c), None, 'deleteSapUserActivities', 'Cap Ana'),
        ('deleteActivities', 'DeleteActivities', lambda c: (c,), ids, 'deleteSapActivities', '3 atividade(s)'),
        ('deleteWorkUnitActivities', 'DeleteWorkUnitActivities', lambda c: (c, c), ids, None, '3 unidade(s)'),
        ('deleteWorkUnits', 'DeleteWorkUnits', lambda c: (c,), ids, 'deleteSapWorkUnits', '3 unidade(s)'),
        ('deleteAssociatedInputs', 'DeleteAssociatedInputs', lambda c: (GRUPOS, c), ids, 'deleteSapAssociatedInputs', 'Grupo A'),
        ('revokePrivileges', 'RevokePrivileges', lambda c: (DBS, c), banco, 'revokeSapPrivileges', 'banco1'),
        ('revokeUserPrivileges', 'RevokeUserPrivileges', lambda c: (DBS, c, c), banco_usuario, 'revokeUserPrivileges', 'Cap Ana'),
    ]


def run():
    for modulo, classe, ctor, preparo, metodo, trecho in cenarios():
        for resposta, esperado in ((QMB.StandardButton.No, False), (QMB.StandardButton.Yes, True)):
            RESPOSTA['valor'] = resposta
            CAIXAS.clear()
            c = Ctrl()
            w = abrir(modulo, classe, *ctor(c))
            if preparo:
                preparo(w)
            w.show()
            app.processEvents()
            w.okBtn.click()
            app.processEvents()
            acionou = bool([x for x in c.executadas()])
            rotulo = '%s / %s' % (classe, 'Sim' if esperado else 'Cancelar')
            check(len(CAIXAS) == 1, rotulo + ': mostra exatamente um aviso (%d)' % len(CAIXAS))
            if CAIXAS:
                cx = CAIXAS[0]
                check(trecho in cx['texto'], rotulo + ': o aviso cita "%s"' % trecho)
                check('Deseja continuar?' in cx['texto'], rotulo + ': o aviso termina perguntando se deseja continuar')
                check(cx['padrao'] == 'Cancelar', rotulo + ': o botão padrão é Cancelar')
                if esperado is False:
                    check(not acionou, rotulo + ': Cancelar não executa nada (%s)' % c.executadas())
                else:
                    check(acionou, rotulo + ': Sim executa a ação (%s)' % c.executadas())
            w.close()

    # Texto de explicação nos .ui só-botão
    for modulo, classe, ctor in [
        ('deleteLoteWithoutProduct', 'DeleteLoteWithoutProduct', lambda c: (c,)),
        ('deleteProductsWithoutUT', 'DeleteProductsWithoutUT', lambda c: (c,)),
        ('deleteUTWithoutActivity', 'DeleteUTWithoutActivity', lambda c: (c,)),
        ('resetPrivileges', 'ResetPrivileges', lambda c: (c,)),
        ('synchronizeUserInformation', 'SynchronizeUserInformation', lambda c: (c,)),
        ('updateLayersQgisProject', 'UpdateLayersQgisProject', lambda c: (c, c)),
        ('downloadQgisProject', 'DownloadQgisProject', lambda c: (c,)),
        ('clearUserActivities', 'ClearUserActivities', lambda c: (USUARIOS, c)),
    ]:
        w = abrir(modulo, classe, *ctor(Ctrl()))
        w.show()
        app.processEvents()
        txt = w.descricaoLabel.text()
        check(len(txt) > 40 and w.descricaoLabel.wordWrap(), '%s: tem texto de explicação (%d caracteres)' % (classe, len(txt)))
        w.close()

    # Telas sem confirmação continuam executando direto
    RESPOSTA['valor'] = QMB.StandardButton.No
    CAIXAS.clear()
    c = Ctrl()
    w = abrir('synchronizeUserInformation', 'SynchronizeUserInformation', c)
    w.show()
    w.okBtn.click()
    app.processEvents()
    check(not CAIXAS and bool(c.executadas()), 'Sincronizar usuários não pede confirmação e executa')
    w.close()

    print('\n%d falha(s)' % len(FALHAS))
    return 1 if FALHAS else 0


if __name__ == '__main__':
    sys.exit(run())
