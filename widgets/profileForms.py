# -*- coding: utf-8 -*-
"""Formulários de cadastro de perfil (lote + subfase + parâmetros específicos).

Dois padrões, com bases próprias:

- `AddProfileSaveDialog` (botão `saveBtn`): cria ou, em modo de edição, atualiza um
  perfil. Usado por Monitoramento, Finalização, Alias e Dificuldade.
- `AddProfileOkDialog` (botão `okBtn`): só cria. Usado por Colunas Ocultas, Menu,
  Modelo, Temas e Workflow.

As bases cuidam do combo de lotes, da cascata lote -> subfases, da validação e da
gravação. Cada formulário declara só o que é seu: o `.ui`, o título, os métodos do SAP,
os combos específicos e como ler/gravar os campos.
"""
import os
import logging
from qgis.PyQt import QtCore, QtGui
from SAP_Gerente.widgets.inputDialog import InputDialog

logger = logging.getLogger(__name__)


class AddProfileBaseDialog(InputDialog):
    """Comum aos formulários de perfil: combos de lote e subfase e o preenchimento deles."""

    UI = ''
    TITULO = None
    CRIA = ''

    def __init__(self, sap, parent=None):
        super(AddProfileBaseDialog, self).__init__(parent=parent)
        if self.TITULO:
            self.setWindowTitle(self.TITULO)
        self.sap = sap
        self.carregar()

    def carregar(self):
        """Preenche os combos na abertura (as subclasses sobrescrevem)."""

    def getUiPath(self):
        return os.path.join(
            os.path.abspath(os.path.dirname(__file__)),
            '..',
            'uis',
            self.UI
        )

    def loadCombo(self, combo, data):
        combo.clear()
        combo.addItem('...', None)
        for row in data:
            combo.addItem(row['value'], row['id'])

    def loadLots(self, lots):
        self.loadCombo(self.lotCb, [{'id': lot['id'], 'value': lot['nome']} for lot in lots])

    @QtCore.pyqtSlot(int)
    def on_lotCb_currentIndexChanged(self, currentIndex):
        if currentIndex < 1:
            self.subphaseCb.clear()
            return
        self.loadSubphases(self.lotCb.itemData(currentIndex))

    def loadSubphases(self, loteId):
        subphases = [s for s in self.sap.getSubphases() if s['lote_id'] == loteId]
        subphases.sort(key=lambda item: int(item['subfase_id']), reverse=True)
        self.loadCombo(
            self.subphaseCb,
            [
                {'id': s['subfase_id'], 'value': '{} - {}'.format(s['fase'], s['subfase'])}
                for s in subphases
            ]
        )


# ---------------------------------------------------------------------------
# Padrão 1: cria ou edita (botão saveBtn)
# ---------------------------------------------------------------------------
class AddProfileSaveDialog(AddProfileBaseDialog):
    ATUALIZA = ''

    def getSpecificData(self):
        raise NotImplementedError()

    def setSpecificData(self, data):
        raise NotImplementedError()

    def getData(self):
        data = self.getSpecificData()
        data['subfase_id'] = self.subphaseCb.itemData(self.subphaseCb.currentIndex())
        data['lote_id'] = self.lotCb.itemData(self.lotCb.currentIndex())
        if self.isEditMode():
            data['id'] = self.getCurrentId()
        return data

    def setData(self, data):
        self.setCurrentId(data['id'])
        self.setSpecificData(data)
        self.lotCb.setCurrentIndex(self.lotCb.findData(data['lote_id']))
        self.subphaseCb.setCurrentIndex(self.subphaseCb.findData(data['subfase_id']))

    @QtCore.pyqtSlot(bool)
    def on_saveBtn_clicked(self):
        try:
            data = self.getData()
            if not all(valor for chave, valor in data.items() if chave != 'id'):
                self.showError('Aviso', 'Preencha todos os campos!')
                return
            metodo = self.ATUALIZA if self.isEditMode() else self.CRIA
            message = getattr(self.sap, metodo)([data])
            message and self.showInfo('Aviso', message)
            self.accept()
        except Exception as e:
            logger.debug('Falha ao salvar o perfil (%s)', self.CRIA, exc_info=True)
            self.showError('Aviso', str(e))


