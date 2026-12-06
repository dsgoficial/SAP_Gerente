import os
from qgis.PyQt import QtCore, uic, QtWidgets, QtGui
from SAP_Gerente.modules.utils.factories.utilsFactory import UtilsFactory
from SAP_Gerente.modules.sap.api.contrato import (
    ErroVersionamento, mensagemErroCampo,
    CODIGO_CAMPO_PENDENTE, CODIGO_SEM_MERGE_PENDENTE, CODIGO_ATIVIDADE_FORA_DE_EXECUCAO,
    CODIGO_INTEGRACAO_LOTE_PELO_PORTAO, CODIGO_INTEGRACAO_EM_ANDAMENTO, ACAO_CONCLUIR_MERGE_COM_PERDA
)
from SAP_Gerente.widgets.cancelarCampo import MOTIVO_MINIMO, MOTIVO_MAXIMO


class ConcluirMergeComPerda(QtWidgets.QDialog):
    # "Concluir merge com perda" (2026-12-06): a saída do gerente para a
    # atividade presa no 409 `edicoes_depois_do_merge` do finaliza. O serviço
    # de versionamento caiu entre o apply do merge no destino e o encerramento
    # do clone, e o clone recebeu trabalho depois do merge; o finaliza comum
    # recusa para não perder esse trabalho. A rota do servidor (`POST
    # .../concluir_merge_com_perda`, `sapHttp.concludeMergeWithLoss`) é a
    # autoridade: confere o merge registrado e o clone aberto, guarda o
    # trabalho posterior ao merge num arquivo de resgate do servidor, conclui
    # o merge, finaliza a atividade e audita a perda. Aqui: o motivo e a
    # confirmação que diz o que se perde.

    def __init__(self,
            controller,
            qgis,
            sap,
            messageFactory=UtilsFactory().createMessageFactory()
        ):
        super(ConcluirMergeComPerda, self).__init__()
        uic.loadUi(self.getUiPath(), self)
        self.controller = controller
        self.qgis = qgis
        self.sap = sap
        self.messageFactory = messageFactory
        self.setWindowTitle(ACAO_CONCLUIR_MERGE_COM_PERDA)
        self.extractFieldBtn.setIcon(QtGui.QIcon(self.getExtractIconPath()))
        self.extractFieldBtn.setIconSize(QtCore.QSize(24, 24))
        self.extractFieldBtn.setToolTip('Extrair valores mediante seleções')

    def getUiPath(self):
        return os.path.join(os.path.abspath(os.path.dirname(__file__)), '..', 'uis', 'concluirMergeComPerda.ui')

    def getExtractIconPath(self):
        return os.path.join(os.path.abspath(os.path.dirname(__file__)), '..', 'icons', 'extract.png')

    def getMotivo(self):
        return (self.motivoTe.toPlainText() or '').strip()

    def showError(self, title, message):
        self.messageFactory.createMessage('ErrorMessageBox').show(self, title, message)

    def showInfo(self, title, message):
        self.messageFactory.createMessage('InfoMessageBox').show(self, title, message)

    def showWarning(self, title, message):
        self.messageFactory.createMessage('WarningMessageBox').show(self, title, message)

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
        motivo = self.getMotivo()
        # O Joi do servidor (`versionamento_schema.concluirMergeComPerda`) cobra
        # de 3 a 1000 caracteres, depois de tirar os espaços das pontas.
        if len(motivo) < MOTIVO_MINIMO:
            self.showError(
                'Aviso',
                'O motivo é obrigatório (pelo menos {0} caracteres): diga por que o trabalho posterior ao '
                'merge fica fora do destino. Nada foi concluído.'.format(MOTIVO_MINIMO)
            )
            return False
        if len(motivo) > MOTIVO_MAXIMO:
            self.showError(
                'Aviso',
                'O motivo tem {0} caracteres, e o servidor aceita até {1}. Nada foi concluído.'.format(
                    len(motivo), MOTIVO_MAXIMO)
            )
            return False
        return True

    @staticmethod
    def mensagemDaRecusa(erro):
        # A frase do servidor diz o que houve e termina em "Nada foi
        # alterado."; aqui vai o caminho pelas ações do painel.
        codigo = getattr(erro, 'codigo', None)
        servidor = getattr(erro, 'mensagem', None) or str(erro)
        if codigo == CODIGO_SEM_MERGE_PENDENTE:
            return (
                '{0}\n\nNo SAP Gerente: esta ação é só para a atividade presa no aviso de edições depois '
                'do merge; aqui o operador finaliza a atividade normalmente.'
            ).format(servidor)
        if codigo == CODIGO_ATIVIDADE_FORA_DE_EXECUCAO:
            return '{0}\n\nConfira o ID da atividade.'.format(servidor)
        if codigo == CODIGO_INTEGRACAO_LOTE_PELO_PORTAO:
            return '{0}\n\nA integração do lote na base fecha pelo finaliza comum.'.format(servidor)
        if codigo == CODIGO_CAMPO_PENDENTE:
            return (
                '{0}\n\nNo SAP Gerente: devolva o arquivo de campo em "Devolver campo" antes de concluir.'
            ).format(servidor)
        return mensagemErroCampo(erro)

    @staticmethod
    def textoDoAndamento(erro):
        # O 409 `integracao_em_andamento` (servidor, obra retomável 2): a
        # aplicação do merge passou de 25 s e segue no serviço. Não é erro: o
        # servidor guardou a tarefa, e o clique seguinte a confere.
        servidor = getattr(erro, 'mensagem', None) or str(erro)
        return (
            '{0}\n\nNada falhou: o ID e o motivo continuam preenchidos. O arquivo de resgate já gravado '
            'não se grava de novo.'
        ).format(servidor)

    @staticmethod
    def textoDaConfirmacao(atividadeId):
        return (
            'Concluir o merge da atividade {0} com perda?\n\n'
            'O trabalho que o merge levou já está no repositório de destino. O que foi salvo no clone '
            'DEPOIS do merge NÃO entra no destino: o servidor guarda esses eventos num arquivo de '
            'resgate, para serem refeitos numa atividade nova, e as edições capturadas que nenhum '
            'salvamento registrou SE PERDEM.\n\n'
            'O clone é encerrado e a atividade é finalizada na hora do servidor; o motivo, a perda e o '
            'arquivo de resgate ficam na auditoria.'
        ).format(atividadeId)

    @staticmethod
    def textoDoResultado(atividadeId, mensagem, dados):
        dados = dados or {}
        perda = dados.get('perda') or None
        resgate = dados.get('resgate') or None
        linhas = ['Atividade {0} finalizada: merge {1} concluído.'.format(
            dados.get('atividade_id') or atividadeId, dados.get('merge') or '?')]
        if perda:
            linhas.append(
                'Ficou fora do destino o trabalho posterior ao merge (geração {0} no merge, {1} no clone; '
                '{2} edição(ões) capturada(s) sem salvamento, perdidas).'.format(
                    perda.get('geracao_no_merge'), perda.get('geracao_atual'),
                    perda.get('edicoes_capturadas_perdidas'))
            )
        else:
            linhas.append('O clone não andou depois do merge: nada se perdeu.')
        if resgate:
            linhas.append(
                'Resgate no servidor: {0} ({1} evento(s) de {2} classe(s){3}).'.format(
                    resgate.get('arquivo'), resgate.get('eventos'), resgate.get('classes'),
                    ', TRUNCADO' if resgate.get('truncado') else '')
            )
        if mensagem:
            linhas.append(mensagem)
        return '\n'.join(linhas)

    @QtCore.pyqtSlot(bool)
    def on_okBtn_clicked(self):
        if not self.validInput():
            return
        atividadeId = int(self.activityIdLe.text())
        if not self.showQuestion('Atenção', self.textoDaConfirmacao(atividadeId)):
            return
        QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.CursorShape.WaitCursor)
        try:
            mensagem, dados = self.sap.concludeMergeWithLoss(atividadeId, self.getMotivo())
        except ErroVersionamento as e:
            QtWidgets.QApplication.restoreOverrideCursor()
            if getattr(e, 'codigo', None) == CODIGO_INTEGRACAO_EM_ANDAMENTO:
                # Andamento, não recusa: aviso, e a tela fica como está para o
                # clique seguinte.
                self.showWarning('Aviso', self.textoDoAndamento(e))
                return
            self.showError('Aviso', self.mensagemDaRecusa(e))
            return
        except Exception as e:
            QtWidgets.QApplication.restoreOverrideCursor()
            self.showError('Aviso', str(e))
            return
        QtWidgets.QApplication.restoreOverrideCursor()
        self.showInfo('Aviso', self.textoDoResultado(atividadeId, mensagem, dados))
        self.motivoTe.setPlainText('')
