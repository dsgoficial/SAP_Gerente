# -*- coding: utf-8 -*-
"""Núcleo dos testes de "retrato" (golden master) das telas de perfil.

Cada cenário abre uma tela com um SAP simulado, aciona a interface e registra o que
aconteceu (controles, chamadas ao SAP). O retrato gravado antes de uma refatoração é
comparado com o de depois: qualquer diferença aparece em um relatório legível.

Uso típico (Python do QGIS, QT_QPA_PLATFORM=offscreen):
    python-qgis.bat tests/golden_lote.py --record      # grava tests/golden/lote.json
    python-qgis.bat tests/golden_lote.py               # compara com o gravado
"""
import os
import re
import sys
import json
import types
import logging
import faulthandler

HERE = os.path.dirname(os.path.abspath(__file__))
PLUGINS = os.path.abspath(os.path.join(HERE, '..', '..'))
GOLDEN_DIR = os.path.join(HERE, 'golden')
logger = logging.getLogger('golden')


def bootstrap(timeout=120):
    """Prepara o ambiente: pacote falso do plugin, QApplication e diálogos modais neutros."""
    faulthandler.enable()
    # PyQt6 aborta o processo se um slot lança exceção; registra em vez de abortar.
    sys.excepthook = lambda tipo, valor, tb: EVENTOS.append(['excecao_em_slot', tipo.__name__, str(valor)[:120]])
    faulthandler.dump_traceback_later(timeout, exit=True)
    logging.basicConfig(level=logging.DEBUG if '--debug' in sys.argv else logging.WARNING)
    if PLUGINS not in sys.path:
        sys.path.insert(0, PLUGINS)
    if 'SAP_Gerente' not in sys.modules:
        pkg = types.ModuleType('SAP_Gerente')
        pkg.__path__ = [os.path.join(PLUGINS, 'SAP_Gerente')]
        sys.modules['SAP_Gerente'] = pkg
    from qgis.PyQt import QtWidgets
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    QMB = QtWidgets.QMessageBox
    EVENTOS.clear()

    def _msg(nome):
        def f(*a, **k):
            EVENTOS.append(['msgbox', nome, str(a[2]) if len(a) > 2 else ''])
            return QMB.StandardButton.Yes
        return staticmethod(f)

    for n in ('warning', 'information', 'critical', 'question'):
        setattr(QMB, n, _msg(n))
    return app


EVENTOS = []


class Rec(dict):
    """Registro permissivo: chave ausente devolve 1 (ids e nomes plausíveis)."""

    def __missing__(self, key):
        return 1


def recs(n=3, **extra):
    out = []
    for i in range(1, n + 1):
        r = Rec(id=i, nome='Nome%d' % i, code=i, uuid='u%d' % i)
        r.update({k: (v(i) if callable(v) else v) for k, v in extra.items()})
        out.append(r)
    return out


class FakeSap:
    """SAP simulado: get* devolve registros permissivos; create/update/delete/outros registram."""

    def __init__(self, listas=None):
        self.calls = []
        self.listas = listas or {}
        self.falhar_em = ()

    def __getattr__(self, name):
        if name.startswith('__'):
            raise AttributeError(name)

        def f(*args, **kwargs):
            self.calls.append([name, norm(args), norm(kwargs)])
            if name in self.falhar_em or ('*' in self.falhar_em and not name.startswith('get')):
                raise Exception('falha simulada em ' + name)
            if name in self.listas:
                v = self.listas[name]
                return [Rec(x) for x in v] if isinstance(v, list) else v
            if name.startswith('get') or name.startswith('load'):
                return recs(3)
            return 'ok'
        return f


def norm(obj):
    """Converte para algo comparável e estável em JSON."""
    try:
        return json.loads(json.dumps(obj, default=_default, sort_keys=True))
    except Exception:
        return repr(obj)


def _default(o):
    if isinstance(o, dict):
        return dict(o)
    return re.sub(r'0x[0-9A-Fa-f]+', '0x?', repr(o))


