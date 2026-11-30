# -*- coding: utf-8 -*-
"""Testa o modo de edicao das 4 telas de metadado (sensores, imagens, usuarios e listas de classes),
com um SAP falso que registra as chamadas.

Uso (Python do QGIS, offscreen): python-qgis.bat test_edicao_metadado.py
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

FALHAS = []
def check(cond, msg):
    print(('OK    ' if cond else 'FALHA ') + msg)
    if not cond: FALHAS.append(msg)


class Sap:
    def __init__(self):
        self.calls = []
        self.sensores = [{'id': 5, 'lote_id': 1, 'tipo': 'Óptico', 'plataforma': 'Satélite', 'nome': 'WorldView-3',
                          'resolucao': '0,31 m', 'bandas': 'PAN', 'nivel_produto': 'Ortorretificado'}]
        self.imagens = [{'id': 7, 'lote_id': 1, 'caminho_imagem': 'C:/img/a.tif', 'caminho_estilo': None, 'epsg': '31982'}]
        self.usuarios = [{'id': 3, 'usuario_sap_id': 12, 'nome': 'Ana', 'funcao': 'Chefe', 'organizacao_id': 2, 'organizacao': 'DSG'}]
        self.listas = [{'id': 1, 'nome': 'Padrão DSG', 'classes': ['a', 'b']}, {'id': 2, 'nome': 'Custom - X', 'classes': ['c']},
                       {'id': 3, 'nome': 'Sem uso', 'classes': ['d']}]
        self.perfis = [{'id': 9, 'lote_id': 1, 'classes_complementares_orto_id': 1}, {'id': 10, 'lote_id': 2, 'classes_complementares_orto_id': 2}]

    def getAllLots(self): return [{'id': 1, 'nome': 'Lote 1', 'status_id': 1}]
    def getProdutosDoLote(self, i): return []
    def getSensorCartaOrtoimagem(self): return list(self.sensores)
    def getImagensCartaOrtoimagem(self): return list(self.imagens)
    def getUsers(self): return [{'id': 12, 'nome': 'Ana'}, {'id': 13, 'nome': 'Bia'}]
    def getMetadadoOrganizacao(self): return [{'code': 1, 'nome': 'EB'}, {'code': 2, 'nome': 'DSG'}]
    def getMetadadoUsuarios(self): return list(self.usuarios)
    def getClassesComplementaresOrto(self): return list(self.listas)
    def getPerfilClassesComplementaresOrto(self): return list(self.perfis)
    def __getattr__(self, n):
        def f(*a, **k):
            self.calls.append((n, a)); return 'ok'
        return f


def chamadas(sap, nome): return [c for c in sap.calls if c[0] == nome]


# ---------------- Sensores
from SAP_Gerente.widgets.mSensorOrto import MSensorOrto
sap = Sap(); w = MSensorOrto(None, None, sap); w.show(); app.processEvents()
check(w.tabela.rowCount() == 1, 'sensores: tabela carregada')
w.tabela.selectRow(0); w.editarBtn.click()
check(w.editandoId == 5 and w.resolucaoLe.text() == '0,31 m' and w.nomeLe.currentText() == 'WorldView-3', 'sensores: formulario preenchido com o registro')
check(w.adicionarBtn.text() == 'Salvar alterações' and not w.cancelarEdicaoBtn.isHidden() and not w.alvoCombo.isEnabled(), 'sensores: modo de edicao (botao, cancelar, alvo travado)')
w.resolucaoLe.setText('0,50 m'); w.adicionarBtn.click()
up = chamadas(sap, 'atualizaSensorCartaOrtoimagem'); cr = chamadas(sap, 'criaSensorCartaOrtoimagem')
check(len(up) == 1 and not cr, 'sensores: chamou atualiza (e nao cria)')
check(up and up[0][1][0][0]['id'] == 5 and up[0][1][0][0]['lote_id'] == 1 and up[0][1][0][0]['resolucao'] == '0,50 m', 'sensores: payload com id, lote_id e resolucao nova')
check(w.editandoId is None and w.adicionarBtn.text() == 'Adicionar' and w.alvoCombo.isEnabled(), 'sensores: saiu do modo de edicao')
w.tabela.selectRow(0); w.editarBtn.click(); w.cancelarEdicaoBtn.click()
check(w.editandoId is None and w.nomeLe.currentText() == '' and len(chamadas(sap, 'atualizaSensorCartaOrtoimagem')) == 1, 'sensores: cancelar nao grava e limpa')
w.adicionarBtn.click()  # campos vazios
check(not chamadas(sap, 'criaSensorCartaOrtoimagem'), 'sensores: adicionar vazio continua validando')
w.close()

# ---------------- Imagens
from SAP_Gerente.widgets.mImagensOrto import MImagensOrto
sap = Sap(); w = MImagensOrto(None, None, sap); w.show(); app.processEvents()
w.tabela.selectRow(0); w.editarBtn.click()
check(w.editandoId == 7 and w.caminhoImagemLe.text() == 'C:/img/a.tif' and w.epsgLe.currentText() == '31982' and w.caminhoEstiloLe.text() == '', 'imagens: formulario preenchido')
w.epsgLe.setCurrentText('4674'); w.adicionarBtn.click()
up = chamadas(sap, 'atualizaImagensCartaOrtoimagem')
check(len(up) == 1 and not chamadas(sap, 'criaImagensCartaOrtoimagem'), 'imagens: chamou atualiza (e nao cria)')
check(up and up[0][1][0][0]['id'] == 7 and up[0][1][0][0]['epsg'] == '4674' and up[0][1][0][0]['caminho_estilo'] is None and up[0][1][0][0]['lote_id'] == 1, 'imagens: payload com id, epsg novo, estilo nulo e lote_id')
check(w.editandoId is None and w.adicionarBtn.text() == 'Adicionar', 'imagens: saiu do modo de edicao')
w.close()

# ---------------- Usuarios de metadado
from SAP_Gerente.widgets.mUsuarioMetadado import MUsuarioMetadado
sap = Sap(); w = MUsuarioMetadado(None, None, sap); w.show(); app.processEvents()
w.tabela.selectRow(0); w.editarBtn.click()
check(w.editandoId == 3 and w.nomeLe.text() == 'Ana' and w.usuarioSapCombo.currentData() == 12 and w.organizacaoCombo.currentData() == 2, 'usuarios: formulario preenchido (combos pelos ids)')
w.funcaoLe.setText('Diretor'); w.usuarioSapCombo.setCurrentIndex(w.usuarioSapCombo.findData(13)); w.adicionarBtn.click()
up = chamadas(sap, 'atualizaMetadadoUsuarios')
check(len(up) == 1 and not chamadas(sap, 'criaMetadadoUsuarios'), 'usuarios: chamou atualiza (e nao cria)')
d = up[0][1][0][0] if up else {}
check(d.get('id') == 3 and d.get('funcao') == 'Diretor' and d.get('usuario_sap_id') == 13 and d.get('organizacao_id') == 2, 'usuarios: payload completo com id')
check(w.editandoId is None and w.editarBtn.isEnabled() and w.removerBtn.isEnabled(), 'usuarios: botoes restaurados')
w.close()

# ---------------- Classes complementares (listas)
from SAP_Gerente.widgets import mClassesComplementaresOrto as M
sap = Sap(); w = M.MClassesComplementaresOrto(None, None, sap); w.show(); app.processEvents()
check(hasattr(w, 'listasBtn'), 'classes: botao Gerenciar listas existe')
dlg = M.ListasClassesDialog(sap, sap.listas, sap.perfis, M.MClassesComplementaresOrto.PADRAO_NOMES)
check(dlg.tabela.rowCount() == 3 and dlg.tabela.item(0, 3).text().startswith('1 lote') and dlg.tabela.item(2, 3).text() == 'sem uso', 'classes: tabela com contagem de uso')
# remover lista em uso: bloqueia
dlg.tabela.selectRow(0); dlg._remover()
check(not chamadas(sap, 'deletaClassesComplementaresOrto'), 'classes: lista em uso nao e removida')
# remover lista sem uso
dlg.tabela.selectRow(2); dlg._remover()
check(len(chamadas(sap, 'deletaClassesComplementaresOrto')) == 1 and chamadas(sap, 'deletaClassesComplementaresOrto')[0][1][0] == [3], 'classes: remove a lista sem uso pelo id')
# editar lista: simula o dialogo de edicao
orig_exec = M.EditarListaClassesDialog.exec
M.EditarListaClassesDialog.exec = lambda self: True
dlg.tabela.selectRow(1); dlg._editar()
up = chamadas(sap, 'atualizaClassesComplementaresOrto')
check(len(up) == 1 and up[0][1][0][0]['id'] == 2 and up[0][1][0][0]['nome'] == 'Custom - X' and up[0][1][0][0]['classes'] == ['c'], 'classes: atualiza com id, nome e classes marcadas')
ed = M.EditarListaClassesDialog('Padrão DSG', ['a', 'b'], sap.listas, nomeBloqueado=True)
check(ed.nomeLe.isReadOnly() and ed.getClasses() == ['a', 'b'], 'classes: nome do padrao bloqueado e classes pre-marcadas')
ed.novaClasseLe.setText('nova_classe'); ed._addClasse()
check('nova_classe' in ed.getClasses(), 'classes: adicionar classe avulsa marca a nova')
M.EditarListaClassesDialog.exec = orig_exec
w.close()

print('\n%d falha(s)' % len(FALHAS))
sys.exit(1 if FALHAS else 0)
