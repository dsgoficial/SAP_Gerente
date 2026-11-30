# -*- coding: utf-8 -*-
"""Rotas de /projeto: projetos, lotes, blocos, unidades de trabalho, estilos, regras, perfis, insumos.

Mixin do SapHttp: usa os helpers de SapHttpCore (_apiGet, httpGet etc.) via self."""
from .sapHttpCore import TIMEOUT


class SapProjetoApi(object):

    def getStyles(self):
        return self._apiGet('projeto/estilos')

    def getGroupStyles(self):
        return self._apiGet('projeto/grupo_estilos')

    def createGroupStyles(self, data):
        return self._apiCreate('projeto/grupo_estilos', 'grupo_estilos', data)

    def deleteGroupStyles(self, data):
        return self._apiDelete('projeto/grupo_estilos', 'grupo_estilos_ids', data)

    def updateGroupStyles(self, data):
        return self._apiUpdate('projeto/grupo_estilos', 'grupo_estilos', data)

    def createStyles(self, data):
        return self._apiCreate('projeto/estilos', 'estilos', data)

    def updateStyles(self, data):
        return self._apiUpdate('projeto/estilos', 'estilos', data)

    def deleteStyles(self, ids):
        return self._apiDelete('projeto/estilos', 'estilos_ids', ids)

    def getModels(self):
        return self._apiGet('projeto/modelos')

    def createModels(self, data):
        return self._apiCreate('projeto/modelos', 'modelos', data)

    def updateModels(self, data):
        return self._apiUpdate('projeto/modelos', 'modelos', data)

    def deleteModels(self, ids):
        return self._apiDelete('projeto/modelos', 'modelos_ids', ids)

    def getRules(self):
        return self._apiGet('projeto/regras')

    def createRules(self, data):
        return self._apiCreate('projeto/regras', 'regras', data)

    def updateRules(self, data):
        return self._apiUpdate('projeto/regras', 'regras', data)

    def deleteRules(self, ids):
        return self._apiDelete('projeto/regras', 'regras_ids', ids)

    def deleteActivities(self, activityIds):
        return self._apiDelete('projeto/atividades', 'atividades_ids', activityIds)
    
    def createActivities(self, data):
        response = self.httpPostJson(
            url="{0}/projeto/atividades".format(self.getServer()),
            postData=data    
        )
        if response:
            return response.json()['message']
        return None

    def getDatabases(self):
        return self._apiGet('projeto/banco_dados')

    def getAuthDatabase(self):
        return self._apiGet('projeto/login')

    def importLayers(self, layersImported):
        return self._apiCreate('projeto/configuracao/camadas', 'camadas', layersImported)

    def getLayers(self):
        return self._apiGet('projeto/configuracao/camadas')

    def getLayersProductionLines(self):
        return self._apiGet('projeto/configuracao/camadas/linha_producao')

    def deleteLayers(self, layersIds):
        return self._apiDelete('projeto/configuracao/camadas', 'camadas_ids', layersIds)

    def updateLayers(self, layersData):
        return self._apiUpdate('projeto/configuracao/camadas', 'camadas', layersData)

    def getLots(self):
        return self._apiGet('projeto/lote?status=execucao')

    def getAllLots(self):
        return self._apiGet('projeto/lote')

    def getWorkUnitsByLot(self, lotId):
        return self._apiGet('projeto/unidade_trabalho?lote_id={0}'.format(lotId))

    def alterBlock(self, workspacesIds, lotId):
        response = self.httpPutJson(
            url="{0}/projeto/unidade_trabalho/bloco".format(self.getServer()),
            postData={
                'unidade_trabalho_ids': workspacesIds,
                'bloco_id': lotId
            }    
        )
        if response:
            return response.json()['message']
        return None

    def getFmeServers(self):
        return self._apiGet('projeto/configuracao/gerenciador_fme')

    def createFmeServers(self, fmeServers):
        return self._apiCreate('projeto/configuracao/gerenciador_fme', 'gerenciador_fme', fmeServers)

    def updateFmeServers(self, fmeServers):
        return self._apiUpdate('projeto/configuracao/gerenciador_fme', 'gerenciador_fme', fmeServers)

    def deleteFmeServers(self, fmeServersIds):
        return self._apiDelete('projeto/configuracao/gerenciador_fme', 'servidores_id', fmeServersIds)

    def getFmeProfiles(self):
        return self._apiGet('projeto/configuracao/perfil_fme')

    def createFmeProfiles(self, fmeProfiles):
        return self._apiCreate('projeto/configuracao/perfil_fme', 'perfis_fme', fmeProfiles)

    def updateFmeProfiles(self, fmeProfiles):
        return self._apiUpdate('projeto/configuracao/perfil_fme', 'perfis_fme', fmeProfiles)

    def deleteFmeProfiles(self, fmeProfilesIds):
        return self._apiDelete('projeto/configuracao/perfil_fme', 'perfil_fme_ids', fmeProfilesIds)
    
    def getPhases(self):
        return self._apiGet('projeto/fases')

    def getSubphases(self):
        return self._apiGet('projeto/subfases')

    def getActiveSubphases(self):
        return self._apiGet('projeto/subfases?status=ativo')

    def getSteps(self):
        return self._apiGet('projeto/etapas')

    def getInputTypes(self):
        return self._apiGet('projeto/tipo_insumo')

    def getAllInputGroups(self):
        return self._apiGet('projeto/grupo_insumo')

    def getInputGroups(self):
        return self._apiGet('projeto/grupo_insumo?disponivel=true')

    def createInputGroups(self, inputGroups):
        return self._apiCreate('projeto/grupo_insumo', 'grupo_insumos', inputGroups)

    def updateInputGroups(self, inputGroups):
        return self._apiUpdate('projeto/grupo_insumo', 'grupo_insumos', inputGroups)

    def deleteInputGroups(self, inputGroupIds):
        return self._apiDelete('projeto/grupo_insumo', 'grupo_insumos_ids', inputGroupIds)

    def getInsumos(self, grupoInsumoId=None, tipoInsumoCode=None):
        params = []
        if grupoInsumoId is not None:
            params.append('grupo_insumo_id={0}'.format(int(grupoInsumoId)))
        if tipoInsumoCode is not None:
            params.append('tipo_insumo_id={0}'.format(tipoInsumoCode))
        endpoint = 'projeto/insumo'
        if params:
            endpoint += '?' + '&'.join(params)
        return self._apiGet(endpoint)

    def updateInsumos(self, insumos):
        return self._apiUpdate('projeto/insumo', 'insumos', insumos)

    def deleteInsumos(self, insumoIds):
        return self._apiDelete('projeto/insumo', 'insumo_ids', insumoIds)

    def getInsumosPorUT(self, unidadeTrabalhoId):
        return self._apiGet('projeto/unidade_trabalho/insumos?unidade_trabalho_id={0}'.format(unidadeTrabalhoId))

    def deleteAssociatedInputs(self, workspacesIds, inputGroupId):
        response = self.httpDeleteJson(
            url="{0}/projeto/unidade_trabalho/insumos".format(self.getServer()),
            postData={
                'unidade_trabalho_ids': workspacesIds,
                'grupo_insumo_id': inputGroupId
            }  
        )
        if response:
            return response.json()['message']
        return None

    def deleteWorkUnits(self, workspacesIds):
        return self._apiDelete('projeto/unidade_trabalho', 'unidade_trabalho_ids', workspacesIds)

    def getProductionLines(self):
        def sortByName(elem):
            return elem['linha_producao']
        response = self.httpGet(
            url="{0}/projeto/linha_producao".format(self.getServer())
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
            url="{0}/projeto/linha_producao?status=ativo".format(self.getServer())
        )
        if response:
            productionLines = response.json()['dados']
            productionLines.sort(key=sortByName)
            return productionLines
        return []

    def createInputs(self, inputGroupCode, inputGroupId, inputs):
        response = self.httpPostJson(
            url="{0}/projeto/insumo".format(self.getServer()),
            postData={
                'tipo_insumo': inputGroupCode,
                'grupo_insumo': inputGroupId,
                'insumos': inputs
            }   
        )
        if response:
            return response.json()['message']
        return None

    def createProducts(self, lotId, products):
        response = self.httpPostJson(
            url="{0}/projeto/produto".format(self.getServer()),
            postData={
                'lote_id': lotId,
                'produtos': products
            }
        )
        if response:
            return response.json()['message']
        return None

    def getProductsByLot(self, lote_id):
        return self._apiGet('projeto/produto?lote_id={0}'.format(lote_id))

    def updateProducts(self, products):
        return self._apiUpdate('projeto/produto', 'produtos', products)

    def getRoutines(self):
        return self._apiGet('projeto/tipo_rotina')

    def getAssociationStrategies(self):
        return self._apiGet('projeto/tipo_estrategia_associacao')

    def associateInputs(self, workspacesIds, inputGroupId, associationStrategyId, defaultPath):
        response = self.httpPostJson(
            url="{0}/projeto/unidade_trabalho/insumos".format(self.getServer()),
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
            url="{0}/projeto/unidade_trabalho".format(self.getServer()),
            postData={
                'lote_id': lotId,
                'subfase_ids': subphaseIds,
                'unidades_trabalho': workUnits
            }   
        )
        if response:
            return response.json()['message']
        return None

    def getProductionData(self):
        return self._apiGet('projeto/dado_producao')

    def getProductionDataType(self):
        return self._apiGet('projeto/tipo_dado_producao')

    def copyWorkUnit(self, workspacesIds, stepsIds, associateInputs):
        response = self.httpPostJson(
            url="{0}/projeto/unidade_trabalho/copiar".format(self.getServer()),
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
        return self._apiGet('projeto/configuracao/perfil_modelo')

    def createModelProfiles(self, data):
        return self._apiCreate('projeto/configuracao/perfil_modelo', 'perfis_modelo', data)

    def updateModelProfiles(self, data):
        return self._apiUpdate('projeto/configuracao/perfil_modelo', 'perfis_modelo', data)

    def deleteModelProfiles(self, ids):
        return self._apiDelete('projeto/configuracao/perfil_modelo', 'perfil_modelo_ids', ids)

    def getRuleProfiles(self):
        return self._apiGet('projeto/configuracao/perfil_regras')

    def createRuleProfiles(self, data):
        return self._apiCreate('projeto/configuracao/perfil_regras', 'perfis_regras', data)

    def updateLinhaProducao(self, data):
        return self._apiUpdate('projeto/linha_producao', 'linhas_producao', data)

    def updateRuleProfiles(self, data):
        return self._apiUpdate('projeto/configuracao/perfil_regras', 'perfis_regras', data)

    def deleteRuleProfiles(self, ids):
        return self._apiDelete('projeto/configuracao/perfil_regras', 'perfil_regras_ids', ids)

    def getStyleProfiles(self):
        return self._apiGet('projeto/configuracao/perfil_estilos')

    def createStyleProfiles(self, data):
        return self._apiCreate('projeto/configuracao/perfil_estilos', 'perfis_estilos', data)

    def updateStyleProfiles(self, data):
        return self._apiUpdate('projeto/configuracao/perfil_estilos', 'perfis_estilos', data)

    def deleteStyleProfiles(self, ids):
        return self._apiDelete('projeto/configuracao/perfil_estilos', 'perfil_estilos_ids', ids)

    def getProjects(self):
        return self._apiGet('projeto/projetos?status=execucao')

    def getAllProjects(self):
        return self._apiGet('projeto/projetos')

    def getStepType(self):
        return self._apiGet('projeto/tipo_etapa')

    def getBlocks(self):
        return self._apiGet('projeto/bloco?status=execucao')

    def getAllBlocks(self):
        return self._apiGet('projeto/bloco')

    def createMenus(self, data):
        return self._apiCreate('projeto/menus', 'menus', data)

    def updateMenus(self, data):
        return self._apiUpdate('projeto/menus', 'menus', data)

    def deleteMenus(self, data):
        return self._apiDelete('projeto/menus', 'menus_ids', data)

    def getMenus(self):
        return self._apiGet('projeto/menus')

    def getMenuProfiles(self):
        return self._apiGet('projeto/configuracao/perfil_menu')

    def createMenuProfiles(self, data):
        return self._apiCreate('projeto/configuracao/perfil_menu', 'perfis_menu', data)

    def updateMenuProfiles(self, data):
        return self._apiUpdate('projeto/configuracao/perfil_menu', 'perfis_menu', data)

    def deleteMenuProfiles(self, data):
        return self._apiDelete('projeto/configuracao/perfil_menu', 'perfil_menu_ids', data)

    def createAllActivities(self, data):
        response = self.httpPostJson(
            url="{0}/projeto/atividades/todas".format(self.getServer()),
            postData=data,
            timeout=TIMEOUT
        )
        if response:
            return response.json()['message']
        return None

    def createDefaultStep(self, padraoCq, phaseId, lotId):
        response = self.httpPostJson(
            url="{0}/projeto/etapas/padrao".format(self.getServer()),
            postData={
                'padrao_cq': padraoCq,
                'fase_id': phaseId,
                'lote_id': lotId,
            },
            timeout=TIMEOUT
        )
        if response:
            return response.json()['message']
        return None

    def deleteWorkUnitActivities(self, workUnitIds):
        return self._apiDelete('projeto/unidade_trabalho/atividades', 'unidade_trabalho_ids', workUnitIds)

    def createProjects(self, data):
        return self._apiCreate('projeto/projetos', 'projetos', data)

    def deleteProjects(self, data):
        return self._apiDelete('projeto/projetos', 'projeto_ids', data)

    def updateProjects(self, data):
        return self._apiUpdate('projeto/projetos', 'projetos', data)

    def createLots(self, data):
        return self._apiCreate('projeto/lote', 'lotes', data)

    def deleteLots(self, data):
        return self._apiDelete('projeto/lote', 'lote_ids', data)

    def updateLots(self, data):
        return self._apiUpdate('projeto/lote', 'lotes', data)

    def createBlocks(self, data):
        return self._apiCreate('projeto/bloco', 'blocos', data)

    def deleteBlocks(self, data):
        return self._apiDelete('projeto/bloco', 'bloco_ids', data)

    def updateBlocks(self, data):
        return self._apiUpdate('projeto/bloco', 'blocos', data)

    def createProductionData(self, data):
        return self._apiCreate('projeto/dado_producao', 'dado_producao', data)

    def deleteProductionData(self, data):
        return self._apiDelete('projeto/dado_producao', 'dado_producao_ids', data)

    def updateProductionData(self, data):
        return self._apiUpdate('projeto/dado_producao', 'dado_producao', data)

    def createBlockInputs(self, data):
        response = self.httpPostJson(
            url="{0}/projeto/bloco/insumos".format(self.getServer()),
            postData=data
        )
        if response:
            return response.json()['message']
        return None

    def getProfileFinalization(self):
        return self._apiGet('projeto/configuracao/perfil_requisito_finalizacao')

    def updateProfileFinalization(self, data):
        return self._apiUpdate('projeto/configuracao/perfil_requisito_finalizacao', 'perfis_requisito', data)

    def createProfileFinalization(self, data):
        return self._apiCreate('projeto/configuracao/perfil_requisito_finalizacao', 'perfis_requisito', data)

    def deleteProfileFinalization(self, data):
        return self._apiDelete('projeto/configuracao/perfil_requisito_finalizacao', 'perfil_requisito_ids', data)

    def getAlias(self):
        return self._apiGet('projeto/alias')

    def updateAlias(self, data):
        return self._apiUpdate('projeto/alias', 'alias', data)

    def createAlias(self, data):
        return self._apiCreate('projeto/alias', 'alias', data)

    def deleteAlias(self, data):
        return self._apiDelete('projeto/alias', 'alias_ids', data)

    def getAliasProfile(self):
        return self._apiGet('projeto/configuracao/perfil_alias')

    def updateAliasProfile(self, data):
        return self._apiUpdate('projeto/configuracao/perfil_alias', 'perfis_alias', data)

    def createAliasProfile(self, data):
        return self._apiCreate('projeto/configuracao/perfil_alias', 'perfis_alias', data)

    def deleteAliasProfile(self, data):
        return self._apiDelete('projeto/configuracao/perfil_alias', 'perfis_alias_ids', data)

    def getStatusDomain(self):
        return self._apiGet('projeto/status')

    def getShowTypes(self):
        return self._apiGet('projeto/tipo_exibicao')

    def getLineages(self):
        return self._apiGet('projeto/configuracao/perfil_linhagem')

    def updateLineages(self, data):
        return self._apiUpdate('projeto/configuracao/perfil_linhagem', 'perfis_linhagem', data)

    def createLineages(self, data):
        return self._apiCreate('projeto/configuracao/perfil_linhagem', 'perfis_linhagem', data)

    def deleteLineages(self, data):
        return self._apiDelete('projeto/configuracao/perfil_linhagem', 'perfil_linhagem_ids', data)

    def getThemes(self):
        return self._apiGet('projeto/temas')

    def updateThemes(self, data):
        return self._apiUpdate('projeto/temas', 'temas', data)

    def createThemes(self, data):
        return self._apiCreate('projeto/temas', 'temas', data)

    def deleteThemes(self, data):
        return self._apiDelete('projeto/temas', 'temas_ids', data)

    def getThemesProfile(self):
        return self._apiGet('projeto/configuracao/perfil_temas')

    def updateThemesProfile(self, data):
        return self._apiUpdate('projeto/configuracao/perfil_temas', 'perfis_temas', data)

    def createThemesProfile(self, data):
        return self._apiCreate('projeto/configuracao/perfil_temas', 'perfis_temas', data)

    def deleteThemesProfile(self, data):
        return self._apiDelete('projeto/configuracao/perfil_temas', 'perfil_temas_ids', data)

    def getHiddenColumns(self):
        return self._apiGet('projeto/colunas_ocultas')

    def updateHiddenColumns(self, data):
        return self._apiUpdate('projeto/colunas_ocultas', 'colunas_ocultas', data)

    def createHiddenColumns(self, data):
        return self._apiCreate('projeto/colunas_ocultas', 'colunas_ocultas', data)

    def deleteHiddenColumns(self, data):
        return self._apiDelete('projeto/colunas_ocultas', 'colunas_ocultas_ids', data)

    def getHiddenColumnsProfile(self):
        return self._apiGet('projeto/configuracao/perfil_colunas_ocultas')

    def updateHiddenColumnsProfile(self, data):
        return self._apiUpdate('projeto/configuracao/perfil_colunas_ocultas', 'perfis_colunas_ocultas', data)

    def createHiddenColumnsProfile(self, data):
        return self._apiCreate('projeto/configuracao/perfil_colunas_ocultas', 'perfis_colunas_ocultas', data)

    def deleteHiddenColumnsProfile(self, data):
        return self._apiDelete('projeto/configuracao/perfil_colunas_ocultas', 'perfil_colunas_ocultas_ids', data)

    def reshapeUT(self, workspacesId, reshapeGeom):
        response = self.httpPutJson(
            url="{0}/projeto/unidade_trabalho/reshape".format(self.getServer()),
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
            url="{0}/projeto/unidade_trabalho/cut".format(self.getServer()),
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
            url="{0}/projeto/unidade_trabalho/merge".format(self.getServer()),
            postData={
                'unidade_trabalho_ids': workspacesIds,
                'merge_geom': mergeGeom
            },
            timeout=TIMEOUT
        )
        if response:
            return response.json()['message']
        return None

    def createProductLine(self, data):
        response = self.httpPostJson(
            url="{0}/projeto/linha_producao".format(self.getServer()),
            postData=data,
            timeout=TIMEOUT
        )
        if response:
            return response.json()['message']
        return None

    def getProfileDifficultyType(self):
        return self._apiGet('projeto/tipo_perfil_dificuldade')

    def createProfileDifficulty(self, data):
        return self._apiCreate('projeto/configuracao/perfil_dificuldade_operador', 'perfis_dificuldade_operador', data)

    def deleteProfileDifficulty(self, data):
        return self._apiDelete('projeto/configuracao/perfil_dificuldade_operador', 'perfis_dificuldade_operador_ids', data)

    def getProfileDifficulty(self):
        return self._apiGet('projeto/configuracao/perfil_dificuldade_operador')

    def updateProfileDifficulty(self, data):
        return self._apiUpdate('projeto/configuracao/perfil_dificuldade_operador', 'perfis_dificuldade_operador', data)

    def copySetupLot(self, data):
        response = self.httpPostJson(
            url="{0}/projeto/configuracao/lote/copiar".format(self.getServer()),
            postData=data
        )
        if response:
            return response.json()['message']
        return None

    def createWorkflows(self, data):
        return self._apiCreate('projeto/workflow', 'workflows', data)

    def deleteWorkflows(self, data):
        return self._apiDelete('projeto/workflow', 'workflows_ids', data)

    def getWorkflows(self):
        return self._apiGet('projeto/workflow')

    def updateWorkflows(self, data):
        return self._apiUpdate('projeto/workflow', 'workflows', data)

    def createWorkflowProfiles(self, data):
        return self._apiCreate('projeto/configuracao/perfil_workflow_dsgtools', 'perfil_workflow_dsgtools', data)

    def deleteWorkflowProfiles(self, data):
        return self._apiDelete('projeto/configuracao/perfil_workflow_dsgtools', 'perfil_workflow_dsgtools_ids', data)

    def getWorkflowProfiles(self):
        return self._apiGet('projeto/configuracao/perfil_workflow_dsgtools')

    def updateWorkflowProfiles(self, data):
        return self._apiUpdate('projeto/configuracao/perfil_workflow_dsgtools', 'perfil_workflow_dsgtools', data)

    def deleteProducts(self, productsIds):
        return self._apiDelete('projeto/produto', 'produto_ids', productsIds)
