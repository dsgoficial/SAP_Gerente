# -*- coding: utf-8 -*-
"""Testa a organização do painel lateral: todas as ferramentas registradas pelo DockDirector têm
lugar na organização (nada cai em "Outras"), os grupos seguem a ordem definida, a busca e o
acordeão funcionam.

Uso (Python do QGIS, offscreen): python-qgis.bat tests/test_dock.py
"""
import sys, types, os, faulthandler
faulthandler.dump_traceback_later(80, exit=True)
P = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
sys.path.insert(0, P)
pkg = types.ModuleType('SAP_Gerente'); pkg.__path__ = [os.path.join(P, 'SAP_Gerente')]; sys.modules['SAP_Gerente'] = pkg
from qgis.PyQt import QtWidgets
app = QtWidgets.QApplication([])
sys.excepthook = lambda *a: (print('EXCECAO NO SLOT:', a[1]), FALHAS.append('excecao: %s' % a[1]))

FALHAS = []
def check(cond, msg):
    print(('OK    ' if cond else 'FALHA ') + msg)
    if not cond: FALHAS.append(msg)


class Qualquer:
    """Objeto permissivo: qualquer atributo é uma função que devolve lista vazia."""
    def __getattr__(self, n):
        return lambda *a, **k: []


from SAP_Gerente.factories.mDockBuilder import MDockBuilder
from SAP_Gerente.factories.dockDirector import DockDirector
from SAP_Gerente.factories import dockOrganizacao as O

builder = MDockBuilder()
DockDirector().constructSapMDock(builder, Qualquer(), Qualquer(), Qualquer())
dock = builder.getResult()
trees = {
    O.GERENCIA: dock.treeWidgetManagement, O.CRIACAO: dock.treeWidgetCreation, O.PERIGO: dock.treeWidgetDanger,
    O.METADADOS: dock.treeWidgetMetadata,
}


def itens(tree):
    """[(grupo ou None, [nomes])] na ordem exibida."""
    saida = []
    for i in range(tree.topLevelItemCount()):
        it = tree.topLevelItem(i)
        if it.childCount():
            saida.append((it.text(0), [it.child(j).text(0) for j in range(it.childCount())]))
        else:
            saida.append((None, [it.text(0)]))
    return saida


registrados = set(dock.widgets)
organizados = {n for grupos in O.ORGANIZACAO.values() for _, nomes in grupos for n in nomes}
check(not (registrados - organizados), 'toda ferramenta registrada tem lugar na organização: %s' % sorted(registrados - organizados))
check(not (organizados - registrados), 'toda ferramenta da organização existe no painel: %s' % sorted(organizados - registrados))

for aba, tree in trees.items():
    esperado = O.ORGANIZACAO[aba]
    atual = itens(tree)
    if esperado[0][0] is None:
        check([n for _, ns in atual for n in ns] == esperado[0][1], '%s: ordem lógica das ferramentas soltas' % aba)
    else:
        check([g for g, _ in atual] == [g for g, _ in esperado], '%s: grupos na ordem definida' % aba)
        check(all(ns == dict(esperado)[g] for g, ns in atual), '%s: ferramentas na ordem dentro de cada grupo' % aba)

gerencia = trees[O.GERENCIA]
check(gerencia.topLevelItemCount() == len(O.ORGANIZACAO[O.GERENCIA]) and trees[O.CRIACAO].topLevelItemCount() == len(O.ORGANIZACAO[O.CRIACAO]), 'abas densas ficam com um item por grupo definido')

# acordeão: expandir um grupo recolhe o outro; o grupo pai de uma ferramenta não é recolhido
g0, g1 = gerencia.topLevelItem(0), gerencia.topLevelItem(1)
g0.setExpanded(True); app.processEvents()
g1.setExpanded(True); app.processEvents()
check(g1.isExpanded() and not g0.isExpanded(), 'acordeão: só um grupo aberto por vez')

# duplo clique no título do grupo não abre ferramenta nem quebra
dock.onItemClicked(g1, 0)
check(dock.active is None, 'duplo clique em grupo não abre ferramenta')

# busca
dock.searchItems('prioritária', gerencia)
visiveis = [(gerencia.topLevelItem(i).text(0), [gerencia.topLevelItem(i).child(j).text(0) for j in range(gerencia.topLevelItem(i).childCount()) if not gerencia.topLevelItem(i).child(j).isHidden()])
            for i in range(gerencia.topLevelItemCount()) if not gerencia.topLevelItem(i).isHidden()]
check(len(visiveis) == 1 and visiveis[0][0] == 'Prioridades' and len(visiveis[0][1]) == 3, 'busca: mostra só o grupo e as ferramentas que combinam %s' % visiveis)
dock.searchItems('Campo e', gerencia)
check([gerencia.topLevelItem(i).text(0) for i in range(gerencia.topLevelItemCount()) if not gerencia.topLevelItem(i).isHidden()] == ['Campo e versionamento'], 'busca pelo título mostra o grupo inteiro')
check(all(not gerencia.topLevelItem(4).child(j).isHidden() for j in range(6)), 'busca pelo título mostra todos os filhos')
dock.searchItems('zzzz', gerencia)
check(all(gerencia.topLevelItem(i).isHidden() for i in range(gerencia.topLevelItemCount())), 'busca sem resultado esconde tudo')
dock.searchItems('', gerencia)
check(not any(gerencia.topLevelItem(i).isHidden() for i in range(gerencia.topLevelItemCount())), 'busca vazia mostra tudo')
dock.searchItems('relatório', gerencia)
esperados = [n for n in O.ORGANIZACAO[O.GERENCIA][0][1] if 'relatório' in n.lower()]
check(sum(not gerencia.topLevelItem(0).child(j).isHidden() for j in range(gerencia.topLevelItem(0).childCount())) == len(esperados) > 0, 'busca: os relatórios ficam no mesmo grupo')

# ferramenta nova fora da organização vai para "Outras" no fim (abas com grupos) ou solta (abas planas)
dock.addProjectManagementWidget('Ferramenta Nova', lambda: None)
check(itens(gerencia)[-1] == ('Outras', ['Ferramenta Nova']), 'ferramenta fora da organização vai para "Outras"')
dock.addMetadataWidget('Outra Nova', lambda: None)
check(itens(trees[O.METADADOS])[-1] == (None, ['Outra Nova']), 'aba plana: ferramenta nova fica solta no fim')

print('\n%d falha(s)' % len(FALHAS))
sys.exit(1 if FALHAS else 0)
