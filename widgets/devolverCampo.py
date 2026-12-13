import os
from qgis.PyQt import QtCore, uic, QtWidgets
from qgis import gui
from SAP_Gerente.modules.utils.factories.utilsFactory import UtilsFactory
from SAP_Gerente.modules.sap.api.contrato import (
    ErroVersionamento, mensagemErroCampo, versionamentoDoPacote, avisoDoVersionamento
)


class DevolverCampo(QtWidgets.QDialog):
    # "Devolver campo" (2.5.0, substitui o "Finalizar SAP Local"): escolhe o
    # GeoPackage de campo, que traz o pacote e o controle (tabela `sap_campo`),
    # devolve-o ao servidor e finaliza a atividade; quem faz é
    # `sapHttp.returnFieldFile`.

    def __init__(self,
            controller,
            qgis,
            sap,
            messageFactory=UtilsFactory().createMessageFactory()
        ):
        super(DevolverCampo, self).__init__()
        uic.loadUi(self.getUiPath(), self)
        self.controller = controller
        self.qgis = qgis
        self.sap = sap
        self.messageFactory = messageFactory
        self.setWindowTitle('Devolver campo')
        self.arquivoCampoFw = gui.QgsFileWidget(self)
        self.arquivoCampoFw.setStorageMode(gui.QgsFileWidget.StorageMode.GetFile)
        self.arquivoCampoFw.setFilter('GeoPackage de campo (*.gpkg)')
        self.arquivoLayout.addWidget(self.arquivoCampoFw, 1)

    def getUiPath(self):
        return os.path.join(os.path.abspath(os.path.dirname(__file__)), '..', 'uis', 'devolverCampo.ui')

    def getFieldFile(self):
        return (self.arquivoCampoFw.filePath() or '').strip()

    def showError(self, title, message):
        self.messageFactory.createMessage('ErrorMessageBox').show(self, title, message)

    def showWarning(self, title, message):
        self.messageFactory.createMessage('WarningMessageBox').show(self, title, message)

    def showInfo(self, title, message):
        self.messageFactory.createMessage('InfoMessageBox').show(self, title, message)

    def resolverConflito(self, erro, pacote):
        # O 409 `conflito_versionamento` do `finalizar_modo_local`: abre a
        # resolução do módulo comum (`modules/versionamento`, cópia do SAP
        # Operador) sobre a sessão que o servidor informou. Devolve True para
        # finalizar de novo; sem o módulo, ou com a tela fechada, False, e quem
        # chamou mostra a mensagem com a sessão.
        QtWidgets.QApplication.restoreOverrideCursor()
        try:
            from SAP_Gerente.modules.versionamento import client as clienteVersionamento
            from SAP_Gerente.modules.versionamento import painel
        except Exception:
            return False
        cliente = clienteVersionamento.Client(
            clienteVersionamento.service_base(self.sap.getServer()),
            token=self.sap.getToken
        )
        payload = painel.ConflictPayload({'message': erro.mensagem, 'dados': erro.dados})
        if not payload.valid:
            return False
        # O `repo_id` do 409 é onde a sessão mora (o clone no pull, o pai no
        # merge): vale ele; só sem ele a sessão é procurada no pai do clone.
        repo = payload.repo
        if not repo:
            versionamento = versionamentoDoPacote(pacote) or {}
            repo = painel.session_repository(cliente, versionamento.get('repo_id'), payload)
        # Com a atividade do pacote, revisado, posição na fila e histórico vão
        # pelas rotas da atividade no SAP, que aceitam o gerente; sem ela, o
        # resolvedor cai no repasse, que só lê.
        atividadeId = ((pacote or {}).get('dados') or {}).get('atividade', {}).get('id')             if isinstance(((pacote or {}).get('dados') or {}).get('atividade'), dict) else None
        rotas = self.sap.rotasDaSessao(atividadeId) if atividadeId else None
        dialogo = painel.ConflictDialog(
            self,
            painel.SessionResolver(cliente, repo, payload.session, sap=rotas),
            payload,
            retryLabel='Finalizar de novo'
        )
        aceito = dialogo.exec() == QtWidgets.QDialog.DialogCode.Accepted
        if aceito:
            QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.CursorShape.WaitCursor)
        return aceito

    def aceitarPerda(self, dados, acao, mudou=False):
        # 2.13.0, rodada 2 (achado 4 da revisão cruzada; regra 4): a subida forçada do modelo
        # do clone na finalização perde edição não integrada. O diálogo da perda do Operador
        # (cópia em `modules/versionamento`) mostra a medida, a já aceita na base à parte,
        # e pede o motivo; None é "Não aceitar", e nada mais vai ao servidor.
        from SAP_Gerente.modules.versionamento import painel
        QtWidgets.QApplication.restoreOverrideCursor()
        try:
            return painel.ask_loss_acceptance(self, dados, acao, gerente='da atividade levada a campo', mudou=mudou)
        finally:
            QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.CursorShape.WaitCursor)

    @QtCore.pyqtSlot(bool)
    def on_okBtn_clicked(self):
        arquivo = self.getFieldFile()
        if not (arquivo and os.path.isfile(arquivo)):
            self.showError('Aviso', 'Escolha o arquivo de campo (GeoPackage) a devolver.')
            return
        QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.CursorShape.WaitCursor)
        try:
            mensagem = self.sap.returnFieldFile(arquivo, resolveConflict=self.resolverConflito,
                                              aceitarPerda=self.aceitarPerda)
            QtWidgets.QApplication.restoreOverrideCursor()
            self.showInfo('Aviso', mensagem or 'Executado com sucesso!')
        except ErroVersionamento as e:
            QtWidgets.QApplication.restoreOverrideCursor()
            # A finalização que segue no serviço (o gerente parou de esperar a
            # barra, que já avisou) e a recusa do serviço: aviso.
            if not avisoDoVersionamento(e, self.showWarning):
                self.showError('Aviso', mensagemErroCampo(e))
        except Exception as e:
            QtWidgets.QApplication.restoreOverrideCursor()
            self.showError('Aviso', str(e))
