import os
from qgis.PyQt import QtCore, uic, QtWidgets, QtGui
from qgis import gui
from SAP_Gerente.modules.utils.factories.utilsFactory import UtilsFactory
from SAP_Gerente.modules.sap.api.contrato import ErroVersionamento, mensagemErroCampo
from SAP_Gerente.modules.versionamento import evolucao


class PrepararCampo(QtWidgets.QDialog):
    # "Preparar campo" (2.5.0, substitui o "Configurar SAP Local"): leva a
    # atividade de base versionada a campo SEM banco local. O GeoPackage do clone
    # vai para a pasta escolhida com o pacote dentro (tabela `sap_campo`) e o
    # SHA-256 ao lado (`<arquivo>.sha256`); quem faz é `sapHttp.prepareFieldFile`.

    def __init__(self,
            controller,
            qgis,
            sap,
            messageFactory=UtilsFactory().createMessageFactory()
        ):
        super(PrepararCampo, self).__init__()
        uic.loadUi(self.getUiPath(), self)
        self.controller = controller
        self.qgis = qgis
        self.sap = sap
        self.messageFactory = messageFactory
        self.setWindowTitle('Preparar campo')
        self.extractFieldBtn.setIcon(QtGui.QIcon(self.getExtractIconPath()))
        self.extractFieldBtn.setIconSize(QtCore.QSize(24, 24))
        self.extractFieldBtn.setToolTip('Extrair valores mediante seleções')
        self.pastaCampoFw = gui.QgsFileWidget(self)
        self.pastaCampoFw.setStorageMode(gui.QgsFileWidget.StorageMode.GetDirectory)
        self.pastaLayout.addWidget(self.pastaCampoFw, 1)

    def getUiPath(self):
        return os.path.join(os.path.abspath(os.path.dirname(__file__)), '..', 'uis', 'prepararCampo.ui')

    def getExtractIconPath(self):
        return os.path.join(os.path.abspath(os.path.dirname(__file__)), '..', 'icons', 'extract.png')

    def getFieldFolder(self):
        return (self.pastaCampoFw.filePath() or '').strip()

    def showError(self, title, message):
        self.messageFactory.createMessage('ErrorMessageBox').show(self, title, message)

    def showInfo(self, title, message):
        self.messageFactory.createMessage('InfoMessageBox').show(self, title, message)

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

    @QtCore.pyqtSlot(bool)
    def on_okBtn_clicked(self):
        if not self.validInput():
            return
        QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.CursorShape.WaitCursor)
        try:
            preparado = self.sap.prepareFieldFile(int(self.activityIdLe.text()), self.getFieldFolder())
            QtWidgets.QApplication.restoreOverrideCursor()
            # `None` é recusa do `iniciar_modo_local`, já mostrada por `checkError`.
            if preparado is None:
                return
            # A revisão do modelo em que o arquivo sai (2.11.0): a do lote; o
            # clone do servidor fica nela até a devolução.
            revisao = evolucao.texto_campo_preparado(evolucao.revisao_do_arquivo(preparado.get('caminho'))
                                                     if preparado.get('caminho') else None)
            self.showInfo(
                'Aviso',
                'Arquivo de campo pronto: {0}\nLeve junto o {0}.sha256 (SHA-256 {1}), que o SAP Operador '
                'confere ao abrir.'.format(preparado['arquivo'], preparado['sha256']) +
                ('\n' + revisao if revisao else '')
            )
        except Exception as e:
            QtWidgets.QApplication.restoreOverrideCursor()
            mensagem = mensagemErroCampo(e) if isinstance(e, ErroVersionamento) else str(e)
            if getattr(e, 'modoLocalIniciado', False):
                # A atividade ficou em campo no servidor sem arquivo na pasta.
                # O preparo se RETOMA (decisão do chefe de 2026-12-05): o
                # arquivo novo nasce com identidade nova, sem cancelar o campo
                # nem reiniciar a atividade.
                mensagem = (
                    '{0}\n\nO modo local já foi iniciado no servidor, e a atividade está em campo sem '
                    'arquivo na pasta. Para gerar o arquivo de novo, use "Atividades em campo", selecione a '
                    'atividade {1} e "Retomar preparo": o arquivo novo nasce com identidade nova, e nenhuma '
                    'cópia anterior deste campo volta ao servidor. Não é preciso cancelar o campo nem '
                    'reiniciar a atividade.'
                ).format(mensagem, self.activityIdLe.text())
            self.showError('Aviso', mensagem)

    def validInput(self):
        try:
            int(self.activityIdLe.text())
        except Exception:
            self.showError('Aviso', 'Campo "ID da atividade" deve ser preenchido com um número!')
            return False
        # A pasta é conferida antes de qualquer chamada ao servidor: sem ela,
        # não há onde gravar o clone da atividade.
        pasta = self.getFieldFolder()
        if not (pasta and os.path.isdir(pasta)):
            self.showError('Aviso', 'Escolha a pasta onde gravar o arquivo de campo.')
            return False
        return True
