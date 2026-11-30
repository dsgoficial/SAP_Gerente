# -*- coding: utf-8 -*-
from qgis.PyQt import QtWidgets
from qgis.PyQt.QtCore import Qt
from SAP_Gerente.widgets.mMetadadoBase import MMetadadoLoteAlvo
from SAP_Gerente.widgets.metadadoHelpers import (
    universoChecklist,
    resolveClassesListaId,
    PADRAO_DSG_FALLBACK,
)
import logging

logger = logging.getLogger(__name__)


class MClassesComplementaresOrto(MMetadadoLoteAlvo):
    """Seleciona as camadas opcionais (classes complementares) da carta
    ortoimagem por LOTE (recomendado) ou por PRODUTO, como um checklist em vez
    de JSON livre. Vem com o 'Padrao DSG' pre-marcado e permite adicionar do
    universo conhecido. Ao salvar, reusa a lista nomeada cujas classes batem
    com a selecao (ou cria uma nova) e grava o vinculo em
    metadado.perfil_classes_complementares_orto."""

    PADRAO_NOMES = ('Padrão DSG', 'Padrao DSG')

    def __init__(self, controller, qgis, sap, parent=None):
        super(MClassesComplementaresOrto, self).__init__(parent)
        self.controller = controller
        self.qgis = qgis
        self.sap = sap
        self.listas = []
        self.perfis = []
        self.padraoClasses = list(PADRAO_DSG_FALLBACK)
        self.currentPerfilId = None
        self.setWindowTitle('Classes Complementares da Carta Ortoimagem (camadas opcionais)')
        self.setMinimumWidth(560)
        self._buildUi()
        self._loadAux()
        self._loadLotes()

    def _buildUi(self):
        layout = QtWidgets.QVBoxLayout(self)
        form = QtWidgets.QFormLayout()

        self.loteCombo = QtWidgets.QComboBox()
        # listas e perfis sao globais (nao variam por lote): busca uma vez em
        # _loadAux e apos cada Salvar, nao a cada troca de lote.
        self.loteCombo.currentIndexChanged.connect(self._loadAlvos)
        form.addRow('Lote:', self.loteCombo)

        self.showFinishedCheckBox = QtWidgets.QCheckBox('Mostrar lotes finalizados')
        self.showFinishedCheckBox.toggled.connect(self._loadLotes)
        form.addRow('', self.showFinishedCheckBox)

        self.destinoCombo = QtWidgets.QComboBox()
        self.destinoCombo.addItem('Lote (recomendado)', 'lote')
        self.destinoCombo.addItem('Produto (exceção)', 'produto')
        self.destinoCombo.currentIndexChanged.connect(self._loadAlvos)
        form.addRow('Preencher por:', self.destinoCombo)

        self.alvoCombo = QtWidgets.QComboBox()
        self.alvoCombo.currentIndexChanged.connect(self._prefill)
        form.addRow('Alvo:', self.alvoCombo)

        layout.addLayout(form)

        info = QtWidgets.QLabel(
            'Marque as camadas opcionais que entram na carta (além das obrigatórias). '
            'O conjunto "Padrão DSG" já vem marcado.'
        )
        info.setWordWrap(True)
        layout.addWidget(info)

        self.classesList = QtWidgets.QListWidget()
        self.classesList.setMinimumHeight(280)
        layout.addWidget(self.classesList)

        addLayout = QtWidgets.QHBoxLayout()
        self.novaClasseLe = QtWidgets.QLineEdit()
        self.novaClasseLe.setPlaceholderText('adicionar classe avulsa (ex.: edicao_limite_legal_l)')
        self.addClasseBtn = QtWidgets.QPushButton('Adicionar classe')
        self.addClasseBtn.clicked.connect(self._addCustomClasse)
        addLayout.addWidget(self.novaClasseLe)
        addLayout.addWidget(self.addClasseBtn)
        layout.addLayout(addLayout)

        btnLayout = QtWidgets.QHBoxLayout()
        self.listasBtn = QtWidgets.QPushButton('Gerenciar listas...')
        self.listasBtn.setToolTip('Editar, renomear ou remover as listas nomeadas de classes')
        self.listasBtn.clicked.connect(self._gerenciarListas)
        btnLayout.addWidget(self.listasBtn)
        btnLayout.addStretch()
        self.salvarBtn = QtWidgets.QPushButton('Salvar')
        self.salvarBtn.clicked.connect(self._salvar)
        self.fecharBtn = QtWidgets.QPushButton('Fechar')
        self.fecharBtn.clicked.connect(self.close)
        btnLayout.addWidget(self.salvarBtn)
        btnLayout.addWidget(self.fecharBtn)
        layout.addLayout(btnLayout)

    def _loadAux(self):
        self._refreshDados()

    def _refreshDados(self):
        try:
            self.listas = self.sap.getClassesComplementaresOrto() or []
        except Exception:
            logger.warning('Falha ignorada em MClassesComplementaresOrto._refreshDados', exc_info=True)
            self.listas = []
        try:
            self.perfis = self.sap.getPerfilClassesComplementaresOrto() or []
        except Exception:
            logger.warning('Falha ignorada em MClassesComplementaresOrto._refreshDados', exc_info=True)
            self.perfis = []
        for lst in self.listas:
            if str(lst.get('nome') or '').strip() in self.PADRAO_NOMES:
                self.padraoClasses = list(lst.get('classes') or [])
                break

    def _gerenciarListas(self):
        dlg = ListasClassesDialog(self.sap, self.listas, self.perfis, self.PADRAO_NOMES, self)
        dlg.exec()
        if dlg.alterou:
            self._refreshDados()
            self._prefill()

    def _findPerfil(self, destino, alvoId):
        chave = 'produto_id' if destino == 'produto' else 'lote_id'
        for p in self.perfis:
            if p.get(chave) == alvoId:
                return p
        return None

    def _checkedClasses(self):
        selecionadas = []
        for i in range(self.classesList.count()):
            item = self.classesList.item(i)
            if item.checkState() == Qt.CheckState.Checked:
                selecionadas.append(item.text())
        return selecionadas

    def _populateChecklist(self, selected):
        selectedSet = set(selected or [])
        self.classesList.clear()
        for classe in universoChecklist(selected, self.listas):
            item = QtWidgets.QListWidgetItem(classe)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(
                Qt.CheckState.Checked if classe in selectedSet else Qt.CheckState.Unchecked
            )
            self.classesList.addItem(item)

    def _prefill(self):
        alvoId = self.alvoCombo.currentData()
        perfil = self._findPerfil(self._destino(), alvoId) if alvoId else None
        if perfil:
            self.currentPerfilId = perfil.get('id')
            selected = perfil.get('classes') or []
        else:
            self.currentPerfilId = None
            selected = list(self.padraoClasses)
        self._populateChecklist(selected)

    def _addCustomClasse(self):
        nome = self.novaClasseLe.text().strip()
        if not nome:
            return
        if ' ' in nome:
            QtWidgets.QMessageBox.warning(self, 'Aviso', 'Nome de classe inválido (sem espaços).')
            return
        for i in range(self.classesList.count()):
            if self.classesList.item(i).text() == nome:
                self.classesList.item(i).setCheckState(Qt.CheckState.Checked)
                self.novaClasseLe.clear()
                return
        item = QtWidgets.QListWidgetItem(nome)
        item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
        item.setCheckState(Qt.CheckState.Checked)
        self.classesList.insertItem(0, item)
        self.novaClasseLe.clear()

    def _salvar(self):
        alvoId = self.alvoCombo.currentData()
        if not alvoId:
            QtWidgets.QMessageBox.warning(self, 'Aviso', 'Selecione um alvo (lote ou produto).')
            return

        chosen = sorted(set(self._checkedClasses()))

        # Sem classes opcionais: remove o vinculo existente (carta so com as
        # obrigatorias) em vez de gravar uma lista vazia.
        if not chosen:
            if self.currentPerfilId:
                try:
                    msg = self.sap.deletaPerfilClassesComplementaresOrto([self.currentPerfilId])
                    if msg:
                        QtWidgets.QMessageBox.information(self, 'Aviso', msg)
                except Exception as e:
                    logger.exception('Falha em MClassesComplementaresOrto._salvar')
                    QtWidgets.QMessageBox.critical(self, 'Erro', str(e))
                    return
            else:
                QtWidgets.QMessageBox.information(self, 'Aviso', 'Nenhuma classe selecionada.')
            # Mostra o estado limpo (so obrigatorias) em vez de reabrir com o
            # Padrao DSG pre-marcado: sem perfil, _prefill re-marcaria o padrao e
            # um segundo Salvar recriaria silenciosamente o vinculo recem-removido.
            self.currentPerfilId = None
            self._refreshDados()
            self._populateChecklist([])
            return

        listaId = resolveClassesListaId(chosen, self.listas)
        if listaId is None:
            nome = 'Custom - {0}'.format(self.alvoCombo.currentText())[:255]
            try:
                self.sap.criaClassesComplementaresOrto([{'nome': nome, 'classes': chosen}])
            except Exception as e:
                logger.exception('Falha em MClassesComplementaresOrto._salvar')
                QtWidgets.QMessageBox.critical(self, 'Erro', str(e))
                return
            self._refreshDados()
            listaId = resolveClassesListaId(chosen, self.listas)
            if listaId is None:
                QtWidgets.QMessageBox.critical(
                    self, 'Erro', 'Não foi possível recuperar a lista de classes criada.'
                )
                return

        payload = {'classes_complementares_orto_id': listaId}
        if self._destino() == 'produto':
            payload['produto_id'] = alvoId
        else:
            payload['lote_id'] = alvoId

        try:
            if self.currentPerfilId:
                payload['id'] = self.currentPerfilId
                msg = self.sap.atualizaPerfilClassesComplementaresOrto([payload])
            else:
                msg = self.sap.criaPerfilClassesComplementaresOrto([payload])
            if msg:
                QtWidgets.QMessageBox.information(self, 'Aviso', msg)
            self._refreshDados()
            self._prefill()
        except Exception as e:
            logger.exception('Falha em MClassesComplementaresOrto._salvar')
            QtWidgets.QMessageBox.critical(self, 'Erro', str(e))


