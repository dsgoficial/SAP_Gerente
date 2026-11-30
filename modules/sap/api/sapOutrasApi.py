import logging

logger = logging.getLogger(__name__)
# -*- coding: utf-8 -*-
"""Rotas de usuarios, microcontrole, acompanhamento, perigo, RH e demais.

Mixin do SapHttp: usa os helpers de SapHttpCore (_apiGet, httpGet etc.) via self."""


class SapOutrasApi(object):

    def getActivityDataById(self, activityId):
        acitivityData = self.openActivity(activityId)
        acitivityData['user'] = self.qgis.getSettingsVariable('sapmanager:user')
        acitivityData['password'] = self.qgis.getSettingsVariable('sapmanager:password')
        return acitivityData

    def getNextActivityDataByUser(self, userId, nextActivity):
        acitivityData = self.openNextActivityByUser(userId, nextActivity)
        acitivityData['user'] = self.qgis.getSettingsVariable('sapmanager:user')
        acitivityData['password'] = self.qgis.getSettingsVariable('sapmanager:password')
        return acitivityData

    def downloadQgisProject(self, destPath):
        try:
            projectXml = self.getQgisProject()
            with open(destPath, 'w') as f:
                f.write(projectXml)
            self.showInfoMessageBox(self.qgis.getMainWindow(), 'Aviso', 'Projeto criado com sucesso!')
        except Exception as e:
            logger.exception('Falha em SapOutrasApi.downloadQgisProject')
            self.showErrorMessageBox(self.qgis.getMainWindow(), 'Aviso', str(e))

    def getActiveUsers(self):
        response = self.httpGet(
            url="{0}/usuarios".format(self.getServer())
        )
        if response:
            activeUses = list(filter(lambda item: item['ativo'], response.json()['dados']))
            activeUses.sort(key=lambda item: item['nome'])
            return activeUses
        return [{'nome': 'Sem usuários', 'id': False}]

    def getUsers(self):
        response = self.httpGet(
            url="{0}/usuarios".format(self.getServer())
        )
        if response:
            users = response.json()['dados']
            users.sort(key=lambda item: item['nome'])
            return users
        return [{'nome': 'Sem usuários', 'id': False}]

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
            raise Exception("Versão do servidor sap errada")
        if not self.isAdminUser(responseJson):
            raise Exception("Usuário não é administrador")
        return responseJson

    def synchronizeUserInformation(self):
        response = self.httpPut(
            url="{0}/usuarios/sincronizar".format(self.getServer())
        )
        if response:
            return response.json()['message']
        return None

    def getUsersFromAuthService(self):
        return self._apiGet('usuarios/servico_autenticacao')

    def importUsersAuthService(self, usersIds):
        return self._apiCreate('usuarios', 'usuarios', usersIds)

    def updateUsersPrivileges(self, usersData):
        return self._apiUpdate('usuarios', 'usuarios', usersData)

    def deleteUserActivities(self, userId):
        response = self.httpDelete(
            url="{0}/perigo/atividades/usuario/{1}".format(self.getServer(), userId)
        )
        if response:
            return response.json()['message']
        return []

    def getRunningActivities(self):
        return self._apiGet('acompanhamento/atividades_em_execucao')

    def createMonitoringProfiles(self, data):
        return self._apiCreate('microcontrole/configuracao/perfil_monitoramento', 'perfis_monitoramento', data)

    def deleteMonitoringProfiles(self, data):
        return self._apiDelete('microcontrole/configuracao/perfil_monitoramento', 'perfis_monitoramento_ids', data)

    def getMonitoringProfiles(self):
        return self._apiGet('microcontrole/configuracao/perfil_monitoramento')

    def updateMonitoringProfiles(self, data):
        return self._apiUpdate('microcontrole/configuracao/perfil_monitoramento', 'perfis_monitoramento', data)

    def getMonitoringTypes(self):
        return self._apiGet('microcontrole/tipo_monitoramento')

    def getAtividadeSubfase(self):
        return self._apiGet('acompanhamento/atividade_subfase')

    def getDadosSiteAcompanhamentoZip(self):
        response = self.httpGet(
            url="{0}/acompanhamento/dados_site_acompanhamento".format(self.getServer())
        )
        if response:
            return response.content
        return None
    
    def deleteProductsWithoutUT(self):
        try:
            response = self.httpDelete(
                url="{0}/perigo/produtos_sem_unidade_trabalho".format(self.getServer())
            )
            if response:
                return True, response.json()['message']
            return False, "Falha na requisição do servidor."
        except Exception as e:
            logger.warning('Falha ignorada em SapOutrasApi.deleteProductsWithoutUT', exc_info=True)
            return False, f'Erro ao excluir produtos: {str(e)}'

    def deleteUTWithoutActivity(self):
        response = self.httpDelete(
            url="{0}/perigo/ut_sem_atividade".format(self.getServer())
        )
        if response:
            return response.json()['message']
        return []
    
    def deleteLoteWithoutProduct(self):
        try:
            response = self.httpDelete(
                url="{0}/perigo/lote_sem_produto".format(self.getServer())
            )
            if response:
                return True, response.json()['message']
            return False, "Falha na requisição do servidor."
        except Exception as e:
            logger.warning('Falha ignorada em SapOutrasApi.deleteLoteWithoutProduct', exc_info=True)
            return False, f'Erro ao excluir lotes: {str(e)}'
    
    def relatorioAtividades(self, data_inicio, data_fim):
        return self._apiGet('rh/atividades_por_periodo/{0}/{1}'.format(data_inicio, data_fim))

    def relatorioAtividadeByUsers(self, user_id, data_inicio, data_fim):
        return self._apiGet('rh/atividades_por_usuario_e_periodo/{0}/{1}/{2}'.format(user_id, data_inicio, data_fim))

    def relatorioByLots(self, data_inicio, data_fim):
        return self._apiGet('rh/lote_stats/{0}/{1}'.format(data_inicio, data_fim))

    def getResumoUsuario(self):
        response = self.httpGet(
            url="{0}/acompanhamento/resumo_usuario".format(self.getServer())
        )
        if response:
            return response.json().get('dados', [])
        return []

    def getUltimosLogin(self):
        return self._apiGet('acompanhamento/ultimos_login')

    def getUsuariosSemPerfil(self):
        return self._apiGet('acompanhamento/usuarios_sem_perfil')

    def getResumoFeicao(self, loteId=None, dataInicio=None, dataFim=None):
        return self._apiGetQuery('microcontrole/feicao/resumo', lote_id=loteId, data_inicio=dataInicio, data_fim=dataFim)

    def getAproveitamentoTela(self, usuarioId, dataInicio=None, dataFim=None):
        return self._apiGetQuery('microcontrole/tela/aproveitamento', usuario_id=usuarioId, data_inicio=dataInicio, data_fim=dataFim)

    def deleteLogsAntigos(self):
        response = self.httpDelete(url="{0}/perigo/log".format(self.getServer()))
        if response:
            return response.json()['message']
        return None
