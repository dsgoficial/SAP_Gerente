# -*- coding: utf-8 -*-
"""Testa o encaminhamento do logging do plugin ao painel de mensagens do QGIS.

Uso (Python do QGIS, offscreen): python-qgis.bat tests/test_logs.py
"""
import os
import sys
import types
import logging
import faulthandler

faulthandler.enable()
faulthandler.dump_traceback_later(60, exit=True)
P = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
sys.path.insert(0, P)
if 'SAP_Gerente' not in sys.modules:
    pkg = types.ModuleType('SAP_Gerente')
    pkg.__path__ = [os.path.join(P, 'SAP_Gerente')]
    sys.modules['SAP_Gerente'] = pkg

from qgis.PyQt import QtWidgets
from qgis.core import Qgis, QgsMessageLog

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
REGISTROS = []
QgsMessageLog.logMessage = staticmethod(lambda msg, tag='', level=Qgis.MessageLevel.Info, *a, **k: REGISTROS.append((msg, tag, level)))
QMB = QtWidgets.QMessageBox
for n in ('warning', 'information', 'critical', 'question'):
    setattr(QMB, n, staticmethod(lambda *a, **k: QMB.StandardButton.Ok))

FALHAS = []


def check(cond, msg):
    print(('OK    ' if cond else 'FALHA ') + msg)
    if not cond:
        FALHAS.append(msg)


from SAP_Gerente.modules.utils import logs

logs.teardownLogging()
raiz = logging.getLogger('SAP_Gerente')
check(not any(isinstance(h, logs.QgisLogHandler) for h in raiz.handlers), 'sem handler antes de instalar')
logs.setupLogging()
logs.setupLogging()
check(sum(isinstance(h, logs.QgisLogHandler) for h in raiz.handlers) == 1, 'instalar duas vezes deixa um só handler')

filho = logging.getLogger('SAP_Gerente.widgets.exemplo')
REGISTROS.clear()
try:
    raise ValueError('causa do erro')
except ValueError:
    filho.exception('Falha em Exemplo.metodo')
check(len(REGISTROS) == 1, 'um erro gera um registro (%d)' % len(REGISTROS))
if REGISTROS:
    msg, tag, nivel = REGISTROS[0]
    check(tag == 'SAP Gerente', 'etiqueta "SAP Gerente"')
    check(nivel == Qgis.MessageLevel.Critical, 'erro vira nível Crítico')
    check('Falha em Exemplo.metodo' in msg and 'ValueError: causa do erro' in msg, 'mensagem traz o texto e a causa (traceback)')

REGISTROS.clear()
filho.warning('Falha ignorada em X')
filho.info('informativo')
filho.debug('detalhe')
niveis = [r[2] for r in REGISTROS]
check(niveis == [Qgis.MessageLevel.Warning, Qgis.MessageLevel.Info], 'aviso e info chegam; debug não (níveis: %s)' % niveis)

# Integração: erro tratado numa tela é mostrado ao usuário E registrado no log
from SAP_Gerente.widgets.mSensorOrto import MSensorOrto


class Sap:
    def __getattr__(self, n):
        def f(*a, **k):
            if n.startswith('cria'):
                raise RuntimeError('servidor recusou')
            return [{'id': 1, 'nome': 'Lote 1', 'status_id': 1}] if n == 'getAllLots' else []
        return f


REGISTROS.clear()
tela = MSensorOrto(None, None, Sap())
tela.show()
app.processEvents()
for c in (tela.tipoLe, tela.plataformaLe, tela.nomeLe, tela.bandasLe, tela.nivelLe):
    c.setCurrentText('x')
tela.resolucaoLe.setText('1')
tela.alvoCombo.setCurrentIndex(0)
tela.adicionarBtn.click()
app.processEvents()
txt = ' '.join(r[0] for r in REGISTROS)
check('Falha em MSensorOrto._adicionar' in txt and 'servidor recusou' in txt, 'erro tratado na tela também fica no log com a causa')
tela.close()

logs.teardownLogging()
check(not any(isinstance(h, logs.QgisLogHandler) for h in raiz.handlers), 'teardown remove o handler')
print('\n%d falha(s)' % len(FALHAS))
sys.exit(1 if FALHAS else 0)
