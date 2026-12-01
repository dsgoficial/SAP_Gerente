# -*- coding: utf-8 -*-
"""Testa as telas que usam rotas do SAP antes sem uso: Situação do Lote, último login e perfil em
Permissões de Usuários, Resumo de Produção, edição de palavra-chave/responsável e limpeza de logs.
Usa um SAP falso que registra as chamadas.

Uso (Python do QGIS, offscreen): python-qgis.bat tests/test_novas_rotas.py
"""
import sys, types, os, faulthandler
faulthandler.dump_traceback_later(80, exit=True)
P = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
sys.path.insert(0, P)
pkg = types.ModuleType('SAP_Gerente'); pkg.__path__ = [os.path.join(P, 'SAP_Gerente')]; sys.modules['SAP_Gerente'] = pkg
from qgis.PyQt import QtWidgets
app = QtWidgets.QApplication([])
QMB = QtWidgets.QMessageBox
QMB.question = staticmethod(lambda *a, **k: QMB.StandardButton.Yes)
for n in ('warning', 'information', 'critical'):
    setattr(QMB, n, staticmethod(lambda *a, **k: QMB.StandardButton.Ok))
sys.excepthook = lambda *a: (print('EXCECAO NO SLOT:', a[1]), FALHAS.append('excecao: %s' % a[1]))

FALHAS = []
def check(cond, msg):
    print(('OK    ' if cond else 'FALHA ') + msg)
    if not cond: FALHAS.append(msg)


class Sap:
    def __init__(self):
        self.calls = []
        self.falhaExtras = False
        self.palavras = [{'id': 4, 'nome': 'Rio', 'tipo_palavra_chave_id': 2, 'tipo_palavra_chave': 'Tema', 'produto_id': 20}]
        self.responsaveis = [{'id': 6, 'usuario_id': 31, 'fase_id': 8, 'lote_id': 1, 'produto_id': None, 'nome': 'Ana', 'tipo_fase': 'Edição'}]

    def getAllLots(self): return [{'id': 1, 'nome': 'Lote 1', 'status_id': 1, 'linha_producao_id': 3}]
    def getProdutosDoLote(self, i): return [{'id': 20, 'inom': 'SF-22'}]
    def getUsers(self):
        return [{'id': 31, 'uuid': 'u-31', 'nome': 'Ana', 'tipo_posto_grad': 'Cap', 'nome_guerra': 'Ana', 'administrador': False, 'ativo': True},
                {'id': 32, 'uuid': 'u-32', 'nome': 'Bia', 'tipo_posto_grad': 'Ten', 'nome_guerra': 'Bia', 'administrador': True, 'ativo': True},
                {'id': 33, 'uuid': 'u-33', 'nome': 'Caio', 'tipo_posto_grad': 'Sgt', 'nome_guerra': 'Caio', 'administrador': False, 'ativo': False}]
    def getUltimosLogin(self):
        if self.falhaExtras: raise RuntimeError('servidor fora')
        return [{'usuario_id': 31, 'data_login': '2026-11-30T15:30:00.000Z'}]
    def getUsuariosSemPerfil(self):
        if self.falhaExtras: raise RuntimeError('servidor fora')
        return [{'usuario_id': 32, 'usuario': 'Ten Bia', 'situacao': 'Usuário sem perfil de produção'}]
    def getSituacaoSubfasesLote(self, loteId):
        self.calls.append(('getSituacaoSubfasesLote', (loteId,)))
        return [{'subfase_id': 7, 'subfase': 'Edição', 'fase_id': 2, 'etapas': 2,
                 'unidades_trabalho': [{'id': 1}, {'id': 2}, {'id': 3}],
                 'atividades': {'por_situacao': {'1': 2, '4': 4}, 'nao_iniciadas': [11, 12],
                                'datas_fim_concluidas': ['2026-10-01T03:00:00.000Z', '2026-10-05T03:00:00.000Z']}},
                {'subfase_id': 8, 'subfase': 'Verificação Final', 'fase_id': 3, 'etapas': 0, 'unidades_trabalho': [],
                 'atividades': {'por_situacao': {}, 'nao_iniciadas': [], 'datas_fim_concluidas': []}}]
    def getResumoFeicao(self, loteId=None, ini=None, fim=None):
        self.calls.append(('getResumoFeicao', (loteId, ini, fim)))
        op = {'insercoes': 3, 'delecoes': 1, 'atualizacoes_atributo': 0, 'atualizacoes_geometria': 2, 'comprimento': '12.5', 'vertices': 40}
        return {'por_operador': [dict(op, usuario_id=31, usuario='Cap Ana')], 'por_camada': [dict(op, camada='rio')], 'serie_diaria': [dict(op, dia='2026-11-01')]}
    def getAproveitamentoTela(self, usuarioId, ini=None, fim=None):
        self.calls.append(('getAproveitamentoTela', (usuarioId, ini, fim)))
        return [{'dia': '2026-11-01', 'tempo_total_min': 120.0, 'tempo_ativo_min': 90.0, 'aproveitamento_pct': 75.0}]
    def getProductsByLot(self, i): return [{'id': 20, 'uuid': 'uu-20', 'inom': 'SF-22', 'mi': '2999'}, {'id': 21, 'uuid': None, 'inom': 'sem uuid'}]
    def getMetadadoXmlLote(self, i):
        self.calls.append(('getMetadadoXmlLote', (i,)))
        return [{'uuid': 'uu-20', 'inom': 'SF-22', 'kind': 'carta', 'xml': '<a/>', 'erros': []}, {'uuid': 'uu-30', 'inom': 'SF-23', 'kind': 'vetor', 'xml': '<b/>', 'erros': []}]
    def getMetadadoXmlProduto(self, uuid):
        self.calls.append(('getMetadadoXmlProduto', (uuid,)))
        return {'uuid': uuid, 'inom': 'SF-22', 'kind': 'carta', 'xml': '<a/>', 'erros': []}
    def getMonitoringProfiles(self): return [{'id': 1, 'lote_id': 99}]
    def getPalavraChaveProduto(self): return list(self.palavras)
    def getMetadadoTipoPalavraChave(self): return [{'code': 1, 'nome': 'Disciplina'}, {'code': 2, 'nome': 'Tema'}]
    def getResponsavelFaseProduto(self): return list(self.responsaveis)
    def getMetadadoUsuarios(self): return [{'id': 30, 'nome': 'Zé'}, {'id': 31, 'nome': 'Ana'}]
    def getPhases(self): return [{'fase_id': 8, 'fase': 'Edição', 'tipo_fase': 'Edição', 'linha_producao_id': 3, 'nome': 'Edição'},
                                 {'fase_id': 9, 'fase': 'Revisão', 'tipo_fase': 'Revisão', 'linha_producao_id': 3, 'nome': 'Revisão'}]
    def __getattr__(self, n):
        def f(*a, **k):
            self.calls.append((n, a)); return 'ok'
        return f


