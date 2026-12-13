import json, requests, socket
import hashlib
import os
import re
import sqlite3
import tempfile
import time
from SAP_Gerente.modules.sap.factories.loginSingleton import LoginSingleton
from SAP_Gerente.modules.utils.factories.utilsFactory import UtilsFactory
from SAP_Gerente.modules.sap.api.contrato import (
    CODIGO_MODELO_COM_PERDA, CODIGO_PERDA_NAO_ACEITA, CODIGO_GESTO_SEM_SUCESSORA,
    PERFIL_GERENTE, MODULO_PRODUCAO,
    naoDisponivel, emAndamento, pacoteEhBaseVersionada,
    CODIGO_CONFLITO, CODIGO_NAO_EM_CAMPO, CODIGO_EM_CAMPO, mensagemEmCampo,
    CODIGO_OPERACAO_EM_ANDAMENTO, CODIGO_RECUSA_VERSIONAMENTO,
    ACAO_FINALIZAR_COM_SERVIDOR,
    ErroVersionamento, codigoDaRecusa, versionamentoDoPacote,
    nomeArquivoCampo, pacoteParaCampo, pluginsDoCliente, FORMATOS_EXPORTACAO_CONFLITOS
)
# O contrato da tabela `sap_campo` (cópia do SAP Operador, só biblioteca padrão).
from SAP_Gerente.modules.versionamento import sapcampo
# A espera do 409 `operacao_em_andamento` com a barra de progresso (cópia do SAP
# Operador, decisão do chefe de 2026-12-06).
from SAP_Gerente.modules.versionamento import andamento
# As recusas do modelo versionado em frase de gente (cópia do SAP Operador, obra
# "o motor de versionamento versiona o modelo", fase 1).
from SAP_Gerente.modules.versionamento import evolucao

SSL_VERIFY=False

TIMEOUT = 60 * 2

# Contrato do SAP 3.0: as constantes estão em `contrato.py`.

