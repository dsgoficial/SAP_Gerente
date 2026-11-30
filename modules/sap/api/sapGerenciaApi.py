# -*- coding: utf-8 -*-
"""Rotas de /gerencia: atividades, filas, permissoes, perfis de producao, FME.

Mixin do SapHttp: usa os helpers de SapHttpCore (_apiGet, httpGet etc.) via self."""
from .sapHttpCore import TIMEOUT


class SapGerenciaApi(object):

    def getProductionProfiles(self):
        response = self.httpGet(
            url="{0}/gerencia/perfil_producao".format(self.getServer())
        )
        if response:
            return response.json()['dados']
        return [{'nome': 'Sem perfis de produção', 'id': False}]
    
    def createProductionProfiles(self, data):
        return self._apiCreate('gerencia/perfil_producao', 'perfil_producao', data)

    def updateProductionProfiles(self, data):
        return self._apiUpdate('gerencia/perfil_producao', 'perfil_producao', data)

    def deleteProductionProfiles(self, data):
        return self._apiDelete('gerencia/perfil_producao', 'perfil_producao_ids', data)

    def advanceActivityToNextStep(self, activityIds, endStep):
        response = self.httpPostJson(
            url="{0}/gerencia/atividade/avancar".format(self.getServer()),
            postData={
                "atividade_ids" : activityIds,
                "concluida" : endStep
            }
        )
        if response:
            return response.json()['message']
        return None

    def createPriorityGroupActivity(self, activityIds, priority, profileId):
        fila = []
        for a in activityIds:
            aux = {
                "atividade_id" : a,
                "prioridade" : int(priority),
                "perfil_producao_id" : profileId
            }
            fila.append(aux)

        response = self.httpPostJson(
            url="{0}/gerencia/fila_prioritaria_grupo".format(self.getServer()),
            postData={
                "fila_prioritaria_grupo": fila
            }
        )
        if response:
            return response.json()['message']
        return None

    def fillCommentActivity(self, activityIds, commentActivity, commentWorkspace):
        response = self.httpPutJson(
            url="{0}/gerencia/observacao".format(self.getServer()),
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
            url="{0}/gerencia/atividade/{1}/observacao".format(self.getServer(), activityId)
        )
        return response.json()['dados']

    def openActivity(self, activityId):
        response = self.httpGet(
            url="{0}/gerencia/atividade/{1}".format(self.getServer(), activityId),
        )
        if response:
            return response.json()
        return None

    #interface
    def openNextActivityByUser(self, userId, nextActivity):
        params = '?proxima=true' if nextActivity else ''
        response = self.httpGet(
            url="{0}/gerencia/atividade/usuario/{1}{2}".format(self.getServer(), userId, params)
        )
        if response:
            return response.json()
        return None
        
    #interface
    def lockWorkspace(self, workspacesIds):
        response = self.httpPostJson(
            url="{0}/gerencia/unidade_trabalho/disponivel".format(self.getServer()),
            postData={
                "unidade_trabalho_ids" : workspacesIds,
                "disponivel" : False
            }
        )
        if response:
            return response.json()['message']
        return None

    #interface
    def pauseActivity(self, workspacesIds):
        return self._apiCreate('gerencia/atividade/pausar', 'unidade_trabalho_ids', workspacesIds)

    #interface
    def restartActivity(self, workspacesIds):
        return self._apiCreate('gerencia/atividade/reiniciar', 'unidade_trabalho_ids', workspacesIds)
    
    #interface
    def returnActivityToPreviousStep(self, activityIds, preserveUser):
        response = self.httpPostJson(
            url="{0}/gerencia/atividade/voltar".format(self.getServer()),
            postData={
                "atividade_ids" : activityIds,
                "manter_usuarios" : preserveUser
            }
        )
        if response:
            return response.json()['message']
        return None

    #interface
    def setPriorityActivity(self, activityIds, priority, userId):
        fila = {
            "atividade_ids" : activityIds,
            "prioridade" : int(priority),
            "usuario_prioridade_id" : userId
        }

        response = self.httpPostJson(
            url="{0}/gerencia/fila_prioritaria".format(self.getServer()),
            postData=fila
        )
        if response:
            return response.json()['message']
        return None

     #interface
    def unlockWorkspace(self, workspacesIds):
        response = self.httpPostJson(
            url="{0}/gerencia/unidade_trabalho/disponivel".format(self.getServer()),
            postData={
                "unidade_trabalho_ids" : workspacesIds,
                "disponivel" : True
            }
        )
        if response:
            return response.json()['message']
        return None

    def getQgisProject(self):
        response = self.httpGet(
            url="{0}/gerencia/projeto_qgis".format(self.getServer())
        )
        if response:
            return response.json()['dados']['projeto']
        return []

    def getLayersQgisProject(self, projectInProgress, block, lotInProgress):
        # Construir os parâmetros da query
        params = []
        
        if projectInProgress:
            params.append('em_andamento_projeto=true')
            
        if lotInProgress:
            params.append('em_andamento_lote=true')
            
        if block:
            params.append(f'bloco={block["id"]}')
        
        # Juntar os parâmetros com &
        query_string = '?' + '&'.join(params) if params else ''
        
        response = self.httpGet(
            url="{0}/gerencia/view_acompanhamento{1}".format(self.getServer(), query_string)
        )
        
        if response:
            return response.json()['dados']
        return []

    def resetPrivileges(self):
        response = self.httpPut(
            url="{0}/gerencia/atividades/permissoes".format(self.getServer()),
            timeout=60*5
        )
        if response:
            return response.json()['message']
        return None

    def revokePrivileges(self, dbHost, dbPort, dbName):
        response = self.httpPostJson(
            url="{0}/gerencia/banco_dados/revogar_permissoes".format(self.getServer()),
            postData={
                "servidor" : dbHost,
                "porta" : int(dbPort),
                "banco" : dbName
            }
        )
        if response:
            return response.json()['message']
        return None

    def getProfileProductionStep(self):
        return self._apiGet('gerencia/perfil_producao_etapa')

    def createProfileProductionStep(self, data):
        return self._apiCreate('gerencia/perfil_producao_etapa', 'perfil_producao_etapa', data)

    def updateProfileProductionStep(self, data):
        return self._apiUpdate('gerencia/perfil_producao_etapa', 'perfil_producao_etapa', data)

    def deleteProfileProductionStep(self, data):
        return self._apiDelete('gerencia/perfil_producao_etapa', 'perfil_producao_etapa_ids', data)

    def getUserProfileProduction(self):
        return self._apiGet('gerencia/perfil_producao_operador')

    def createUserProfileProduction(self, data):
        return self._apiCreate('gerencia/perfil_producao_operador', 'perfil_producao_operador', data)

    def updateUserProfileProduction(self, data):
        return self._apiUpdate('gerencia/perfil_producao_operador', 'perfil_producao_operador', data)

    def deleteUserProfileProduction(self, data):
        return self._apiDelete('gerencia/perfil_producao_operador', 'perfil_producao_operador_ids', data)

    def getUserBlocks(self):
        return self._apiGet('gerencia/perfil_bloco_operador')

    def createUserBlockProduction(self, data):
        return self._apiCreate('gerencia/perfil_bloco_operador', 'perfil_bloco_operador', data)

    def updateUserBlockProduction(self, data):
        return self._apiUpdate('gerencia/perfil_bloco_operador', 'perfil_bloco_operador', data)

    def deleteUserBlockProduction(self, data):
        return self._apiDelete('gerencia/perfil_bloco_operador', 'perfil_bloco_operador_ids', data)

    def updateLayersQgisProject(self):
        response = self.httpPut(
            url="{0}/gerencia/refresh_views".format(self.getServer())
        )
        if response:
            return response.json()['message']
        return None

    def revokeUserPrivileges(self, data):
        response = self.httpPostJson(
            url="{0}/gerencia/banco_dados/revogar_permissoes_usuario".format(self.getServer()),
            postData=data
        )
        if response:
            return response.json()['message']
        return None

    def getQgisVersion(self):
        return self._apiGet('gerencia/versao_qgis')

    def updateQgisVersion(self, data):
        response = self.httpPutJson(
            url="{0}/gerencia/versao_qgis".format(self.getServer()),
            postData=data
        )
        if response:
            return response.json()['message']
        return None

    def getPlugins(self):
        return self._apiGet('gerencia/plugins')

    def updatePlugins(self, data):
        return self._apiUpdate('gerencia/plugins', 'plugins', data)

    def createPlugins(self, data):
        return self._apiCreate('gerencia/plugins', 'plugins', data)

    def deletePlugins(self, data):
        return self._apiDelete('gerencia/plugins', 'plugins_ids', data)

    def getShortcuts(self):
        return self._apiGet('gerencia/atalhos')

    def updateShortcuts(self, data):
        return self._apiUpdate('gerencia/atalhos', 'qgis_shortcuts', data)

    def createShortcuts(self, data):
        return self._apiCreate('gerencia/atalhos', 'qgis_shortcuts', data)

    def deleteShortcuts(self, data):
        return self._apiDelete('gerencia/atalhos', 'qgis_shortcuts_ids', data)

    def getProblemActivity(self):
        return self._apiGet('gerencia/problema_atividade')

    def updateProblemActivity(self, data):
        return self._apiUpdate('gerencia/problema_atividade', 'problema_atividade', data)

    def startLocalMode(self, activityId, userId):
        response = self.httpPutJson(
            url="{0}/gerencia/iniciar_modo_local".format(self.getServer()),
            postData={
                'atividade_id': activityId,
                'usuario_id': userId
            },
            timeout=TIMEOUT
        )
        if response:
            return response.json()['message']
        return None

    def createChangeReport(self, data):
        return self._apiCreate('gerencia/relatorio_alteracao', 'relatorio_alteracao', data)

    def deleteChangeReport(self, data):
        return self._apiDelete('gerencia/relatorio_alteracao', 'relatorio_alteracao_ids', data)

    def getChangeReport(self):
        return self._apiGet('gerencia/relatorio_alteracao')

    def updateChangeReport(self, data):
        return self._apiUpdate('gerencia/relatorio_alteracao', 'relatorio_alteracao', data)

    def resetPropertiesUT(self, data):
        return self._apiUpdate('gerencia/unidade_trabalho/propriedades', 'unidades_trabalho', data)

    def getRemotePluginsPath(self):
        response = self.httpGet(
            url="{0}/gerencia/plugin_path".format(self.getServer())
        )
        if response:
            return response.json()
        return {}

    def updateRemotePluginsPath(self, pluginPath):
        return self._apiUpdate('gerencia/plugin_path', 'plugin_path', pluginPath)
    
    def createFilaPrioritaria(self, data):
        return self._apiCreate('gerencia/fila_prioritaria', 'fila_prioritaria', data)

    def deleteFilaPrioritaria(self, data):
        return self._apiDelete('gerencia/fila_prioritaria', 'fila_prioritaria_ids', data)

    def getFilaPrioritaria(self):
        return self._apiGet('gerencia/fila_prioritaria')

    def updateFilaPrioritaria(self, data):
        return self._apiUpdate('gerencia/fila_prioritaria', 'fila_prioritaria', data)

    def getFilaPrioritariaGrupo(self):
        return self._apiGet('gerencia/fila_prioritaria_grupo')

    def updateFilaPrioritariaGrupo(self, data):
        return self._apiUpdate('gerencia/fila_prioritaria_grupo', 'fila_prioritaria_grupo', data)

    def deleteFilaPrioritariaGrupo(self, ids):
        return self._apiDelete('gerencia/fila_prioritaria_grupo', 'fila_prioritaria_grupo_ids', ids)
    
    ###############################
    def createPITs(self, data):
        return self._apiCreate('gerencia/pit', 'pit', data)

    def deletePITs(self, data):
        return self._apiDelete('gerencia/pit', 'pit_ids', data)

    def getPITs(self):
        return self._apiGet('gerencia/pit')

    def getProducaoDetalhada(self, ano):
        return self._apiGet('gerencia/pit/producao_detalhada/{0}'.format(ano))

    def updatePITs(self, data):
        return self._apiUpdate('gerencia/pit', 'pit', data)
    
    def getAlteracaoFluxo(self):
        response = self.httpGet(
            url="{0}/gerencia/alteracao_fluxo".format(self.getServer())
        )
        if response:
            return response.json().get('dados', [])
        return []

    def atualizaAlteracaoFluxo(self, data):
        return self._apiUpdate('gerencia/alteracao_fluxo', 'alteracao_fluxo', data)