def chamadas(sap, nome): return [c for c in sap.calls if c[0] == nome]


# ---------------- Situação do Lote
from SAP_Gerente.widgets import mSituacaoLote as SL
check(SL.formataSituacoes({'4': 4, '1': 2}) == 'Não iniciada: 2 · Finalizada: 4', 'situacao: textos por código, em ordem')
check(SL.formataDatas(['2026-10-05T03:00:00.000Z', '2026-10-01T03:00:00.000Z', '2026-10-01T09:00:00.000Z']) == '2026-10-01, 2026-10-05', 'situacao: datas distintas ordenadas')
sap = Sap(); w = SL.MSituacaoLote(None, None, sap); w.show(); app.processEvents()
check(chamadas(sap, 'getSituacaoSubfasesLote') and chamadas(sap, 'getSituacaoSubfasesLote')[0][1] == (1,), 'situacao: consultou o lote selecionado')
check(w.tabela.rowCount() == 1 and w.tabela.item(0, 0).text() == 'Edição', 'situacao: só as subfases do lote (a sem etapa fica de fora)')
check(w.tabela.item(0, 2).text() == '3' and w.tabela.item(0, 3).text() == '6', 'situacao: unidades e atividades contadas')
check(w.tabela.columnCount() == 6 and w.tabela.item(0, 5).text() == '2026-10-01, 2026-10-05', 'situacao: sem coluna de ids e com as datas')
w.close()

# ---------------- Permissões de Usuários
from SAP_Gerente.widgets.mUsersPrivileges import MUsersPrivileges
sap = Sap(); w = MUsersPrivileges(None, None, sap); w.show(); app.processEvents()
def linhas(w):
    return {w.tableWidget.item(r, 1).text(): (w.tableWidget.item(r, 4).text(), w.tableWidget.item(r, 5).text(), w.tableWidget.isRowHidden(r))
            for r in range(w.tableWidget.rowCount())}
l = linhas(w)
check(l['Cap Ana'][0].startswith('2026-11-30') and l['Cap Ana'][1] == 'Completo', 'usuarios: último login e perfil completo')
check(l['Ten Bia'][0] == '' and l['Ten Bia'][1] == 'Usuário sem perfil de produção', 'usuarios: sem login e com perfil faltando')
check(l['Sgt Caio'][2] and not l['Cap Ana'][2], 'usuarios: inativo oculto por padrão')
w.semPerfilCb.setChecked(True); app.processEvents()
l = linhas(w)
check(l['Cap Ana'][2] and not l['Ten Bia'][2], 'usuarios: filtro "só sem perfil" mostra apenas quem tem pendência')
w.semPerfilCb.setChecked(False); w.hideInactiveCb.setChecked(False); app.processEvents()
check(not any(v[2] for v in linhas(w).values()), 'usuarios: sem filtros mostra todos')
dados = w.getAllTableData()
check(all(set(d) == {'uuid', 'administrador', 'ativo'} for d in dados), 'usuarios: payload de Atualizar não mudou')
w.close()
sap = Sap(); sap.falhaExtras = True
w = MUsersPrivileges(None, None, sap); w.show(); app.processEvents()
check(w.tableWidget.rowCount() == 3 and w.tableWidget.item(0, 5).text() == 'Completo', 'usuarios: falha nas rotas extras não derruba a tela')
w.close()

