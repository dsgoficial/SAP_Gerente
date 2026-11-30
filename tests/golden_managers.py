# -*- coding: utf-8 -*-
"""Retrato das telas de gerenciamento de perfil (lista + adicionar/editar/excluir/copiar).

    python-qgis.bat tests/golden_managers.py --record     # antes de refatorar
    python-qgis.bat tests/golden_managers.py              # depois: compara
"""
import sys
import importlib

import golden_core as G

GRAVAR = '--record' in sys.argv
app = G.bootstrap(timeout=170)

LOTES = [{'id': 1, 'nome': 'Lote1', 'nome_abrev': 'L1', 'status_id': 1},
         {'id': 2, 'nome': 'Lote2', 'nome_abrev': 'L2', 'status_id': 1}]
SUBFASES = [{'lote_id': 1, 'subfase_id': 10, 'fase': 'F1', 'subfase': 'S10', 'linha_producao_id': 1},
            {'lote_id': 1, 'subfase_id': 11, 'fase': 'F1', 'subfase': 'S11', 'linha_producao_id': 1},
            {'lote_id': 2, 'subfase_id': 20, 'fase': 'F2', 'subfase': 'S20', 'linha_producao_id': 1}]


def perfis(extra):
    out = []
    for i, (lote, sub) in enumerate([(1, 10), (2, 20)], start=1):
        d = {'id': i, 'lote_id': lote, 'subfase_id': sub}
        d.update(extra(i))
        out.append(d)
    return out


# (módulo, classe, listas do SAP, método de exclusão esperado)
TELAS = [
    ('mProfileMonitoring', 'MProfileMonitoring', {
        'getMonitoringProfiles': perfis(lambda i: {'tipo_monitoramento': 'Tipo%d' % i, 'tipo_monitoramento_id': i}),
    }),
    ('mProfileFinalization', 'MProfileFinalization', {
        'getProfileFinalization': perfis(lambda i: {'descricao': 'Desc%d' % i, 'ordem': i * 10}),
    }),
    ('mAliasProfile', 'MAliasProfile', {
        'getAliasProfile': perfis(lambda i: {'alias_id': i}),
        'getAlias': [{'id': 1, 'nome': 'AliasA'}, {'id': 2, 'nome': 'AliasB'}],
    }),
    ('mProfileDifficulty', 'MProfileDifficulty', {
        'getProfileDifficulty': perfis(lambda i: {'usuario_id': i, 'tipo_perfil_dificuldade_id': i}),
        'getActiveUsers': [{'id': 1, 'tipo_posto_grad': 'Cap', 'nome_guerra': 'Ana'},
                           {'id': 2, 'tipo_posto_grad': 'Ten', 'nome_guerra': 'Bia'}],
        'getProfileDifficultyType': [{'code': 1, 'tipo_perfil_dificuldade': 'Facil'},
                                     {'code': 2, 'tipo_perfil_dificuldade': 'Dificil'}],
    }),
]


def carregar(modulo, classe):
    for nome in (modulo, 'profileManagers'):
        try:
            return getattr(importlib.import_module('SAP_Gerente.widgets.' + nome), classe)
        except (ImportError, AttributeError):
            continue
    raise ImportError(classe)


def botoes_da_linha(tela, linha):
    from qgis.PyQt import QtWidgets
    for c in range(tela.tableWidget.columnCount()):
        cw = tela.tableWidget.cellWidget(linha, c)
        if cw is not None:
            btns = cw.findChildren(QtWidgets.QPushButton)
            if btns:
                return {b.toolTip(): b for b in btns}
    return {}


def descreve_dialogo(dlg):
    if dlg is None:
        return None
    d = G.snapshot_widget(dlg)
    d['modo_edicao'] = bool(dlg.isEditMode()) if hasattr(dlg, 'isEditMode') else None
    d['selected'] = G.norm(getattr(dlg, 'selected', None))
    d['pai'] = type(dlg.parent()).__name__ if dlg.parent() is not None else None
    return d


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
    if acao == 'adicionar':
        tela.addProfileBtn.click()
        app.processEvents()
        out['dialogo'] = descreve_dialogo(tela.profileDlg)
    elif acao == 'editar':
        botoes_da_linha(tela, 0)['Editar'].click()
        app.processEvents()
        out['dialogo'] = descreve_dialogo(tela.profileDlg)
    elif acao == 'excluir':
        botoes_da_linha(tela, 1)['Deletar'].click()
        app.processEvents()
    elif acao == 'copiar_sem_selecao':
        tela.copyBtn.click()
        app.processEvents()
    elif acao == 'copiar':
        t.selectAll()
        tela.copyBtn.click()
        app.processEvents()
        out['dialogo'] = descreve_dialogo(tela.profileLotDlg)
    elif acao == 'buscar':
        tela.searchLe.setText('2')
        tela.searchRows('2')
        out['ocultas'] = [t.isRowHidden(r) for r in range(t.rowCount())]
    elif acao == 'ordenar':
        from qgis.PyQt import QtCore
        t.sortByColumn(1, QtCore.Qt.SortOrder.DescendingOrder)
        out['celulas_ordenadas'] = G.tabela_celulas(t)
    out['evento'] = {'msgs': list(G.EVENTOS), 'chamadas': [c for c in sap.calls if not c[0].startswith('get')]}
    tela.close()
    return out


def run():
    retrato = {}
    for modulo, classe, listas in TELAS:
        cls = carregar(modulo, classe)
        for acao in ('abrir', 'adicionar', 'editar', 'excluir', 'copiar_sem_selecao', 'copiar', 'buscar', 'ordenar'):
            chave = '%s/%s' % (classe, acao)
            try:
                retrato[chave] = cenario(cls, listas, acao)
            except Exception as e:
                retrato[chave] = {'erro': type(e).__name__ + ': ' + str(e)[:140]}
    return G.comparar('managers', retrato, 'managers.json', GRAVAR)


if __name__ == '__main__':
    sys.exit(run())