class AddProfileMonitoring(AddProfileSaveDialog):
    UI = 'addProfileMonitoring.ui'
    TITULO = 'Adicionar Perfil Monitoramento'
    CRIA = 'createMonitoringProfiles'
    ATUALIZA = 'updateMonitoringProfiles'

    def carregar(self):
        self.loadLots(self.sap.getLots())
        self.loadCombo(self.profileCb, [{'id': i['code'], 'value': i['nome']} for i in self.sap.getMonitoringTypes()])

    def getSpecificData(self):
        return {'tipo_monitoramento_id': self.profileCb.itemData(self.profileCb.currentIndex())}

    def setSpecificData(self, data):
        self.profileCb.setCurrentIndex(self.profileCb.findData(data['tipo_monitoramento_id']))


class AddProfileFinalization(AddProfileSaveDialog):
    UI = 'addProfileFinalization.ui'
    TITULO = 'Adicionar Perfil Finalização'
    CRIA = 'createProfileFinalization'
    ATUALIZA = 'updateProfileFinalization'

    def carregar(self):
        self.loadLots(self.sap.getLots())

    def getSpecificData(self):
        return {
            'descricao': self.descriptionTe.toPlainText(),
            'ordem': int(self.orderLe.text())
        }

    def setSpecificData(self, data):
        self.descriptionTe.setPlainText(data['descricao'])
        self.orderLe.setText(str(data['ordem']))


class AddAliasProfile(AddProfileSaveDialog):
    UI = 'addAliasProfile.ui'
    TITULO = 'Adicionar Perfil Alias'
    CRIA = 'createAliasProfile'
    ATUALIZA = 'updateAliasProfile'

    def carregar(self):
        self.loadCombo(self.aliasCb, [{'id': i['id'], 'value': i['nome']} for i in self.sap.getAlias()])
        self.loadLots(self.sap.getLots())

    def getSpecificData(self):
        return {'alias_id': self.aliasCb.itemData(self.aliasCb.currentIndex())}

    def setSpecificData(self, data):
        self.aliasCb.setCurrentIndex(self.aliasCb.findData(data['alias_id']))


class AddProfileDifficulty(AddProfileSaveDialog):
    UI = 'addProfileDifficulty.ui'
    TITULO = 'Adicionar Perfil Dificuldade'
    CRIA = 'createProfileDifficulty'
    ATUALIZA = 'updateProfileDifficulty'

    def carregar(self):
        self.loadCombo(
            self.userCb,
            [
                {'id': i['id'], 'value': '{} - {}'.format(i['tipo_posto_grad'], i['nome_guerra'])}
                for i in self.sap.getActiveUsers()
            ]
        )
        self.loadCombo(
            self.profileCb,
            [{'id': i['code'], 'value': i['tipo_perfil_dificuldade']} for i in self.sap.getProfileDifficultyType()]
        )
        self.loadLots(self.sap.getLots())

    def getSpecificData(self):
        return {
            'usuario_id': self.userCb.itemData(self.userCb.currentIndex()),
            'tipo_perfil_dificuldade_id': self.profileCb.itemData(self.profileCb.currentIndex())
        }

    def setSpecificData(self, data):
        self.userCb.setCurrentIndex(self.userCb.findData(data['usuario_id']))
        self.profileCb.setCurrentIndex(self.profileCb.findData(data['tipo_perfil_dificuldade_id']))


# ---------------------------------------------------------------------------
# Padrão 2: só cria (botão okBtn)
# ---------------------------------------------------------------------------
class AddProfileOkDialog(AddProfileBaseDialog):
    # Combos que voltam a '...' ao abrir o formulário.
    RESETAR = ('subphaseCb', 'lotCb')
    # Combos que não podem ficar em '...' para salvar.
    OBRIGATORIOS = ('subphaseCb', 'lotCb')

    def getSpecificData(self):
        raise NotImplementedError()

    def clearExtra(self):
        """Limpa campos que não são combos (as subclasses sobrescrevem)."""

    def validExtra(self):
        """Validação adicional além dos combos obrigatórios."""
        return True

    def clearInput(self):
        for nome in self.RESETAR:
            getattr(self, nome).setCurrentIndex(0)
        self.clearExtra()

    def validInput(self):
        return (
            all(getattr(self, nome).currentIndex() != 0 for nome in self.OBRIGATORIOS)
            and self.validExtra()
        )

    def getData(self):
        data = self.getSpecificData()
        data['subfase_id'] = self.subphaseCb.itemData(self.subphaseCb.currentIndex())
        data['lote_id'] = self.lotCb.itemData(self.lotCb.currentIndex())
        return data

    @QtCore.pyqtSlot(bool)
    def on_okBtn_clicked(self):
        if not self.validInput():
            self.showError('Aviso', 'Preencha todos os campos!')
            return
        try:
            message = getattr(self.sap, self.CRIA)([self.getData()])
            message and self.showInfo('Aviso', message)
            self.accept()
        except Exception as e:
            logger.debug('Falha ao criar o perfil (%s)', self.CRIA, exc_info=True)
            self.showError('Aviso', str(e))


