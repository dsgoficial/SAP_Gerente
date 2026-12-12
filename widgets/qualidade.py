# -*- coding: utf-8 -*-
# Metadado de qualidade no SAP Gerente (SAP 3.62.0, obra de 2026-12-12: a
# qualidade sai da feição e mora no schema `qualidade` do SAP).
#
# - "Consulta da Feição": a mesma tela do SAP Operador (`modules/versionamento/
#   consulta.py`, copiada), sem os gestos: o gerente consulta, quem marca é o
#   operador na atividade dele. A feição vem da seleção na camada ativa (do
#   clone aberto só para ver ou do GeoPackage de campo) ou de classe e geocódigo
#   digitados.
# - "Regras de Qualidade por Subfase": o que a conclusão de uma atividade
#   ATESTA, por subfase e tipo de etapa (`GET` e `PUT /qualidade/regras_subfase`),
#   com os níveis de `GET /qualidade/dominios`.
# - "Qualidade do insumo" (opção da linha no "Gerenciador de Insumos"): os cinco
#   campos de qualidade do insumo (`GET` e `PUT /qualidade/insumo/:id`).

from qgis.PyQt import QtCore, QtWidgets
from qgis import utils

from SAP_Gerente.modules.sap.api.contrato import ErroVersionamento
from SAP_Gerente.widgets.versionamento import DialogoVersionamento

NAO_ATESTA = '(não atesta)'
DIMENSOES = (
    ('validacao', 'Validação'),
    ('confirmacao_geometria', 'Confirmação da geometria'),
    ('confirmacao_atributos', 'Confirmação dos atributos'),
)


class ClienteQualidade:
    # O que a tela de consulta do módulo copiado pede (`sap_get` e `sap_post`, com o
    # caminho depois de `/api`), pelas chamadas do SapHttp. A recusa vira o
    # `ServiceError` do módulo, que a tela trata (404 da feição desconhecida).

    PREFIXO = '/qualidade/'

    def __init__(self, sap):
        self.sap = sap

    def _chamar(self, metodo, caminho, corpo=None):
        from SAP_Gerente.modules.versionamento.client import ServiceError
        if not caminho.startswith(self.PREFIXO):
            raise ServiceError('Rota fora da qualidade: {0}'.format(caminho), 404)
        try:
            return self.sap._qualidade(metodo, caminho[len(self.PREFIXO):], corpo)
        except ErroVersionamento as erro:
            raise ServiceError(str(erro), erro.status or 0, code=erro.codigo)

    def sap_get(self, caminho):
        return self._chamar('get', caminho)

    def sap_post(self, caminho, corpo, method='POST'):
        return self._chamar(method.lower(), caminho, corpo)


def dominio(dados, chave):
    from SAP_Gerente.modules.versionamento import qualidade
    return qualidade.dominio(dados, chave)


class ConsultaFeicao(DialogoVersionamento):

    def __init__(self, controller, sap):
        super(ConsultaFeicao, self).__init__(controller, sap)
        self.setWindowTitle('Consulta da Feição')
        self.classeLe = self.linha('Classe:', QtWidgets.QLineEdit(self))
        self.geocodigoLe = self.linha('Geocódigo:', QtWidgets.QLineEdit(self))
        self.repoLe = self.linha('Repositório (opcional):', QtWidgets.QLineEdit(self))
        self.classeLe.setObjectName('consultaClasse')
        self.geocodigoLe.setObjectName('consultaGeocodigo')
        linha = QtWidgets.QHBoxLayout()
        self.selecaoBtn = QtWidgets.QPushButton('Usar a feição selecionada', self)
        self.selecaoBtn.setObjectName('consultaSelecao')
        self.selecaoBtn.clicked.connect(self.usarSelecao)
        self.consultarBtn = QtWidgets.QPushButton('Consultar', self)
        self.consultarBtn.setObjectName('consultaConsultar')
        self.consultarBtn.clicked.connect(self.consultar)
        linha.addWidget(self.selecaoBtn)
        linha.addWidget(self.consultarBtn)
        self.layoutPrincipal.addLayout(linha)
        self.dialogo = None

    def closeEvent(self, e):
        QtWidgets.QDialog.closeEvent(self, e)

    def usarSelecao(self):
        from SAP_Gerente.modules.versionamento import consulta
        try:
            classe, geocodigo, repo = consulta.selected_target(utils.iface.activeLayer())
        except ValueError as e:
            self.showError('Aviso', str(e))
            return None
        self.classeLe.setText(classe)
        self.geocodigoLe.setText(geocodigo)
        self.repoLe.setText(repo or '')
        return self.consultar()

    def consultar(self):
        from SAP_Gerente.modules.versionamento import consulta
        from SAP_Gerente.modules.versionamento.client import ServiceError
        classe = self.classeLe.text().strip()
        geocodigo = self.geocodigoLe.text().strip()
        if not (classe and geocodigo):
            self.showError('Aviso', 'Informe a classe e o geocódigo, ou use a feição selecionada.')
            return None
        try:
            self.dialogo = consulta.FeatureQueryDialog(
                self, ClienteQualidade(self.sap), classe, geocodigo, self.repoLe.text().strip() or None)
        except (ServiceError, ValueError) as e:
            self.showError('Aviso', str(e))
            return None
        self.dialogo.show()
        return self.dialogo


