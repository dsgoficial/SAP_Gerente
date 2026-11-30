# -*- coding: utf-8 -*-
"""Situação do Lote: painel somente de leitura com o estado de cada subfase do lote
(etapas, unidades de trabalho e atividades por situação)."""
import logging
from qgis.PyQt import QtCore, QtWidgets
from SAP_Gerente.widgets.mMetadadoBase import MLoteComboDialog

logger = logging.getLogger(__name__)

SITUACOES = {
    '1': 'Não iniciada',
    '2': 'Em execução',
    '3': 'Pausada',
    '4': 'Finalizada',
    '5': 'Não finalizada'
}
COLUNAS = ['Subfase', 'Etapas', 'Unidades de trabalho', 'Atividades', 'Situação das atividades',
           'Concluída em']


def formataSituacoes(porSituacao):
    """'Em execução: 2 · Finalizada: 10' na ordem dos códigos de situação."""
    partes = []
    for codigo in sorted(porSituacao, key=lambda c: int(c)):
        partes.append('{}: {}'.format(SITUACOES.get(str(codigo), 'Situação ' + str(codigo)), porSituacao[codigo]))
    return ' · '.join(partes)


def formataDatas(datas):
    """Datas distintas (aaaa-mm-dd), separadas por vírgula; mais de uma indica conclusão em dias diferentes."""
    return ', '.join(sorted({str(d)[:10] for d in datas or []}))


def pertenceAoLote(subfase):
    """O servidor lista todas as subfases do sistema; só interessam as que têm etapa ou unidade de
    trabalho no lote escolhido."""
    return bool(subfase.get('etapas')) or bool(subfase.get('unidades_trabalho'))


def linhaDaSubfase(subfase):
    """Valores das colunas de uma subfase devolvida pelo servidor."""
    atividades = subfase.get('atividades') or {}
    porSituacao = atividades.get('por_situacao') or {}
    return [
        subfase.get('subfase') or '',
        subfase.get('etapas', 0),
        len(subfase.get('unidades_trabalho') or []),
        sum(int(v) for v in porSituacao.values()),
        formataSituacoes(porSituacao),
        formataDatas(atividades.get('datas_fim_concluidas'))
    ]


class MSituacaoLote(MLoteComboDialog):

    def __init__(self, controller, qgis, sap, parent=None):
        super(MSituacaoLote, self).__init__(parent)
        self.controller = controller
        self.qgis = qgis
        self.sap = sap
        self.setWindowTitle('Situação do Lote')
        self.setMinimumSize(900, 460)
        self._buildUi()
        self._loadLotes()

    def _buildUi(self):
        layout = QtWidgets.QVBoxLayout(self)
        explicacao = QtWidgets.QLabel(
            'Mostra, para cada subfase do lote, quantas etapas, unidades de trabalho e atividades existem '
            'e em que situação estão. '
            'Mais de uma data em "Concluída em" indica que a subfase não terminou de uma vez. '
            'Esta tela só consulta; não altera nada.'
        )
        explicacao.setWordWrap(True)
        layout.addWidget(explicacao)

        form = QtWidgets.QFormLayout()
        self.loteCombo = QtWidgets.QComboBox()
        self.loteCombo.currentIndexChanged.connect(self._fetch)
        form.addRow('Lote:', self.loteCombo)
        self.showFinishedCheckBox = QtWidgets.QCheckBox('Mostrar lotes finalizados')
        self.showFinishedCheckBox.toggled.connect(self._loadLotes)
        form.addRow('', self.showFinishedCheckBox)
        layout.addLayout(form)

        self.tabela = QtWidgets.QTableWidget(0, len(COLUNAS))
        self.tabela.setHorizontalHeaderLabels(COLUNAS)
        self.tabela.setEditTriggers(QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers)
        self.tabela.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectionBehavior.SelectRows)
        self.tabela.setSortingEnabled(True)
        layout.addWidget(self.tabela)

        botoes = QtWidgets.QHBoxLayout()
        self.atualizarBtn = QtWidgets.QPushButton('Atualizar')
        self.atualizarBtn.clicked.connect(self._fetch)
        botoes.addWidget(self.atualizarBtn)
        botoes.addStretch()
        self.fecharBtn = QtWidgets.QPushButton('Fechar')
        self.fecharBtn.clicked.connect(self.close)
        botoes.addWidget(self.fecharBtn)
        layout.addLayout(botoes)

    def _fetch(self):
        loteId = self.loteCombo.currentData()
        self.tabela.setSortingEnabled(False)
        self.tabela.setRowCount(0)
        try:
            if not loteId:
                return
            QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.CursorShape.WaitCursor)
            try:
                subfases = self.sap.getSituacaoSubfasesLote(loteId) or []
            finally:
                QtWidgets.QApplication.restoreOverrideCursor()
            for subfase in [sf for sf in subfases if pertenceAoLote(sf)]:
                row = self.tabela.rowCount()
                self.tabela.insertRow(row)
                for col, valor in enumerate(linhaDaSubfase(subfase)):
                    item = QtWidgets.QTableWidgetItem()
                    item.setData(QtCore.Qt.ItemDataRole.DisplayRole, valor)
                    self.tabela.setItem(row, col, item)
            self.tabela.resizeColumnsToContents()
        except Exception as e:
            logger.exception('Falha em MSituacaoLote._fetch')
            QtWidgets.QMessageBox.critical(self, 'Erro', str(e))
        finally:
            self.tabela.setSortingEnabled(True)
