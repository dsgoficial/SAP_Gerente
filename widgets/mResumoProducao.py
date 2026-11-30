# -*- coding: utf-8 -*-
"""Resumo de Produção: relatório do microcontrole (operações de feição por operador, camada e dia)
e aproveitamento diário de tela de um operador."""
import logging
from qgis.PyQt import QtCore, QtWidgets
from SAP_Gerente.widgets.mMetadadoBase import MLoteComboDialog

logger = logging.getLogger(__name__)

COLUNAS_OPERACOES = [
    ('insercoes', 'Inserções'),
    ('delecoes', 'Deleções'),
    ('atualizacoes_atributo', 'Atualizações de atributo'),
    ('atualizacoes_geometria', 'Atualizações de geometria'),
    ('comprimento', 'Comprimento (m)'),
    ('vertices', 'Vértices')
]
COLUNAS_APROVEITAMENTO = [
    ('dia', 'Dia'),
    ('tempo_total_min', 'Tempo total (min)'),
    ('tempo_ativo_min', 'Tempo ativo (min)'),
    ('aproveitamento_pct', 'Aproveitamento (%)')
]
COLUNAS_TEXTO = ('usuario', 'camada', 'dia')


def valorDaCelula(chave, valor):
    """O servidor devolve somas de numeric como texto; converte para número para ordenar direito."""
    if valor is None:
        return ''
    if chave not in COLUNAS_TEXTO and isinstance(valor, str):
        try:
            return float(valor)
        except ValueError:
            return valor
    return valor


def preencheTabela(tabela, colunas, registros):
    """Preenche a tabela com os registros (lista de dicts) nas colunas (chave, título)."""
    tabela.setSortingEnabled(False)
    tabela.clear()
    tabela.setColumnCount(len(colunas))
    tabela.setHorizontalHeaderLabels([titulo for _, titulo in colunas])
    tabela.setRowCount(len(registros))
    for row, registro in enumerate(registros):
        for col, (chave, _) in enumerate(colunas):
            item = QtWidgets.QTableWidgetItem()
            item.setData(QtCore.Qt.ItemDataRole.DisplayRole, valorDaCelula(chave, registro.get(chave)))
            item.setFlags(QtCore.Qt.ItemFlag.ItemIsEnabled | QtCore.Qt.ItemFlag.ItemIsSelectable)
            tabela.setItem(row, col, item)
    tabela.resizeColumnsToContents()
    tabela.setSortingEnabled(True)


