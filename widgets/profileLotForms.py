# -*- coding: utf-8 -*-
"""Formulários "copiar perfil para outro lote".

Todos escolhem um lote de destino e chamam o `create*` do SAP com os perfis
selecionados, trocando o `lote_id`. Só diferem no método chamado, no título e em
dois detalhes (esconder os lotes que já têm o perfil; exigir a mesma linha de
produção). A base `AddProfileLotDialog` concentra o comportamento comum, e cada
formulário declara apenas o que o diferencia.
"""
import os
import logging
from qgis.PyQt import QtCore, QtWidgets
from SAP_Gerente.widgets.inputDialog import InputDialog

logger = logging.getLogger(__name__)


class AddProfileLotDialog(InputDialog):
    """Base dos formulários de cópia de perfil por lote."""

    TITULO = ''
    # Nome do método do SAP que grava os perfis copiados (ex.: 'createMonitoringProfiles').
    CRIA = ''
    # Esconde do combo os lotes que já aparecem em `selected`.
    EXCLUI_LOTES_SELECIONADOS = False
    # O combo guarda o lote inteiro (não só o id) e a cópia exige a mesma linha de produção.
    EXIGE_MESMA_LINHA_PRODUCAO = False

    def __init__(self, sap, selected, parent=None):
        super(AddProfileLotDialog, self).__init__(parent=parent)
        self.setWindowTitle(self.TITULO)
        self.sap = sap
        self.selected = selected
        self.subphases = self.sap.getSubphases() if self.EXIGE_MESMA_LINHA_PRODUCAO else []
        self.loadLots(self.sap.getLots())

    def getUiPath(self):
        return os.path.join(
            os.path.abspath(os.path.dirname(__file__)),
            '..',
            'uis',
            'addProfileLot.ui'
        )

    def loadLots(self, lots):
        self.lotsCb.clear()
        self.lotsCb.addItem('...', None)
        excluidos = {s['lote_id'] for s in self.selected} if self.EXCLUI_LOTES_SELECIONADOS else set()
        for lot in lots:
            if int(lot['id']) in excluidos:
                continue
            self.lotsCb.addItem(lot['nome'], lot if self.EXIGE_MESMA_LINHA_PRODUCAO else lot['id'])

    def clearInput(self):
        self.lotsCb.setCurrentIndex(0)

    def validInput(self):
        return self.lotsCb.currentIndex() != 0

    def getData(self):
        destino = self.lotsCb.itemData(self.lotsCb.currentIndex())
        data = []
        for s in self.selected:
            if self.EXIGE_MESMA_LINHA_PRODUCAO:
                subphase = next(filter(lambda item: item['subfase_id'] == s['subfase_id'], self.subphases), None)
                if subphase['linha_producao_id'] != destino['linha_producao_id']:
                    raise Exception('Não é permitido copiar para linhas de produção diferentes!')
                s['lote_id'] = int(destino['id'])
            else:
                s['lote_id'] = int(destino)
            data.append(s)
        return data

    def onSaved(self):
        """Gancho chamado depois de salvar e fechar (as subclasses podem emitir sinais)."""

    @QtCore.pyqtSlot(bool)
    def on_okBtn_clicked(self):
        if not self.validInput():
            self.showError('Aviso', 'Preencha todos os campos!')
            return
        QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.CursorShape.WaitCursor)
        try:
            getattr(self.sap, self.CRIA)(self.getData())
            QtWidgets.QApplication.restoreOverrideCursor()
            self.showInfo('Aviso', 'Salvo com sucesso!')
            self.accept()
            self.onSaved()
        except Exception as e:
            QtWidgets.QApplication.restoreOverrideCursor()
            logger.debug('Falha ao copiar o perfil (%s)', self.CRIA, exc_info=True)
            self.showError('Aviso', str(e))


class AddAliasProfileLot(AddProfileLotDialog):
    TITULO = 'Adicionar Perfil Alias'
    CRIA = 'createAliasProfile'


class AddHiddenColumnsProfileLotForm(AddProfileLotDialog):
    TITULO = 'Adicionar Perfil Colunas Ocultas'
    CRIA = 'createHiddenColumnsProfile'


class AddMenuProfileLotForm(AddProfileLotDialog):
    TITULO = 'Adicionar Perfil Menu'
    CRIA = 'createMenuProfiles'


class AddModelProfileLotForm(AddProfileLotDialog):
    TITULO = 'Copiar Perfil Modelo'
    CRIA = 'createModelProfiles'


class AddProfileDifficultyLot(AddProfileLotDialog):
    TITULO = 'Adicionar Perfil Dificuldade'
    CRIA = 'createProfileDifficulty'
    EXCLUI_LOTES_SELECIONADOS = True


class AddProfileFinalizationLot(AddProfileLotDialog):
    TITULO = 'Adicionar Perfil Finalização'
    CRIA = 'createProfileFinalization'


class AddProfileMonitoringLot(AddProfileLotDialog):
    TITULO = 'Adicionar Perfil Monitoramento'
    CRIA = 'createMonitoringProfiles'


class AddRuleProfileLotForm(AddProfileLotDialog):
    TITULO = 'Adicionar Perfil Regra'
    CRIA = 'createRuleProfiles'
    EXCLUI_LOTES_SELECIONADOS = True
    EXIGE_MESMA_LINHA_PRODUCAO = True


class AddStyleProfileLotForm(AddProfileLotDialog):
    TITULO = 'Copiar Perfil Estilo'
    CRIA = 'createStyleProfiles'
    EXIGE_MESMA_LINHA_PRODUCAO = True

    save = QtCore.pyqtSignal()

    def __init__(self, controller, qgis, sap, selected, parent=None):
        super(AddStyleProfileLotForm, self).__init__(sap, selected, parent=parent)

    def onSaved(self):
        self.save.emit()


class AddThemesProfileLotForm(AddProfileLotDialog):
    TITULO = 'Adicionar Perfil Temas'
    CRIA = 'createThemesProfile'


class AddWorkflowProfileLotForm(AddProfileLotDialog):
    TITULO = 'Copiar Perfil Workflow'
    CRIA = 'createWorkflowProfiles'