class AddHiddenColumnsProfileForm(AddProfileOkDialog):
    UI = 'addHiddenColumnsProfileForm.ui'
    CRIA = 'createHiddenColumnsProfile'
    RESETAR = ('subphaseCb', 'lotCb', 'columnSetsCb')
    OBRIGATORIOS = ('subphaseCb', 'lotCb', 'columnSetsCb')

    def carregar(self):
        self.loadCombo(self.columnSetsCb, [{'id': d['id'], 'value': d['nome']} for d in self.sap.getHiddenColumns()])
        self.loadLots(self.sap.getLots())

    def getSpecificData(self):
        return {'colunas_ocultas_id': self.columnSetsCb.itemData(self.columnSetsCb.currentIndex())}


class AddMenuProfileForm(AddProfileOkDialog):
    UI = 'addMenuProfileForm.ui'
    CRIA = 'createMenuProfiles'
    RESETAR = ('subphaseCb', 'lotCb', 'menusCb')
    OBRIGATORIOS = ('subphaseCb', 'lotCb', 'menusCb')

    def carregar(self):
        self.loadCombo(self.menusCb, [{'id': m['id'], 'value': m['nome']} for m in self.sap.getMenus()])
        self.loadLots(self.sap.getLots())

    def getSpecificData(self):
        return {
            'menu_id': self.menusCb.itemData(self.menusCb.currentIndex()),
            'menu_revisao': self.revCkb.isChecked()
        }


class AddThemesProfileForm(AddProfileOkDialog):
    UI = 'addThemesProfileForm.ui'
    CRIA = 'createThemesProfile'
    RESETAR = ('subphaseCb', 'lotCb', 'themesCb')
    OBRIGATORIOS = ('subphaseCb', 'lotCb', 'themesCb')

    def carregar(self):
        self.loadCombo(self.themesCb, [{'id': d['id'], 'value': d['nome']} for d in self.sap.getThemes()])
        self.loadLots(self.sap.getLots())

    def getSpecificData(self):
        return {'tema_id': self.themesCb.itemData(self.themesCb.currentIndex())}


class AddModelProfileForm(AddProfileOkDialog):
    UI = 'addModelProfileForm.ui'
    CRIA = 'createModelProfiles'
    RESETAR = ('subphaseCb', 'modelsCb', 'routinesCb', 'lotCb')
    # O lote e a rotina não são exigidos aqui (comportamento mantido da versão anterior).
    OBRIGATORIOS = ('subphaseCb', 'modelsCb')

    def carregar(self):
        self.orderLe.setValidator(QtGui.QIntValidator(0, 1000))
        self.loadCombo(self.modelsCb, [{'id': m['id'], 'value': m['nome']} for m in self.sap.getModels()])
        self.loadLots(self.sap.getLots())
        self.loadCombo(self.routinesCb, [{'id': r['code'], 'value': r['nome']} for r in self.sap.getRoutines()])

    def clearExtra(self):
        self.completionCkb.setChecked(False)
        self.orderLe.setText('')

    def validExtra(self):
        return self.orderLe.text() != ''

    def getSpecificData(self):
        return {
            'qgis_model_id': self.modelsCb.itemData(self.modelsCb.currentIndex()),
            'tipo_rotina_id': self.routinesCb.itemData(self.routinesCb.currentIndex()),
            'requisito_finalizacao': self.completionCkb.isChecked(),
            'ordem': int(self.orderLe.text()),
            'parametros': self.parametersLe.text()
        }


class AddWorkflowProfileForm(AddProfileOkDialog):
    UI = 'addWorkflowProfileForm.ui'
    CRIA = 'createWorkflowProfiles'
    RESETAR = ()
    # O lote não é exigido aqui (comportamento mantido da versão anterior).
    OBRIGATORIOS = ('subphaseCb', 'workflowCb')

    def carregar(self):
        self.loadCombo(self.workflowCb, [{'id': m['id'], 'value': m['nome']} for m in self.sap.getWorkflows()])
        self.loadLots(self.sap.getLots())

    def getSpecificData(self):
        return {
            'workflow_dsgtools_id': self.workflowCb.itemData(self.workflowCb.currentIndex()),
            'requisito_finalizacao': self.completionCkb.isChecked()
        }
