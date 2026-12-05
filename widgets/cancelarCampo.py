import os
from datetime import datetime, timedelta, timezone
from qgis.PyQt import QtCore, uic, QtWidgets, QtGui
from SAP_Gerente.modules.utils.factories.utilsFactory import UtilsFactory
from SAP_Gerente.modules.sap.api.contrato import ErroVersionamento, mensagemErroCampo, CODIGO_NAO_EM_CAMPO

# O Joi do servidor (`versionamento_schema.cancelarCampo`) cobra de 3 a 1000
# caracteres, depois de tirar os espaços das pontas.
MOTIVO_MINIMO = 3
MOTIVO_MAXIMO = 1000


def emBrasilia(instante):
    # O `em_campo_desde` vem em UTC (ISO 8601); a tela mostra a hora de
    # Brasília (UTC-3, sem horário de verão desde 2019).
    if not instante:
        return 'instante não informado'
    try:
        data = datetime.fromisoformat(str(instante).replace('Z', '+00:00'))
    except ValueError:
        return str(instante)
    if data.tzinfo is None:
        data = data.replace(tzinfo=timezone.utc)
    return data.astimezone(timezone(timedelta(hours=-3))).strftime('%d/%m/%Y %H:%M') + ' (Brasília)'


class CancelarCampo(QtWidgets.QDialog):
    # "Cancelar campo" (decisão do chefe de 2026-12-05, contrato do
    # versionamento, seção 15): tira a marca de campo do clone da atividade SEM
    # arquivo devolvido, quando o arquivo de campo se perdeu. O trabalho de
    # campo que não voltou se perde: o clone do servidor fica como saiu, e um
    # arquivo daquela ida que aparecer depois é recusado. Reiniciar (e soltar
    # pela zona de perigo) atividade em campo é 409 `em_campo`; depois daqui, a
    # atividade pode ser reiniciada ou finalizada com o que o servidor tem.
    # Quem chama a rota é `sapHttp.cancelFieldWork`.

    def __init__(self,
            controller,
            qgis,
            sap,
            messageFactory=UtilsFactory().createMessageFactory()
        ):
        super(CancelarCampo, self).__init__()
        uic.loadUi(self.getUiPath(), self)
        self.controller = controller
        self.qgis = qgis
        self.sap = sap
        self.messageFactory = messageFactory
        self.setWindowTitle('Cancelar campo')
        self.extractFieldBtn.setIcon(QtGui.QIcon(self.getExtractIconPath()))
        self.extractFieldBtn.setIconSize(QtCore.QSize(24, 24))
        self.extractFieldBtn.setToolTip('Extrair valores mediante seleções')

    def getUiPath(self):
        return os.path.join(os.path.abspath(os.path.dirname(__file__)), '..', 'uis', 'cancelarCampo.ui')

    def getExtractIconPath(self):
        return os.path.join(os.path.abspath(os.path.dirname(__file__)), '..', 'icons', 'extract.png')

    def getMotivo(self):
        return (self.motivoTe.toPlainText() or '').strip()

    def showError(self, title, message):
        self.messageFactory.createMessage('ErrorMessageBox').show(self, title, message)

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
        motivo = self.getMotivo()
        if len(motivo) < MOTIVO_MINIMO:
            self.showError(
                'Aviso',
                'O motivo é obrigatório (pelo menos {0} caracteres): diga por que o arquivo de campo não '
                'volta. Nada foi cancelado.'.format(MOTIVO_MINIMO)
            )
            return False
        if len(motivo) > MOTIVO_MAXIMO:
            self.showError(
                'Aviso',
                'O motivo tem {0} caracteres, e o servidor aceita até {1}. Nada foi cancelado.'.format(
                    len(motivo), MOTIVO_MAXIMO)
            )
            return False
        return True

    @staticmethod
    def mensagemDaRecusa(erro, atividadeId):
        if getattr(erro, 'codigo', None) == CODIGO_NAO_EM_CAMPO:
            return (
                'A atividade {0} não está em campo (nao_em_campo): o arquivo de campo já voltou, o campo '
                'já foi cancelado, ou a atividade não foi levada a campo. Nada foi cancelado.\n{1}'
            ).format(atividadeId, erro.mensagem)
        if getattr(erro, 'status', None) == 404:
            return (
                'A atividade {0} não tem clone vivo no versionamento, e não há campo a cancelar. Nada '
                'foi cancelado.\n{1}'
            ).format(atividadeId, erro.mensagem)
        return mensagemErroCampo(erro)

    @QtCore.pyqtSlot(bool)
    def on_okBtn_clicked(self):
        if not self.validInput():
            return
        atividadeId = int(self.activityIdLe.text())
        if not self.showQuestion(
                'Atenção',
                'Cancelar o campo da atividade {0}?\n\nO trabalho de campo que não foi devolvido ao servidor '
                'SE PERDE: o clone do servidor fica como saiu para campo, e um arquivo de campo desta ida '
                'que aparecer depois será recusado. Use só se o arquivo de campo se perdeu; se ele existe, '
                'use "Devolver campo".\n\nDepois, a atividade pode ser reiniciada ou finalizada com o que '
                'o servidor tem.'.format(atividadeId)
            ):
            return
        QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.CursorShape.WaitCursor)
        try:
            dados = self.sap.cancelFieldWork(atividadeId, self.getMotivo())
        except ErroVersionamento as e:
            QtWidgets.QApplication.restoreOverrideCursor()
            self.showError('Aviso', self.mensagemDaRecusa(e, atividadeId))
            return
        except Exception as e:
            QtWidgets.QApplication.restoreOverrideCursor()
            self.showError('Aviso', str(e))
            return
        QtWidgets.QApplication.restoreOverrideCursor()
        self.showInfo(
            'Aviso',
            'Campo da atividade {0} cancelado (estava em campo desde {1}). O clone do servidor ficou como '
            'saiu para campo, e o trabalho de campo não devolvido ficou para trás. Agora a atividade pode '
            'ser reiniciada ou finalizada.'.format(
                dados.get('atividade_id') or atividadeId, emBrasilia(dados.get('em_campo_desde')))
        )
        self.motivoTe.setPlainText('')
