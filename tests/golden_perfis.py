# -*- coding: utf-8 -*-
"""Retrato das telas de perfil com tabela editável de Regras, Estilos e Workflows.

    python-qgis.bat tests/golden_perfis.py --record     # antes de refatorar
    python-qgis.bat tests/golden_perfis.py              # depois: compara
"""
import sys
import importlib

import golden_core as G

GRAVAR = '--record' in sys.argv
app = G.bootstrap(timeout=170)

LOTES = [{'id': 1, 'nome': 'Lote1', 'nome_abrev': 'L1', 'status_id': 1},
         {'id': 2, 'nome': 'Lote2', 'nome_abrev': 'L2', 'status_id': 1},
         {'id': 3, 'nome': 'Lote3', 'nome_abrev': 'L3', 'status_id': 2}]
SUBFASES = [{'lote_id': 1, 'subfase_id': 10, 'fase': 'F1', 'subfase': 'S10', 'linha_producao_id': 1},
            {'lote_id': 1, 'subfase_id': 11, 'fase': 'F1', 'subfase': 'S11', 'linha_producao_id': 1},
            {'lote_id': 2, 'subfase_id': 20, 'fase': 'F2', 'subfase': 'S20', 'linha_producao_id': 1},
            {'lote_id': 3, 'subfase_id': 30, 'fase': 'F3', 'subfase': 'S30', 'linha_producao_id': 1}]


def perfis(chave, nome_chave, extra=None):
    out = []
    for i, (lote, sub) in enumerate([(1, 10), (2, 20), (3, 30)], start=1):
        d = {'id': i, 'lote_id': lote, 'subfase_id': sub, chave: i, nome_chave: 'Item%d' % i}
        d.update(extra(i) if extra else {})
        out.append(d)
    return out


ITENS = [{'id': 1, 'nome': 'Item1'}, {'id': 2, 'nome': 'Item2'}, {'id': 3, 'nome': 'Item3'}]

TELAS = [
    ('mRuleProfiles', 'MRuleProfiles', 'layer_rules', {
        'getRuleProfiles': perfis('layer_rules_id', 'regra'),
        'getRules': ITENS,
    }),
    ('mStyleProfiles', 'MStyleProfiles', 'grupo_estilo', {
        'getStyleProfiles': perfis('grupo_estilo_id', 'estilo'),
        'getGroupStyles': ITENS,
    }),
    ('mWorkflowProfile', 'MWorkflowProfile', 'workflow', {
        'getWorkflowProfiles': perfis('workflow_dsgtools_id', 'workflow', lambda i: {'requisito_finalizacao': i % 2 == 1}),
        'getWorkflows': ITENS,
    }),
]


def carregar(modulo, classe):
    for nome in (modulo, 'profileTables', 'profileComboTables'):
        try:
            return getattr(importlib.import_module('SAP_Gerente.widgets.' + nome), classe)
        except (ImportError, AttributeError):
            continue
    raise ImportError(classe)


def combos_da_linha(t, linha):
    from qgis.PyQt import QtWidgets
    out = []
    for c in range(t.columnCount()):
        cw = t.cellWidget(linha, c)
        if cw is not None:
            out.append((c, cw.findChildren(QtWidgets.QComboBox), cw.findChildren(QtWidgets.QCheckBox)))
    return out


def descreve_dialogo(dlg):
    if dlg is None:
        return None
    d = G.snapshot_widget(dlg)
    d['selected'] = G.norm(getattr(dlg, 'selected', None))
    d['pai'] = type(dlg.parent()).__name__ if dlg.parent() is not None else None
    return d


def procura_dialogo(tela):
    """Acha o diálogo filho aberto por adicionar/copiar (o nome do atributo varia por tela)."""
    for nome, valor in vars(tela).items():
        if 'Form' in nome or 'Dlg' in nome or 'form' in nome:
            if valor is not None and valor is not tela and hasattr(valor, 'accept') and hasattr(valor, 'show'):
                return nome, valor
    return None, None


def cenario(cls, listas, acao):
    base = {'getAllLots': LOTES, 'getLots': LOTES, 'getSubphases': SUBFASES}
    base.update(listas)
    sap = G.FakeSap(listas=base)
    G.EVENTOS.clear()
    tela = cls(None, None, sap)
    tela.show()
    app.processEvents()
    t = tela.tableWidget
    out = {'abrir': G.snapshot_widget(tela), 'celulas': G.tabela_celulas(t), 'busca': tela.getColumnsIndexToSearch(),
           'titulo': tela.windowTitle()}
    out['dados_linha0'] = G.norm(tela.getRowData(0)) if t.rowCount() else None
    if acao == 'adicionar':
        (getattr(tela, 'addBtn', None) or tela.addFormBtn).click()
        app.processEvents()
        nome, dlg = procura_dialogo(tela)
        out['dialogo'] = descreve_dialogo(dlg)
    elif acao == 'salvar':
        tela.saveBtn.click()
        app.processEvents()
    elif acao == 'salvar_editado':
        for c, combos, checks in combos_da_linha(t, 0):
            if c == 3 and combos:
                combos[0].setCurrentIndex(1)      # troca o item específico da linha 0
            if checks:
                checks[0].setChecked(not checks[0].isChecked())
        tela.saveBtn.click()
        app.processEvents()
    elif acao == 'remover':
        t.selectRow(0)
        tela.delBtn.click()
        app.processEvents()
        out['linhas_apos'] = t.rowCount()
    elif acao == 'copiar_sem_selecao':
        tela.copyBtn.click()
        app.processEvents()
    elif acao == 'copiar':
        t.selectAll()
        tela.copyBtn.click()
        app.processEvents()
        nome, dlg = procura_dialogo(tela)
        out['dialogo'] = descreve_dialogo(dlg)
    elif acao == 'buscar':
        tela.searchLe.setText('Item2')
        tela.searchRows('Item2')
        out['ocultas'] = [t.isRowHidden(r) for r in range(t.rowCount())]
    elif acao == 'finalizados' and hasattr(tela, 'showFinishedCheckBox'):
        tela.showFinishedCheckBox.setChecked(True)
        app.processEvents()
        out['celulas_apos'] = G.tabela_celulas(t)
    out['evento'] = {'msgs': list(G.EVENTOS), 'chamadas': [c for c in sap.calls if not c[0].startswith('get')]}
    tela.close()
    return out


def run():
    retrato = {}
    for modulo, classe, _, listas in TELAS:
        cls = carregar(modulo, classe)
        for acao in ('abrir', 'adicionar', 'salvar', 'salvar_editado', 'remover', 'copiar_sem_selecao', 'copiar',
                     'buscar', 'finalizados'):
            chave = '%s/%s' % (classe, acao)
            print('>>', chave, flush=True)
            try:
                retrato[chave] = cenario(cls, listas, acao)
            except Exception as e:
                retrato[chave] = {'erro': type(e).__name__ + ': ' + str(e)[:140]}
    return G.comparar('perfis', retrato, 'perfis.json', GRAVAR)


if __name__ == '__main__':
    sys.exit(run())