# ---------------- Resumo de Produção
from SAP_Gerente.widgets.mResumoProducao import MResumoProducao
sap = Sap(); w = MResumoProducao(None, None, sap); w.show(); app.processEvents()
check(w.loteCombo.itemText(0) == 'Todos os lotes' and w.loteCombo.currentData() is None, 'resumo: opção "Todos os lotes" por padrão')
w.gerarBtn.click()
c = chamadas(sap, 'getResumoFeicao')
check(len(c) == 1 and c[0][1][0] is None and len(c[0][1][1]) == 10, 'resumo: consulta sem lote e com datas aaaa-mm-dd')
check(w.operadorTb.rowCount() == 1 and w.operadorTb.item(0, 0).text() == 'Cap Ana' and w.camadaTb.rowCount() == 1 and w.diaTb.rowCount() == 1, 'resumo: três abas preenchidas')
check(w.operadorTb.item(0, 5).data(0) == 12.5, 'resumo: soma em texto vira número')
sap.getResumoFeicao = lambda *a, **k: {'por_operador': [], 'por_camada': [], 'serie_diaria': []}
w.gerarBtn.click()
check('Confira' in w.avisoLb.text(), 'resumo: vazio sem lote explica o microcontrole')
w.loteCombo.setCurrentIndex(1); w.gerarBtn.click()
check('não tem perfil de monitoramento' in w.avisoLb.text(), 'resumo: vazio em lote sem perfil de monitoramento avisa')
w.loteCombo.setCurrentIndex(0)
w.abas.setCurrentIndex(3); w.gerarBtn.click()
c = chamadas(sap, 'getAproveitamentoTela')
check(len(c) == 1 and c[0][1][0] == 31 and w.aproveitamentoTb.rowCount() == 1, 'resumo: aproveitamento do operador escolhido')
n = len(sap.calls)
w.fimDe.setDate(w.inicioDe.date().addDays(-1)); w.gerarBtn.click()
check(len(sap.calls) == n, 'resumo: período invertido não consulta')
w.close()

# ---------------- Palavra-chave: edição
from SAP_Gerente.widgets.mPalavraChave import MPalavraChave
sap = Sap(); w = MPalavraChave(None, None, sap); w.show(); app.processEvents()
check(w.tabela.rowCount() == 1, 'palavra-chave: tabela carregada')
w.tabela.selectRow(0); w.editarBtn.click()
check(w.editandoId == 4 and w.nomeLe.text() == 'Rio' and w.tipoCombo.currentData() == 2, 'palavra-chave: formulário preenchido')
check(w.adicionarBtn.text() == 'Salvar alterações' and not w.alvoCombo.isEnabled(), 'palavra-chave: modo de edição')
w.nomeLe.setText('Lago'); w.adicionarBtn.click()
up = chamadas(sap, 'updatePalavraChaveProduto')
check(len(up) == 1 and not chamadas(sap, 'criaPalavraChaveProduto'), 'palavra-chave: chamou atualiza (e não cria)')
d = up[0][1][0][0] if up else {}
check(d == {'nome': 'Lago', 'tipo_palavra_chave_id': 2, 'produto_id': 20, 'id': 4}, 'palavra-chave: payload completo %s' % d)
check(w.editandoId is None and w.adicionarBtn.text() == 'Adicionar' and w.nomeLe.text() == '', 'palavra-chave: saiu da edição')
w.tabela.selectRow(0); w.editarBtn.click(); w.cancelarEdicaoBtn.click()
check(len(chamadas(sap, 'updatePalavraChaveProduto')) == 1 and w.editandoId is None, 'palavra-chave: cancelar não grava')
w.close()

