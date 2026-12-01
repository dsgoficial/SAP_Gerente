# -*- coding: utf-8 -*-
"""Testa o Novo Lote (rápido): leitura da escala pelo MI, sugestões de nome, o processo
de criação (SAP limpo e SAP com lote-modelo, retomada depois de falha) e a tela.

Uso (Python do QGIS, offscreen): python-qgis.bat tests/test_novo_lote.py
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


from qgis import core
from SAP_Gerente.modules.sap.wizard import novoLoteRapidoState as W
from SAP_Gerente.modules.sap.wizard.novoLoteProcesso import NovoLoteProcesso, Pedido

# ---------------- escala pelo MI
def escala(txt):
    a = W.analisaIndices(txt)
    return (a['rotulo'], a['tipo'], a['escalaIdx'], a['erros'])

check(escala('2965-1, 2965-2')[:3] == ('1:50.000', 0, 4) and not escala('2965-1')[3], 'MI com um nível: 1:50.000')
check(escala('2965')[:3] == ('1:100.000', 0, 3), 'MI de 4 dígitos sozinho: 1:100.000')
check(escala('2965-1-NE')[:3] == ('1:25.000', 0, 5), 'MI com dois níveis: 1:25.000')
check(escala('2965-1-NE-A')[:3] == ('1:10.000', 0, 6), 'MI com três níveis: 1:10.000')
check(escala('534')[:3] == ('1:250.000', 0, 2), 'MIR de 3 dígitos: 1:250.000')
check(escala('SF-23-Z-A-II-1')[:3] == ('1:50.000', 1, 4), 'INOM: escala pelas partes (50.000)')
check(escala('SF-23-Z-A')[:3] == ('1:250.000', 1, 2), 'INOM de 4 partes: 250.000')
check(escala('2965-1, 2965-1-NE')[3] and 'mistura escalas' in escala('2965-1, 2965-1-NE')[3][0], 'escalas misturadas são recusadas')
check('mistura MI e INOM' in ' '.join(escala('2965-1, SF-23-Z-A-II-1')[3]), 'MI e INOM misturados são recusados')
check('Não reconheci' in ' '.join(escala('abc')[3]), 'texto que não é MI é recusado')
check('Informe ao menos um MI' in ' '.join(escala('')[3]), 'lista vazia pede ao menos um MI')
check('repetido' in ' '.join(escala('2965-1, 2965-1')[3]), 'MI repetido é apontado')
check(W.analisaIndices('2965-1;2965-2\n2966-3')['indices'] == ['2965-1', '2965-2', '2966-3'], 'separadores: vírgula, ponto e vírgula e quebra de linha')

# ---------------- sugestões
check(W.sugereNomeLote('Hidrografia', '1:50.000', 2026) == 'Hidrografia 1:50.000 2026', 'nome sugerido: linha, escala e ano')
check(W.sugereNomeLote('', '', 2026) == '2026', 'nome sugerido sem linha nem escala')
check(W.sugereAbreviacao('BC 1:250.000 Hidrografia com Nome 2026') == 'BC 1:250.000 Hidr. Nome 2026', 'abreviação: curtas ficam, longas encurtam, conectivos saem')
check(W.abreviacaoUnica('L1', ['l1', 'L1 2']) == 'L1 3', 'abreviação única acrescenta número')
check(W.activityFlags(2) == {'atividades_revisao': False, 'atividades_revisao_correcao': True, 'atividades_revisao_final': False}, 'atividades: Revisão/Correção segue o padrão 2')
check(W.activityFlags(3)['atividades_revisao'] and not W.activityFlags(1)['atividades_revisao'], 'atividades: Revisão segue o padrão 3; sem CQ não cria revisão')
check(W.DEFAULT_SPLIT_PARAM == 2 and dict(W.SPLIT_OPTIONS)['1/9'] == 2, 'divisão padrão da folha: 1/9')
check([l['id'] for l in W.modelLotCandidates([{'id': 1, 'linha_producao_id': 5}, {'id': 3, 'linha_producao_id': 5}, {'id': 2, 'linha_producao_id': 6}], 5)] == [3, 1], 'lote-modelo: mesma linha, o mais novo primeiro')


# ---------------- SAP e controller simulados
def camada_memoria(campos, wkts, nome='x'):
    camada = core.QgsVectorLayer('Polygon?crs=EPSG:4674&' + '&'.join('field=%s:string' % c for c in campos), nome, 'memory')
    feicoes = []
    for valores, wkt in wkts:
        f = core.QgsFeature(camada.fields())
        f.setAttributes(valores)
        f.setGeometry(core.QgsGeometry.fromWkt(wkt))
        feicoes.append(f)
    camada.dataProvider().addFeatures(feicoes)
    return camada


QUADRO = 'Polygon((-43 -22,-42.5 -22,-42.5 -21.5,-43 -21.5,-43 -22))'


class Sap:
    def __init__(self, comModelo=False):
        self.calls = []
        self.projetos, self.bancos, self.lotes, self.blocos, self.produtos, self.uts = [], [], [], [], [], []
        self.falhaProdutos = False
        if comModelo:
            self.projetos.append({'id': 1, 'nome': 'Projeto A', 'nome_abrev': 'PA', 'status_id': 1})
            self.bancos.append({'id': 7, 'configuracao_producao': 'srv:5432/edicao', 'tipo_dado_producao_id': 2})
            self.lotes.append({'id': 10, 'nome': 'Lote velho', 'linha_producao_id': 3, 'projeto_id': 1, 'denominador_escala': 50000})
            self.uts.append({'id': 1, 'lote_id': 10, 'dado_producao_id': 7})

    def getActiveProductionLines(self): return [{'linha_producao': 'Hidrografia', 'linha_producao_id': 3}]
    def getProjects(self): return [p for p in self.projetos if p['status_id'] == 1]
    def getAllProjects(self): return list(self.projetos)
    def createProjects(self, d):
        self.calls.append(('createProjects', d))
        for p in d: self.projetos.append(dict(p, id=len(self.projetos) + 1))
    def getProductionData(self): return list(self.bancos)
    def createProductionData(self, d):
        self.calls.append(('createProductionData', d))
        for b in d: self.bancos.append(dict(b, id=len(self.bancos) + 50))
    def getAllLots(self): return list(self.lotes)
    def createLots(self, d):
        self.calls.append(('createLots', d))
        for l in d: self.lotes.append(dict(l, id=len(self.lotes) + 100))
    def getAllBlocks(self): return list(self.blocos)
    def createBlocks(self, d):
        self.calls.append(('createBlocks', d))
        for b in d: self.blocos.append(dict(b, id=len(self.blocos) + 200))
    def getPhases(self): return [{'fase_id': 1, 'linha_producao_id': 3}, {'fase_id': 2, 'linha_producao_id': 3}, {'fase_id': 9, 'linha_producao_id': 4}]
    def getSubphases(self):
        return [{'subfase_id': 11, 'linha_producao_id': 3}, {'subfase_id': 12, 'linha_producao_id': 3}, {'subfase_id': 99, 'linha_producao_id': 4}]
    def copySetupLot(self, d): self.calls.append(('copySetupLot', d))
    def getProductsByLot(self, i): return [p for p in self.produtos if p['lote_id'] == i]
    def createProducts(self, lotId, produtos):
        self.calls.append(('createProducts', lotId, produtos))
        if self.falhaProdutos:
            raise RuntimeError('servidor fora')
        for p in produtos: self.produtos.append(dict(p, lote_id=lotId))
    def getWorkUnitsByLot(self, i): return [u for u in self.uts if u['lote_id'] == i]
    def createAllActivities(self, d): self.calls.append(('createAllActivities', d))


class Controller:
    def __init__(self, sap):
        self.sap = sap
        self.calls = []

    def createDefaultStep(self, cq, fase, lote): self.calls.append(('createDefaultStep', cq, fase, lote))

    def generateFramesFromIndex(self, data):
        self.calls.append(('generateFramesFromIndex', data))
        return camada_memoria(['mi', 'inom'], [([i, 'INOM-' + i], QUADRO) for i in data['index'].split(',')])

    def createWorkUnitSimple(self, data):
        self.calls.append(('createWorkUnitSimple', {k: v for k, v in data.items() if k not in ('layer',)}))
        self.moldura = data['layer']
        return camada_memoria(W.WORK_UNIT_FIELDS, [(['ut%d' % i, '4674', '', str(data['dado_producao_id']), str(data['bloco_id']), 'false', '1', '0', '0'], QUADRO) for i in range(9)])

    def loadSapWorkUnits(self, layer, lotId, subphaseIds, onlySelected, fields):
        self.calls.append(('loadSapWorkUnits', lotId, subphaseIds, layer.featureCount(), fields == {c: c for c in W.WORK_UNIT_FIELDS}))
        for sub in subphaseIds:
            for _ in range(layer.featureCount()):
                self.sap.uts.append({'id': len(self.sap.uts) + 1, 'lote_id': lotId, 'subfase_id': sub, 'dado_producao_id': 0})


class Qgis:
    def geometryToEwkt(self, geom, de, para): return 'SRID=4326;' + geom.asWkt()
    def addDockWidget(self, w): pass
    def removeDockWidget(self, w): pass


def nomes(sap): return [c[0] for c in sap.calls]


# ---------------- SAP limpo: cria projeto, banco, lote, bloco, etapas, produtos, UT e atividades
sap = Sap(); ctrl = Controller(sap); logs = []
analise = W.analisaIndices('2965-1, 2965-2')
pedido = Pedido('Hidrografia 1:50.000 2026', 3, analise, bancoNovo=('srv', '5432', 'edicao', 2))
proc = NovoLoteProcesso(sap, ctrl, Qgis(), pedido, log=lambda t, e=False: logs.append((t, e)), testarBanco=lambda h, p, n: True)
ok = proc.executar()
check(ok and proc.concluido(), 'SAP limpo: o processo termina com tudo criado')
check(nomes(sap) == ['createProjects', 'createProductionData', 'createLots', 'createBlocks', 'createProducts', 'createAllActivities'],
      'SAP limpo: ordem das criações (sem cópia de perfis) %s' % nomes(sap))
check(sap.calls[0][1][0]['nome'] == 'Hidrografia 1:50.000 2026' and sap.calls[0][1][0]['status_id'] == 1, 'projeto novo leva o nome do lote')
check(sap.calls[1][1][0]['configuracao_producao'] == 'srv:5432/edicao' and sap.calls[1][1][0]['tipo_dado_producao_id'] == 2, 'conexão nova: endereço:porta/banco e tipo PostGIS')
lote = sap.calls[2][1][0]
check(lote['denominador_escala'] == 50000 and lote['linha_producao_id'] == 3 and lote['descricao'] == lote['nome'], 'lote: escala vem do MI, descrição = nome')
check(sap.calls[3][1][0]['nome'] == 'Bloco 1' and sap.calls[3][1][0]['prioridade'] == 1, 'bloco padrão: Bloco 1, prioridade 1')
check([c for c in ctrl.calls if c[0] == 'createDefaultStep'] == [('createDefaultStep', 2, 1, 100), ('createDefaultStep', 2, 2, 100)], 'etapas padrão (Revisão e Correção) em cada fase da linha')
produtos = sap.calls[4][2]
check(len(produtos) == 2 and all(p['denominador_escala'] == '50000' and p['edicao'] == '1' and p['geom'].startswith('SRID=4326;MultiPolygon') for p in produtos), 'produtos: escala do MI, edição 1, geometria multi em 4326')
check(len({p['uuid'] for p in produtos}) == 2, 'produtos: uuid próprio')
gen = [c for c in ctrl.calls if c[0] == 'generateFramesFromIndex'][0][1]
check(gen['scaleIndex'] == 4 and gen['indexType'] == 0 and gen['index'] == '2965-1,2965-2', 'molduras geradas com a escala e o tipo de índice detectados')
ut = [c for c in ctrl.calls if c[0] == 'createWorkUnitSimple'][0][1]
check(ut['param'] == 2 and ut['epsg'] == '4674' and ut['overlap'] == 0.0 and ut['bloco_id'] == 200 and ut['dado_producao_id'] == 50, 'UT: folha/9, EPSG 4674, sem sobreposição, bloco e banco criados')
carga = [c for c in ctrl.calls if c[0] == 'loadSapWorkUnits'][0]
check(carga[2] == [11, 12] and carga[3] == 9 and carga[4], 'UT: todas as subfases da linha e mapeamento direto dos campos')
check(sap.calls[-1][1] == {'lote_id': 100, 'atividades_revisao': False, 'atividades_revisao_correcao': True, 'atividades_revisao_final': False}, 'atividades criadas com a revisão do padrão')
check(proc.produtos == 2 and proc.unidades == 18, 'resumo: 2 produtos e 18 UT (2 subfases x 9)')
check(any('lote-modelo' in a for a in proc.avisos), 'aviso de perfis não copiados (sem lote-modelo)')
check(len(core.QgsProject.instance().mapLayers()) == 0, 'camadas temporárias saem do projeto ao final')

# ---------------- SAP com lote-modelo: usa projeto e conexão existentes e copia os perfis
sap = Sap(comModelo=True); ctrl = Controller(sap)
pedido = Pedido('Hidro 2', 3, W.analisaIndices('2965-1'), projetoId=1, bancoId=7, modeloId=10)
proc = NovoLoteProcesso(sap, ctrl, Qgis(), pedido)
check(proc.executar(), 'com lote-modelo: o processo termina')
check('createProjects' not in nomes(sap) and 'createProductionData' not in nomes(sap), 'com lote-modelo: não cria projeto nem conexão')
check(('copySetupLot' in nomes(sap)) and [c for c in sap.calls if c[0] == 'copySetupLot'][0][1]['lote_id_origem'] == 10, 'com lote-modelo: perfis copiados do modelo')
check(not proc.avisos or not any('lote-modelo' in a for a in proc.avisos), 'com lote-modelo: sem aviso de perfis')

# ---------------- falha no meio e retomada sem repetir o que já foi criado
sap = Sap(); ctrl = Controller(sap); logs = []
sap.falhaProdutos = True
proc = NovoLoteProcesso(sap, ctrl, Qgis(), Pedido('Lote falho', 3, W.analisaIndices('2965-1'), bancoNovo=('srv', '5432', 'edicao', 2)),
                        log=lambda t, e=False: logs.append((t, e)), testarBanco=lambda h, p, n: True)
check(not proc.executar() and proc.feitos == ['projeto', 'banco', 'lote', 'perfis'], 'falha: para no passo dos produtos e guarda o que fez')
check(any(e and 'Produtos' in t for t, e in logs), 'falha: a mensagem de erro cita o passo')
sap.falhaProdutos = False
antes = nomes(sap).count('createLots') + nomes(sap).count('createProjects') + nomes(sap).count('createProductionData')
check(proc.executar() and proc.concluido(), 'retomada: termina depois que o servidor volta')
depois = nomes(sap).count('createLots') + nomes(sap).count('createProjects') + nomes(sap).count('createProductionData')
check(antes == depois == 3, 'retomada: não recria projeto, banco nem lote')
check(len([c for c in ctrl.calls if c[0] == 'createDefaultStep']) == 2, 'retomada: não repete as etapas')

# ---------------- banco novo recusado
sap = Sap(); proc = NovoLoteProcesso(sap, Controller(sap), Qgis(), Pedido('Lote B', 3, W.analisaIndices('2965-1'), bancoNovo=('srv', '5432', 'edicao', 2)), testarBanco=lambda h, p, n: False)
check(not proc.executar() and 'createLots' not in nomes(sap), 'banco sem conexão: nada do lote é criado')

# ---------------- validação do formulário
bn = ('', '5432', '')
erros = W.validaPedido('', '', None, W.analisaIndices(''), True, None, bn, '', 'x', ['Lote velho'])
check(len(erros) >= 7, 'validação: aponta nome, linha, MI, banco, bloco e prioridade (%d erros)' % len(erros))
check(any('Já existe um lote' in e for e in W.validaPedido('lote VELHO', 'a', 3, W.analisaIndices('2965-1'), True, 7, bn, 'B', '1', ['Lote velho'])), 'validação: nome de lote repetido')
check(not W.validaPedido('Novo', 'a', 3, W.analisaIndices('2965-1'), True, 7, bn, 'B', '1', ['Lote velho']), 'validação: pedido completo passa')

# ---------------- tela
from SAP_Gerente.widgets.novoLoteRapido import NovoLoteRapido, NOVO
import SAP_Gerente.widgets.novoLoteRapido as modulo_tela

sap = Sap(); ctrl = Controller(sap)
tela = NovoLoteRapido(ctrl, Qgis(), sap); tela.show(); app.processEvents()
check(tela.projectCb.currentData() == NOVO and tela.dbNewRb.isChecked() and not tela.dbExistingRb.isEnabled(), 'tela, SAP limpo: projeto novo e cadastro de conexão já escolhidos')
check(not tela.dbNewBody.isHidden() and tela.dbNewRb.text() == 'Cadastrar nova conexão', 'tela, SAP limpo: campos da nova conexão em evidência, fora da lista')
check(all(tela.dbExistingCb.itemData(i) != NOVO for i in range(tela.dbExistingCb.count())), 'tela: a lista só tem conexões cadastradas')
tela.miListTe.setPlainText('2965-1, 2965-2'); app.processEvents()
check('1:50.000' in tela.scaleLb.text() and '2 folha' in tela.scaleLb.text(), 'tela: mostra a escala e a quantidade de folhas')
check(tela.lotNameLe.text() == 'Hidrografia 1:50.000 %d' % __import__('datetime').date.today().year, 'tela: nome sugerido com linha, escala e ano')
check(tela.lotAliasLe.text() == W.sugereAbreviacao(tela.lotNameLe.text()), 'tela: abreviação sugerida')
check(tela.advancedBody.isHidden() and not tela.advancedGb.isChecked(), 'tela: opções avançadas começam recolhidas')
tela.lotNameLe.setText('Meu lote'); tela.lotNameLe.textEdited.emit('Meu lote')
tela.miListTe.setPlainText('2965-1, 2965-2, 2965-3'); app.processEvents()
check(tela.lotNameLe.text() == 'Meu lote', 'tela: nome digitado não é sobrescrito pela sugestão')
tela.createBtn.click(); app.processEvents()
check('endereço' in tela.logTe.toPlainText() and not sap.calls, 'tela: banco novo sem dados é recusado antes de criar algo')
tela.dbHostLe.setText('srv'); tela.dbNameLe.setText('edicao')
modulo_tela.TestDatabase = type('TD', (), {'__init__': lambda self, h, p, n, parent=None: None, 'exec': lambda self: QtWidgets.QDialog.DialogCode.Accepted})
tela.createBtn.click(); app.processEvents()
check(tela.processo is not None and tela.processo.concluido() and not tela.createBtn.isVisible() and tela.newBtn.isVisible(), 'tela: um clique cria tudo e oferece "Novo lote"')
check('3 produto(s)' in tela.summaryLb.text() and '18 unidade' in tela.summaryLb.text(), 'tela: resumo com produtos e unidades (%s)' % tela.summaryLb.text())
check(not tela.form.isEnabled(), 'tela: formulário trava depois de criar')
tela.newBtn.click(); app.processEvents()
check(tela.form.isEnabled() and tela.miListTe.toPlainText() == '' and tela.createBtn.isVisible(), 'tela: "Novo lote" limpa as folhas e destrava o formulário')
check(tela.projectCb.currentData() == 101 or tela.projectCb.itemData(0) != NOVO, 'tela: o projeto criado aparece na lista')
tela.close()

# EPSG em evidência: padrão 4674, produtos sempre em 4326, valor digitado e validação
sap = Sap(); ctrl = Controller(sap)
tela = NovoLoteRapido(ctrl, Qgis(), sap); tela.show(); app.processEvents()
check(tela.readEpsg() == 4674 and '4674' in tela.epsgCb.currentText(), 'EPSG: padrão 4674 (SIRGAS 2000) à vista no formulário principal')
check('EPSG:4326' in tela.epsgProductLb.text() and not tela.advancedBody.isVisible(), 'EPSG: aviso de que os produtos ficam em 4326, fora das opções avançadas')
tela.epsgCb.setCurrentIndex(tela.epsgCb.findData(31982)); check(tela.readEpsg() == 31982, 'EPSG: UTM da lista (31982 = 22S)')
tela.epsgCb.setEditText('31983'); check(tela.readEpsg() == 31983, 'EPSG: código digitado')
tela.epsgCb.setEditText('99999999'); check(tela.readEpsg() is None, 'EPSG: código inexistente é recusado')
tela.epsgCb.setEditText('abc'); check(tela.readEpsg() is None, 'EPSG: texto sem código é recusado')
tela.miListTe.setPlainText('2965-1'); tela.dbHostLe.setText('srv'); tela.dbNameLe.setText('edicao')
pedido, erros = tela.readRequest()
check(pedido is None and any('EPSG' in e for e in erros), 'EPSG inválido impede a criação')
tela.epsgCb.setEditText('31983 - SIRGAS 2000 / UTM 23S')
pedido, erros = tela.readRequest()
check(pedido is not None and pedido.epsg == 31983, 'EPSG escolhido chega ao pedido (%s)' % erros)
check(W.parseEpsg('EPSG:4674') == 4674 and W.parseEpsg('4674 - SIRGAS') == 4674 and W.parseEpsg('x') is None, 'EPSG: leitura do texto')
tela.close()

# puxar o MI das feições selecionadas na camada ativa
sap = Sap(); ctrl = Controller(sap)
tela = NovoLoteRapido(ctrl, Qgis(), sap); tela.show(); app.processEvents()
camada = camada_memoria(['mi', 'nome'], [(['2965-1', 'a'], QUADRO), (['2965-2', 'b'], QUADRO), (['2965-2', 'c'], QUADRO), ([None, 'd'], QUADRO)], 'folhas')
class IfaceFalsa:
    camada = None
    def activeLayer(self): return IfaceFalsa.camada
modulo_tela.iface = IfaceFalsa()
tela.pullBtn.click(); app.processEvents()
check('Ative' in tela.logTe.toPlainText(), 'puxar: sem camada ativa, orienta o gerente')
IfaceFalsa.camada = camada
tela.pullBtn.click(); app.processEvents()
check('Nenhuma feição selecionada' in tela.logTe.toPlainText() and tela.miListTe.toPlainText() == '', 'puxar: sem seleção, não preenche')
camada.selectAll(); tela.pullBtn.click(); app.processEvents()
check(tela.miListTe.toPlainText() == '2965-1, 2965-2', 'puxar: lê o campo mi das selecionadas, sem repetido nem vazio')
check('2 folha(s)' in tela.scaleLb.text() and '1:50.000' in tela.scaleLb.text(), 'puxar: a escala sai do que foi puxado')
camada2 = camada_memoria(['codigo', 'x'], [(['2966-1', 'a'], QUADRO), (['2966-2', 'b'], QUADRO)], 'sem_mi')
IfaceFalsa.camada = camada2; camada2.selectAll(); perguntas = []
tela.chooseField = lambda nomes: (perguntas.append(list(nomes)), 'codigo')[1]
tela.pullBtn.click(); app.processEvents()
check(perguntas == [['codigo', 'x']] and tela.miListTe.toPlainText() == '2966-1, 2966-2', 'puxar: sem campo mi/inom, pergunta qual campo usar')
check(W.campoDeIndice(['ID', 'INOM', 'Mi']) == 'Mi' and W.campoDeIndice(['a', 'inom']) == 'inom' and W.campoDeIndice(['a']) is None, 'puxar: mi vem antes de inom')
check(W.valoresDeIndice([None, ' a ', 'a', '', 'NULL', 'b']) == ['a', 'b'], 'puxar: valores sem vazio, NULL nem repetição')
tela.close()

# com lote-modelo: o banco do modelo vira o padrão e o projeto existente vem escolhido
sap = Sap(comModelo=True); ctrl = Controller(sap)
tela = NovoLoteRapido(ctrl, Qgis(), sap); tela.show(); app.processEvents()
check(tela.dbExistingRb.isChecked() and tela.dbExistingCb.currentData() == 7 and tela.dbNewBody.isHidden(), 'tela, com modelo: conexão do lote-modelo escolhida e campos do cadastro ocultos')
tela.dbNewRb.setChecked(True); app.processEvents()
check(not tela.dbNewBody.isHidden() and not tela.dbExistingCb.isEnabled(), 'tela, com modelo: escolher "Cadastrar nova conexão" mostra os campos')
tela.dbExistingRb.setChecked(True)
check(tela.projectCb.currentData() == 1, 'tela, com modelo: projeto existente escolhido')
check(tela.modelLotCb.currentData() == 10 and tela.modelLotCb.count() == 2, 'tela, com modelo: perfis copiados do lote mais novo da linha')
tela.close()

print('\n%d falha(s)' % len(FALHAS))
sys.exit(1 if FALHAS else 0)
