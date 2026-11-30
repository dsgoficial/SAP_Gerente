# -*- coding: utf-8 -*-
"""Retrato dos 9 formulários de perfil (Monitoramento, Finalização, Alias, Dificuldade,
Colunas Ocultas, Menu, Modelo, Temas e Workflow).

    python-qgis.bat tests/golden_forms.py --record     # antes de refatorar
    python-qgis.bat tests/golden_forms.py              # depois: compara
"""
import sys
import inspect
import importlib

import golden_core as G

GRAVAR = '--record' in sys.argv
app = G.bootstrap(timeout=170)

# (módulo antigo, classe, dados de edição ou None)
FORMS = [
    ('addProfileMonitoring', 'AddProfileMonitoring', {'tipo_monitoramento_id': 1}),
    ('addProfileFinalization', 'AddProfileFinalization', {'descricao': 'desc', 'ordem': 3}),
    ('addAliasProfile', 'AddAliasProfile', {'alias_id': 1}),
    ('addProfileDifficulty', 'AddProfileDifficulty', {'usuario_id': 1, 'tipo_perfil_dificuldade_id': 1}),
    ('addHiddenColumnsProfileForm', 'AddHiddenColumnsProfileForm', None),
    ('addMenuProfileForm', 'AddMenuProfileForm', None),
    ('addModelProfileForm', 'AddModelProfileForm', None),
    ('addThemesProfileForm', 'AddThemesProfileForm', None),
    ('addWorkflowProfileForm', 'AddWorkflowProfileForm', None),
]


def carregar(modulo, classe):
    for nome in (modulo, 'profileForms'):
        try:
            return getattr(importlib.import_module('SAP_Gerente.widgets.' + nome), classe)
        except (ImportError, AttributeError):
            continue
    raise ImportError(classe)


def novo_sap(falhar):
    sap = G.FakeSap(listas={
        'getLots': [{'id': i, 'nome': 'Lote%d' % i} for i in (1, 2, 3)],
        'getSubphases': [
            {'lote_id': 1, 'subfase_id': 10, 'fase': 'F1', 'subfase': 'S10', 'linha_producao_id': 1},
            {'lote_id': 1, 'subfase_id': 11, 'fase': 'F1', 'subfase': 'S11', 'linha_producao_id': 1},
            {'lote_id': 2, 'subfase_id': 20, 'fase': 'F2', 'subfase': 'S20', 'linha_producao_id': 1},
        ],
        'getProfileDifficultyType': [{'code': 1, 'tipo_perfil_dificuldade': 'Facil'},
                                     {'code': 2, 'tipo_perfil_dificuldade': 'Dificil'}],
        'getActiveUsers': [{'id': 1, 'tipo_posto_grad': 'Cap', 'nome_guerra': 'Ana'},
                           {'id': 2, 'tipo_posto_grad': 'Ten', 'nome_guerra': 'Bia'}],
    })
    sap.falhar_em = ('*',) if falhar else ()
    return sap


def preencher(dlg):
    from qgis.PyQt import QtWidgets
    combos = dlg.findChildren(QtWidgets.QComboBox)
    ordem = sorted(combos, key=lambda c: (c.objectName() == 'subphaseCb', c.objectName() != 'lotCb', c.objectName()))
    for c in ordem:
        if c.count() > 1:
            c.setCurrentIndex(1)
        app.processEvents()
    for c in dlg.findChildren(QtWidgets.QLineEdit):
        if c.objectName() and not c.objectName().startswith('qt_'):
            c.setText('5' if 'order' in c.objectName().lower() else 'x')
    for c in dlg.findChildren(QtWidgets.QTextEdit):
        c.setPlainText('descricao')
    for c in dlg.findChildren(QtWidgets.QCheckBox):
        c.setChecked(True)


def botao(dlg):
    return getattr(dlg, 'saveBtn', None) or dlg.okBtn


def cenario(cls, tipo, edicao):
    sap = novo_sap(falhar=(tipo == 'falha'))
    G.EVENTOS.clear()
    params = [p for p in inspect.signature(cls.__init__).parameters.values()
              if p.name != 'self' and p.default is inspect.Parameter.empty]
    dlg = cls(*[sap for _ in params])
    dlg.show()
    app.processEvents()
    out = {'abrir': G.snapshot_widget(dlg)}
    if tipo == 'edicao':
        dlg.activeEditMode(True)
        d = {'id': 9, 'lote_id': 1, 'subfase_id': 10}
        d.update(edicao or {})
        dlg.setData(d)
        app.processEvents()
        out['apos_setdata'] = G.snapshot_widget(dlg)
    elif tipo != 'vazio':
        preencher(dlg)
        out['preenchido'] = G.snapshot_widget(dlg)
    botao(dlg).click()
    app.processEvents()
    out['resultado'] = {
        'result': dlg.result(), 'visivel': dlg.isVisible(), 'eventos': list(G.EVENTOS),
        'chamadas': [c for c in sap.calls if not c[0].startswith('get')],
    }
    dlg.close()
    return out


def run():
    retrato = {}
    for modulo, classe, edicao in FORMS:
        cls = carregar(modulo, classe)
        tipos = ['vazio', 'preenchido', 'falha'] + (['edicao'] if edicao is not None else [])
        for tipo in tipos:
            chave = '%s/%s' % (classe, tipo)
            try:
                retrato[chave] = cenario(cls, tipo, edicao)
            except Exception as e:
                retrato[chave] = {'erro': type(e).__name__ + ': ' + str(e)[:120]}
    return G.comparar('forms', retrato, 'forms.json', GRAVAR)


if __name__ == '__main__':
    sys.exit(run())