class RegrasQualidadeSubfase(DialogoVersionamento):
    # Uma linha por tipo de etapa; cada dimensão com o nível que a conclusão da
    # atividade daquela etapa atesta, ou "(não atesta)". Salvar manda a lista
    # INTEIRA da subfase (a etapa sem nenhum nível sai da lista e deixa de atestar).

    def __init__(self, controller, sap):
        super(RegrasQualidadeSubfase, self).__init__(controller, sap)
        self.setWindowTitle('Regras de Qualidade por Subfase')
        self.setMinimumWidth(760)
        self.subfasesCb = self.linha('Subfase:', QtWidgets.QComboBox(self))
        self.subfasesCb.setObjectName('regrasSubfase')
        self.tabela = QtWidgets.QTableWidget(self)
        self.tabela.setObjectName('regrasTabela')
        self.tabela.setColumnCount(1 + len(DIMENSOES))
        self.tabela.setHorizontalHeaderLabels(['Tipo de etapa'] + [rotulo for _, rotulo in DIMENSOES])
        self.tabela.horizontalHeader().setStretchLastSection(True)
        self.layoutPrincipal.addWidget(self.tabela, 1)
        self.aviso = QtWidgets.QLabel(
            'A conclusão de uma atividade desta subfase, na etapa da linha, atesta as feições das classes da subfase '
            'dentro da UT com estes níveis, menos as que o operador deixou em dúvida.', self)
        self.aviso.setWordWrap(True)
        self.layoutPrincipal.addWidget(self.aviso)
        self.salvarBtn = QtWidgets.QPushButton('Salvar', self)
        self.salvarBtn.setObjectName('regrasSalvar')
        self.salvarBtn.clicked.connect(self.salvar)
        self.layoutPrincipal.addWidget(self.salvarBtn)
        self.etapas = []
        self.dominios = {}
        self.carregar()
        self.subfasesCb.currentIndexChanged.connect(self.carregarRegras)

    def closeEvent(self, e):
        QtWidgets.QDialog.closeEvent(self, e)

    def carregar(self):
        try:
            self.dominios = self.sap.getDominiosQualidade()
        except ErroVersionamento as e:
            self.showError('Aviso', 'Domínios da qualidade não lidos: {0}'.format(e))
            self.dominios = {}
        self.etapas = [e for e in (self.sap.getStepType() or []) if isinstance(e, dict) and e.get('code') is not None]
        self.subfasesCb.clear()
        self.subfasesCb.addItem('...', None)
        vistas = set()
        subfases = sorted(self.sap.getSubphases() or [], key=lambda s: (str(s.get('fase') or ''), str(s.get('subfase') or '')))
        for subfase in subfases:
            if subfase.get('subfase_id') in vistas:
                continue
            vistas.add(subfase.get('subfase_id'))
            fase = subfase.get('fase')
            texto = '{0} - {1}'.format(fase, subfase['subfase']) if fase else subfase['subfase']
            self.subfasesCb.addItem(texto, subfase['subfase_id'])
        self.carregarRegras()

    def combo(self, chave, valor):
        cb = QtWidgets.QComboBox(self.tabela)
        cb.addItem(NAO_ATESTA, None)
        for codigo, nome in dominio(self.dominios, chave):
            cb.addItem('{0} ({1})'.format(nome, codigo), codigo)
        indice = cb.findData(valor) if valor is not None else 0
        cb.setCurrentIndex(indice if indice >= 0 else 0)
        return cb

    def carregarRegras(self, *args):
        subfaseId = self.subfasesCb.itemData(self.subfasesCb.currentIndex())
        regras = {}
        if subfaseId is not None:
            try:
                regras = {r.get('tipo_etapa_id'): r for r in self.sap.getRegrasQualidadeSubfase(subfaseId)
                          if r.get('subfase_id') in (None, subfaseId)}
            except ErroVersionamento as e:
                self.showError('Aviso', str(e))
        self.tabela.setRowCount(len(self.etapas))
        for linha, etapa in enumerate(self.etapas):
            item = QtWidgets.QTableWidgetItem(str(etapa.get('nome') or etapa['code']))
            item.setFlags(item.flags() & ~QtCore.Qt.ItemFlag.ItemIsEditable)
            item.setData(QtCore.Qt.ItemDataRole.UserRole, etapa['code'])
            self.tabela.setItem(linha, 0, item)
            regra = regras.get(etapa['code']) or {}
            for coluna, (chave, _) in enumerate(DIMENSOES, start=1):
                self.tabela.setCellWidget(linha, coluna, self.combo(chave, regra.get(chave)))
        self.tabela.resizeColumnsToContents()

    def regras(self):
        saida = []
        for linha in range(self.tabela.rowCount()):
            regra = {'tipo_etapa_id': self.tabela.item(linha, 0).data(QtCore.Qt.ItemDataRole.UserRole)}
            for coluna, (chave, _) in enumerate(DIMENSOES, start=1):
                cb = self.tabela.cellWidget(linha, coluna)
                regra[chave] = cb.itemData(cb.currentIndex())
            if any(regra[chave] is not None for chave, _ in DIMENSOES):
                saida.append(regra)
        return saida

    def salvar(self):
        subfaseId = self.subfasesCb.itemData(self.subfasesCb.currentIndex())
        if subfaseId is None:
            self.showError('Aviso', 'Escolha a subfase.')
            return None
        regras = self.regras()
        try:
            gravadas = self.sap.putRegrasQualidadeSubfase(subfaseId, regras)
        except ErroVersionamento as e:
            self.showError('Aviso', str(e))
            return None
        self.carregarRegras()
        self.showInfo('Aviso', 'Regras da subfase gravadas: {0} etapa(s) atestam.'.format(
            len(gravadas) if isinstance(gravadas, list) else len(regras)))
        return gravadas