# ---------------- Responsável por fase: edição
from SAP_Gerente.widgets.mResponsavelFase import MResponsavelFase
sap = Sap(); w = MResponsavelFase(None, None, sap); w.show(); app.processEvents()
check(w.tabela.rowCount() == 1, 'responsável: tabela carregada (alvo lote)')
w.tabela.selectRow(0); w.editarBtn.click()
check(w.editandoId == 6 and w.usuarioCombo.currentData() == 31 and w.faseCombo.currentData() == 8, 'responsável: combos pelos ids')
w.faseCombo.setCurrentIndex(w.faseCombo.findData(9)); w.adicionarBtn.click()
up = chamadas(sap, 'updateResponsavelFaseProduto')
check(len(up) == 1 and not chamadas(sap, 'criaResponsavelFaseProduto'), 'responsável: chamou atualiza (e não cria)')
d = up[0][1][0][0] if up else {}
check(d == {'usuario_id': 31, 'fase_id': 9, 'lote_id': 1, 'id': 6}, 'responsável: payload com lote_id e sem produto_id %s' % d)
check(w.editandoId is None and w.adicionarBtn.text() == 'Adicionar' and w.destinoCombo.isEnabled(), 'responsável: saiu da edição')
w.close()

# ---------------- Limpar logs do servidor
from SAP_Gerente.widgets import dockWidget
from SAP_Gerente.widgets.limparLogsServidor import LimparLogsServidor
pedidos = []
dockWidget.confirmar = lambda parent, texto, aviso=None: (pedidos.append(texto), False)[1]
sap = Sap(); w = LimparLogsServidor(None, sap)
w.okBtn.click(); app.processEvents()
check(pedidos and 'log' in pedidos[0].lower() and not chamadas(sap, 'deleteLogsAntigos'), 'logs: pede confirmação e Cancelar não executa')
dockWidget.confirmar = lambda *a, **k: True
w.showInfo = lambda *a: None
w.okBtn.click(); app.processEvents()
check(len(chamadas(sap, 'deleteLogsAntigos')) == 1, 'logs: confirmado, chama a rota')

# ---------------- Cliente REST: URLs
from SAP_Gerente.modules.sap.api.sapHttp import SapHttp
class Resp:
    def __init__(self, dados): self._d = dados
    def json(self): return {'dados': self._d, 'message': 'ok'}
h = SapHttp.__new__(SapHttp); h.server = 'http://x/api'; urls = []
h.httpGet = lambda url: (urls.append(('GET', url)), Resp([]))[1]
h.httpDelete = lambda url, postData=None, headers=None: (urls.append(('DELETE', url)), Resp([]))[1]
h.getResumoFeicao(None, '2026-11-01', '2026-11-30'); h.getResumoFeicao(2); h.getAproveitamentoTela(31, '2026-11-01', None)
h.getSituacaoSubfasesLote(5); h.getUltimosLogin(); h.getUsuariosSemPerfil(); h.deleteLogsAntigos()
check(urls == [
    ('GET', 'http://x/api/microcontrole/feicao/resumo?data_inicio=2026-11-01&data_fim=2026-11-30'),
    ('GET', 'http://x/api/microcontrole/feicao/resumo?lote_id=2'),
    ('GET', 'http://x/api/microcontrole/tela/aproveitamento?usuario_id=31&data_inicio=2026-11-01'),
    ('GET', 'http://x/api/projeto/lote/5/subfases'),
    ('GET', 'http://x/api/acompanhamento/ultimos_login'),
    ('GET', 'http://x/api/acompanhamento/usuarios_sem_perfil'),
    ('DELETE', 'http://x/api/perigo/log')], 'cliente REST: URLs e parâmetros das rotas novas %s' % urls)

# ---------------- Gerar Metadados XML: um produto só
import tempfile
from SAP_Gerente.widgets.gerarMetadadoXml import GerarMetadadoXml
sap = Sap(); w = GerarMetadadoXml(None, None, sap); w.show(); app.processEvents()
check([w.produtoCombo.itemText(i) for i in range(w.produtoCombo.count())] == ['Todos os produtos do lote', 'SF-22'], 'xml: combo de produtos (só com uuid) e opção "todos"')
with tempfile.TemporaryDirectory() as pasta:
    w.pastaLe.setText(pasta)
    w.produtoCombo.setCurrentIndex(1); w._gerar()
    check(chamadas(sap, 'getMetadadoXmlProduto') == [('getMetadadoXmlProduto', ('uu-20',))] and not chamadas(sap, 'getMetadadoXmlLote'), 'xml: produto escolhido consulta só a rota do produto')
    check(sorted(os.listdir(pasta)) == ['SF-22.xml'], 'xml: grava só o arquivo do produto %s' % os.listdir(pasta))
    w.produtoCombo.setCurrentIndex(0); w._gerar()
    check(chamadas(sap, 'getMetadadoXmlLote') and sorted(os.listdir(pasta)) == ['SF-22.xml', 'SF-23_vetor.xml'], 'xml: "todos" mantém o comportamento por lote')
w.close()
h.getMetadadoXmlProduto('abc-1')
check(urls[-1] == ('GET', 'http://x/api/metadados/xml/produto/abc-1'), 'cliente REST: URL do XML por produto')

print('\n%d falha(s)' % len(FALHAS))
sys.exit(1 if FALHAS else 0)