class SapHttp:   

    def __init__(self, 
            qgis, 
            loginSingleton=LoginSingleton,
            messageFactory=UtilsFactory().createMessageFactory()
        ):
        super(SapHttp, self).__init__()
        self.qgis = qgis
        self.messageFactory = messageFactory
        self.loginView = loginSingleton.getInstance(loginCtrl=self)
        self.server = None
        self.token = None
        self.isAdmin = False
        self.perfis = {}
        self._isReAuthenticating = False
        self.session = requests.Session()
        self.session.trust_env = False
        self.session.verify = SSL_VERIFY

    def closeSession(self):
        if self.session:
            self.session.close()
            self.session = None

    def showErrorMessageBox(self, parent, title, message):
        errorMessageBox = self.messageFactory.createMessage('ErrorMessageBox')
        errorMessageBox.show(parent, title, message)

    def showInfoMessageBox(self, parent, title, message):
        infoMessageBox = self.messageFactory.createMessage('InfoMessageBox')
        infoMessageBox.show(parent, title, message)

    def showWarningMessageBox(self, parent, title, message):
        self.messageFactory.createMessage('WarningMessageBox').show(parent, title, message)

    def login(self):
        self.loginView.loadData(
            user=self.qgis.getSettingsVariable('sapmanager:user'), 
            password=self.qgis.getSettingsVariable('sapmanager:password'), 
            server=self.qgis.getSettingsVariable('sapmanager:server')
        )
        return self.loginView.showView()

    def saveLoginData(self, user, password, server):
        self.qgis.setSettingsVariable('sapmanager:user', user)
        self.qgis.setSettingsVariable('sapmanager:password', password)
        self.qgis.setSettingsVariable('sapmanager:server', server)

    def authUser(self, user, password, server):
        try:
            self.setServer(server)
            response = self.loginAdminUser(
                user, 
                password,
                self.qgis.getVersion(),
                self.qgis.getPluginsVersions()
            )
            if not response:
                return None
            
            self.setToken(response['dados']['token'])
            self.loginView.accept()
            self.saveLoginData(user, password, server)
            return True       
        except Exception as e:
            self.showErrorMessageBox(self.loginView, 'Aviso', str(e))

    def getActivityDataById(self, activityId):
        acitivityData = self.openActivity(activityId)
        return acitivityData

    def getNextActivityDataByUser(self, userId, nextActivity):
        acitivityData = self.openNextActivityByUser(userId, nextActivity)
        return acitivityData

    def _reAuth(self):
        user = self.qgis.getSettingsVariable('sapmanager:user')
        password = self.qgis.getSettingsVariable('sapmanager:password')
        if not (user and password):
            return False
        self._isReAuthenticating = True
        try:
            response = self.loginAdminUser(
                user,
                password,
                self.qgis.getVersion(),
                self.qgis.getPluginsVersions()
            )
            if not response:
                return False
            self.setToken(response['dados']['token'])
            return True
        except Exception:
            return False
        finally:
            self._isReAuthenticating = False

    def _requestWithRetry(self, method, url, **kwargs):
        headers = kwargs.get('headers', {}) or {}
        if self.getToken():
            headers['authorization'] = self.getToken()
        kwargs['headers'] = headers
        kwargs.setdefault('timeout', TIMEOUT)
        inicio = time.monotonic()
        response = getattr(self.session, method)(url, **kwargs)
        if response.status_code == 401 and not self._isReAuthenticating and self._reAuth():
            kwargs['headers']['authorization'] = self.getToken()
            response = getattr(self.session, method)(url, **kwargs)
        try:
            response = self._esperarAndamento(response, method, url, kwargs.get('data'), kwargs, inicio)
        except andamento.WaitStopped:
            # O gerente parou de esperar: a barra já avisou que a operação
            # continua no servidor e que o mesmo botão retoma. Falha já mostrada.
            return None
        if not self.checkError(response):
            return None
        return response

    def _esperarAndamento(self, response, method, url, corpo, kwargs, inicio):
        # O 409 `operacao_em_andamento` da mesma operação: o plugin repete o
        # pedido sozinho, com a barra de progresso, até a resposta final
        # (decisão do chefe de 2026-12-06, contrato do versionamento no SAP 3.0,
        # seção 20). Parar de esperar sobe `andamento.WaitStopped`, já avisado.
        if callable(corpo) or not andamento.should_wait(response, url, method):
            return response
        return andamento.wait(
            response, method, url,
            body=corpo,
            headers=lambda: dict(kwargs.get('headers') or {}, authorization=self.getToken()),
            renew_login=lambda: not self._isReAuthenticating and self._reAuth(),
            verify_ssl=SSL_VERIFY,
            timeout=kwargs.get('timeout') or TIMEOUT,
            parent=self.qgis.getMainWindow(),
            started=inicio
        )

    def httpPost(self, url, postData, headers, timeout=TIMEOUT):
        return self._requestWithRetry('post', url, data=json.dumps(postData), headers=headers, timeout=timeout)

    def httpGet(self, url):
        return self._requestWithRetry('get', url, headers={})

    def httpPut(self, url, postData=None, headers=None, timeout=TIMEOUT):
        return self._requestWithRetry('put', url, data=json.dumps(postData or {}), headers=headers or {}, timeout=timeout)

    def httpDelete(self, url, postData=None, headers=None):
        return self._requestWithRetry('delete', url, data=json.dumps(postData or {}), headers=headers or {})

    def setServer(self, server):
        self.server = "{0}/api".format(server)

    def getServer(self):
        return self.server

    def setToken(self, token):
        self.token = token

    def getToken(self):
        return self.token

    def getProductionProfiles(self):
        response = self.httpGet(
            url="{0}/gerencia_producao/habilitacao".format(self.getServer())
        )
        if response:
            return response.json()['dados']
        return [{'nome': 'Sem habilitações de produção', 'id': False}]
    
    def createProductionProfiles(self, data):
        return self._apiCreate('gerencia_producao/habilitacao', 'habilitacao', data)

    def updateProductionProfiles(self, data):
        return self._apiUpdate('gerencia_producao/habilitacao', 'habilitacao', data)

    def deleteProductionProfiles(self, data):
        return self._apiDelete('gerencia_producao/habilitacao', 'habilitacao_ids', data)

    def _usuariosDoGerente(self):
        # GET /api/usuarios é do ADMINISTRADOR no SAP 3.0. O gerente de produção
        # que não é administrador monta a lista pelas duas rotas de gerente que
        # trazem gente: quem tem habilitação (habilitacao_usuario) e quem não tem
        # (acompanhamento/usuarios_sem_perfil, só ativos). As linhas da primeira
        # não trazem `ativo` e entram como ativas.
        usuarios = {}
        for row in self._apiGet('gerencia_producao/habilitacao_usuario'):
            usuarios[row['usuario_uuid']] = row['usuario']
        for row in self._apiGet('acompanhamento/usuarios_sem_perfil'):
            usuarios[row['usuario_uuid']] = row['usuario']
        return [
            {
                'uuid': uuid,
                'nome': rotulo,
                'rotulo': rotulo,
                'ativo': True,
                'administrador': False
            }
            for uuid, rotulo in usuarios.items()
        ]

    def getUsers(self):
        # Usuário no SAP 3.0 se identifica por `uuid` (a resposta não tem `id`).
        # `rotulo` é o "posto nome de guerra" que as telas exibem.
        if self.isAdmin:
            response = self.httpGet(
                url="{0}/usuarios".format(self.getServer())
            )
            users = response.json()['dados'] if response else []
            for u in users:
                u['rotulo'] = '{0} {1}'.format(u.get('tipo_posto_grad') or '', u.get('nome_guerra') or '').strip()
        else:
            users = self._usuariosDoGerente()
        users.sort(key=lambda item: item['rotulo'])
        return users

    def getActiveUsers(self):
        return [u for u in self.getUsers() if u['ativo']]

    def loginAdminUser(self, user, password, gisVersion, pluginsVersion):
        response = self.httpPostJson(
            url="{0}/login".format(self.getServer()), 
            postData={
                "usuario" : user,
                "senha" : password,
                'plugins' : pluginsVersion,
                'qgis' : gisVersion,
                'cliente' : 'sap_fg'
            }
        )
        if not response:
            return None
        responseJson = response.json()
        if not self.validVersion(responseJson):
            raise Exception("Este plugin fala só com o SAP 3.0, e o servidor respondeu outra versão.")
        if not self.isManagerUser(responseJson):
            raise Exception("É preciso ter perfil de gerente no módulo Produção do SAP (ou ser administrador) para usar o SAP Gerente.")
        self.isAdmin = bool(responseJson['dados'].get('administrador'))
        self.perfis = responseJson['dados'].get('perfis') or {}
        return responseJson

    def validVersion(self, responseJson):
        return ('version' in responseJson and str(responseJson['version']).split('.')[0] == '3')

    def isManagerUser(self, responseJson):
        # Login do SAP 3.0 (cliente `sap_fg`): `dados.perfis` é
        # { '<nome_abrev do módulo>': perfil_id } (1 consulta, 2 operador,
        # 3 gerente). Entra o administrador global ou o gerente de `producao`.
        dados = responseJson.get('dados') or {}
        if dados.get('administrador'):
            return True
        perfis = dados.get('perfis') or {}
        return perfis.get(MODULO_PRODUCAO) == PERFIL_GERENTE

    def httpPostJson(self, url, postData, timeout=TIMEOUT):
        headers = {
            'content-type' : 'application/json'
        }
        return  self.httpPost(
            url, 
            postData,
            headers,
            timeout=timeout
        )

    def checkError(self, response):
        if response.status_code == 429:
            self.showErrorMessageBox(self.qgis.getMainWindow(), 'Aviso', 'Excesso de requisições, aguarde um momento!')
            return False
        if response.status_code == 404:
            self.showErrorMessageBox(self.qgis.getMainWindow(), 'Aviso', 'Servidor não encontrado!')
            return False
        if response.status_code == 413:
            self.showErrorMessageBox(self.qgis.getMainWindow(), 'Aviso', 'Request Entity Too Large!')
            return False
        if response.status_code == 504:
            self.showErrorMessageBox(self.qgis.getMainWindow(), 'Aviso', 'Tempo excedido!')
            return False
        if response.status_code == 401:
            self.showErrorMessageBox(self.qgis.getMainWindow(), 'Aviso', 'Sessão expirada, faça o login novamente!')
            return False
        if not response.ok:
            # 403 no SAP 3.0 é falta de PERFIL (ex.: rota do acervo para quem
            # só é gerente da produção), e a mensagem do servidor diz qual.
            try:
                corpo = response.json()
                message = corpo['message']
            except Exception:
                corpo = None
                message = 'Erro {0} do servidor.'.format(response.status_code)
            # 409 `em_campo` (reiniciar, pausar ou soltar atividade em campo,
            # decisão do chefe de 2026-12-05): a frase do servidor cita as
            # rotas, e o gerente precisa das ações do painel.
            if codigoDaRecusa(corpo) == CODIGO_EM_CAMPO:
                message = mensagemEmCampo(message)
            # As recusas do modelo versionado (`modelo_atrasado`, `modelo_com_perda`,
            # e as do serviço em `dados.codigo_servico`: `model_behind`, `open_session`,
            # `field_out`, `phase_unsupported`, ...) dizem o que houve e o que fazer.
            if isinstance(corpo, dict):
                message = evolucao.traduzir(codigoDaRecusa(corpo), message,
                                            corpo.get('dados') if isinstance(corpo.get('dados'), dict) else None)
            # A recusa do serviço (a tarefa recusada), o 409 de andamento de outra
            # operação e o lote atrás da base no modelo não são erro do plugin:
            # aviso, com a frase dele.
            if codigoDaRecusa(corpo) in (CODIGO_RECUSA_VERSIONAMENTO, CODIGO_OPERACAO_EM_ANDAMENTO,
                                         evolucao.CODIGO_ATRASADO):
                self.showWarningMessageBox(self.qgis.getMainWindow(), 'Aviso', message)
                return False
            self.showErrorMessageBox(self.qgis.getMainWindow(), 'Aviso', message)
            return False
        return True

    def httpPutJson(self, url, postData, timeout=TIMEOUT):
        headers = {
            'content-type' : 'application/json'
        }
        return  self.httpPut(
            url, 
            postData,
            headers,
            timeout=timeout
        )

    def httpDeleteJson(self, url, postData):
        headers = {
            'content-type' : 'application/json'
        }
        return  self.httpDelete(
            url,
            postData,
            headers
        )

    def _apiGet(self, endpoint):
        response = self.httpGet(url="{0}/{1}".format(self.getServer(), endpoint))
        if response:
            return response.json()['dados']
        return []

    def _apiCreate(self, endpoint, key, data, timeout=TIMEOUT):
        response = self.httpPostJson(
            url="{0}/{1}".format(self.getServer(), endpoint),
            postData={key: data},
            timeout=timeout
        )
        if response:
            return response.json()['message']
        return None

    def _apiUpdate(self, endpoint, key, data, timeout=TIMEOUT):
        response = self.httpPutJson(
            url="{0}/{1}".format(self.getServer(), endpoint),
            postData={key: data},
            timeout=timeout
        )
        if response:
            return response.json()['message']
        return None

    def _apiDelete(self, endpoint, key, ids):
        response = self.httpDeleteJson(
            url="{0}/{1}".format(self.getServer(), endpoint),
            postData={key: ids}
        )
        if response:
            return response.json()['message']
        return None

    def advanceActivityToNextStep(self, activityIds, endStep):
        response = self.httpPostJson(
            url="{0}/gerencia_producao/atividade/avancar".format(self.getServer()),
            postData={
                "atividade_ids" : activityIds,
                "concluida" : endStep
            }
        )
        if response:
            return response.json()['message']
        return None

    def createPriorityGroupActivity(self, activityIds, priority, habilitacaoId):
        # SAP 3.0: o corpo é a LISTA de atividades com UMA habilitação e UMA
        # prioridade, como na fila de uma pessoa.
        response = self.httpPostJson(
            url="{0}/gerencia_producao/fila_prioritaria_grupo".format(self.getServer()),
            postData={
                "atividade_ids" : activityIds,
                "prioridade" : int(priority),
                "habilitacao_id" : habilitacaoId
            }
        )
        if response:
            return response.json()['message']
        return None

    def fillCommentActivity(self, activityIds, commentActivity, commentWorkspace):
        response = self.httpPutJson(
            url="{0}/gerencia_producao/observacao".format(self.getServer()),
            postData={
                "atividade_ids" : activityIds,
                "observacao_atividade" : commentActivity,
                "observacao_unidade_trabalho" : commentWorkspace
            }
        )
        if response:
            return response.json()['message']
        return None

    def getCommentsByActivity(self, activityId):
        response = self.httpGet(
            url="{0}/gerencia_producao/atividade/{1}/observacao".format(self.getServer(), activityId)
        )
        return response.json()['dados']

    def openActivity(self, activityId):
        response = self.httpGet(
            url="{0}/gerencia_producao/atividade/{1}".format(self.getServer(), activityId),
        )
        if response:
            return response.json()
        return None

    #interface
    def openNextActivityByUser(self, userUuid, nextActivity):
        # SAP 3.0: a pessoa é o `uuid`, e não mais o id inteiro.
        params = '?proxima=true' if nextActivity else ''
        response = self.httpGet(
            url="{0}/gerencia_producao/atividade/usuario/{1}{2}".format(self.getServer(), userUuid, params)
        )
        if response:
            return response.json()
        return None
        
    #interface
    def lockWorkspace(self, workspacesIds):
        response = self.httpPostJson(
            url="{0}/gerencia_producao/unidade_trabalho/disponivel".format(self.getServer()),
            postData={
                "unidade_trabalho_ids" : workspacesIds,
                "disponivel" : False
            }
        )
        if response:
            return response.json()['message']
        return None

    # Pausar, reiniciar e voltar devolvem o ENVELOPE inteiro (`message` e
    # `dados`): `dados.versionamento` diz se o clone vivo das atividades
    # encerradas foi mesmo descartado no serviço. Quem chama monta o texto com
    # `contrato.mensagemComDescarte`. `None` é falha já mostrada por
    # `checkError`.
    def _apiPostEnvelope(self, endpoint, postData, timeout=TIMEOUT):
        response = self.httpPostJson(
            url="{0}/{1}".format(self.getServer(), endpoint),
            postData=postData,
            timeout=timeout
        )
        if response:
            return response.json()
        return None

    #interface
    def pauseActivity(self, workspacesIds):
        return self._apiPostEnvelope(
            'gerencia_producao/atividade/pausar',
            {'unidade_trabalho_ids': workspacesIds}
        )

    #interface
    def restartActivity(self, workspacesIds):
        return self._apiPostEnvelope(
            'gerencia_producao/atividade/reiniciar',
            {'unidade_trabalho_ids': workspacesIds}
        )
    
    #interface
    def returnActivityToPreviousStep(self, activityIds, preserveUser):
        return self._apiPostEnvelope(
            'gerencia_producao/atividade/voltar',
            {
                "atividade_ids" : activityIds,
                "manter_usuarios" : preserveUser
            }
        )

    #interface
    def setPriorityActivity(self, activityIds, priority, userUuid):
        fila = {
            "atividade_ids" : activityIds,
            "prioridade" : int(priority),
            "usuario_uuid" : userUuid
        }

        response = self.httpPostJson(
            url="{0}/gerencia_producao/fila_prioritaria".format(self.getServer()),
            postData=fila
        )
        if response:
            return response.json()['message']
        return None

     #interface
    def unlockWorkspace(self, workspacesIds):
        response = self.httpPostJson(
            url="{0}/gerencia_producao/unidade_trabalho/disponivel".format(self.getServer()),
            postData={
                "unidade_trabalho_ids" : workspacesIds,
                "disponivel" : True
            }
        )
        if response:
            return response.json()['message']
        return None

    def getStyles(self):
        return self._apiGet('producao/estilos')

    def getGroupStyles(self):
        return self._apiGet('producao/grupo_estilos')

    def createGroupStyles(self, data):
        return self._apiCreate('producao/grupo_estilos', 'grupo_estilos', data)

    def deleteGroupStyles(self, data):
        return self._apiDelete('producao/grupo_estilos', 'grupo_estilos_ids', data)

    def updateGroupStyles(self, data):
        return self._apiUpdate('producao/grupo_estilos', 'grupo_estilos', data)

    def createStyles(self, data):
        return self._apiCreate('producao/estilos', 'estilos', data)

    def updateStyles(self, data):
        return self._apiUpdate('producao/estilos', 'estilos', data)

    def deleteStyles(self, ids):
        return self._apiDelete('producao/estilos', 'estilos_ids', ids)

    def getModels(self):
        return self._apiGet('producao/modelos')

    def createModels(self, data):
        return self._apiCreate('producao/modelos', 'modelos', data)

    def updateModels(self, data):
        return self._apiUpdate('producao/modelos', 'modelos', data)

    def deleteModels(self, ids):
        return self._apiDelete('producao/modelos', 'modelos_ids', ids)

    def getRules(self):
        return self._apiGet('producao/regras')

    def createRules(self, data):
        return self._apiCreate('producao/regras', 'regras', data)

    def updateRules(self, data):
        return self._apiUpdate('producao/regras', 'regras', data)

    def deleteRules(self, ids):
        return self._apiDelete('producao/regras', 'regras_ids', ids)

    def getCamadasAcompanhamento(self, projectInProgress, lot, lotInProgress):
        # O catálogo do provedor `sapacompanhamento` (SAP 3.0, 2.5.0): a mesma
        # lista que `/gerencia_producao/view_acompanhamento` dava, com o esquema
        # e a extensão de cada camada, e SEM credencial de banco. O terceiro
        # filtro é o LOTE desde a 2.6.0 (`?lote=`, SAP 3.57.0; era `?bloco=`):
        # só as camadas de linha e de subfase daquele lote, e a camada única
        # `lote` (tipo `lotes`) de todos, que quem chama filtra pelo `id`.
        params = []
        if projectInProgress:
            params.append('em_andamento_projeto=true')
        if lotInProgress:
            params.append('em_andamento_lote=true')
        if lot:
            params.append('lote={0}'.format(int(lot['id'])))
        query_string = '?' + '&'.join(params) if params else ''
        response = self.httpGet(
            url="{0}/camadas_acompanhamento{1}".format(self.getServer(), query_string)
        )
        if response:
            return response.json()['dados']
        return {'camadas': []}

    # No SAP 3.0 o usuário é da PLATAFORMA (dgeo.usuario) e não há serviço de
    # autenticação externo: quem cria e edita conta é o administrador, na tela
    # Usuários do SAP.
    def deleteActivities(self, activityIds):
        return self._apiDelete('producao/atividades', 'atividades_ids', activityIds)
    
    def createActivities(self, data):
        response = self.httpPostJson(
            url="{0}/producao/atividades".format(self.getServer()),
            postData=data    
        )
        if response:
            return response.json()['message']
        return None

    def importLayers(self, layersImported):
        return self._apiCreate('producao/configuracao/camadas', 'camadas', layersImported)

    def getLayers(self):
        return self._apiGet('producao/configuracao/camadas')

    def getLayersProductionLines(self):
        return self._apiGet('producao/configuracao/camadas/linha_producao')

    def deleteLayers(self, layersIds):
        return self._apiDelete('producao/configuracao/camadas', 'camadas_ids', layersIds)

    def updateLayers(self, layersData):
        return self._apiUpdate('producao/configuracao/camadas', 'camadas', layersData)

    # O LOTE é do ACERVO no SAP 3.0 (acervo.lote), e se cadastra na tela do Acervo,
    # nunca aqui. O seletor vem de GET /api/gerencia_producao/lotes (desde a 3.31.0):
    # todo lote, inclusive o que ainda não tem unidade de trabalho, para quem é
    # gerente da produção, sem exigir perfil no Acervo. "Em execução" do SAP
    # 2.3.5 é "não encerrado", e o lote desativado no Acervo sai da escolha.
    def getLots(self):
        return [l for l in self.getAllLots() if emAndamento(l) and l.get('ativo', True)]

    def getAllLots(self):
        return self._apiGet('gerencia_producao/lotes')

    def getPhases(self):
        return self._apiGet('producao/fases')

    def getSubphases(self):
        return self._apiGet('producao/subfases')

    def getActiveSubphases(self):
        return self._apiGet('producao/subfases?status=ativo')

    def getSteps(self):
        return self._apiGet('producao/etapas')

    def deleteUserActivities(self, userUuid):
        # SAP 3.0: a confirmação é repetir o uuid da pessoa no corpo, e as
        # atividades FINALIZADAS não são tocadas.
        response = self.httpDeleteJson(
            url="{0}/perigo/atividades/usuario/{1}".format(self.getServer(), userUuid),
            postData={
                'confirmar': userUuid
            }
        )
        if response:
            return response.json()['message']
        return []

    def getInputTypes(self):
        return self._apiGet('producao/tipo_insumo')

    def getAllInputGroups(self):
        return self._apiGet('producao/grupo_insumo')

    def getInputGroups(self):
        return self._apiGet('producao/grupo_insumo?disponivel=true')

    def createInputGroups(self, inputGroups):
        return self._apiCreate('producao/grupo_insumo', 'grupo_insumos', inputGroups)

    def updateInputGroups(self, inputGroups):
        return self._apiUpdate('producao/grupo_insumo', 'grupo_insumos', inputGroups)

    def deleteInputGroups(self, inputGroupIds):
        return self._apiDelete('producao/grupo_insumo', 'grupo_insumos_ids', inputGroupIds)

    def getInsumos(self, grupoInsumoId=None, tipoInsumoCode=None):
        params = []
        if grupoInsumoId is not None:
            params.append('grupo_insumo_id={0}'.format(int(grupoInsumoId)))
        if tipoInsumoCode is not None:
            params.append('tipo_insumo_id={0}'.format(tipoInsumoCode))
        query = '?' + '&'.join(params) if params else ''
        return self._apiGet('producao/insumo' + query)

    def updateInsumos(self, insumos):
        return self._apiUpdate('producao/insumo', 'insumos', insumos)

    def deleteInsumos(self, insumoIds):
        return self._apiDelete('producao/insumo', 'insumo_ids', insumoIds)

    def getInsumosPorUT(self, unidadeTrabalhoId):
        return self._apiGet('producao/unidade_trabalho/insumos?unidade_trabalho_id={0}'.format(unidadeTrabalhoId))

    def deleteAssociatedInputs(self, workspacesIds, inputGroupId):
        response = self.httpDeleteJson(
            url="{0}/producao/unidade_trabalho/insumos".format(self.getServer()),
            postData={
                'unidade_trabalho_ids': workspacesIds,
                'grupo_insumo_id': inputGroupId
            }  
        )
        if response:
            return response.json()['message']
        return None

    def deleteWorkUnits(self, workspacesIds):
        return self._apiDelete('producao/unidade_trabalho', 'unidade_trabalho_ids', workspacesIds)

    def getProductionLines(self):
        def sortByName(elem):
            return elem['linha_producao']
        response = self.httpGet(
            url="{0}/producao/linha_producao".format(self.getServer())
        )
        if response:
            productionLines = response.json()['dados']
            productionLines.sort(key=sortByName)
            return productionLines
        return []

    def getActiveProductionLines(self):
        def sortByName(elem):
            return elem['linha_producao']
        response = self.httpGet(
            url="{0}/producao/linha_producao?status=ativo".format(self.getServer())
        )
        if response:
            productionLines = response.json()['dados']
            productionLines.sort(key=sortByName)
            return productionLines
        return []

    def createInputs(self, inputGroupCode, inputGroupId, inputs):
        response = self.httpPostJson(
            url="{0}/producao/insumo".format(self.getServer()),
            postData={
                'tipo_insumo_id': inputGroupCode,
                'grupo_insumo_id': inputGroupId,
                'insumos': inputs
            }
        )
        if response:
            return response.json()['message']
        return None

    def getRoutines(self):
        return self._apiGet('producao/tipo_rotina')

    def getAssociationStrategies(self):
        return self._apiGet('producao/tipo_estrategia_associacao')

    def associateInputs(self, workspacesIds, inputGroupId, associationStrategyId, defaultPath):
        response = self.httpPostJson(
            url="{0}/producao/unidade_trabalho/insumos".format(self.getServer()),
            postData={
                'unidade_trabalho_ids': workspacesIds,
                'grupo_insumo_id': inputGroupId,
                'estrategia_id': associationStrategyId,
                'caminho_padrao': defaultPath
            }   
        )
        if response:
            return response.json()['message']
        return None

    def loadWorkUnit(self, lotId, subphaseIds, workUnits):
        response = self.httpPostJson(
            url="{0}/producao/unidade_trabalho".format(self.getServer()),
            postData={
                # O id do lote chega do servidor como texto (BIGINT no JSON do
                # node-postgres), e a rota cobra número estrito.
                'lote_id': int(lotId),
                'subfase_ids': subphaseIds,
                'unidades_trabalho': workUnits
            }   
        )
        if response:
            return response.json()['message']
        return None

    def getProductionData(self):
        return self._apiGet('producao/dado_producao')

    def copyWorkUnit(self, workspacesIds, stepsIds, associateInputs):
        response = self.httpPostJson(
            url="{0}/producao/unidade_trabalho/copiar".format(self.getServer()),
            postData={
                'unidade_trabalho_ids': workspacesIds,
                'subfase_ids': stepsIds,
                'associar_insumos': associateInputs
            },
            timeout=TIMEOUT
        )
        if response:
            return response.json()['message']
        return None

    def getModelProfiles(self):
        return self._apiGet('producao/configuracao/perfil_modelo')

    def createModelProfiles(self, data):
        return self._apiCreate('producao/configuracao/perfil_modelo', 'perfis_modelo', data)

    def updateModelProfiles(self, data):
        return self._apiUpdate('producao/configuracao/perfil_modelo', 'perfis_modelo', data)

    def deleteModelProfiles(self, ids):
        return self._apiDelete('producao/configuracao/perfil_modelo', 'perfil_modelo_ids', ids)

    def getRuleProfiles(self):
        return self._apiGet('producao/configuracao/perfil_regras')

    def createRuleProfiles(self, data):
        return self._apiCreate('producao/configuracao/perfil_regras', 'perfis_regras', data)

    def updateLinhaProducao(self, data):
        return self._apiUpdate('producao/linha_producao', 'linhas_producao', data)

    def updateRuleProfiles(self, data):
        return self._apiUpdate('producao/configuracao/perfil_regras', 'perfis_regras', data)

    def deleteRuleProfiles(self, ids):
        return self._apiDelete('producao/configuracao/perfil_regras', 'perfil_regras_ids', ids)

    def getStyleProfiles(self):
        return self._apiGet('producao/configuracao/perfil_estilos')

    def createStyleProfiles(self, data):
        return self._apiCreate('producao/configuracao/perfil_estilos', 'perfis_estilos', data)

    def updateStyleProfiles(self, data):
        return self._apiUpdate('producao/configuracao/perfil_estilos', 'perfis_estilos', data)

    def deleteStyleProfiles(self, ids):
        return self._apiDelete('producao/configuracao/perfil_estilos', 'perfil_estilos_ids', ids)

    # O PROJETO é do ACERVO no SAP 3.0 (acervo.projeto), e se cadastra na tela do
    # Acervo. O seletor vem do quadro de projetos do acompanhamento (consulta em
    # `producao`), que traz todo projeto, com os nomes de campo de antes.
    # "Em execução" do SAP 2.3.5 é "não encerrado".
    def getProjects(self):
        return [p for p in self.getAllProjects() if emAndamento(p)]

    def getAllProjects(self):
        return [
            {
                'id': p['projeto_id'],
                'nome': p['projeto'],
                'descricao': p['descricao'],
                'data_inicio': p['data_inicio'],
                'data_fim': p['data_fim'],
                'status_execucao_id': p['status_execucao_id'],
                'status_execucao': p['status']
            }
            for p in self._apiGet('acompanhamento/projetos')
        ]

    def getStepType(self):
        return self._apiGet('producao/tipo_etapa')

    # Os padrões de "Criar Etapas Padrão" (`dominio.tipo_controle_qualidade`).
    # Lidos do servidor para que o padrão que ele acrescentar (por exemplo, com a
    # etapa 6 'Integração') apareça sem mudar o plugin.
    def getQualityControlTypes(self):
        return self._apiGet('producao/tipo_controle_qualidade')

    def getProfileProductionStep(self):
        return self._apiGet('gerencia_producao/habilitacao_etapa')

    def createProfileProductionStep(self, data):
        return self._apiCreate('gerencia_producao/habilitacao_etapa', 'habilitacao_etapa', data)

    def updateProfileProductionStep(self, data):
        return self._apiUpdate('gerencia_producao/habilitacao_etapa', 'habilitacao_etapa', data)

    def deleteProfileProductionStep(self, data):
        return self._apiDelete('gerencia_producao/habilitacao_etapa', 'habilitacao_etapa_ids', data)

    def getUserProfileProduction(self):
        return self._apiGet('gerencia_producao/habilitacao_usuario')

    def createUserProfileProduction(self, data):
        return self._apiCreate('gerencia_producao/habilitacao_usuario', 'habilitacao_usuario', data)

    def updateUserProfileProduction(self, data):
        return self._apiUpdate('gerencia_producao/habilitacao_usuario', 'habilitacao_usuario', data)

    def deleteUserProfileProduction(self, data):
        return self._apiDelete('gerencia_producao/habilitacao_usuario', 'habilitacao_usuario_ids', data)

    # A HABILITAÇÃO POR LOTE (2.6.0, SAP 3.57.0; era a `habilitacao_bloco`):
    # quem pode receber trabalho de qual lote na fila. A linha do GET traz
    # `{id, usuario_uuid, lote_id, usuario, lote, pit, prioridade}`; o POST
    # leva `[{usuario_uuid, lote_id}]`, o PUT `[{id, usuario_uuid, lote_id}]`
    # (a dupla pessoa e lote é única) e o DELETE os ids.
    def getUserLots(self):
        return self._apiGet('gerencia_producao/habilitacao_lote')

    def createUserLotProduction(self, data):
        return self._apiCreate('gerencia_producao/habilitacao_lote', 'habilitacao_lote', data)

    def updateUserLotProduction(self, data):
        return self._apiUpdate('gerencia_producao/habilitacao_lote', 'habilitacao_lote', data)

    def deleteUserLotProduction(self, data):
        return self._apiDelete('gerencia_producao/habilitacao_lote', 'habilitacao_lote_ids', data)

    # A PRIORIDADE DO LOTE NA FILA (2.6.0, SAP 3.57.0; era a do bloco): a
    # primeira chave da distribuição, menor sai primeiro. O GET lista os lotes
    # com produção (`{lote_id, lote, pit, status_execucao_id, status_execucao,
    # prioridade, ...}`, `prioridade` nula no lote sem linha, que vai para o
    # fim da fila), com `status=execucao` só os não encerrados; o PUT grava
    # `[{lote_id, prioridade}]` (cria a linha que falta) e o DELETE devolve os
    # lotes ao fim da fila.
    def getPrioridadeLotes(self, emExecucao=True):
        return self._apiGet('producao/prioridade_lote{0}'.format('?status=execucao' if emExecucao else ''))

    def updatePrioridadeLotes(self, data):
        return self._apiUpdate('producao/prioridade_lote', 'prioridades', data)

    def deletePrioridadeLotes(self, loteIds):
        return self._apiDelete('producao/prioridade_lote', 'lote_ids', loteIds)

    def createMenus(self, data):
        return self._apiCreate('producao/menus', 'menus', data)

    def updateMenus(self, data):
        return self._apiUpdate('producao/menus', 'menus', data)

    def deleteMenus(self, data):
        return self._apiDelete('producao/menus', 'menus_ids', data)

    def getMenus(self):
        return self._apiGet('producao/menus')

    def getMenuProfiles(self):
        return self._apiGet('producao/configuracao/perfil_menu')

    def createMenuProfiles(self, data):
        return self._apiCreate('producao/configuracao/perfil_menu', 'perfis_menu', data)

    def updateMenuProfiles(self, data):
        return self._apiUpdate('producao/configuracao/perfil_menu', 'perfis_menu', data)

    def deleteMenuProfiles(self, data):
        return self._apiDelete('producao/configuracao/perfil_menu', 'perfil_menu_ids', data)

    def createAllActivities(self, data):
        # O lote como número: ver loadWorkUnit.
        data = dict(data, lote_id=int(data['lote_id']))
        response = self.httpPostJson(
            url="{0}/producao/atividades/todas".format(self.getServer()),
            postData=data,
            timeout=TIMEOUT
        )
        if response:
            return response.json()['message']
        return None

    def createDefaultStep(self, padraoCq, phaseId, lotId):
        response = self.httpPostJson(
            url="{0}/producao/etapas/padrao".format(self.getServer()),
            postData={
                'tipo_controle_qualidade_id': padraoCq,
                'fase_id': phaseId,
                'lote_id': lotId,
            },
            timeout=TIMEOUT
        )
        if response:
            return response.json()['message']
        return None

    def deleteWorkUnitActivities(self, workUnitIds):
        return self._apiDelete('producao/unidade_trabalho/atividades', 'unidade_trabalho_ids', workUnitIds)

    # Projeto e lote do ACERVO: POST e PUT recebem UM objeto por vez (e não
    # uma lista sob uma chave), por isso o laço. A rota cobra perfil no módulo
    # Acervo (operador para criar e editar, gerente para apagar).
    def createProductionData(self, data):
        return self._apiCreate('producao/dado_producao', 'dado_producao', data)

    def deleteProductionData(self, data):
        return self._apiDelete('producao/dado_producao', 'dado_producao_ids', data)

    def updateProductionData(self, data):
        return self._apiUpdate('producao/dado_producao', 'dado_producao', data)

    def createLotInputs(self, data):
        # `POST /producao/lote/insumos {lote_id, subfase_ids, grupo_insumo_id,
        # estrategia_id, caminho_padrao}` (2.6.0, SAP 3.57.0; era a de bloco):
        # associa o grupo de insumo às UTs do lote nas subfases escolhidas.
        response = self.httpPostJson(
            url="{0}/producao/lote/insumos".format(self.getServer()),
            postData=data
        )
        if response:
            return response.json()['message']
        return None

    def getQgisVersion(self):
        return self._apiGet('gerencia_producao/versao_qgis')

    def updateQgisVersion(self, data):
        response = self.httpPutJson(
            url="{0}/gerencia_producao/versao_qgis".format(self.getServer()),
            postData=data
        )
        if response:
            return response.json()['message']
        return None

    def getProfileFinalization(self):
        return self._apiGet('producao/configuracao/perfil_requisito_finalizacao')

    def updateProfileFinalization(self, data):
        return self._apiUpdate('producao/configuracao/perfil_requisito_finalizacao', 'perfis_requisito', data)

    def createProfileFinalization(self, data):
        return self._apiCreate('producao/configuracao/perfil_requisito_finalizacao', 'perfis_requisito', data)

    def deleteProfileFinalization(self, data):
        return self._apiDelete('producao/configuracao/perfil_requisito_finalizacao', 'perfil_requisito_ids', data)

    def getAlias(self):
        return self._apiGet('producao/alias')

    def updateAlias(self, data):
        return self._apiUpdate('producao/alias', 'alias', data)

    def createAlias(self, data):
        return self._apiCreate('producao/alias', 'alias', data)

    def deleteAlias(self, data):
        return self._apiDelete('producao/alias', 'alias_ids', data)

    def getAliasProfile(self):
        return self._apiGet('producao/configuracao/perfil_alias')

    def updateAliasProfile(self, data):
        return self._apiUpdate('producao/configuracao/perfil_alias', 'perfis_alias', data)

    def createAliasProfile(self, data):
        return self._apiCreate('producao/configuracao/perfil_alias', 'perfis_alias', data)

    def deleteAliasProfile(self, data):
        return self._apiDelete('producao/configuracao/perfil_alias', 'perfis_alias_ids', data)

    def getPlugins(self, cliente=None):
        # Os plugins exigidos no login, por cliente (`cliente` em cada linha;
        # contrato.pluginsDoCliente). O filtro é aqui, e não na consulta, para
        # a lista sair certa também do servidor que ainda não filtra.
        plugins = self._apiGet('gerencia_producao/plugins')
        return pluginsDoCliente(plugins, cliente) if cliente else plugins

    def updatePlugins(self, data):
        return self._apiUpdate('gerencia_producao/plugins', 'plugins', data)

    def createPlugins(self, data):
        return self._apiCreate('gerencia_producao/plugins', 'plugins', data)

    def deletePlugins(self, data):
        return self._apiDelete('gerencia_producao/plugins', 'plugins_ids', data)

    def getShortcuts(self):
        return self._apiGet('gerencia_producao/atalhos')

    def updateShortcuts(self, data):
        return self._apiUpdate('gerencia_producao/atalhos', 'atalhos', data)

    def createShortcuts(self, data):
        return self._apiCreate('gerencia_producao/atalhos', 'atalhos', data)

    def deleteShortcuts(self, data):
        return self._apiDelete('gerencia_producao/atalhos', 'atalhos_ids', data)

    def getStatusDomain(self):
        return self._apiGet('producao/status')

    def getShowTypes(self):
        return self._apiGet('producao/tipo_exibicao')

    def getLineages(self):
        return self._apiGet('producao/configuracao/perfil_linhagem')

    def updateLineages(self, data):
        return self._apiUpdate('producao/configuracao/perfil_linhagem', 'perfis_linhagem', data)

    def createLineages(self, data):
        return self._apiCreate('producao/configuracao/perfil_linhagem', 'perfis_linhagem', data)

    def deleteLineages(self, data):
        return self._apiDelete('producao/configuracao/perfil_linhagem', 'perfil_linhagem_ids', data)

    def getProblemActivity(self):
        return self._apiGet('gerencia_producao/problema_atividade')

    def updateProblemActivity(self, data):
        return self._apiUpdate('gerencia_producao/problema_atividade', 'problema_atividade', data)

    def getThemes(self):
        return self._apiGet('producao/temas')

    def updateThemes(self, data):
        return self._apiUpdate('producao/temas', 'temas', data)

    def createThemes(self, data):
        return self._apiCreate('producao/temas', 'temas', data)

    def deleteThemes(self, data):
        return self._apiDelete('producao/temas', 'temas_ids', data)

    def getThemesProfile(self):
        return self._apiGet('producao/configuracao/perfil_temas')

    def updateThemesProfile(self, data):
        return self._apiUpdate('producao/configuracao/perfil_temas', 'perfis_temas', data)

    def createThemesProfile(self, data):
        return self._apiCreate('producao/configuracao/perfil_temas', 'perfis_temas', data)

    def deleteThemesProfile(self, data):
        return self._apiDelete('producao/configuracao/perfil_temas', 'perfil_temas_ids', data)

    def getHiddenColumns(self):
        return self._apiGet('producao/colunas_ocultas')

    def updateHiddenColumns(self, data):
        return self._apiUpdate('producao/colunas_ocultas', 'colunas_ocultas', data)

    def createHiddenColumns(self, data):
        return self._apiCreate('producao/colunas_ocultas', 'colunas_ocultas', data)

    def deleteHiddenColumns(self, data):
        return self._apiDelete('producao/colunas_ocultas', 'colunas_ocultas_ids', data)

    def getHiddenColumnsProfile(self):
        return self._apiGet('producao/configuracao/perfil_colunas_ocultas')

    def updateHiddenColumnsProfile(self, data):
        return self._apiUpdate('producao/configuracao/perfil_colunas_ocultas', 'perfis_colunas_ocultas', data)

    def createHiddenColumnsProfile(self, data):
        return self._apiCreate('producao/configuracao/perfil_colunas_ocultas', 'perfis_colunas_ocultas', data)

    def deleteHiddenColumnsProfile(self, data):
        return self._apiDelete('producao/configuracao/perfil_colunas_ocultas', 'perfil_colunas_ocultas_ids', data)

    def getRunningActivities(self):
        return self._apiGet('acompanhamento/atividades_em_execucao')

    def reshapeUT(self, workspacesId, reshapeGeom):
        response = self.httpPutJson(
            url="{0}/producao/unidade_trabalho/reshape".format(self.getServer()),
            postData={
                'unidade_trabalho_id': workspacesId,
                'reshape_geom': reshapeGeom
            },
            timeout=TIMEOUT
        )
        if response:
            return response.json()['message']
        return None

    def cutUT(self, workspacesId, cutGeoms):
        response = self.httpPutJson(
            url="{0}/producao/unidade_trabalho/cut".format(self.getServer()),
            postData={
                'unidade_trabalho_id': workspacesId,
                'cut_geoms': cutGeoms
            },
            timeout=TIMEOUT
        )
        if response:
            return response.json()['message']
        return None

    def mergeUT(self, workspacesIds, mergeGeom):
        response = self.httpPutJson(
            url="{0}/producao/unidade_trabalho/merge".format(self.getServer()),
            postData={
                'unidade_trabalho_ids': workspacesIds,
                'merge_geom': mergeGeom
            },
            timeout=TIMEOUT
        )
        if response:
            return response.json()['message']
        return None

    def startLocalMode(self, activityId):
        # SAP 3.0: a atividade é iniciada em nome de quem chama (o gerente); quem
        # executou de fato vai no `finalizar_modo_local`.
        response = self.httpPutJson(
            url="{0}/gerencia_producao/iniciar_modo_local".format(self.getServer()),
            postData={
                'atividade_id': activityId
            },
            timeout=TIMEOUT
        )
        if response:
            return response.json()['message']
        return None

    # --- Campo da base versionada sem banco local (2.5.0) ----------------------
    #
    # O pacote da atividade vai DENTRO do GeoPackage de campo, na tabela
    # `sap_campo`, e o SHA-256 do arquivo pronto, ao lado (`<arquivo>.sha256`).
    # O contrato da tabela está num lugar só, `modules/versionamento/sapcampo.py`,
    # cópia do SAP Operador (decisão do chefe da DGEO, 2026-12-03).

    @staticmethod
    def _molduraEm4326(geom):
        # A geometria da unidade de trabalho do pacote (EWKT, `SRID=4674;...`) em
        # WKT no EPSG:4326, como a coluna `geom` do antigo `public.sap_local`
        # (`ST_Transform(..., 4326)`), agora pela transformação do QGIS.
        from qgis.core import (
            Qgis, QgsCoordinateReferenceSystem, QgsCoordinateTransform, QgsCsException, QgsGeometry, QgsProject
        )
        texto = str(geom or '').strip()
        srid = 4326
        wkt = texto
        if texto.upper().startswith('SRID='):
            cabecalho, _, wkt = texto.partition(';')
            try:
                srid = int(cabecalho.split('=', 1)[1])
            except ValueError:
                raise Exception('A geometria da unidade de trabalho tem um SRID ilegível ({0}).'.format(cabecalho))
        geometria = QgsGeometry.fromWkt(wkt)
        if geometria is None or geometria.isNull() or geometria.isEmpty():
            raise Exception('A atividade não trouxe a geometria da unidade de trabalho (moldura) legível.')
        if srid != 4326:
            transformacao = QgsCoordinateTransform(
                QgsCoordinateReferenceSystem('EPSG:{0}'.format(srid)),
                QgsCoordinateReferenceSystem('EPSG:4326'),
                QgsProject.instance()
            )
            try:
                resultado = geometria.transform(transformacao)
            except QgsCsException as e:
                raise Exception('A moldura não passa do EPSG:{0} para o EPSG:4326: {1}'.format(srid, e))
            if resultado != Qgis.GeometryOperationResult.Success:
                raise Exception('A moldura não passa do EPSG:{0} para o EPSG:4326 ({1}).'.format(srid, resultado))
        return geometria.asWkt()

    @staticmethod
    def _conferirPasta(pasta, nada='Nada foi iniciado.'):
        # A pasta do arquivo de campo aceita gravação: conferido ANTES do
        # `iniciar_modo_local` (e da retomada), que muda o servidor.
        if not (pasta and os.path.isdir(pasta)):
            raise Exception('Escolha a pasta onde gravar o arquivo de campo. {0}'.format(nada))
        try:
            descritor, teste = tempfile.mkstemp(prefix='.sap_campo_', dir=pasta)
            os.close(descritor)
            os.remove(teste)
        except OSError as e:
            raise Exception('A pasta do arquivo de campo não aceita gravação ({0}). {1}'.format(e, nada))

    def _conferirParaCampo(self, activityId, folder, nada):
        # As conferências que vêm ANTES de mudar o servidor (o
        # `iniciar_modo_local` do preparo, a retomada): a pasta, a base
        # versionada e a moldura. Devolve a moldura em 4326 e o pacote.
        self._conferirPasta(folder, nada)
        activityData = self.getActivityDataById(activityId)
        if not pacoteEhBaseVersionada(activityData):
            raise Exception(
                'O dado de produção da atividade {0} não é uma base versionada, e o SAP '
                'Gerente só leva a campo atividade de base versionada. {1}'.format(activityId, nada)
            )
        atividade = ((activityData or {}).get('dados') or {}).get('atividade') or {}
        try:
            moldura = self._molduraEm4326(atividade.get('geom'))
        except Exception as e:
            raise Exception('{0} {1}'.format(e, nada))
        return moldura, activityData

    def _baixarEGravarCampo(self, activityId, folder, moldura, marca):
        # Depois de o servidor pôr a atividade em campo (ou de retomar o
        # preparo): o pacote relido (só então ele tem o `repo_id` do clone), o
        # download, a `sap_campo` gravada no arquivo e SÓ ENTÃO o SHA-256, que o
        # SAP Operador confere, gravado ao lado. Devolve `{arquivo, caminho,
        # sha256}`. A falha sai com o atributo `marca` verdadeiro, e não deixa
        # arquivo pela metade na pasta.
        caminho = None
        try:
            activityData = self.getActivityDataById(activityId)
            versionamento = versionamentoDoPacote(activityData)
            if versionamento is None:
                raise Exception('O pacote da atividade não trouxe a seção "versionamento".')
            nome, _ = self.downloadFieldFile(activityId, folder, versionamento.get('repo_id'))
            caminho = os.path.join(folder, nome)
            pacote = pacoteParaCampo(activityData, nome)
            sapcampo.criar(caminho, activityId, pacote, moldura)
            sha256 = sapcampo.sha256(caminho)
            sapcampo.gravarSha256(caminho, sha256)
            # Prova da escrita: o que o SAP Operador vai ler, relido do arquivo.
            relido = sapcampo.ler(caminho)
            relidoRepo = (versionamentoDoPacote(relido['pacote']) or {}).get('repo_id')
            if (
                    relido['atividade_id'] != int(activityId)
                    or relidoRepo != versionamento.get('repo_id')
                    or sapcampo.lerSha256(caminho) != sha256
                    or sapcampo.sha256(caminho) != sha256
                ):
                raise Exception(
                    'O arquivo de campo {0} não ficou como gravado (atividade {1}, repositório {2}).'.format(
                        nome, relido['atividade_id'], relidoRepo)
                )
            return {'arquivo': nome, 'caminho': caminho, 'sha256': sha256}
        except Exception as e:
            # O arquivo baixado nesta chamada ainda não tem edição de campo: não
            # fica pela metade na pasta (sem a `sap_campo` ou sem o `.sha256`).
            if caminho:
                for resto in (caminho, sapcampo.caminhoSha256(caminho), caminho + '-wal', caminho + '-shm'):
                    try:
                        if os.path.exists(resto):
                            os.remove(resto)
                    except OSError:
                        pass
                # O download terminou, e o servidor o registrou como entregue;
                # o arquivo saiu da pasta. A entrega se zera aqui (com evento),
                # para a lista "Atividades em campo" dizer "sem arquivo" e a
                # retomada não avisar de um arquivo que não existe. Sem
                # garantia: se falhar, a lista diz "entregue" e a retomada
                # pergunta com o aviso mais forte.
                try:
                    motivo = 'O SAP Gerente baixou o arquivo de campo e não o gravou na pasta: {0}'.format(e)
                    self.resumeFieldWork(activityId, motivo[:1000])
                except Exception:
                    pass
            setattr(e, marca, True)
            raise

    def prepareFieldFile(self, activityId, folder):
        # "Preparar campo" (substitui o "Configurar SAP Local"). As conferências
        # vêm ANTES do `iniciar_modo_local`, que muda o servidor: a pasta, a base
        # versionada e a moldura. Depois dele, `_baixarEGravarCampo`.
        # Devolve `{arquivo, caminho, sha256}`, ou None quando o servidor recusou
        # o `iniciar_modo_local` (a recusa já foi mostrada por `checkError`).
        # Falha depois do `iniciar_modo_local` sai com `modoLocalIniciado`: a
        # atividade ficou em campo sem arquivo, e o caminho é retomar o preparo
        # ("Atividades em campo").
        moldura, _ = self._conferirParaCampo(activityId, folder, 'Nada foi iniciado.')
        if self.startLocalMode(activityId) is None:
            return None
        return self._baixarEGravarCampo(activityId, folder, moldura, 'modoLocalIniciado')

    def resumeFieldFile(self, activityId, folder, motivo=None):
        # "Retomar preparo" (decisão do chefe de 2026-12-05, contrato do
        # versionamento, seção 15): a atividade está em campo sem o arquivo na
        # pasta (o QGIS caiu no "Preparar campo"). As conferências do preparo
        # vêm ANTES da retomada, que muda o servidor, e mais uma: o arquivo do
        # clone não pode já estar na pasta, porque o arquivo que existe é
        # levado a campo, e a retomada o invalidaria. Depois da retomada, o
        # download é uma exportação nova (identidade nova), e o arquivo da
        # anterior passa a ser recusado na devolução (`campo_substituido`).
        # Devolve `{arquivo, caminho, sha256, retomada}`; a falha depois da
        # retomada sai com `preparoRetomado` (a atividade segue em campo sem
        # arquivo, e se retoma de novo). As recusas da retomada sobem como
        # `ErroVersionamento`.
        nada = 'Nada foi retomado.'
        moldura, activityData = self._conferirParaCampo(activityId, folder, nada)
        repoId = (versionamentoDoPacote(activityData) or {}).get('repo_id')
        if repoId:
            existente = os.path.join(folder, nomeArquivoCampo(None, repoId))
            if os.path.exists(existente):
                raise Exception(
                    'Já existe o arquivo {0} na pasta escolhida: pode ser o arquivo de campo desta atividade, '
                    'e retomar o preparo o invalidaria. Se ele está inteiro (com o {0}.sha256), leve-o a campo '
                    'e não retome; se não, mova-o para outra pasta e retome. {1}'.format(
                        os.path.basename(existente), nada)
                )
        retomada = self.resumeFieldWork(activityId, motivo)
        preparado = self._baixarEGravarCampo(activityId, folder, moldura, 'preparoRetomado')
        preparado['retomada'] = retomada
        return preparado

    def listFieldActivities(self):
        # `GET /api/versionamento/campo/atividades` (gerente, decisão do chefe
        # de 2026-12-05): as atividades em campo, as sem arquivo entregue nesta
        # ida primeiro (`sem_arquivo`). A recusa sobe como `ErroVersionamento`.
        response = self._requestSemCaixa('get', '{0}/versionamento/campo/atividades'.format(self.getServer()))
        try:
            if not response.ok:
                raise self._erroDaResposta(response)
            corpo = response.json()
        finally:
            response.close()
        dados = corpo.get('dados') if isinstance(corpo, dict) else None
        return dados if isinstance(dados, list) else []

    def resumeFieldWork(self, activityId, motivo=None):
        # `POST .../campo/retomar` (gerente, `{motivo}` opcional, de 3 a 1000
        # caracteres no Joi): zera a entrega do arquivo de campo, com evento, e
        # libera o download seguinte. As recusas (404 sem clone vivo, 409
        # `campo_ja_devolvido` e `nao_em_campo`) sobem como
        # `ErroVersionamento`. Devolve `dados`: `{atividade_id,
        # repositorio_id, repo_id, em_campo_desde, entregue_em_anterior,
        # identidade_anterior}`.
        corpo = {'motivo': motivo} if motivo else {}
        response = self._requestSemCaixa(
            'post',
            '{0}/retomar'.format(self._campoUrl(activityId)),
            corpo=json.dumps(corpo),
            headers={'content-type': 'application/json'}
        )
        try:
            if not response.ok:
                raise self._erroDaResposta(response)
            resposta = response.json()
        finally:
            response.close()
        dados = resposta.get('dados') if isinstance(resposta, dict) else None
        return dados if isinstance(dados, dict) else {}

    def returnFieldFile(self, path, resolveConflict=None, aceitarPerda=None):
        # "Devolver campo" (substitui o "Finalizar SAP Local"): tudo vem do
        # arquivo. O controle da `sap_campo` (início, fim, nome e UUID de quem
        # executou) tem de estar preenchido e válido ANTES de qualquer chamada ao
        # servidor. Depois o arquivo volta ao servidor e SÓ ENTÃO se chama
        # `finalizar_modo_local`. `resolveConflict(erro, pacote)` abre a
        # resolução do 409 de conflito e diz se vale finalizar de novo; sem ela,
        # ou recusada, o 409 sobe como `ErroVersionamento`.
        nome = os.path.basename(path or '')
        if not (path and os.path.isfile(path)):
            raise Exception('Escolha o arquivo de campo (GeoPackage) a devolver. Nada foi enviado.')
        porGravar = self._camadasComEdicaoPorGravar(path)
        if porGravar:
            raise ErroVersionamento(
                'O arquivo de campo {0} está aberto no QGIS com edição ainda não gravada (camada {1}). Salve '
                'ou descarte a edição, feche as camadas desse arquivo e use "Devolver campo" de novo. Nada foi '
                'enviado ao servidor.'.format(nome, ', '.join(porGravar))
            )
        # O que o QGIS editou e não passou pelo checkpoint está no `-wal`: sem
        # consolidar, nem a `sap_campo` lida nem o arquivo que sobe levam essas
        # edições.
        self._consolidarWal(path, nome)
        try:
            registro = sapcampo.ler(path)
        except sapcampo.SapCampoError as e:
            raise ErroVersionamento('{0} Nada foi enviado ao servidor.'.format(e))
        faltas = sapcampo.faltasDoControle(registro)
        if faltas:
            raise ErroVersionamento(
                'O controle do arquivo de campo {0} não está pronto para a devolução: {1}. Preencha o quadro '
                '"Controle" no SAP Operador e use "Devolver campo" de novo. Nada foi enviado ao '
                'servidor.'.format(nome, '; '.join(faltas))
            )
        pacote = registro['pacote']
        atividadePacote = ((pacote.get('dados') or {}).get('atividade') or {}).get('id')
        if not pacoteEhBaseVersionada(pacote) or atividadePacote != registro['atividade_id']:
            raise ErroVersionamento(
                'O pacote da sap_campo do arquivo {0} não é de base versionada da atividade {1}. Nada foi '
                'enviado ao servidor.'.format(nome, registro['atividade_id'])
            )
        corpo = sapcampo.corpoDaFinalizacao(registro)
        # A revisão do modelo em que o arquivo saiu (2.11.0, obra "o motor de
        # versionamento versiona o modelo"), lida antes da subida; a do lote vem
        # na resposta da devolução (`dados.modelo`, SAP 3.63.0).
        revisaoArquivo = evolucao.revisao_do_arquivo(path)
        # 2.14.0 (fase 4): a classe dos gestos conferida contra o modelo do lote ANTES de
        # qualquer envio (o arquivo pode ter ido a campo antes de uma revisão).
        classesDosGestos = self._classesDosGestosDeCampo(path, registro)
        self.ultimoModeloCampo = None
        self._returnFieldFile(path, registro)
        # Gestos de qualidade do campo (2.10.0): entre a subida e a finalização.
        self._enviarGestosDeCampo(path, registro, classesDosGestos)
        perda = {}
        while True:
            try:
                mensagem = self.finishLocalModeVersioned(corpo)
                frase = evolucao.texto_campo_devolvido(revisaoArquivo, self.ultimoModeloCampo)
                return '{0}\n{1}'.format(mensagem, frase) if mensagem and frase else (mensagem or frase)
            except ErroVersionamento as erro:
                if (
                        erro.codigo == CODIGO_CONFLITO
                        and resolveConflict
                        and resolveConflict(erro, pacote)
                    ):
                    continue
                if self._aceiteDaPerda(erro, corpo, aceitarPerda, 'Devolver campo', perda):
                    continue
                raise

    @staticmethod
    def _gravarMarca(caminho, nome, sha256, identidade, divergente=None):
        # As marcas da devolução aceita vão para a `sap_campo` DEPOIS da subida,
        # e mudam os bytes do arquivo. Por isso a finalização repetida NÃO sobe
        # o arquivo marcado de novo (o serviço o recusaria com
        # `campo_ja_devolvido`: depois de uma devolução, só o mesmo arquivo, byte
        # a byte, é aceito de novo, decisão do chefe de 2026-12-05): ela confere
        # a identidade do repositório (`dsg_meta.repo_id` e `dsg_seq.last`, que a
        # gravação na `sap_campo` não muda), nunca os bytes. O serviço não
        # compara a `sap_campo` (ela não casa com `dsg_*`, `v_*` nem `*_dsg_*`,
        # `field_file.rs`).
        try:
            sapcampo.gravarEnvio(
                caminho, sha256,
                identidade['repo_id'] if identidade else None,
                identidade['seq'] if identidade else None,
                divergente
            )
        except sapcampo.SapCampoError as e:
            raise ErroVersionamento(
                'O servidor recebeu o arquivo de campo {0}, mas a marca da devolução não foi gravada nele ({1}). '
                'A atividade não foi finalizada: use "Devolver campo" de novo, e o arquivo será conferido com o '
                'clone no servidor antes de finalizar.'.format(nome, e)
            )

    def _returnFieldFile(self, caminho, registro):
        pacote = registro['pacote']
        versionamento = versionamentoDoPacote(pacote) or {}
        nome = os.path.basename(caminho)
        # A identidade lida antes do SHA-256: ler o arquivo pelo SQLite não pode
        # mudar os bytes que sobem depois.
        identidade = self._identidadeCampo(caminho)
        # O SHA-256 é o do arquivo que sobe, calculado agora. O `.sha256` ao lado
        # é o do "Preparar campo" e não confere depois de o QGIS abrir o arquivo
        # (abrir já muda os bytes, e o quadro "Controle" grava na `sap_campo`).
        sha256 = self._sha256(caminho)
        # Uma devolução anterior que o servidor não confirmou por inteiro: a
        # devolução para sempre com o mesmo motivo, nunca calada.
        if registro.get('enviado_divergente'):
            raise ErroVersionamento(registro['enviado_divergente'])
        # Já devolvido (a marca grava depois da subida, então os bytes nunca são
        # os que subiram): vale a identidade do repositório, não os bytes. Sem
        # edição capturada depois da devolução, o servidor tem tudo e só a
        # finalização se repete; com edição nova, para com o motivo.
        if registro.get('enviado_sha256') and registro.get('enviado_seq') is not None:
            self._conferirJaDevolvido(nome, registro, identidade)
            return
        repoId = versionamento.get('repo_id')
        if identidade and repoId and identidade['repo_id'] != repoId:
            raise ErroVersionamento(
                'O arquivo de campo {0} é do repositório {1}, e esta atividade é do repositório {2}. '
                'Nada foi enviado nem finalizado.'.format(nome, identidade['repo_id'], repoId)
            )
        try:
            resposta = self.uploadFieldFile(registro['atividade_id'], caminho)
        except ErroVersionamento as erro:
            # `campo_ja_devolvido` (decisão do chefe de 2026-12-05): o servidor
            # já recebeu OUTRO arquivo desta ida, e o primeiro vale. Para aqui,
            # sem conferir geração nem finalizar (a conferência pela geração
            # passava com outro notebook de mesma contagem); a mensagem é a de
            # `contrato.mensagemErroCampo`. O mesmo arquivo de novo o servidor
            # aceita como foi (200), e a devolução segue abaixo.
            if erro.codigo != CODIGO_NAO_EM_CAMPO:
                raise
            # `nao_em_campo`: o clone saiu de campo e o servidor não tem arquivo
            # devolvido desta ida (o campo foi cancelado, ou a devolução foi
            # por outro caminho num servidor sem a marca `field_returned`). O
            # arquivo não sobe. Uma marca sem a identidade (o arquivo devolvido
            # não era um repositório legível) não prova que é este: para, em
            # vez de finalizar calado.
            if registro.get('enviado_sha256'):
                raise ErroVersionamento(
                    'O arquivo de campo {0} mudou depois de devolvido ao servidor, que já tem a '
                    'versão anterior e não aceita outra. Nada foi finalizado.'.format(nome),
                    status=erro.status, codigo=erro.codigo, dados=erro.dados
                )
            # Sem a marca: o arquivo é conferido com o clone que o servidor tem
            # antes de finalizar, e só finaliza se o arquivo não tem versão
            # capturada que o servidor não tenha (nada de campo fica para trás);
            # a marca é gravada com o que conferiu.
            self._conferirComOServidor(nome, versionamento, identidade)
            self._gravarMarca(caminho, nome, sha256, identidade)
            return
        divergencia = None
        dadosDevolucao = (resposta or {}).get('dados') if isinstance(resposta, dict) else None
        if isinstance(dadosDevolucao, dict) and isinstance(dadosDevolucao.get('modelo'), dict):
            self.ultimoModeloCampo = dadosDevolucao['modelo']
        if identidade:
            # O que a devolução prova: o servidor relê o clone que recebeu e
            # responde `repo_id` e `pending_versions` (as versões capturadas a
            # registrar). Têm de ser as do arquivo: menos versões no servidor
            # seria edição de campo perdida no caminho.
            dados = (resposta or {}).get('dados') if isinstance(resposta, dict) else None
            dados = dados if isinstance(dados, dict) else {}
            servidorRepo = dados.get('repo_id')
            servidorPendentes = dados.get('pending_versions')
            if servidorRepo is not None and servidorRepo != identidade['repo_id']:
                divergencia = 'o servidor respondeu o repositório {0}, e o arquivo é do {1}'.format(
                    servidorRepo, identidade['repo_id'])
            elif isinstance(servidorPendentes, int) and servidorPendentes != identidade['pendentes']:
                divergencia = 'o servidor tem {0} versão(ões) capturada(s) a registrar, e o arquivo tem {1}'.format(
                    servidorPendentes, identidade['pendentes'])
            if divergencia:
                divergencia = (
                    'A devolução do arquivo de campo {0} não confere com o que o servidor recebeu: {1}. '
                    'A atividade não foi finalizada, para nenhuma edição de campo sumir em silêncio; '
                    'verifique o clone da atividade no servidor antes de finalizar.'
                ).format(nome, divergencia)
        self._gravarMarca(caminho, nome, sha256, identidade, divergencia)
        if divergencia:
            raise ErroVersionamento(divergencia)

    @staticmethod
    def _identidadeCampo(caminho):
        # A identidade do GeoPackage de campo como repositório do versionamento
        # (`dsg_meta`: `family`, `repo_id`, `parent_id`) e o contador das
        # versões capturadas (`dsg_seq.last`, que só a captura de uma edição faz
        # andar), com as pendentes de registro (`dsg_seq.last` menos o maior
        # `seq_last` das revisões, como o serviço as conta). None quando o
        # arquivo não é um repositório do versionamento legível.
        try:
            conexao = sqlite3.connect(caminho, timeout=2)
            try:
                meta = dict(conexao.execute('SELECT key, value FROM dsg_meta').fetchall())
                seq = conexao.execute('SELECT last FROM dsg_seq WHERE k = 1').fetchone()
                feito = conexao.execute(
                    'SELECT coalesce(max(seq_last), 0) FROM dsg_revisions WHERE seq_last IS NOT NULL'
                ).fetchone()
            finally:
                conexao.close()
        except sqlite3.Error:
            return None
        if meta.get('family') != 'dsg-versioning' or not meta.get('repo_id') or not seq:
            return None
        try:
            schema = int(meta.get('schema_generation') or 0)
        except ValueError:
            schema = 0
        return {
            'repo_id': meta['repo_id'],
            'parent_id': meta.get('parent_id'),
            'schema': schema,
            'seq': int(seq[0]),
            'pendentes': int(seq[0]) - int(feito[0] if feito else 0)
        }

    def _conferirComOServidor(self, nome, versionamento, identidade):
        # O clone saiu de campo sem arquivo devolvido desta ida (`nao_em_campo`:
        # o campo foi cancelado, ou a devolução foi por outro caminho) e a
        # `sap_campo` do arquivo não tem a marca de uma devolução. O clone de
        # campo é GeoPackage, e o `generation` do `status` dele no serviço é
        # `dsg_seq.last` mais o `schema_generation` do `dsg_meta`
        # (`storage-gpkg`, `repo.rs`): a mesma conta feita no arquivo da pasta.
        # Igual, o servidor tem tudo o que o arquivo capturou; qualquer outra
        # coisa para, com o motivo.
        semMarca = (
            'A atividade não está em campo no servidor (nao_em_campo: o campo foi cancelado, ou o '
            'arquivo voltou por outro caminho), e o arquivo não tem a marca de uma devolução. '
        )
        if identidade is None:
            raise ErroVersionamento(
                semMarca + 'O arquivo {0} não é um repositório do versionamento legível, e não dá para '
                'conferir se ele tem edição que o servidor não tem. Nada foi finalizado.'.format(nome)
            )
        repoId = versionamento.get('repo_id') or identidade['repo_id']
        response = self._requestSemCaixa(
            'get', '{0}/versionamento/servico/repos/{1}/status'.format(self.getServer(), repoId)
        )
        try:
            if not response.ok:
                erro = self._erroDaResposta(response)
                raise ErroVersionamento(
                    semMarca + 'Não foi possível conferir o arquivo {0} com o clone no servidor ({1}). '
                    'Nada foi finalizado.'.format(nome, erro.mensagem),
                    status=erro.status, codigo=erro.codigo, dados=erro.dados
                )
            servidor = response.json()
        finally:
            response.close()
        servidor = servidor if isinstance(servidor, dict) else {}
        servidorRepo = servidor.get('repo_id')
        servidorGeracao = servidor.get('generation')
        arquivoGeracao = identidade['seq'] + identidade['schema']
        if servidorRepo != identidade['repo_id'] or not isinstance(servidorGeracao, int):
            raise ErroVersionamento(
                semMarca + 'O arquivo {0} é do repositório {1}, e o servidor respondeu {2}. '
                'Nada foi finalizado.'.format(nome, identidade['repo_id'], servidorRepo)
            )
        if arquivoGeracao > servidorGeracao:
            raise ErroVersionamento(
                semMarca + 'O arquivo {0} tem {1} versão(ões) capturada(s) que o clone no servidor não tem '
                '(geração {2} no arquivo, {3} no servidor), e o servidor não aceita mais arquivo de campo '
                'desta ida. Nada foi finalizado.'.format(
                    nome, arquivoGeracao - servidorGeracao, arquivoGeracao, servidorGeracao)
            )
        if arquivoGeracao < servidorGeracao:
            raise ErroVersionamento(
                semMarca + 'O clone no servidor está adiante do arquivo {0} (geração {1} no servidor, {2} no '
                'arquivo), e não dá para provar que o arquivo não tem edição nova. Nada foi '
                'finalizado.'.format(nome, servidorGeracao, arquivoGeracao)
            )

    @staticmethod
    def _conferirJaDevolvido(nome, versionamento, identidade):
        # O arquivo já voltou ao servidor (as marcas `enviado_*` da `sap_campo`,
        # em `versionamento`) e os bytes mudaram depois. Igual pela identidade e
        # sem versão capturada depois da devolução: nada a subir. Qualquer outra
        # coisa para, com o motivo, sem finalizar.
        if identidade is None:
            raise ErroVersionamento(
                'O arquivo de campo {0} mudou depois de devolvido ao servidor e não é mais um repositório '
                'do versionamento legível. Nada foi finalizado.'.format(nome)
            )
        devolvido = versionamento.get('enviado_repo_id')
        if identidade['repo_id'] != devolvido:
            raise ErroVersionamento(
                'O arquivo de campo {0} é do repositório {1}, e o devolvido ao servidor era do {2}. '
                'Nada foi finalizado.'.format(nome, identidade['repo_id'], devolvido)
            )
        novas = identidade['seq'] - int(versionamento['enviado_seq'])
        if novas > 0:
            primeira = int(versionamento['enviado_seq']) + 1
            versoes = 'versão {0}'.format(primeira) if novas == 1 else 'versões {0} a {1}'.format(primeira, identidade['seq'])
            raise ErroVersionamento(
                'O arquivo de campo {0} tem {1} edição(ões) gravada(s) depois de devolvido ao servidor ({2}). '
                'O servidor já tem o arquivo devolvido e não aceita outro, então elas não entrariam na '
                'finalização: nada foi finalizado. Para finalizar com o que o servidor já tem, devolva '
                'o arquivo como ele foi devolvido, ou use "{3}", que deixa essas edições para '
                'trás.'.format(nome, novas, versoes, ACAO_FINALIZAR_COM_SERVIDOR)
            )
        if novas < 0:
            raise ErroVersionamento(
                'O arquivo de campo {0} é anterior ao devolvido ao servidor ({1} versões capturadas, e o '
                'devolvido tinha {2}). Nada foi finalizado.'.format(nome, identidade['seq'], versionamento['enviado_seq'])
            )

    @staticmethod
    def _camadasComEdicaoPorGravar(caminho):
        # As camadas do projeto aberto que leem este GeoPackage e têm edição
        # ainda no buffer do QGIS (`isModified`): o que está lá não foi gravado
        # no arquivo, e subir o arquivo deixaria essa edição de fora sem aviso.
        # Decisão do chefe de 2026-12-07 (campanha e2e do SAP 3.0): o Devolver
        # recusa e manda salvar ou descartar antes.
        try:
            from qgis.core import QgsProject, QgsProviderRegistry
        except ImportError:
            return []
        alvo = os.path.normcase(os.path.abspath(caminho))
        nomes = []
        for layer in QgsProject.instance().mapLayers().values():
            try:
                if not (hasattr(layer, 'isModified') and layer.isModified()):
                    continue
                partes = QgsProviderRegistry.instance().decodeUri(layer.providerType(), layer.source())
                origem = partes.get('path') or layer.source().split('|')[0]
                if origem and os.path.normcase(os.path.abspath(origem)) == alvo:
                    nomes.append(layer.name())
            except Exception:
                continue
        return sorted(nomes)

    @staticmethod
    def _consolidarWal(caminho, nome):
        # O GeoPackage editado pelo QGIS fica em modo WAL: o que não passou pelo
        # checkpoint mora em `<arquivo>-wal`, e só o arquivo principal sobe.
        # Com `-wal` ou `-shm` ao lado, o checkpoint TRUNCATE leva tudo para o
        # arquivo principal; se não der (arquivo aberto em outro programa, ou
        # que não é SQLite), recusa e não sobe nada.
        wal = caminho + '-wal'
        if not ( os.path.exists(wal) or os.path.exists(caminho + '-shm') ):
            return
        recusa = (
            'O arquivo de campo {0} tem edições que ainda não foram gravadas nele (estão em '
            '{0}-wal), e não foi possível consolidá-las{1}. Feche o arquivo no QGIS (e em '
            'qualquer outro programa) e use "Devolver campo" de novo. Nada foi enviado.'
        )
        try:
            conexao = sqlite3.connect(caminho, timeout=2)
            try:
                ocupado = conexao.execute('PRAGMA wal_checkpoint(TRUNCATE)').fetchone()[0]
            finally:
                conexao.close()
        except sqlite3.Error as e:
            raise Exception(recusa.format(nome, ' ({0})'.format(e)))
        if ocupado or ( os.path.exists(wal) and os.path.getsize(wal) > 0 ):
            raise Exception(recusa.format(nome, ' (o arquivo está em uso)'))

    @staticmethod
    def _sha256(caminho):
        h = hashlib.sha256()
        with open(caminho, 'rb') as f:
            for pedaco in iter(lambda: f.read(1024 * 1024), b''):
                h.update(pedaco)
        return h.hexdigest()

    # --- Campo da base versionada (contrato, seção 9.2) -----------------------
    #
    # Estas chamadas não passam por `checkError`: as recusas delas (409 com
    # código) são decididas por quem chama, e viram `ErroVersionamento`.

    def _requestSemCaixa(self, method, url, corpo=None, headers=None, **kwargs):
        # `corpo` pode ser uma função que devolve um corpo novo a cada
        # tentativa: o arquivo aberto é consumido pelo envio, e o 401 repete o
        # pedido depois de renovar o login.
        kwargs.setdefault('timeout', TIMEOUT)
        inicio = time.monotonic()
        for tentativa in (0, 1):
            cabecalhos = dict(headers or {})
            if self.getToken():
                cabecalhos['authorization'] = self.getToken()
            dados = corpo() if callable(corpo) else corpo
            try:
                response = getattr(self.session, method)(url, data=dados, headers=cabecalhos, **kwargs)
            finally:
                if hasattr(dados, 'close'):
                    dados.close()
            if (
                    response.status_code == 401 and tentativa == 0
                    and not self._isReAuthenticating and self._reAuth()
                ):
                response.close()
                continue
            try:
                return self._esperarAndamento(
                    response, method, url, corpo, dict(kwargs, headers=dict(headers or {})), inicio)
            except andamento.WaitStopped as parada:
                # O gerente parou de esperar, e a barra já avisou: quem chama
                # recebe o andamento `avisado` e não mostra outra caixa.
                raise ErroVersionamento(
                    parada.message, status=409, codigo=CODIGO_OPERACAO_EM_ANDAMENTO, dados=parada.data, avisado=True)

    @staticmethod
    def _erroDaResposta(response):
        try:
            corpo = response.json()
        except Exception:
            corpo = None
        mensagem = None
        if isinstance(corpo, dict):
            mensagem = corpo.get('message') or corpo.get('error')
        return ErroVersionamento(
            mensagem or 'Erro {0} do servidor.'.format(response.status_code),
            status=response.status_code,
            codigo=codigoDaRecusa(corpo),
            dados=corpo.get('dados') if isinstance(corpo, dict) else None
        )

    # --- Metadado de qualidade (SAP 3.62.0, obra de 2026-12-12) ---------------
    #
    # A qualidade saiu da feição e mora no schema `qualidade` do SAP. Rotas do
    # contrato da obra (seção 6, formatos nos Desvios da frente SERVIDOR), todas
    # em `/api/qualidade` e no envelope `{message, dados}`. Sem caixa de
    # mensagem: a recusa sobe como `ErroVersionamento` com a frase do SAP, e a
    # tela que chamou a mostra.

    def _qualidade(self, method, caminho, corpo=None):
        # O caminho depois de `/api/qualidade/` (a tela de consulta do módulo copiado).
        return self._qualidadeUrl(method, '{0}/qualidade/{1}'.format(self.getServer(), caminho), corpo)

    def _qualidadeUrl(self, method, url, corpo=None):
        response = self._requestSemCaixa(
            method, url,
            corpo=None if corpo is None else json.dumps(corpo),
            headers={'content-type': 'application/json'} if corpo is not None else None
        )
        try:
            if not response.ok:
                raise self._erroDaResposta(response)
            resposta = response.json()
        finally:
            response.close()
        return resposta.get('dados') if isinstance(resposta, dict) and 'dados' in resposta else resposta

    def getQualidadeFeicao(self, classe, geocodigo, repoId=None):
        # `GET /qualidade/feicao/:classe/:geocodigo?repo_id=` (consulta por feição).
        from urllib.parse import urlencode
        consulta = '?' + urlencode({'repo_id': repoId}) if repoId not in (None, '') else ''
        return self._qualidadeUrl('get', '{0}/qualidade/feicao/{1}/{2}{3}'.format(
            self.getServer(), self._seg(classe), self._seg(str(geocodigo).strip().lower()), consulta))

    def postGestosQualidade(self, corpo):
        # `POST /qualidade/gestos` `{gestos: [{classe, geocodigo, tipo, atividade_id,
        # motivo?, ocorrido_em}]}`: os gestos do arquivo de campo, na devolução.
        # Resposta `{estados: [{classe, geocodigo, estado}]}`.
        return self._qualidadeUrl('post', '{0}/qualidade/gestos'.format(self.getServer()), corpo)

    def getRegrasQualidadeSubfase(self, subfaseId=None):
        # `GET /qualidade/regras_subfase[?subfase_id=]`: `[{id, subfase_id, subfase,
        # tipo_etapa_id, tipo_etapa, validacao, confirmacao_geometria, confirmacao_atributos}]`.
        consulta = '?subfase_id={0}'.format(int(subfaseId)) if subfaseId is not None else ''
        dados = self._qualidadeUrl('get', '{0}/qualidade/regras_subfase{1}'.format(self.getServer(), consulta))
        return dados if isinstance(dados, list) else []

    def putRegrasQualidadeSubfase(self, subfaseId, regras):
        # `PUT /qualidade/regras_subfase` `{subfase_id, regras: [{tipo_etapa_id, validacao,
        # confirmacao_geometria, confirmacao_atributos}]}`: a lista INTEIRA da subfase
        # (a etapa que sai da lista deixa de atestar). Devolve a lista gravada.
        return self._qualidadeUrl('put', '{0}/qualidade/regras_subfase'.format(self.getServer()),
                                  {'subfase_id': int(subfaseId), 'regras': list(regras)})

    def getQualidadeInsumo(self, insumoId):
        # `GET /qualidade/insumo/:id`: `{id, nome, acuracia_planimetrica, acuracia_altimetrica,
        # escala_denominador, data_referencia, fonte_descricao}`.
        return self._qualidadeUrl('get', '{0}/qualidade/insumo/{1}'.format(self.getServer(), int(insumoId)))

    def putQualidadeInsumo(self, insumoId, dados):
        # `PUT /qualidade/insumo/:id` com os CINCO campos (nulo apaga).
        campos = ('acuracia_planimetrica', 'acuracia_altimetrica', 'escala_denominador', 'data_referencia', 'fonte_descricao')
        return self._qualidadeUrl('put', '{0}/qualidade/insumo/{1}'.format(self.getServer(), int(insumoId)),
                                  {c: dados.get(c) for c in campos})

    def getDominiosQualidade(self):
        # `GET /qualidade/dominios`: `{validacao, confirmacao_geometria, confirmacao_atributos,
        # nivel_completude, confiabilidade, tipo_evento}`, cada um `[{code, nome}]`.
        dados = self._qualidadeUrl('get', '{0}/qualidade/dominios'.format(self.getServer()))
        return dados if isinstance(dados, dict) else {}

    GESTOS_POR_LOTE = 5000

    def _datasetsDoLoteDoCampo(self, registro):
        # O `/datasets` do clone pai (o do lote) do clone da atividade levada a campo, ou
        # None quando não se acha: a lista dos repositórios dá o `pai_id` do clone.
        repoId = (versionamentoDoPacote(registro.get('pacote')) or {}).get('repo_id')
        if not repoId:
            return None
        linhas = self._apiGetSemCaixa('versionamento/repositorios') or []
        clone = next((r for r in linhas if isinstance(r, dict) and r.get('repo_id') == repoId), None)
        pai = next((r for r in linhas if isinstance(r, dict) and clone and r.get('id') == clone.get('pai_id')), None)
        if not (pai and pai.get('repo_id')):
            return None
        corpo = self.versionamentoServicoGet(
            'repos/{0}/datasets'.format(requests.utils.quote(str(pai['repo_id']), safe='')))
        datasets = corpo.get('datasets') if isinstance(corpo, dict) else corpo
        return [d for d in (datasets or []) if isinstance(d, dict)]

    def _classesDosGestosDeCampo(self, caminho, registro):
        # 2.14.0 (fase 4): o arquivo que foi a campo antes de uma revisão do modelo traz os
        # gestos com a classe daquela revisão. A renomeada segue aqui o nome novo; a que
        # saiu (transferida, fundida, dividida, retirada) vai como está, e o SAP 3.66.0 a
        # resolve pela linhagem do geocódigo até a sucessora única, ou recusa todos com o 409
        # `gesto_sem_sucessora` (`_enviarGestosDeCampo`). Sem a lista do lote, vale a classe
        # do arquivo.
        nome = os.path.basename(caminho)
        try:
            pendentes = sapcampo.lerGestos(caminho, pendentes=True)
        except sapcampo.SapCampoError:
            return {}
        if not pendentes:
            return {}
        try:
            datasets = self._datasetsDoLoteDoCampo(registro)
        except Exception as e:
            from qgis.core import Qgis, QgsMessageLog
            QgsMessageLog.logMessage(
                'Classes do lote não lidas para os gestos do arquivo de campo {0}: {1}'.format(nome, e),
                'SAP Gerente', Qgis.MessageLevel.Warning)
            return {}
        if datasets is None:
            return {}
        return evolucao.classes_dos_gestos(pendentes, datasets)

    def _enviarGestosDeCampo(self, caminho, registro, classes=None):
        # Os gestos que o operador marcou em campo (tabela `sap_gestos` do arquivo,
        # contrato `sapcampo` versão 2) vão ao SAP DEPOIS da subida do arquivo e ANTES
        # da finalização, e cada um aceito ganha a marca de enviado no arquivo (a
        # devolução repetida não os manda de novo; a marca, como a do envio, muda os
        # bytes depois da subida, e o servidor não compara a `sap_gestos`). A recusa
        # para a devolução sem finalizar: finalizar atestaria a feição que o operador
        # deixou em dúvida.
        nome = os.path.basename(caminho)
        try:
            pendentes = sapcampo.lerGestos(caminho, pendentes=True)
        except sapcampo.SapCampoError as e:
            raise ErroVersionamento(
                'Os gestos de qualidade do arquivo de campo {0} não foram lidos ({1}). A atividade não foi '
                'finalizada.'.format(nome, e))
        # Em lotes: o Joi do SAP aceita até 5.000 gestos por corpo
        # (`qualidade_schema.js`), e cada lote aceito é marcado antes do próximo.
        for inicio in range(0, len(pendentes), self.GESTOS_POR_LOTE):
            lote = pendentes[inicio:inicio + self.GESTOS_POR_LOTE]
            try:
                corpo = sapcampo.corpoDosGestos(registro['atividade_id'], lote)
                for item in corpo['gestos']:
                    item['classe'] = (classes or {}).get(item['classe'], item['classe'])
            except sapcampo.SapCampoError as e:
                raise ErroVersionamento(
                    'Os gestos de qualidade do arquivo de campo {0} não foram lidos ({1}). A atividade não foi '
                    'finalizada.'.format(nome, e))
            try:
                self.postGestosQualidade(corpo)
            except ErroVersionamento as erro:
                if erro.codigo == CODIGO_GESTO_SEM_SUCESSORA:
                    # Fase 4: a frase do SAP diz a feição sem sucessora única e a saída; nenhum
                    # gesto foi gravado, e nenhum fica marcado como enviado no arquivo.
                    raise ErroVersionamento(
                        '{0}\n\nO arquivo de campo {1} já subiu ao servidor e fica como está, com os gestos '
                        'pendentes; a atividade não foi finalizada.'.format(erro.mensagem or erro, nome),
                        status=erro.status, codigo=erro.codigo, dados=erro.dados)
                raise ErroVersionamento(
                    'O SAP recusou os gestos de qualidade do arquivo de campo {0} ({1}). O arquivo já foi devolvido; a '
                    'atividade não foi finalizada, para nenhuma feição em dúvida ser atestada. Corrija e use "Devolver '
                    'campo" de novo.'.format(nome, erro), status=erro.status, codigo=erro.codigo, dados=erro.dados)
            try:
                sapcampo.marcarGestosEnviados(caminho, [g['id'] for g in lote])
            except sapcampo.SapCampoError as e:
                raise ErroVersionamento(
                    'O SAP recebeu os gestos de qualidade do arquivo de campo {0}, mas a marca de enviado não foi '
                    'gravada nele ({1}). A atividade não foi finalizada: use "Devolver campo" de novo.'.format(nome, e))
        return len(pendentes)

    def _campoUrl(self, activityId):
        return '{0}/versionamento/atividade/{1}/campo'.format(self.getServer(), int(activityId))

    def downloadFieldFile(self, activityId, folder, repoId=None):
        # `GET /api/versionamento/atividade/:id/campo`, em FLUXO para o disco:
        # o GeoPackage do clone pode ter gigabytes. Grava num `.part` e só o
        # renomeia completo. Devolve o nome do arquivo (sem caminho) e o SHA-256.
        response = self._requestSemCaixa('get', self._campoUrl(activityId), stream=True)
        try:
            if not response.ok:
                raise self._erroDaResposta(response)
            nome = nomeArquivoCampo(response.headers.get('Content-Disposition'), repoId)
            destino = os.path.join(folder, nome)
            if os.path.exists(destino):
                # Pode ser o campo de uma configuração anterior, com edições:
                # nunca sobrescrito.
                raise Exception(
                    'Já existe o arquivo {0} na pasta escolhida. Mova-o antes de preparar de novo.'.format(nome)
                )
            parcial = destino + '.part'
            h = hashlib.sha256()
            try:
                with open(parcial, 'wb') as f:
                    for pedaco in response.iter_content(chunk_size=1024 * 1024):
                        if pedaco:
                            f.write(pedaco)
                            h.update(pedaco)
                os.replace(parcial, destino)
            except Exception:
                if os.path.exists(parcial):
                    os.remove(parcial)
                raise
            return nome, h.hexdigest()
        finally:
            response.close()

    def uploadFieldFile(self, activityId, path):
        # `POST /api/versionamento/atividade/:id/campo`, corpo binário em FLUXO
        # (o `requests` lê o arquivo aberto aos pedaços). Com sucesso o servidor
        # limpa o `em_campo` e devolve o que o serviço respondeu.
        tamanho = os.path.getsize(path)
        response = self._requestSemCaixa(
            'post',
            self._campoUrl(activityId),
            corpo=lambda: open(path, 'rb'),
            headers={
                'content-type': 'application/geopackage+sqlite3',
                'content-length': str(tamanho)
            }
        )
        if not response.ok:
            raise self._erroDaResposta(response)
        return response.json()

    def cancelFieldWork(self, activityId, motivo):
        # "Cancelar campo" (decisão do chefe de 2026-12-05, contrato do
        # versionamento, seção 15): `POST .../campo/cancelar` com `{motivo}`
        # (3 a 1000 caracteres no Joi do servidor). Tira a marca de campo SEM
        # arquivo, auditada com o motivo; o clone do servidor fica como saiu,
        # e um arquivo daquela ida que aparecer depois é `nao_em_campo`. As
        # recusas (404 sem clone vivo, 409 `nao_em_campo`) sobem como
        # `ErroVersionamento`, para a tela dizer o motivo. Devolve `dados`:
        # `{atividade_id, repositorio_id, repo_id, em_campo_desde}`.
        response = self._requestSemCaixa(
            'post',
            '{0}/cancelar'.format(self._campoUrl(activityId)),
            corpo=json.dumps({'motivo': motivo}),
            headers={'content-type': 'application/json'}
        )
        try:
            if not response.ok:
                raise self._erroDaResposta(response)
            corpo = response.json()
        finally:
            response.close()
        dados = corpo.get('dados') if isinstance(corpo, dict) else None
        return dados if isinstance(dados, dict) else {}

    def fieldReturnOnServer(self, activityId):
        # "Finalizar com o que o servidor recebeu" (decisão do chefe de
        # 2026-12-05), a PRIMEIRA BARREIRA, antes da confirmação: o servidor
        # tem de ter recebido um arquivo de campo desta ida. O pacote da
        # atividade (`GET /gerencia_producao/atividade/:id`) diz se ela é da
        # base versionada e o `repo_id` do clone vivo; o `status` do clone pelo
        # repasse traz `field_returned` (`{at, versions, actor}` do arquivo que
        # voltou desde a última exportação, ou nulo: `status` de `ops.rs` do
        # serviço), que a confirmação mostra. A AUTORIDADE é a rota
        # `campo/finalizar_com_servidor`, que confere o mesmo no servidor e
        # recusa com código; aqui é a mensagem rápida, antes de perguntar.
        # Devolve `{pacote, repo_id, at, versions, actor}`.
        activityId = int(activityId)
        pacote = self.getActivityDataById(activityId)
        if not pacote:
            raise ErroVersionamento(
                'Não foi possível ler a atividade {0} no servidor. Nada foi finalizado.'.format(activityId)
            )
        if not pacoteEhBaseVersionada(pacote):
            raise ErroVersionamento(
                'O dado de produção da atividade {0} não é uma base versionada, e "{1}" só finaliza '
                'atividade de base versionada que voltou de campo. Nada foi finalizado.'.format(
                    activityId, ACAO_FINALIZAR_COM_SERVIDOR)
            )
        repoId = (versionamentoDoPacote(pacote) or {}).get('repo_id')
        if not repoId:
            raise ErroVersionamento(
                'A atividade {0} não tem clone vivo no versionamento: ela já foi finalizada, ou não foi '
                'levada a campo. Nada foi finalizado.'.format(activityId)
            )
        response = self._requestSemCaixa(
            'get', '{0}/versionamento/servico/repos/{1}/status'.format(self.getServer(), repoId)
        )
        try:
            if not response.ok:
                erro = self._erroDaResposta(response)
                raise ErroVersionamento(
                    'Não foi possível ler o clone {0} da atividade {1} no servidor ({2}). Nada foi '
                    'finalizado.'.format(repoId, activityId, erro.mensagem),
                    status=erro.status, codigo=erro.codigo, dados=erro.dados
                )
            status = response.json()
        finally:
            response.close()
        devolvido = status.get('field_returned') if isinstance(status, dict) else None
        if not isinstance(devolvido, dict):
            raise ErroVersionamento(
                'O servidor não recebeu nenhum arquivo de campo desta ida da atividade {0} (o clone {1} '
                'não tem devolução registrada): o arquivo ainda está em campo, o campo foi cancelado sem '
                'arquivo, ou a atividade não foi levada a campo. "{2}" só finaliza com um arquivo que o '
                'servidor já recebeu: com o arquivo em mãos, use "Devolver campo"; se ele se perdeu sem '
                'nunca ter sido devolvido, use "Cancelar campo" e reinicie a atividade. Nada foi '
                'finalizado.'.format(activityId, repoId, ACAO_FINALIZAR_COM_SERVIDOR)
            )
        return {
            'pacote': pacote,
            'repo_id': repoId,
            'at': devolvido.get('at'),
            'versions': devolvido.get('versions'),
            'actor': devolvido.get('actor'),
        }

    def concludeMergeWithLoss(self, activityId, motivo):
        # "Concluir merge com perda" (2026-12-06): `POST
        # /versionamento/atividade/:id/concluir_merge_com_perda` com
        # `{motivo, confirmar_perda: true}` (Joi estrito; motivo de 3 a 1000
        # caracteres). O servidor confere que o destino registra o merge do
        # clone e que o clone está aberto, guarda o trabalho posterior ao merge
        # num arquivo de resgate, reaplica a mesma operação (o clone se
        # encerra), finaliza a atividade e audita a perda. Recusas: 409
        # `sem_merge_pendente`, `atividade_fora_de_execucao`,
        # `integracao_lote_pelo_portao` e `campo_pendente`; 409
        # `operacao_em_andamento` quando a aplicação passa de 25 s e segue no
        # serviço, que a camada HTTP repete sozinha com a barra de progresso; 409
        # `recusa_versionamento` quando o serviço recusa a tarefa; 400 corpo ou
        # atividade fora da base versionada; 404 atividade. Devolve
        # `(mensagem, dados)`, com `dados` `{atividade_id, repositorio_id, repo_id,
        # merge, perda, resgate}`; as recusas sobem como `ErroVersionamento`.
        corpo = json.dumps({'motivo': motivo, 'confirmar_perda': True})
        response = self._requestSemCaixa(
            'post',
            '{0}/versionamento/atividade/{1}/concluir_merge_com_perda'.format(self.getServer(), int(activityId)),
            corpo=corpo,
            headers={'content-type': 'application/json'}
        )
        try:
            if not response.ok:
                raise self._erroDaResposta(response)
            resposta = response.json()
        finally:
            response.close()
        resposta = resposta if isinstance(resposta, dict) else {}
        dados = resposta.get('dados') if isinstance(resposta.get('dados'), dict) else {}
        return resposta.get('message'), dados

    def finishFieldWithServerCopy(self, activityId, executorUuid, motivo, resolveConflict=None, pacote=None,
                                  aceitarPerda=None):
        # "Finalizar com o que o servidor recebeu": `POST
        # /versionamento/atividade/:id/campo/finalizar_com_servidor` com
        # `{usuario_uuid, motivo}` (Joi estrito; motivo de 3 a 1000
        # caracteres), SEM arquivo e sem datas: o servidor exige a atividade
        # levada a campo e o arquivo já recebido, finaliza pelo mesmo miolo do
        # `finalizar_modo_local` na hora dele e grava o evento próprio com o
        # motivo. Recusas: 409 `atividade_finalizada`, `nao_foi_a_campo`,
        # `campo_pendente`, `campo_nao_devolvido` e `conflito_versionamento`
        # (`sessao_id`, `repo_id`); 400 corpo ou executor; 404 atividade.
        # `resolveConflict(erro, pacote)` abre a resolução do conflito e diz se
        # vale finalizar de novo, como em `returnFieldFile`. Devolve
        # `(mensagem, dados)`; as recusas sobem como `ErroVersionamento`.
        corpo = {'usuario_uuid': executorUuid, 'motivo': motivo}
        perda = {}
        while True:
            try:
                response = self._requestSemCaixa(
                    'post',
                    '{0}/finalizar_com_servidor'.format(self._campoUrl(activityId)),
                    corpo=json.dumps(corpo),
                    headers={'content-type': 'application/json'}
                )
                try:
                    if not response.ok:
                        raise self._erroDaResposta(response)
                    resposta = response.json()
                finally:
                    response.close()
                resposta = resposta if isinstance(resposta, dict) else {}
                dados = resposta.get('dados') if isinstance(resposta.get('dados'), dict) else {}
                return resposta.get('message'), dados
            except ErroVersionamento as erro:
                if (
                        erro.codigo == CODIGO_CONFLITO
                        and resolveConflict
                        and resolveConflict(erro, pacote)
                    ):
                    continue
                if self._aceiteDaPerda(erro, corpo, aceitarPerda, 'Finalizar com o servidor', perda):
                    continue
                raise

    @staticmethod
    def _aceiteDaPerda(erro, corpo, aceitarPerda, acao, perda):
        # 2.13.0, rodada 2 (achado 4 da revisão cruzada; regra 4): o 409 `modelo_com_perda`
        # da subida forçada do modelo do clone na finalização do campo. `aceitarPerda(dados,
        # acao, mudou)` mostra a medida e devolve o motivo ou None. Com o motivo, o pedido
        # se repete com `aceitar_perda` (True); a recusa repetida com a MESMA medida sobe
        # como veio, e com outra medida pergunta de novo, uma vez por medida. Sem aceite,
        # sobe `perda_nao_aceita` com a medida e a saída, e nada mais vai ao servidor.
        if erro.codigo != CODIGO_MODELO_COM_PERDA or not aceitarPerda:
            return False
        # 2.14.0 (achado 9 da revisão cruzada da fase 4): a medida inclui a identidade.
        medida = evolucao.medida_para_comparar(erro.dados)
        if 'aceitar_perda' in corpo:
            if perda.get('medida') == medida:
                return False
        motivo = aceitarPerda(erro.dados, acao, 'aceitar_perda' in corpo)
        perda['medida'] = medida
        if not motivo:
            raise ErroVersionamento(evolucao.texto_perda_nao_aceita(erro.dados, acao), status=erro.status,
                                    codigo=CODIGO_PERDA_NAO_ACEITA, dados=erro.dados)
        corpo['aceitar_perda'] = evolucao.corpo_aceite(motivo)
        return True

    def finishLocalModeVersioned(self, corpo):
        # `PUT /api/gerencia_producao/finalizar_modo_local` do tipo 4: 409
        # `campo_pendente` enquanto o campo não voltou, e o 409
        # `conflito_versionamento` (`sessao_id`, `repo_id`, `conflitos`).
        response = self._requestSemCaixa(
            'put',
            "{0}/gerencia_producao/finalizar_modo_local".format(self.getServer()),
            corpo=json.dumps(corpo),
            headers={'content-type': 'application/json'}
        )
        if not response.ok:
            raise self._erroDaResposta(response)
        return response.json()['message']

    def createChangeReport(self, data):
        return self._apiCreate('gerencia_producao/relatorio_alteracao', 'relatorio_alteracao', data)

    def deleteChangeReport(self, data):
        return self._apiDelete('gerencia_producao/relatorio_alteracao', 'relatorio_alteracao_ids', data)

    def getChangeReport(self):
        return self._apiGet('gerencia_producao/relatorio_alteracao')

    def updateChangeReport(self, data):
        return self._apiUpdate('gerencia_producao/relatorio_alteracao', 'relatorio_alteracao', data)

    def resetPropertiesUT(self, data):
        return self._apiUpdate('gerencia_producao/unidade_trabalho/propriedades', 'unidades_trabalho', data)

    def getRemotePluginsPath(self):
        response = self.httpGet(
            url="{0}/gerencia_producao/plugin_path".format(self.getServer())
        )
        if response:
            return response.json()
        return {}

    def updateRemotePluginsPath(self, pluginPath):
        return self._apiUpdate('gerencia_producao/plugin_path', 'plugin_path', pluginPath)

    def createProductLine(self, data):
        response = self.httpPostJson(
            url="{0}/producao/linha_producao".format(self.getServer()),
            postData=data,
            timeout=TIMEOUT
        )
        if response:
            return response.json()['message']
        return None

    def getProfileDifficultyType(self):
        return self._apiGet('producao/tipo_perfil_dificuldade')

    def createProfileDifficulty(self, data):
        return self._apiCreate('producao/configuracao/perfil_dificuldade_operador', 'perfis_dificuldade_operador', data)

    def deleteProfileDifficulty(self, data):
        return self._apiDelete('producao/configuracao/perfil_dificuldade_operador', 'perfis_dificuldade_operador_ids', data)

    def getProfileDifficulty(self):
        return self._apiGet('producao/configuracao/perfil_dificuldade_operador')

    def updateProfileDifficulty(self, data):
        return self._apiUpdate('producao/configuracao/perfil_dificuldade_operador', 'perfis_dificuldade_operador', data)

    def copySetupLot(self, data):
        response = self.httpPostJson(
            url="{0}/producao/configuracao/lote/copiar".format(self.getServer()),
            postData=data
        )
        if response:
            return response.json()['message']
        return None

    def createWorkflows(self, data):
        return self._apiCreate('producao/workflow', 'workflows', data)

    def deleteWorkflows(self, data):
        return self._apiDelete('producao/workflow', 'workflows_ids', data)

    def getWorkflows(self):
        return self._apiGet('producao/workflow')

    def updateWorkflows(self, data):
        return self._apiUpdate('producao/workflow', 'workflows', data)

    def createWorkflowProfiles(self, data):
        return self._apiCreate('producao/configuracao/perfil_workflow_dsgtools', 'perfil_workflow_dsgtools', data)

    def deleteWorkflowProfiles(self, data):
        return self._apiDelete('producao/configuracao/perfil_workflow_dsgtools', 'perfil_workflow_dsgtools_ids', data)

    def getWorkflowProfiles(self):
        return self._apiGet('producao/configuracao/perfil_workflow_dsgtools')

    def updateWorkflowProfiles(self, data):
        return self._apiUpdate('producao/configuracao/perfil_workflow_dsgtools', 'perfil_workflow_dsgtools', data)

    def createMonitoringProfiles(self, data):
        return self._apiCreate('microcontrole/configuracao/perfil_monitoramento', 'perfis_monitoramento', data)

    def deleteMonitoringProfiles(self, data):
        return self._apiDelete('microcontrole/configuracao/perfil_monitoramento', 'perfis_monitoramento_ids', data)

    def getMonitoringProfiles(self):
        return self._apiGet('microcontrole/configuracao/perfil_monitoramento')

    def getMonitoringTypes(self):
        return self._apiGet('microcontrole/tipo_monitoramento')
    
    def createFilaPrioritaria(self, data):
        # SAP 3.0: o POST é o mesmo de "Definir Atividades Prioritárias".
        return self.setPriorityActivity(
            data['atividade_ids'],
            data['prioridade'],
            data['usuario_uuid']
        )

    def deleteFilaPrioritaria(self, data):
        return self._apiDelete('gerencia_producao/fila_prioritaria', 'fila_prioritaria_ids', data)

    def getFilaPrioritaria(self):
        return self._apiGet('gerencia_producao/fila_prioritaria')

    ###############################
    def deleteUTWithoutActivity(self):
        # SAP 3.0: a confirmação é o NOME DA AÇÃO no corpo.
        response = self.httpDeleteJson(
            url="{0}/perigo/ut_sem_atividade".format(self.getServer()),
            postData={
                'confirmar': 'apagar_ut_sem_atividade'
            }
        )
        if response:
            return response.json()['message']
        return []

    def getResumoUsuario(self):
        response = self.httpGet(
            url="{0}/acompanhamento/resumo_usuario".format(self.getServer())
        )
        if response:
            return response.json().get('dados', [])
        return []
    
    def getAlteracaoFluxo(self):
        response = self.httpGet(
            url="{0}/gerencia_producao/alteracao_fluxo".format(self.getServer())
        )
        if response:
            return response.json().get('dados', [])
        return []

    def atualizaAlteracaoFluxo(self, data):
        return self._apiUpdate('gerencia_producao/alteracao_fluxo', 'alteracao_fluxo', data)

    ## Metadados (alimentam o JSON de edicao da carta)
    def getInformacoesEdicao(self):
        return self._apiGet('metadados/informacoes_edicao')

    def criaInformacoesEdicao(self, data):
        return self._apiCreate('metadados/informacoes_edicao', 'informacoes_edicao', data)

    def atualizaInformacoesEdicao(self, data):
        return self._apiUpdate('metadados/informacoes_edicao', 'informacoes_edicao', data)

    def getSensorCartaOrtoimagem(self):
        return self._apiGet('metadados/sensor_carta_ortoimagem')

    def criaSensorCartaOrtoimagem(self, data):
        return self._apiCreate('metadados/sensor_carta_ortoimagem', 'sensor_carta_ortoimagem', data)

    def deletaSensorCartaOrtoimagem(self, ids):
        return self._apiDelete('metadados/sensor_carta_ortoimagem', 'sensor_carta_ortoimagem_ids', ids)

    def getImagensCartaOrtoimagem(self):
        return self._apiGet('metadados/imagens_carta_ortoimagem')

    def criaImagensCartaOrtoimagem(self, data):
        return self._apiCreate('metadados/imagens_carta_ortoimagem', 'imagens_carta_ortoimagem', data)

    def deletaImagensCartaOrtoimagem(self, ids):
        return self._apiDelete('metadados/imagens_carta_ortoimagem', 'imagens_carta_ortoimagem_ids', ids)


    def getCreditosQpt(self):
        return self._apiGet('metadados/creditos_qpt')

    def criaCreditosQpt(self, data):
        return self._apiCreate('metadados/creditos_qpt', 'creditos_qpt', data)

    def atualizaCreditosQpt(self, data):
        return self._apiUpdate('metadados/creditos_qpt', 'creditos_qpt', data)

    def deletaCreditosQpt(self, ids):
        return self._apiDelete('metadados/creditos_qpt', 'creditos_qpt_ids', ids)

    def getResponsavelFaseProduto(self):
        return self._apiGet('metadados/responsavel_fase_produto')

    def criaResponsavelFaseProduto(self, data):
        return self._apiCreate('metadados/responsavel_fase_produto', 'responsavel_fase_produto', data)

    def deletaResponsavelFaseProduto(self, ids):
        return self._apiDelete('metadados/responsavel_fase_produto', 'responsavel_fase_produto_ids', ids)

    ## JSON de edicao gerado pelo backend (uma folha por produto do lote)
    def getJsonEdicaoLote(self, loteId):
        response = self.httpGet(
            url="{0}/metadados/json_edicao/lote/{1}".format(self.getServer(), loteId)
        )
        if response:
            return response.json()['dados']
        return []

    def getProdutosDoLote(self, loteId):
        # O alvo do metadado no SAP 3.0 é a VERSÃO (`versao_id`): cada linha traz
        # o `id` da versão e o `inom`, `mi` e `nome` da folha, sem Registro Histórico.
        return self._apiGet('gerencia_producao/lote/{0}/versoes'.format(loteId))

    def getMetadadoXmlLote(self, loteId):
        response = self.httpGet(
            url="{0}/metadados/xml/lote/{1}".format(self.getServer(), loteId)
        )
        if response:
            return response.json()['dados']
        return []

    def getInformacoesProduto(self):
        return self._apiGet('metadados/informacoes_produto')

    def criaInformacoesProduto(self, data):
        return self._apiCreate('metadados/informacoes_produto', 'informacoes_produto', data)

    def atualizaInformacoesProduto(self, data):
        return self._apiUpdate('metadados/informacoes_produto', 'informacoes_produto', data)

    def getPalavraChaveProduto(self):
        return self._apiGet('metadados/palavra_chave_produto')

    def criaPalavraChaveProduto(self, data):
        return self._apiCreate('metadados/palavra_chave_produto', 'palavras_chave_produto', data)

    def deletaPalavraChaveProduto(self, ids):
        return self._apiDelete('metadados/palavra_chave_produto', 'palavras_chave_produto_ids', ids)

    def getMetadadoUsuarios(self):
        return self._apiGet('metadados/usuario')

    def criaMetadadoUsuarios(self, data):
        return self._apiCreate('metadados/usuario', 'usuario', data)

    def deletaMetadadoUsuarios(self, ids):
        return self._apiDelete('metadados/usuario', 'usuarios_ids', ids)

    # dominios de metadado (para preencher os combos)
    def getMetadadoOrganizacao(self):
        return self._apiGet('metadados/organizacao')

    def atualizaMetadadoOrganizacao(self, data):
        return self._apiUpdate('metadados/organizacao', 'organizacoes', data)

    def getMetadadoEspecificacao(self):
        return self._apiGet('metadados/especificacao')

    def getMetadadoDatumVertical(self):
        return self._apiGet('metadados/datum_vertical')

    def getMetadadoCodigoRestricao(self):
        return self._apiGet('metadados/codigo_restricao')

    def getMetadadoCodigoClassificacao(self):
        return self._apiGet('metadados/codigo_classificacao')

    def getMetadadoTipoPalavraChave(self):
        return self._apiGet('metadados/tipo_palavra_chave')

    # --- Versionamento (contrato do versionamento no SAP 3.0, seção 5) ---------
    #
    # O QGIS fala só com o SAP. O ciclo (lote, integração, descarte) é rota do SAP; o
    # que é do serviço passa pelo repasse `/api/versionamento/servico/*`, que
    # devolve a resposta do serviço como veio (sem o envelope do SAP).

    def versionarLote(self, loteId, dadoProducaoId):
        # 202 com `job_id`: o clone da base para o lote é tarefa longa.
        return self._apiPostEnvelope(
            'versionamento/lote/{0}'.format(int(loteId)),
            {'dado_producao_id': int(dadoProducaoId)}
        )

    def criarIntegracaoLote(self, loteId, subfaseId, dadoProducaoId=None):
        # `POST /api/versionamento/lote/:lote_id/integracao` (contrato 9.2): a
        # atividade de integração do lote na base, numa UT com a geometria do
        # lote. `dado_producao_id` só vai quando escolhido (o servidor o pede
        # quando o lote tem mais de uma base versionada).
        corpo = {'subfase_id': int(subfaseId)}
        if dadoProducaoId:
            corpo['dado_producao_id'] = int(dadoProducaoId)
        return self._apiPostEnvelope(
            'versionamento/lote/{0}/integracao'.format(int(loteId)),
            corpo
        )

    def getRepositoriosVersionamento(self, loteId=None):
        params = []
        if loteId:
            params.append('lote_id={0}'.format(int(loteId)))
        query = '?' + '&'.join(params) if params else ''
        return self._apiGet('versionamento/repositorios{0}'.format(query))

    def descartarRepositorio(self, repositorioId, motivo):
        return self._apiCreate(
            'versionamento/repositorio/{0}/descartar'.format(int(repositorioId)),
            'motivo',
            motivo
        )

    def _servicoUrl(self, caminho):
        return '{0}/versionamento/servico/{1}'.format(self.getServer(), caminho)

    @staticmethod
    def _corpoDoServico(corpo):
        # O repasse devolve o corpo do serviço; se vier no envelope do SAP, a
        # carga está em `dados`.
        if isinstance(corpo, dict) and 'dados' in corpo and 'success' in corpo:
            return corpo['dados']
        return corpo

    def _getSemCaixa(self, url, timeout=30):
        # SEM caixa de mensagem: serve à tarefa em segundo plano (QgsTask), que
        # não pode tocar a interface, e às leituras opcionais. Erro vira exceção
        # com a mensagem do servidor. Sessão própria: a do plugin é da linha
        # principal.
        sessao = requests.Session()
        sessao.trust_env = False
        sessao.verify = SSL_VERIFY
        try:
            response = sessao.get(
                url,
                headers={'authorization': self.getToken() or ''},
                timeout=timeout
            )
        finally:
            sessao.close()
        if not response.ok:
            try:
                corpo = response.json()
                mensagem = corpo.get('message') or corpo.get('error') or ''
            except Exception:
                mensagem = ''
            raise Exception(mensagem or 'Erro {0} do servidor.'.format(response.status_code))
        return response.json()

    def _apiGetSemCaixa(self, endpoint, timeout=30):
        # Rota do SAP (envelope): devolve `dados`, ou exceção com a mensagem.
        corpo = self._getSemCaixa("{0}/{1}".format(self.getServer(), endpoint), timeout)
        return corpo.get('dados') if isinstance(corpo, dict) else corpo

    def versionamentoServicoGet(self, caminho, timeout=30):
        return self._corpoDoServico(self._getSemCaixa(self._servicoUrl(caminho), timeout))

    def getVersionamentoRepos(self):
        # A lista das bases no serviço, para escolher o `repo_id` do dado de
        # produção tipo 4. O repasse pode não liberar `GET /repos` ao gerente
        # (403): aí a lista vem vazia e o `repo_id` é digitado.
        try:
            corpo = self.versionamentoServicoGet('repos?details=false', timeout=15)
        except Exception:
            return []
        repos = corpo.get('repositories') if isinstance(corpo, dict) else corpo
        return [r for r in (repos or []) if isinstance(r, dict) and r.get('id')]

    def getVersionamentoDatasets(self, repoId):
        response = self.httpGet(
            url=self._servicoUrl('repos/{0}/datasets'.format(requests.utils.quote(str(repoId), safe='')))
        )
        if not response:
            return []
        corpo = self._corpoDoServico(response.json())
        datasets = corpo.get('datasets') if isinstance(corpo, dict) else corpo
        # 2.14.0 (fase 4): a classe aposentada que ainda vem na lista (`retired`) não se
        # importa: ela só se lê, para as versões velhas, e nada se grava nela.
        return [
            d['name'] if isinstance(d, dict) else d
            for d in (datasets or [])
            if (isinstance(d, dict) and d.get('name') and not d.get('retired')) or isinstance(d, str)
        ]

    def getVersionamentoJob(self, jobId):
        return self.versionamentoServicoGet(
            'jobs/{0}'.format(requests.utils.quote(str(jobId), safe=''))
        )

    def getIntegracoesBase(self, loteId=None):
        # `GET /api/versionamento/integracoes_base` (portão, 3.40.0): a trilha
        # da integração do lote na base (`versionamento.integracao_base`), as
        # mais novas primeiro. Leitura opcional da tela de acompanhamento: o
        # erro sobe como exceção, sem caixa, e a coluna diz que não leu.
        query = '?lote_id={0}'.format(int(loteId)) if loteId else ''
        return self._apiGetSemCaixa('versionamento/integracoes_base{0}'.format(query)) or []

    # --- A revisão do modelo (obra "o motor de versionamento versiona o modelo",
    # fase 1, SAP 3.63.0; contrato da obra, seção 6.3) ----------------------------
    #
    # A publicação de revisão nova na base fica só no SAP web (ela pede a leitura
    # do relatório inteiro); aqui a última publicação só se vê. O lote sobe só por
    # ordem do gerente, com simulação antes.

    def getModeloBase(self, dadoProducaoId):
        # `GET /modelo/base/:dado_producao_id`: a revisão da base, as revisões do
        # serviço e as publicações. Leitura opcional: o erro sobe sem caixa.
        return self._apiGetSemCaixa('versionamento/modelo/base/{0}'.format(int(dadoProducaoId))) or {}

    def getPublicacaoModelo(self, publicacaoId):
        return self._apiGetSemCaixa('versionamento/modelo/publicacao/{0}'.format(int(publicacaoId))) or {}

    def atualizarModeloLote(self, loteId, simular, motivo=None, dadoProducaoId=None):
        # `POST /modelo/lote/:lote_id/atualizar`: 202 `{atualizacao_id, job_id}`.
        # O aceite da perda vai com o motivo (piso de 10 caracteres no banco).
        corpo = {'simular': bool(simular), 'aceitar_perda': {'motivo': motivo.strip()} if motivo else None}
        if dadoProducaoId:
            corpo['dado_producao_id'] = int(dadoProducaoId)
        return self._apiPostEnvelope('versionamento/modelo/lote/{0}/atualizar'.format(int(loteId)), corpo)

    def receberClassesLote(self, loteId, simular, dadoProducaoId=None):
        # `POST /modelo/lote/:lote_id/receber_classes` (SAP 3.64.0, P12): o lote em dia
        # recebe as classes cadastradas que o clone dele não tem; 202 `{atualizacao_id,
        # job_id, classes}`, acompanhada como a atualização do modelo.
        corpo = {'simular': bool(simular)}
        if dadoProducaoId:
            corpo['dado_producao_id'] = int(dadoProducaoId)
        return self._apiPostEnvelope('versionamento/modelo/lote/{0}/receber_classes'.format(int(loteId)), corpo)

    def getAtualizacaoModelo(self, atualizacaoId):
        # A linha de `atualizacao_modelo`, com o andamento: lida na QgsTask, sem caixa.
        return self._apiGetSemCaixa('versionamento/modelo/atualizacao/{0}'.format(int(atualizacaoId))) or {}

    def getModelosAtrasados(self, loteId=None, dadoProducaoId=None):
        params = []
        if loteId:
            params.append('lote_id={0}'.format(int(loteId)))
        if dadoProducaoId:
            params.append('dado_producao_id={0}'.format(int(dadoProducaoId)))
        query = '?' + '&'.join(params) if params else ''
        return self._apiGetSemCaixa('versionamento/modelo/atrasados{0}'.format(query)) or []

    # --- Preparo da base de edição (decisão do chefe, 2026-12-03) -------------
    #
    # Duas funções separadas: CRIAR BANCO DE EDIÇÃO (o servidor cria o banco
    # PostGIS UTM e converte a extração nos MI escolhidos, e o registra como
    # origem de importação; credencial só no servidor) e IMPORTAR COMO BASE
    # (`POST /base` com a origem, que no fim cadastra o dado tipo 4).

    def criarBancoEdicao(self, loteId, mis, srid, nome=None, dadoProducaoIdExtracao=None):
        # 202 `{job_id, origem_id}`. `mi` nulo é "todos os MI do lote". Sem
        # `dado_producao_id_extracao` vale a única base versionada das UTs do
        # lote; com duas ou nenhuma o servidor responde 400 pedindo a escolha.
        # Sem `modelo` (SAP 3.61.0): o modelo é a EDGV Topo 2.0, e o servidor
        # tira do lote se aplica o corte da Carta Ortoimagem.
        corpo = {
            'lote_id': int(loteId),
            'mi': [str(m) for m in mis] if mis is not None else None,
            'srid': int(srid)
        }
        if nome:
            corpo['nome'] = nome
        if dadoProducaoIdExtracao:
            corpo['dado_producao_id_extracao'] = int(dadoProducaoIdExtracao)
        return self._apiPostEnvelope('versionamento/banco_edicao', corpo)

    def getBancoEdicaoJob(self, jobId):
        # Lido pela QgsTask (sem caixa): estado, progresso, log e as contagens
        # por classe da origem ao destino.
        return self._apiGetSemCaixa(
            'versionamento/banco_edicao/job/{0}'.format(requests.utils.quote(str(jobId), safe=''))
        )

    def getOrigensImportacao(self):
        return self._apiGet('versionamento/origens_importacao') or []

    def deletarOrigemImportacao(self, origemId):
        # Só a origem sem base importada: o servidor recusa a outra, com o motivo.
        response = self.httpDelete(
            url="{0}/versionamento/origens_importacao/{1}".format(self.getServer(), int(origemId))
        )
        if response:
            return response.json().get('message') or 'Origem excluída.'
        return None

    def aceitarPerdaOrigem(self, origemId, motivo):
        # A origem 'com_perda' (o conversor relatou perda) só vira base depois
        # que um gerente aceita a perda, com motivo (decisão do chefe,
        # 2026-12-03); a resposta traz a mensagem do servidor.
        return self._apiPostEnvelope(
            'versionamento/origens_importacao/{0}/aceitar_perda'.format(int(origemId)),
            {'motivo': motivo}
        )

    def importarBaseDeOrigem(self, origemId, nome):
        # `POST /api/versionamento/base` com a origem registrada pelo "Criar
        # Banco de Edição": 202 `{repositorio, job_id}`, e a tarefa `import` é
        # do serviço (`GET /servico/jobs/:id`).
        return self._apiPostEnvelope(
            'versionamento/base',
            {'origem_importacao_id': int(origemId), 'nome': nome}
        )

    # --- Conflitos do versionamento para o Gerente (obra F3 e F4, 2026-12-03) -
    #
    # Ver, destravar e auditar: o painel de conflitos por lote, a sessão aberta
    # só para ver, o histórico de decisões, a exportação e a presença no lote
    # (até a 2.5.0, painel e presença eram também por bloco, que saiu do SAP
    # 3.0 na 3.57.0). Leituras SEM caixa: quem chama mostra o motivo.

    def getConflitosLote(self, loteId):
        # Contagem por tipo, por operador e idade da sessão mais velha, com a
        # lista das sessões abertas.
        return self._apiGetSemCaixa('versionamento/lote/{0}/conflitos'.format(int(loteId))) or {}

    def getConflitosNivel(self, nivel, alvoId):
        if nivel == 'lote':
            return self.getConflitosLote(alvoId)
        raise Exception('Nível de conflitos desconhecido: {0}'.format(nivel))

    def getPresencaLote(self, loteId):
        # `GET /versionamento/lote/:id/presenca` (SAP 3.57.0): GeoJSON em
        # EPSG:4326 das UTs do lote com clone vivo e salvamento ainda não
        # integrado (ut_id, atividade_id, repo_id, operador, operador_login,
        # n_salvamentos, ultimo_salvamento) e `nao_lidos`, no envelope do SAP
        # ou cru.
        return self._corpoDoServico(self._getSemCaixa(
            '{0}/versionamento/lote/{1}/presenca'.format(self.getServer(), int(loteId))
        ))

    @staticmethod
    def _consultaEstados(estados):
        # `?estados=1`: cada decisão traz também `base`, `ours`, `theirs` e
        # `result` (`{id, properties, geometry}`, GeoJSON no SRID da classe).
        return '?estados=1' if estados else ''

    def getDecisoesAtividade(self, atividadeId, estados=False):
        # O histórico da sessão pendente da atividade pelo SAP:
        # `{decisions, truncated, repo_id}`, cada decisão com `nome` ao lado
        # do login; nulo quando a atividade não tem sessão pendente.
        return self._apiGetSemCaixa(
            'versionamento/atividade/{0}/sessao/decisoes{1}'.format(
                int(atividadeId), self._consultaEstados(estados))
        )

    # As rotas da sessão de conflito da atividade pelo SAP (3.56.0), do executor
    # e do gerente: o repasse ao serviço não aceita PUT, e o `SessionResolver`
    # sem estas rotas tentava `PUT repos/.../cursor` e `.../review` pelo repasse
    # e levava 403 (fumaça do painel, `conferir_chamadas`, 2026-12-05).
    def getItensAtividade(self, atividadeId, parametros=None):
        from urllib.parse import urlencode
        consulta = '?' + urlencode(parametros) if parametros else ''
        return self._apiGetSemCaixa(
            'versionamento/atividade/{0}/sessao/itens{1}'.format(int(atividadeId), consulta))

    def _apiPutSemCaixa(self, endpoint, corpo):
        resposta = self.httpPutJson("{0}/{1}".format(self.getServer(), endpoint), corpo)
        dados = resposta.json() if resposta is not None else None
        return dados.get('dados') if isinstance(dados, dict) else dados

    def putRevisaoItemAtividade(self, atividadeId, classe, dsgId, revisado, nota=None):
        return self._apiPutSemCaixa(
            'versionamento/atividade/{0}/sessao/itens/{1}/{2}/revisao'.format(
                int(atividadeId), self._seg(classe), self._seg(dsgId)),
            {'reviewed': bool(revisado), 'note': nota})

    def putCursorAtividade(self, atividadeId, classe, dsgId):
        return self._apiPutSemCaixa(
            'versionamento/atividade/{0}/sessao/cursor'.format(int(atividadeId)),
            {'class': classe, 'dsg_id': dsgId})

    def rotasDaSessao(self, atividadeId):
        """O adaptador `sap` do `SessionResolver` (mesma forma do SAP Operador,
        `remoteSapCtrl.sessionRoutes`), para a sessão da atividade `atividadeId`."""
        sap = self

        class RotasDaSessao:
            def review(self, classe, dsgId, revisado, nota):
                return sap.putRevisaoItemAtividade(atividadeId, classe, dsgId, revisado, nota)

            def cursor(self, classe, dsgId):
                return sap.putCursorAtividade(atividadeId, classe, dsgId)

            def decisions(self):
                return sap.getDecisoesAtividade(atividadeId)

            def items(self, params=None):
                return sap.getItensAtividade(atividadeId, params)

        return RotasDaSessao()

    @staticmethod
    def _seg(valor):
        return requests.utils.quote(str(valor), safe='')

    def getSessaoVersionamento(self, repoId, sessaoId):
        return self.versionamentoServicoGet(
            'repos/{0}/sessions/{1}'.format(self._seg(repoId), self._seg(sessaoId))
        )

    def getItensSessaoVersionamento(self, repoId, sessaoId, soConflitos=True, cursor=None, limite=100):
        # Os itens da sessão (só leitura): com `ours_meta`, `theirs_meta` e
        # `review` desde a obra dos conflitos. `cursor` é `{dataset, id}`.
        from urllib.parse import urlencode
        parametros = {'limit': int(limite), 'conflicts': 'true' if soConflitos else 'false'}
        if cursor:
            parametros.update(after_dataset=cursor['dataset'], after_id=cursor['id'])
        return self.versionamentoServicoGet(
            'repos/{0}/sessions/{1}/items?{2}'.format(
                self._seg(repoId), self._seg(sessaoId), urlencode(parametros))
        )

    def getDecisoesSessao(self, repoId, sessaoId, estados=False):
        # Pelo repasse, para a sessão que não é de atividade (a da integração).
        return self.versionamentoServicoGet(
            'repos/{0}/sessions/{1}/decisions{2}'.format(
                self._seg(repoId), self._seg(sessaoId), self._consultaEstados(estados))
        )

    def getDecisoesFeicao(self, repoId, classe, dsgId, estados=False):
        return self.versionamentoServicoGet(
            'repos/{0}/features/{1}/{2}/decisions{3}'.format(
                self._seg(repoId), self._seg(classe), self._seg(dsgId), self._consultaEstados(estados))
        )

    def getSridsDatasets(self, repoId):
        # `{classe: srid}` do repositório (`GET repos/:repo/datasets` pelo
        # repasse): o SRID em que vêm as geometrias dos estados do histórico.
        corpo = self.versionamentoServicoGet('repos/{0}/datasets'.format(self._seg(repoId)))
        datasets = corpo.get('datasets') if isinstance(corpo, dict) else corpo
        return {
            d['name']: d.get('srid') for d in (datasets or [])
            if isinstance(d, dict) and d.get('name') and d.get('srid')
        }

    def exportarConflitos(self, nivel, alvoId, formato, destino):
        # `GET /versionamento/lote/:id/exportar_conflitos?formato=` para o
        # arquivo `destino`, por um `.part` renomeado só completo. Devolve o
        # número de bytes gravados.
        if formato not in FORMATOS_EXPORTACAO_CONFLITOS:
            raise Exception('Formato de exportação desconhecido: {0}'.format(formato))
        if nivel == 'lote':
            response = self._requestSemCaixa(
                'get',
                '{0}/versionamento/lote/{1}/exportar_conflitos?formato={2}'.format(
                    self.getServer(), int(alvoId), formato),
                stream=True
            )
        else:
            raise Exception('Nível de conflitos desconhecido: {0}'.format(nivel))
        # O servidor responde o ARQUIVO, fora do envelope (`enviarExportacao`
        # de `versionamento_route.js`): GeoJSON ou CSV com ponto e vírgula. O
        # que vier como JSON do SAP é recusa e não se grava como arquivo.
        parcial = destino + '.part'
        try:
            if not response.ok:
                raise self._erroDaResposta(response)
            tipo = (response.headers.get('Content-Type') or '').split(';')[0].strip().lower()
            if tipo == 'application/json':
                raise self._erroDaResposta(response)
            total = 0
            with open(parcial, 'wb') as f:
                for pedaco in response.iter_content(chunk_size=1024 * 1024):
                    if pedaco:
                        f.write(pedaco)
                        total += len(pedaco)
            os.replace(parcial, destino)
            return total
        except Exception:
            if os.path.exists(parcial):
                os.remove(parcial)
            raise
        finally:
            response.close()