class QualidadeInsumo(QtWidgets.QDialog):
    # Os cinco campos de qualidade do insumo; vazio grava nulo (apaga).

    CAMPOS = (
        ('acuracia_planimetrica', 'Acurácia planimétrica (m)', 'real'),
        ('acuracia_altimetrica', 'Acurácia altimétrica (m)', 'real'),
        ('escala_denominador', 'Denominador da escala', 'inteiro'),
        ('data_referencia', 'Data de referência (aaaa-mm-dd)', 'data'),
        ('fonte_descricao', 'Fonte (descrição)', 'texto'),
    )

    def __init__(self, sap, insumoId, parent=None, messageFactory=None):
        super(QualidadeInsumo, self).__init__(parent)
        from SAP_Gerente.modules.utils.factories.utilsFactory import UtilsFactory
        self.sap = sap
        self.insumoId = int(insumoId)
        self.messageFactory = messageFactory or UtilsFactory().createMessageFactory()
        self.setWindowTitle('Qualidade do insumo')
        self.setMinimumWidth(460)
        layout = QtWidgets.QVBoxLayout(self)
        self.nomeLb = QtWidgets.QLabel('', self)
        self.nomeLb.setWordWrap(True)
        layout.addWidget(self.nomeLb)
        form = QtWidgets.QFormLayout()
        layout.addLayout(form)
        self.campos = {}
        for chave, rotulo, _ in self.CAMPOS:
            le = QtWidgets.QLineEdit(self)
            le.setObjectName('qualidadeInsumo_' + chave)
            form.addRow(rotulo, le)
            self.campos[chave] = le
        botoes = QtWidgets.QDialogButtonBox(
            QtWidgets.QDialogButtonBox.StandardButton.Save | QtWidgets.QDialogButtonBox.StandardButton.Cancel, self)
        botoes.accepted.connect(self.salvar)
        botoes.rejected.connect(self.reject)
        layout.addWidget(botoes)
        self.carregar()

    def showError(self, title, message):
        self.messageFactory.createMessage('ErrorMessageBox').show(self, title, message)

    def carregar(self):
        try:
            dados = self.sap.getQualidadeInsumo(self.insumoId) or {}
        except ErroVersionamento as e:
            self.showError('Aviso', str(e))
            dados = {}
        self.nomeLb.setText('Insumo {0}{1}'.format(self.insumoId, ': ' + dados['nome'] if dados.get('nome') else ''))
        for chave, _, _ in self.CAMPOS:
            valor = dados.get(chave)
            self.campos[chave].setText('' if valor is None else str(valor)[:10] if chave == 'data_referencia' else str(valor))

    def valores(self):
        import datetime
        saida = {}
        for chave, rotulo, tipo in self.CAMPOS:
            texto = self.campos[chave].text().strip()
            if not texto:
                saida[chave] = None
                continue
            try:
                if tipo == 'real':
                    valor = float(texto.replace(',', '.'))
                    if valor < 0:
                        raise ValueError
                elif tipo == 'inteiro':
                    valor = int(texto)
                    if valor <= 0:
                        raise ValueError
                elif tipo == 'data':
                    valor = datetime.date.fromisoformat(texto).isoformat()
                else:
                    valor = texto
            except ValueError:
                raise ValueError('{0}: valor inválido ({1}).'.format(rotulo, texto))
            saida[chave] = valor
        return saida

    def salvar(self):
        try:
            self.sap.putQualidadeInsumo(self.insumoId, self.valores())
        except (ValueError, ErroVersionamento) as e:
            self.showError('Aviso', str(e))
            return None
        self.accept()
        return True