class EditarListaClassesDialog(QtWidgets.QDialog):
    """Edita o nome e as classes de uma lista nomeada de classes complementares."""

    def __init__(self, nome, classes, listas, nomeBloqueado=False, aviso='', parent=None):
        super(EditarListaClassesDialog, self).__init__(parent)
        self.setWindowTitle('Editar lista de classes')
        self.setMinimumWidth(480)
        layout = QtWidgets.QVBoxLayout(self)
        if aviso:
            lbl = QtWidgets.QLabel(aviso)
            lbl.setWordWrap(True)
            layout.addWidget(lbl)
        form = QtWidgets.QFormLayout()
        self.nomeLe = QtWidgets.QLineEdit(nome or '')
        self.nomeLe.setReadOnly(nomeBloqueado)
        if nomeBloqueado:
            self.nomeLe.setToolTip('O nome desta lista é usado para pré-marcar o padrão e não pode ser alterado.')
        form.addRow('Nome:', self.nomeLe)
        layout.addLayout(form)

        self.classesList = QtWidgets.QListWidget()
        self.classesList.setMinimumHeight(260)
        selecionadas = set(classes or [])
        for classe in universoChecklist(list(selecionadas), listas):
            item = QtWidgets.QListWidgetItem(classe)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Checked if classe in selecionadas else Qt.CheckState.Unchecked)
            self.classesList.addItem(item)
        layout.addWidget(self.classesList)

        addLayout = QtWidgets.QHBoxLayout()
        self.novaClasseLe = QtWidgets.QLineEdit()
        self.novaClasseLe.setPlaceholderText('adicionar classe avulsa (sem espaços)')
        addBtn = QtWidgets.QPushButton('Adicionar classe')
        addBtn.clicked.connect(self._addClasse)
        addLayout.addWidget(self.novaClasseLe)
        addLayout.addWidget(addBtn)
        layout.addLayout(addLayout)

        btns = QtWidgets.QDialogButtonBox(
            QtWidgets.QDialogButtonBox.StandardButton.Ok | QtWidgets.QDialogButtonBox.StandardButton.Cancel
        )
        btns.accepted.connect(self._aceitar)
        btns.rejected.connect(self.reject)
        layout.addWidget(btns)

    def _addClasse(self):
        nome = self.novaClasseLe.text().strip()
        if not nome:
            return
        if ' ' in nome:
            QtWidgets.QMessageBox.warning(self, 'Aviso', 'Nome de classe inválido (sem espaços).')
            return
        for i in range(self.classesList.count()):
            if self.classesList.item(i).text() == nome:
                self.classesList.item(i).setCheckState(Qt.CheckState.Checked)
                self.novaClasseLe.clear()
                return
        item = QtWidgets.QListWidgetItem(nome)
        item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
        item.setCheckState(Qt.CheckState.Checked)
        self.classesList.insertItem(0, item)
        self.novaClasseLe.clear()

    def getNome(self):
        return self.nomeLe.text().strip()

    def getClasses(self):
        return sorted({
            self.classesList.item(i).text()
            for i in range(self.classesList.count())
            if self.classesList.item(i).checkState() == Qt.CheckState.Checked
        })

    def _aceitar(self):
        if not self.getNome():
            QtWidgets.QMessageBox.warning(self, 'Aviso', 'Informe o nome da lista.')
            return
        if not self.getClasses():
            QtWidgets.QMessageBox.warning(self, 'Aviso', 'Marque ao menos uma classe.')
            return
        self.accept()


