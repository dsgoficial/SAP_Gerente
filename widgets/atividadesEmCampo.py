import os
from qgis.PyQt import QtCore, QtWidgets
from qgis import gui
from SAP_Gerente.modules.utils.factories.utilsFactory import UtilsFactory
from SAP_Gerente.modules.sap.api.contrato import (
    ErroVersionamento, mensagemErroCampo, CODIGO_NAO_EM_CAMPO, CODIGO_CAMPO_JA_DEVOLVIDO
)
from SAP_Gerente.widgets.cancelarCampo import emBrasilia

# O Joi do servidor (`versionamento_schema.retomarCampo`) aceita o motivo
# ausente, ou de 3 a 1000 caracteres depois de tirar os espaços das pontas.
MOTIVO_MINIMO = 3
MOTIVO_MAXIMO = 1000

COLUNAS = ['Atividade', 'Unidade de trabalho', 'Levada a campo por', 'Em campo desde',
           'Arquivo entregue em', 'Situação']
SEM_ARQUIVO = 'SEM ARQUIVO ENTREGUE'


class AtividadesEmCampo(QtWidgets.QDialog):
    # "Atividades em campo" (decisão do chefe de 2026-12-05, contrato do
    # versionamento, seção 15): as atividades com o clone em campo, as SEM
    # arquivo entregue nesta ida primeiro (o QGIS caiu no "Preparar campo"
    # entre a marca de campo no servidor e a gravação do arquivo na pasta), e a
    # ação "Retomar preparo": o servidor zera a entrega, com evento, e o
    # arquivo novo é baixado e preparado na pasta escolhida, com identidade
    # nova; o arquivo da exportação anterior, se aparecer, é recusado na
    # devolução (`campo_substituido`). A retomada é recusada se um arquivo já
    # voltou ou se o clone já tem versão capturada (`campo_ja_devolvido`), e
    # fora de campo (`nao_em_campo`). Quem chama as rotas é `sapHttp`
    # (`listFieldActivities`, `resumeFieldFile`).

    def __init__(self,
            controller,
            qgis,
            sap,
            messageFactory=UtilsFactory().createMessageFactory()
        ):
        super(AtividadesEmCampo, self).__init__()
        self.controller = controller
        self.qgis = qgis
        self.sap = sap
        self.messageFactory = messageFactory
        self.linhas = []
        self.setWindowTitle('Atividades em campo')
        self.resize(760, 420)
        layout = QtWidgets.QVBoxLayout(self)

        self.avisoLb = QtWidgets.QLabel(self)
        self.avisoLb.setWordWrap(True)
        layout.addWidget(self.avisoLb)

        self.tabelaTw = QtWidgets.QTableWidget(0, len(COLUNAS), self)
        self.tabelaTw.setHorizontalHeaderLabels(COLUNAS)
        self.tabelaTw.setEditTriggers(QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers)
        self.tabelaTw.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectionBehavior.SelectRows)
        self.tabelaTw.setSelectionMode(QtWidgets.QAbstractItemView.SelectionMode.SingleSelection)
        self.tabelaTw.horizontalHeader().setStretchLastSection(True)
        self.tabelaTw.verticalHeader().setVisible(False)
        layout.addWidget(self.tabelaTw, 1)

        pastaLayout = QtWidgets.QHBoxLayout()
        pastaLayout.addWidget(QtWidgets.QLabel('Pasta do arquivo de campo:', self))
        self.pastaCampoFw = gui.QgsFileWidget(self)
        self.pastaCampoFw.setStorageMode(gui.QgsFileWidget.StorageMode.GetDirectory)
        pastaLayout.addWidget(self.pastaCampoFw, 1)
        layout.addLayout(pastaLayout)

        motivoLayout = QtWidgets.QHBoxLayout()
        motivoLayout.addWidget(QtWidgets.QLabel('Motivo (opcional):', self))
        self.motivoLe = QtWidgets.QLineEdit(self)
        self.motivoLe.setPlaceholderText('Por exemplo: o QGIS caiu antes de gravar o arquivo na pasta')
        motivoLayout.addWidget(self.motivoLe, 1)
        layout.addLayout(motivoLayout)

        botoes = QtWidgets.QHBoxLayout()
        self.atualizarBtn = QtWidgets.QPushButton('Atualizar', self)
        self.retomarBtn = QtWidgets.QPushButton('Retomar preparo', self)
        self.retomarBtn.setToolTip(
            'Gera de novo o arquivo de campo da atividade selecionada, que está em campo sem o arquivo na pasta.')
        botoes.addWidget(self.atualizarBtn)
        botoes.addStretch(1)
        botoes.addWidget(self.retomarBtn)
        layout.addLayout(botoes)

        self.atualizarBtn.clicked.connect(lambda: self.carregar())
        self.retomarBtn.clicked.connect(lambda: self.retomar())
        self.carregar()

    def showError(self, title, message):
        self.messageFactory.createMessage('ErrorMessageBox').show(self, title, message)

    def showInfo(self, title, message):
        self.messageFactory.createMessage('InfoMessageBox').show(self, title, message)

    def showQuestion(self, title, message):
        return self.messageFactory.createMessage('QuestionMessageBox').show(self, title, message)

    def getFieldFolder(self):
        return (self.pastaCampoFw.filePath() or '').strip()

    def getMotivo(self):
        return (self.motivoLe.text() or '').strip()

    def semArquivo(self):
        return [linha for linha in self.linhas if linha.get('sem_arquivo')]

    def carregar(self):
        try:
            self.linhas = self.sap.listFieldActivities()
        except ErroVersionamento as e:
            self.linhas = []
            self.preencher()
            self.showError('Aviso', 'Não foi possível ler as atividades em campo.\n{0}'.format(e.mensagem))
            return
        except Exception as e:
            self.linhas = []
            self.preencher()
            self.showError('Aviso', 'Não foi possível ler as atividades em campo.\n{0}'.format(e))
            return
        self.preencher()

    def preencher(self):
        self.tabelaTw.setRowCount(0)
        for linha in self.linhas:
            i = self.tabelaTw.rowCount()
            self.tabelaTw.insertRow(i)
            unidade = linha.get('unidade_trabalho') or ''
            if linha.get('unidade_trabalho_id') is not None:
                unidade = '{0} ({1})'.format(unidade, linha.get('unidade_trabalho_id')).strip()
            valores = [
                str(linha.get('atividade_id')),
                unidade,
                linha.get('em_campo_por_nome') or linha.get('em_campo_por') or '',
                emBrasilia(linha.get('em_campo_desde')),
                emBrasilia(linha.get('campo_entregue_em')) if linha.get('campo_entregue_em') else '',
                SEM_ARQUIVO if linha.get('sem_arquivo') else 'arquivo entregue',
            ]
            for j, valor in enumerate(valores):
                item = QtWidgets.QTableWidgetItem(valor)
                item.setData(QtCore.Qt.ItemDataRole.UserRole, linha.get('atividade_id'))
                self.tabelaTw.setItem(i, j, item)
        self.tabelaTw.resizeColumnsToContents()
        sem = self.semArquivo()
        if not self.linhas:
            self.avisoLb.setText('Nenhuma atividade em campo.')
        elif sem:
            self.avisoLb.setText(
                'ATENÇÃO: {0} atividade(s) em campo SEM arquivo entregue ({1}): o "Preparar campo" não '
                'terminou. Selecione a atividade, escolha a pasta e use "Retomar preparo".'.format(
                    len(sem), ', '.join(str(linha.get('atividade_id')) for linha in sem))
            )
        else:
            self.avisoLb.setText(
                '{0} atividade(s) em campo, todas com o arquivo de campo entregue.'.format(len(self.linhas)))

    def selecionada(self):
        linhas = sorted({indice.row() for indice in self.tabelaTw.selectionModel().selectedRows()})
        if len(linhas) != 1:
            return None
        atividadeId = self.tabelaTw.item(linhas[0], 0).data(QtCore.Qt.ItemDataRole.UserRole)
        for linha in self.linhas:
            if linha.get('atividade_id') == atividadeId:
                return linha
        return None

    def validInput(self, linha):
        if linha is None:
            self.showError('Aviso', 'Selecione uma atividade da lista. Nada foi retomado.')
            return False
        pasta = self.getFieldFolder()
        if not (pasta and os.path.isdir(pasta)):
            self.showError('Aviso', 'Escolha a pasta onde gravar o arquivo de campo. Nada foi retomado.')
            return False
        motivo = self.getMotivo()
        if motivo and len(motivo) < MOTIVO_MINIMO:
            self.showError(
                'Aviso',
                'O motivo, quando informado, tem pelo menos {0} caracteres. Nada foi retomado.'.format(
                    MOTIVO_MINIMO)
            )
            return False
        if len(motivo) > MOTIVO_MAXIMO:
            self.showError(
                'Aviso',
                'O motivo tem {0} caracteres, e o servidor aceita até {1}. Nada foi retomado.'.format(
                    len(motivo), MOTIVO_MAXIMO)
            )
            return False
        return True

    @staticmethod
    def mensagemDaRecusa(erro, atividadeId):
        codigo = getattr(erro, 'codigo', None)
        if codigo == CODIGO_CAMPO_JA_DEVOLVIDO:
            return (
                'O preparo do campo da atividade {0} não se retoma (campo_ja_devolvido): um arquivo de campo '
                'já voltou ao servidor, ou o clone já tem versão capturada de campo. Finalize a atividade '
                '("Devolver campo" com o arquivo devolvido). Nada foi retomado.\n{1}'
            ).format(atividadeId, erro.mensagem)
        if codigo == CODIGO_NAO_EM_CAMPO:
            return (
                'A atividade {0} não está em campo (nao_em_campo): o campo foi cancelado, ou o arquivo já '
                'voltou. Atualize a lista. Nada foi retomado.\n{1}'
            ).format(atividadeId, erro.mensagem)
        if getattr(erro, 'status', None) == 404:
            return (
                'A atividade {0} não tem clone vivo no versionamento. Nada foi retomado.\n{1}'
            ).format(atividadeId, erro.mensagem)
        return mensagemErroCampo(erro)

    def pergunta(self, linha):
        atividadeId = linha.get('atividade_id')
        if linha.get('sem_arquivo'):
            return (
                'Retomar o preparo do campo da atividade {0}?\n\nEla está em campo desde {1} e o servidor não '
                'registrou arquivo de campo entregue nesta ida. Um arquivo novo será gerado na pasta escolhida, '
                'com identidade nova; qualquer cópia anterior deste campo passa a ser recusada na devolução.'
            ).format(atividadeId, emBrasilia(linha.get('em_campo_desde')))
        return (
            'Retomar o preparo do campo da atividade {0}?\n\nATENÇÃO: o arquivo de campo desta ida JÁ FOI '
            'ENTREGUE em {1}. Se esse arquivo existe (no notebook ou na pasta), leve-o a campo e NÃO retome: '
            'retomar o invalida, e o trabalho de campo feito nele será recusado na devolução. Retome só se o '
            'arquivo não chegou à pasta.'
        ).format(atividadeId, emBrasilia(linha.get('campo_entregue_em')))

    def retomar(self):
        linha = self.selecionada()
        if not self.validInput(linha):
            return
        atividadeId = int(linha.get('atividade_id'))
        if not self.showQuestion('Atenção', self.pergunta(linha)):
            return
        QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.CursorShape.WaitCursor)
        try:
            preparado = self.sap.resumeFieldFile(atividadeId, self.getFieldFolder(), self.getMotivo() or None)
        except ErroVersionamento as e:
            QtWidgets.QApplication.restoreOverrideCursor()
            mensagem = self.mensagemDaRecusa(e, atividadeId)
            if getattr(e, 'preparoRetomado', False):
                mensagem = mensagemErroCampo(e) + self.dicaRetomado()
            self.showError('Aviso', mensagem)
            self.carregar()
            return
        except Exception as e:
            QtWidgets.QApplication.restoreOverrideCursor()
            mensagem = str(e)
            if getattr(e, 'preparoRetomado', False):
                mensagem = mensagem + self.dicaRetomado()
            self.showError('Aviso', mensagem)
            self.carregar()
            return
        QtWidgets.QApplication.restoreOverrideCursor()
        self.showInfo(
            'Aviso',
            'Preparo do campo da atividade {0} retomado. Arquivo de campo pronto: {1}\nLeve junto o {1}.sha256 '
            '(SHA-256 {2}), que o SAP Operador confere ao abrir. Cópias anteriores deste campo não voltam mais '
            'ao servidor.'.format(atividadeId, preparado['arquivo'], preparado['sha256'])
        )
        self.motivoLe.setText('')
        self.carregar()

    @staticmethod
    def dicaRetomado():
        return (
            '\n\nO preparo foi retomado no servidor, mas o arquivo de campo não ficou na pasta: a atividade '
            'continua em campo sem arquivo. Corrija o motivo acima e use "Retomar preparo" de novo.'
        )
