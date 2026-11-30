# -*- coding: utf-8 -*-
"""Nucleo do cliente REST do SAP: sessao, autenticacao, tentativas e os helpers
_apiGet/_apiCreate/_apiUpdate/_apiDelete usados pelos mixins por dominio."""
import json
import requests
from urllib.parse import urlencode
from SAP_Gerente.modules.sap.factories.loginSingleton import LoginSingleton
from SAP_Gerente.modules.utils.factories.utilsFactory import UtilsFactory
import logging

logger = logging.getLogger(__name__)

SSL_VERIFY = False
TIMEOUT = 60 * 2


class SapHttpCore(object):

    def __init__(self, 
            qgis, 
            fmeCtrl,
            loginSingleton=LoginSingleton,
            messageFactory=UtilsFactory().createMessageFactory()
        ):
        super(SapHttpCore, self).__init__()
        self.qgis = qgis
        self.fmeCtrl = fmeCtrl
        self.messageFactory = messageFactory
        self.loginView = loginSingleton.getInstance(loginCtrl=self)
        self.server = None
        self.token = None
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
            logger.exception('Falha em SapHttpCore.authUser')
            self.showErrorMessageBox(self.loginView, 'Aviso', str(e))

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
            logger.warning('Falha ignorada em SapHttpCore._reAuth', exc_info=True)
            return False
        finally:
            self._isReAuthenticating = False

    def _requestWithRetry(self, method, url, **kwargs):
        headers = kwargs.get('headers', {}) or {}
        if self.getToken():
            headers['authorization'] = self.getToken()
        kwargs['headers'] = headers
        kwargs.setdefault('timeout', TIMEOUT)
        response = getattr(self.session, method)(url, **kwargs)
        if response.status_code == 403 and not self._isReAuthenticating and self._reAuth():
            kwargs['headers']['authorization'] = self.getToken()
            response = getattr(self.session, method)(url, **kwargs)
        if not self.checkError(response):
            return None
        return response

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

    def validVersion(self, responseJson):
        return ('version' in responseJson and responseJson['version'].split('.')[0] == '2')

    def isAdminUser(self, responseJson):
        return ('administrador' in responseJson['dados'] and responseJson['dados']['administrador'])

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
        if response.status_code == 403:
            self.showErrorMessageBox(self.qgis.getMainWindow(), 'Aviso', 'Token expirado, faça o login novamente!')
            return False
        if not response.ok:
            self.showErrorMessageBox(self.qgis.getMainWindow(), 'Aviso', response.json()['message'])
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

    def _apiGetQuery(self, endpoint, **params):
        """GET com parametros de consulta; os vazios (None ou '') sao omitidos."""
        query = urlencode({k: v for k, v in params.items() if v not in (None, '')})
        return self._apiGet(endpoint + ('?' + query if query else ''))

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