def snapshot_widget(w):
    """Retrato dos controles de um diálogo: combos, textos, rótulos, botões, tabelas."""
    from qgis.PyQt import QtWidgets
    snap = {'classe': type(w).__name__, 'titulo': w.windowTitle()}
    ctrls = {}
    for c in w.findChildren(QtWidgets.QWidget):
        nome = c.objectName()
        if not nome or nome.startswith('qt_'):
            continue
        info = {'tipo': type(c).__name__}
        if isinstance(c, QtWidgets.QComboBox):
            info['itens'] = [[c.itemText(i), norm(c.itemData(i))] for i in range(c.count())]
            info['indice'] = c.currentIndex()
        elif isinstance(c, (QtWidgets.QLineEdit,)):
            info['texto'] = c.text()
        elif isinstance(c, (QtWidgets.QLabel, QtWidgets.QAbstractButton)):
            info['texto'] = c.text()
            if isinstance(c, QtWidgets.QAbstractButton) and c.isCheckable():
                info['marcado'] = c.isChecked()
        elif isinstance(c, QtWidgets.QTableWidget):
            info['colunas'] = [
                (c.horizontalHeaderItem(i).text() if c.horizontalHeaderItem(i) else '') for i in range(c.columnCount())
            ]
            info['ocultas'] = [i for i in range(c.columnCount()) if c.isColumnHidden(i)]
            info['linhas'] = c.rowCount()
        info['visivel'] = not c.isHidden()
        info['habilitado'] = c.isEnabled()
        ctrls[nome] = info
    snap['controles'] = dict(sorted(ctrls.items()))
    return snap


def tabela_celulas(table):
    """Texto de cada célula (item ou widget interno) de uma QTableWidget."""
    from qgis.PyQt import QtWidgets
    out = []
    for r in range(table.rowCount()):
        linha = []
        for c in range(table.columnCount()):
            it = table.item(r, c)
            txt = it.text() if it else ''
            cw = table.cellWidget(r, c)
            if cw is not None:
                partes = []
                for ch in cw.findChildren(QtWidgets.QWidget):
                    if isinstance(ch, QtWidgets.QComboBox):
                        partes.append('combo:' + ch.currentText())
                    elif isinstance(ch, QtWidgets.QLabel):
                        partes.append('label:' + ch.text())
                    elif isinstance(ch, QtWidgets.QCheckBox):
                        partes.append('check:' + str(ch.isChecked()))
                    elif isinstance(ch, QtWidgets.QPushButton):
                        partes.append('botao:' + (ch.toolTip() or ch.text()))
                txt = (txt + ' ' if txt else '') + '|'.join(partes)
            linha.append(txt)
        out.append(linha)
    return out


def comparar(nome, atual, arquivo, gravar):
    """Grava ou compara o retrato. Devolve 0 se igual, 1 se houve diferença."""
    os.makedirs(GOLDEN_DIR, exist_ok=True)
    caminho = os.path.join(GOLDEN_DIR, arquivo)
    if gravar:
        with open(caminho, 'w', encoding='utf-8') as f:
            json.dump(atual, f, ensure_ascii=False, indent=1, sort_keys=True)
        print('%s: retrato gravado em %s (%d cenarios)' % (nome, caminho, len(atual)))
        return 0
    with open(caminho, encoding='utf-8') as f:
        antigo = json.load(f)
    atual = json.loads(json.dumps(atual, ensure_ascii=False, sort_keys=True))
    difs = 0
    for chave in sorted(set(antigo) | set(atual)):
        if antigo.get(chave) == atual.get(chave):
            print('OK    ' + chave)
            continue
        difs += 1
        print('DIFF  ' + chave)
        _mostrar_dif(antigo.get(chave), atual.get(chave), '      ')
    print('\n%d diferenca(s) em %d cenario(s)' % (difs, len(set(antigo) | set(atual))))
    return 1 if difs else 0


def _mostrar_dif(a, b, ind, caminho=''):
    if isinstance(a, dict) and isinstance(b, dict):
        for k in sorted(set(a) | set(b)):
            if a.get(k) != b.get(k):
                _mostrar_dif(a.get(k), b.get(k), ind, caminho + '/' + str(k))
    else:
        sa, sb = json.dumps(a, ensure_ascii=False), json.dumps(b, ensure_ascii=False)
        print('%s%s\n%s  antes: %s\n%s  agora: %s' % (ind, caminho, ind, sa[:220], ind, sb[:220]))
