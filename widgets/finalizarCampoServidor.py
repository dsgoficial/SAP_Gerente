import os
from qgis.PyQt import QtCore, uic, QtWidgets, QtGui
from SAP_Gerente.modules.utils.factories.utilsFactory import UtilsFactory
from SAP_Gerente.modules.sap.api.contrato import (
    ErroVersionamento, mensagemErroCampo, horaBrasilia,
    CODIGO_CAMPO_PENDENTE, CODIGO_CONFLITO, CODIGO_ATIVIDADE_FINALIZADA, CODIGO_NAO_FOI_A_CAMPO,
    CODIGO_CAMPO_NAO_DEVOLVIDO, ACAO_FINALIZAR_COM_SERVIDOR, avisoDoVersionamento
)
from SAP_Gerente.widgets.devolverCampo import DevolverCampo
from SAP_Gerente.widgets.cancelarCampo import MOTIVO_MINIMO, MOTIVO_MAXIMO


class FinalizarCampoServidor(QtWidgets.QDialog):
    # "Finalizar com o que o servidor recebeu" (decisão do chefe de
    # 2026-12-05): finaliza a atividade de base versionada com o arquivo de
    # campo que o servidor JÁ recebeu, quando o arquivo devolvido se perdeu ou
    # foi alterado depois da devolução e "Devolver campo" não tem com o que
    # trabalhar. A primeira barreira é daqui (`sapHttp.fieldReturnOnServer`:
    # base versionada, clone vivo, `field_returned`), para a mensagem rápida e
    # para a confirmação dizer quando o arquivo voltou; a AUTORIDADE é a rota
    # `campo/finalizar_com_servidor` do servidor, que confere o mesmo, recusa
    # com código e grava o evento com o motivo
    # (`sapHttp.finishFieldWithServerCopy`). A finalização depois do
    # cancelamento com um arquivo que nada traz além do servidor continua em
    # "Devolver campo".

    # A resolução do 409 `conflito_versionamento` é a mesma do "Devolver campo".
    resolverConflito = DevolverCampo.resolverConflito
    # 2.13.0, rodada 2: o mesmo diálogo da perda da devolução.
    aceitarPerda = DevolverCampo.aceitarPerda

    def __init__(self,
            controller,
            qgis,
            sap,
            messageFactory=UtilsFactory().createMessageFactory()
        ):
        super(FinalizarCampoServidor, self).__init__()
        uic.loadUi(self.getUiPath(), self)
        self.controller = controller
        self.qgis = qgis
        self.sap = sap
        self.messageFactory = messageFactory
        self.setWindowTitle(ACAO_FINALIZAR_COM_SERVIDOR)
        self.extractFieldBtn.setIcon(QtGui.QIcon(self.getExtractIconPath()))
        self.extractFieldBtn.setIconSize(QtCore.QSize(24, 24))
        self.extractFieldBtn.setToolTip('Extrair valores mediante seleções')
        self.loadUsers()

    def getUiPath(self):
        return os.path.join(os.path.abspath(os.path.dirname(__file__)), '..', 'uis', 'finalizarCampoServidor.ui')

    def getExtractIconPath(self):
        return os.path.join(os.path.abspath(os.path.dirname(__file__)), '..', 'icons', 'extract.png')

    def loadUsers(self):
        # Quem executou o campo: o servidor o declara responsável do clone, e
        # as edições de campo chegam ao lote no nome dele (contrato do
        # versionamento, seção 10.1). Sem o arquivo, não há `sap_campo` de onde
        # lê-lo: o gerente escolhe.
        self.executorCb.clear()
        self.executorCb.addItem('...', None)
        for usuario in (self.sap.getUsers() or []):
            if usuario.get('uuid'):
                self.executorCb.addItem(usuario.get('rotulo') or usuario.get('nome') or usuario['uuid'], usuario['uuid'])

    def getMotivo(self):
        return (self.motivoTe.toPlainText() or '').strip()

    def showError(self, title, message):
        self.messageFactory.createMessage('ErrorMessageBox').show(self, title, message)

    def showWarning(self, title, message):
        self.messageFactory.createMessage('WarningMessageBox').show(self, title, message)

    def showInfo(self, title, message):
        self.messageFactory.createMessage('InfoMessageBox').show(self, title, message)

    def showQuestion(self, title, message):
        return self.messageFactory.createMessage('QuestionMessageBox').show(self, title, message)

    @QtCore.pyqtSlot(bool)
    def on_extractFieldBtn_clicked(self):
        try:
            values = self.controller.getValuesFromLayer('sapLocalActivity', 'activity', raiseOnError=True)
            if len(values.split(',')) != 1:
                self.showError('Aviso', "Selecione apenas uma unidade de trabalho!")
                return
            self.activityIdLe.setText(values)
        except Exception as e:
            self.showError('Aviso', str(e))

    def validInput(self):
        try:
            int(self.activityIdLe.text())
        except Exception:
            self.showError('Aviso', 'Campo "ID da atividade" deve ser preenchido com um número!')
            return False
        if not self.executorCb.currentData():
            self.showError(
                'Aviso',
                'Escolha quem executou o campo: as edições de campo entram no nome dessa pessoa. Nada foi '
                'finalizado.'
            )
            return False
        motivo = self.getMotivo()
        # O Joi do servidor (`versionamento_schema.finalizarCampoComServidor`)
        # cobra de 3 a 1000 caracteres, depois de tirar os espaços das pontas.
        if len(motivo) < MOTIVO_MINIMO:
            self.showError(
                'Aviso',
                'O motivo é obrigatório (pelo menos {0} caracteres): diga por que a atividade é finalizada '
                'sem o arquivo de campo. Nada foi finalizado.'.format(MOTIVO_MINIMO)
            )
            return False
        if len(motivo) > MOTIVO_MAXIMO:
            self.showError(
                'Aviso',
                'O motivo tem {0} caracteres, e o servidor aceita até {1}. Nada foi finalizado.'.format(
                    len(motivo), MOTIVO_MAXIMO)
            )
            return False
        return True

    @staticmethod
    def mensagemDaRecusa(erro, atividadeId):
        # A frase do servidor diz o que houve e termina em "Nada foi
        # finalizado."; aqui vai o caminho pelas ações do painel.
        codigo = getattr(erro, 'codigo', None)
        servidor = getattr(erro, 'mensagem', None) or str(erro)
        if codigo == CODIGO_CAMPO_PENDENTE:
            return (
                '{0}\n\nNo SAP Gerente: se o arquivo de campo existe, use "Devolver campo" com ele; se ele se '
                'perdeu sem nunca ter sido devolvido, use "Cancelar campo" e reinicie a atividade.'
            ).format(servidor)
        if codigo == CODIGO_CAMPO_NAO_DEVOLVIDO:
            return (
                '{0}\n\nNo SAP Gerente: com o campo cancelado e nenhum arquivo recebido, reinicie a '
                'atividade; se o arquivo daquela ida existe, "Devolver campo" o confere com o que o servidor '
                'tem.'
            ).format(servidor)
        if codigo in (CODIGO_NAO_FOI_A_CAMPO, CODIGO_ATIVIDADE_FINALIZADA):
            return '{0}\n\nConfira o ID da atividade.'.format(servidor)
        if codigo == CODIGO_CONFLITO:
            dados = getattr(erro, 'dados', None) or {}
            return (
                '{0}\nA atividade {1} não foi finalizada: resolva os conflitos da sessão {2} (repositório '
                '{3}) e use "{4}" de novo.'
            ).format(servidor, atividadeId, dados.get('sessao_id'), dados.get('repo_id'),
                     ACAO_FINALIZAR_COM_SERVIDOR)
        return mensagemErroCampo(erro)

    @staticmethod
    def textoDaConfirmacao(atividadeId, devolvido, executor):
        quando = horaBrasilia(devolvido.get('at')) or 'instante não informado'
        versoes = devolvido.get('versions')
        quem = devolvido.get('actor') or 'login não informado'
        return (
            'Finalizar a atividade {0} com o que o servidor recebeu?\n\n'
            'O servidor recebeu o arquivo de campo em {1} (Brasília), com {2} versão(ões) capturada(s), '
            'devolvido por {3}. A atividade é finalizada com esse arquivo, como o servidor o recebeu.\n\n'
            'As edições que não chegaram ao servidor SE PERDEM: as gravadas no arquivo depois da '
            'devolução e as de qualquer outro arquivo desta ida. Use só se o arquivo devolvido se perdeu '
            'ou foi alterado; se ele existe como foi devolvido, use "Devolver campo".\n\n'
            'Executor: {4}. Início e fim da atividade são os do servidor, e o motivo fica no registro '
            'da finalização.'
        ).format(atividadeId, quando, versoes if versoes is not None else '?', quem, executor)

    @QtCore.pyqtSlot(bool)
    def on_okBtn_clicked(self):
        if not self.validInput():
            return
        atividadeId = int(self.activityIdLe.text())
        executorUuid = self.executorCb.currentData()
        motivo = self.getMotivo()
        QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.CursorShape.WaitCursor)
        try:
            devolvido = self.sap.fieldReturnOnServer(atividadeId)
        except ErroVersionamento as e:
            QtWidgets.QApplication.restoreOverrideCursor()
            self.showError('Aviso', self.mensagemDaRecusa(e, atividadeId))
            return
        except Exception as e:
            QtWidgets.QApplication.restoreOverrideCursor()
            self.showError('Aviso', str(e))
            return
        QtWidgets.QApplication.restoreOverrideCursor()
        if not self.showQuestion(
                'Atenção',
                self.textoDaConfirmacao(atividadeId, devolvido, self.executorCb.currentText())
            ):
            return
        QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.CursorShape.WaitCursor)
        try:
            mensagem, dados = self.sap.finishFieldWithServerCopy(
                atividadeId, executorUuid, motivo,
                resolveConflict=self.resolverConflito, pacote=devolvido.get('pacote'),
                aceitarPerda=self.aceitarPerda
            )
        except ErroVersionamento as e:
            QtWidgets.QApplication.restoreOverrideCursor()
            # A finalização que segue no serviço (o gerente parou de esperar a
            # barra, que já avisou) e a recusa do serviço: aviso.
            if not avisoDoVersionamento(e, self.showWarning):
                self.showError('Aviso', self.mensagemDaRecusa(e, atividadeId))
            return
        except Exception as e:
            QtWidgets.QApplication.restoreOverrideCursor()
            self.showError('Aviso', str(e))
            return
        QtWidgets.QApplication.restoreOverrideCursor()
        # O que vale é o que o SERVIDOR respondeu que recebeu, não a leitura
        # de antes da confirmação.
        recebido = (dados or {}).get('campo_devolvido') or devolvido
        self.showInfo(
            'Aviso',
            'Atividade {0} finalizada com o arquivo de campo que o servidor recebeu em {1} (Brasília), com '
            '{2} versão(ões) capturada(s). As edições que não chegaram ao servidor ficaram para trás.\n{3}'.format(
                (dados or {}).get('atividade_id') or atividadeId,
                horaBrasilia(recebido.get('at')) or 'instante não informado',
                recebido.get('versions') if recebido.get('versions') is not None else '?',
                mensagem or '')
        )
        self.motivoTe.setPlainText('')
