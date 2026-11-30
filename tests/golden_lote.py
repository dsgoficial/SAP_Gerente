# -*- coding: utf-8 -*-
"""Retrato dos 12 formulários "por Lote" (copiar perfil para outro lote).

    python-qgis.bat tests/golden_lote.py --record     # antes de refatorar
    python-qgis.bat tests/golden_lote.py              # depois: compara
"""
import sys
import inspect
import importlib

import golden_core as G

GRAVAR = '--record' in sys.argv
app = G.bootstrap()

# (módulo antigo, classe). Depois da consolidação as classes passam a viver em profileLotForms.
CLASSES = [
    ('addAliasProfileLot', 'AddAliasProfileLot'),
    ('addHiddenColumnsProfileLotForm', 'AddHiddenColumnsProfileLotForm'),
    ('addMenuProfileLotForm', 'AddMenuProfileLotForm'),
    ('addModelProfileLotForm', 'AddModelProfileLotForm'),
    ('addProfileDifficultyLot', 'AddProfileDifficultyLot'),
    ('addProfileFinalizationLot', 'AddProfileFinalizationLot'),
    ('addProfileMonitoringLot', 'AddProfileMonitoringLot'),
    ('addRuleProfileLotForm', 'AddRuleProfileLotForm'),
    ('addStyleProfileLotForm', 'AddStyleProfileLotForm'),
    ('addThemesProfileLotForm', 'AddThemesProfileLotForm'),
    ('addWorkflowProfileLotForm', 'AddWorkflowProfileLotForm'),
]


def carregar(modulo, classe):
    for nome in (modulo, 'profileLotForms'):
        try:
            return getattr(importlib.import_module('SAP_Gerente.widgets.' + nome), classe)
        except (ImportError, AttributeError):
            continue
    raise ImportError(classe)


def combo(dlg):
    return getattr(dlg, 'lotsCb', None) or getattr(dlg, 'lotCb')


def cenario(cls, selecionar, falhar):
    lotes = [
        {'id': 1, 'nome': 'Lote1', 'linha_producao_id': 1},
        {'id': 2, 'nome': 'Lote2', 'linha_producao_id': 1},
        {'id': 3, 'nome': 'Lote3', 'linha_producao_id': 1},
    ]
    sap = G.FakeSap(listas={
        'getLots': lotes,
        'getSubphases': [{'subfase_id': 1, 'linha_producao_id': 1}],
    })
    sap.falhar_em = ('createAliasProfile', 'createHiddenColumnsProfile', 'createMenuProfiles', 'createModelProfiles',
                     'createProfileDifficulty', 'createProfileFinalization', 'createMonitoringProfiles',
                     'createRuleProfiles', 'createStyleProfiles', 'createThemesProfile',
                     'createWorkflowProfiles') if falhar else ()
    selected = [G.Rec(id=50, lote_id=2, subfase_id=1, nome='perfil')]
    G.EVENTOS.clear()
    nomes = [p for p in inspect.signature(cls.__init__).parameters if p != 'self']
    if 'controller' in nomes:          # AddStyleProfileLotForm(controller, qgis, sap, selected, parent)
        dlg = cls(None, None, sap, selected, None)
    else:                              # demais: (sap, selected, parent)
        dlg = cls(sap, selected, None)
    dlg.show()
    app.processEvents()
    out = {'abrir': G.snapshot_widget(dlg)}
    cb = combo(dlg)
    if selecionar:
        cb.setCurrentIndex(min(selecionar, cb.count() - 1))
    out['antes_ok'] = {'indice': cb.currentIndex(), 'dado': G.norm(cb.itemData(cb.currentIndex()))}
    emitiu = []
    if hasattr(dlg, 'save'):
        dlg.save.connect(lambda *a: emitiu.append(1))
    dlg.okBtn.click()
    app.processEvents()
    out['depois_ok'] = {
        'sinal_save': len(emitiu),
        'resultado': dlg.result(), 'visivel': dlg.isVisible(), 'eventos': list(G.EVENTOS),
        'chamadas': [c for c in sap.calls if not c[0].startswith('get')],
        'selected': G.norm(selected),
    }
    dlg.close()
    return out


def run():
    from SAP_Gerente.widgets.inputDialog import InputDialog  # noqa: garante a base carregada
    retrato = {}
    for modulo, classe in CLASSES:
        cls = carregar(modulo, classe)
        for nome, (sel, falhar) in {
            'sem_selecao': (0, False), 'com_selecao': (1, False), 'com_falha': (1, True),
        }.items():
            try:
                retrato['%s/%s' % (classe, nome)] = cenario(cls, sel, falhar)
            except Exception as e:
                retrato['%s/%s' % (classe, nome)] = {'erro': type(e).__name__ + ': ' + str(e)[:120]}
    return G.comparar('lote', retrato, 'lote.json', GRAVAR)


if __name__ == '__main__':
    sys.exit(run())