class MResumoProducao(MLoteComboDialog):

    def __init__(self, controller, qgis, sap, parent=None):
        super(MResumoProducao, self).__init__(parent)
        self.controller = controller
        self.qgis = qgis
        self.sap = sap
        self.setWindowTitle('Resumo de Produção')
        self.setMinimumSize(900, 520)
        self._buildUi()
        self._loadLotes()
        self._loadUsuarios()

    def _loadLotes(self):
        super(MResumoProducao, self)._loadLotes()
        self.loteCombo.insertItem(0, 'Todos os lotes', None)
        self.loteCombo.setCurrentIndex(0)

    def _loadUsuarios(self):
        try:
            usuarios = [u for u in (self.sap.getUsers() or []) if u.get('id')]
        except Exception:
            logger.warning('Falha ignorada em MResumoProducao._loadUsuarios', exc_info=True)
            usuarios = []
        self.usuarioCombo.clear()
        for u in usuarios:
            nome = '{} {}'.format(u.get('tipo_posto_grad') or '', u.get('nome_guerra') or u.get('nome') or '').strip()
            self.usuarioCombo.addItem(nome, u.get('id'))

    def _buildUi(self):
        layout = QtWidgets.QVBoxLayout(self)
        explicacao = QtWidgets.QLabel(
            'Resume o que os operadores fizeram nas feições (inserções, deleções, atualizações, comprimento e '
            'vértices), por operador, por camada e por dia, no período escolhido. '
            'A aba "Aproveitamento de tela" mostra, para um operador, quanto do tempo diante da tela foi de '
            'trabalho ativo. Os dados vêm do banco de microcontrole, que só recebe registros de operadores '
            'com perfil de monitoramento (feição e tela) trabalhando com o plugin do Operador; sem isso, o '
            'resultado vem vazio. Esta tela só consulta.'
        )
        explicacao.setWordWrap(True)
        layout.addWidget(explicacao)

        form = QtWidgets.QFormLayout()
        self.loteCombo = QtWidgets.QComboBox()
        form.addRow('Lote:', self.loteCombo)
        self.showFinishedCheckBox = QtWidgets.QCheckBox('Mostrar lotes finalizados')
        self.showFinishedCheckBox.toggled.connect(self._loadLotes)
        form.addRow('', self.showFinishedCheckBox)

        periodo = QtWidgets.QHBoxLayout()
        hoje = QtCore.QDate.currentDate()
        self.inicioDe = QtWidgets.QDateEdit(hoje.addDays(-30))
        self.fimDe = QtWidgets.QDateEdit(hoje)
        for de in (self.inicioDe, self.fimDe):
            de.setCalendarPopup(True)
            de.setDisplayFormat('dd/MM/yyyy')
        periodo.addWidget(self.inicioDe)
        periodo.addWidget(QtWidgets.QLabel('até'))
        periodo.addWidget(self.fimDe)
        periodo.addStretch()
        form.addRow('Período:', periodo)
        layout.addLayout(form)

        self.abas = QtWidgets.QTabWidget()
        self.operadorTb = QtWidgets.QTableWidget()
        self.camadaTb = QtWidgets.QTableWidget()
        self.diaTb = QtWidgets.QTableWidget()
        self.abas.addTab(self.operadorTb, 'Por operador')
        self.abas.addTab(self.camadaTb, 'Por camada')
        self.abas.addTab(self.diaTb, 'Por dia')

        aproveitamento = QtWidgets.QWidget()
        aLayout = QtWidgets.QVBoxLayout(aproveitamento)
        aForm = QtWidgets.QFormLayout()
        self.usuarioCombo = QtWidgets.QComboBox()
        aForm.addRow('Operador:', self.usuarioCombo)
        aLayout.addLayout(aForm)
        self.aproveitamentoTb = QtWidgets.QTableWidget()
        aLayout.addWidget(self.aproveitamentoTb)
        self.abas.addTab(aproveitamento, 'Aproveitamento de tela')
        for tb in (self.operadorTb, self.camadaTb, self.diaTb, self.aproveitamentoTb):
            tb.setEditTriggers(QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers)
        layout.addWidget(self.abas)
        self.avisoLb = QtWidgets.QLabel('')
        self.avisoLb.setWordWrap(True)
        layout.addWidget(self.avisoLb)

        botoes = QtWidgets.QHBoxLayout()
        self.gerarBtn = QtWidgets.QPushButton('Gerar')
        self.gerarBtn.clicked.connect(self._gerar)
        botoes.addWidget(self.gerarBtn)
        botoes.addStretch()
        self.fecharBtn = QtWidgets.QPushButton('Fechar')
        self.fecharBtn.clicked.connect(self.close)
        botoes.addWidget(self.fecharBtn)
        layout.addLayout(botoes)

    def _motivoVazio(self, loteId):
        """Explica por que o resumo veio vazio: sem perfil de monitoramento no lote, ou sem registros no período."""
        base = 'Sem registros de microcontrole no período. '
        if loteId:
            try:
                perfis = [p for p in (self.sap.getMonitoringProfiles() or []) if p.get('lote_id') == loteId]
            except Exception:
                logger.warning('Falha ignorada em MResumoProducao._motivoVazio', exc_info=True)
                return base
            if not perfis:
                return base + 'Este lote não tem perfil de monitoramento: nenhum operador gera dados de microcontrole nele.'
        return base + 'Confira se há perfil de monitoramento para o lote e se os operadores trabalharam no período.'

    def _periodo(self):
        return self.inicioDe.date().toString('yyyy-MM-dd'), self.fimDe.date().toString('yyyy-MM-dd')

    def _gerar(self):
        if self.fimDe.date() < self.inicioDe.date():
            QtWidgets.QMessageBox.warning(self, 'Aviso', 'A data de fim não pode ser menor que a data de início.')
            return
        inicio, fim = self._periodo()
        self.avisoLb.setText('')
        QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.CursorShape.WaitCursor)
        try:
            if self.abas.currentIndex() == 3:
                usuarioId = self.usuarioCombo.currentData()
                if not usuarioId:
                    QtWidgets.QMessageBox.warning(self, 'Aviso', 'Selecione um operador.')
                    return
                dados = self.sap.getAproveitamentoTela(usuarioId, inicio, fim) or []
                preencheTabela(self.aproveitamentoTb, COLUNAS_APROVEITAMENTO, dados)
                if not dados:
                    self.avisoLb.setText('Sem registros de tela deste operador no período. Ele precisa ter perfil de monitoramento de tela e usar o plugin do Operador.')
                return
            dados = self.sap.getResumoFeicao(self.loteCombo.currentData(), inicio, fim) or {}
            if not isinstance(dados, dict):
                dados = {}
            preencheTabela(self.operadorTb, [('usuario', 'Operador')] + COLUNAS_OPERACOES, dados.get('por_operador') or [])
            preencheTabela(self.camadaTb, [('camada', 'Camada')] + COLUNAS_OPERACOES, dados.get('por_camada') or [])
            preencheTabela(self.diaTb, [('dia', 'Dia')] + COLUNAS_OPERACOES[:4], dados.get('serie_diaria') or [])
            if not any(dados.get(k) for k in ('por_operador', 'por_camada', 'serie_diaria')):
                self.avisoLb.setText(self._motivoVazio(self.loteCombo.currentData()))
        except Exception as e:
            logger.exception('Falha em MResumoProducao._gerar')
            QtWidgets.QMessageBox.critical(self, 'Erro', str(e))
        finally:
            QtWidgets.QApplication.restoreOverrideCursor()