class ListasClassesDialog(QtWidgets.QDialog):
    """Gerencia as listas nomeadas de classes complementares: editar, renomear e
    remover. Uma lista em uso por algum lote ou produto não pode ser removida, e
    editar uma lista em uso altera todos os que a usam."""

    def __init__(self, sap, listas, perfis, nomesPadrao, parent=None):
        super(ListasClassesDialog, self).__init__(parent)
        self.sap = sap
        self.listas = list(listas or [])
        self.perfis = list(perfis or [])
        self.nomesPadrao = tuple(nomesPadrao or ())
        self.alterou = False
        self.setWindowTitle('Listas de classes complementares')
        self.setMinimumWidth(560)
        layout = QtWidgets.QVBoxLayout(self)

        self.tabela = QtWidgets.QTableWidget(0, 4)
        self.tabela.setHorizontalHeaderLabels(['id', 'nome', 'classes', 'em uso por'])
        self.tabela.setColumnHidden(0, True)
        self.tabela.setEditTriggers(QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers)
        self.tabela.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectionBehavior.SelectRows)
        self.tabela.setSelectionMode(QtWidgets.QAbstractItemView.SelectionMode.SingleSelection)
        self.tabela.doubleClicked.connect(lambda *args: self._editar())
        layout.addWidget(self.tabela)

        btnLayout = QtWidgets.QHBoxLayout()
        self.editarBtn = QtWidgets.QPushButton('Editar selecionada')
        self.editarBtn.clicked.connect(self._editar)
        self.removerBtn = QtWidgets.QPushButton('Remover selecionada')
        self.removerBtn.clicked.connect(self._remover)
        self.fecharBtn = QtWidgets.QPushButton('Fechar')
        self.fecharBtn.clicked.connect(self.accept)
        btnLayout.addWidget(self.editarBtn)
        btnLayout.addWidget(self.removerBtn)
        btnLayout.addStretch()
        btnLayout.addWidget(self.fecharBtn)
        layout.addLayout(btnLayout)
        self._preencher()

    def _usos(self, listaId):
        return sum(1 for p in self.perfis if p.get('classes_complementares_orto_id') == listaId)

    def _preencher(self):
        self.tabela.setRowCount(0)
        for lst in self.listas:
            row = self.tabela.rowCount()
            self.tabela.insertRow(row)
            usos = self._usos(lst.get('id'))
            valores = [lst.get('id'), lst.get('nome'), len(lst.get('classes') or []),
                       '{} lote(s)/produto(s)'.format(usos) if usos else 'sem uso']
            for col, v in enumerate(valores):
                self.tabela.setItem(row, col, QtWidgets.QTableWidgetItem('' if v is None else str(v)))
        self.tabela.resizeColumnsToContents()

    def _recarregar(self):
        try:
            self.listas = self.sap.getClassesComplementaresOrto() or []
            self.perfis = self.sap.getPerfilClassesComplementaresOrto() or []
        except Exception as e:
            logger.exception('Falha em ListasClassesDialog._recarregar')
            QtWidgets.QMessageBox.critical(self, 'Erro', str(e))
        self.alterou = True
        self._preencher()

    def _selecionada(self):
        row = self.tabela.currentRow()
        if row < 0:
            QtWidgets.QMessageBox.warning(self, 'Aviso', 'Selecione uma lista na tabela.')
            return None
        item = self.tabela.item(row, 0)
        if not item or not item.text():
            return None
        listaId = int(item.text())
        return next((l for l in self.listas if l.get('id') == listaId), None)

    def _editar(self):
        lst = self._selecionada()
        if lst is None:
            return
        usos = self._usos(lst.get('id'))
        aviso = ''
        if usos:
            aviso = 'Esta lista é usada por {} lote(s)/produto(s). A alteração vale para todos.'.format(usos)
        nome = str(lst.get('nome') or '')
        dlg = EditarListaClassesDialog(
            nome, lst.get('classes') or [], self.listas,
            nomeBloqueado=nome.strip() in self.nomesPadrao, aviso=aviso, parent=self
        )
        if not dlg.exec():
            return
        try:
            message = self.sap.atualizaClassesComplementaresOrto([{
                'id': lst.get('id'), 'nome': dlg.getNome(), 'classes': dlg.getClasses()
            }])
            if message:
                QtWidgets.QMessageBox.information(self, 'Aviso', message)
        except Exception as e:
            logger.exception('Falha em ListasClassesDialog._editar')
            QtWidgets.QMessageBox.critical(self, 'Erro', str(e))
            return
        self._recarregar()

    def _remover(self):
        lst = self._selecionada()
        if lst is None:
            return
        if self._usos(lst.get('id')):
            QtWidgets.QMessageBox.warning(
                self, 'Aviso',
                'A lista está em uso e não pode ser removida. Troque as classes dos lotes/produtos que a usam antes.'
            )
            return
        if QtWidgets.QMessageBox.question(
                self, 'Atenção', 'Remover a lista "{}"?'.format(lst.get('nome'))
        ) != QtWidgets.QMessageBox.StandardButton.Yes:
            return
        try:
            message = self.sap.deletaClassesComplementaresOrto([lst.get('id')])
            if message:
                QtWidgets.QMessageBox.information(self, 'Aviso', message)
        except Exception as e:
            logger.exception('Falha em ListasClassesDialog._remover')
            QtWidgets.QMessageBox.critical(self, 'Erro', str(e))
            return
        self._recarregar()
