# -*- coding: utf-8 -*-
"""Rotas de /projeto da estrutura de producao: projetos, lotes, blocos, unidades de trabalho, produtos, linhas de producao, fases, etapas, atividades, dados de producao, insumos e camadas.

Mixin do SapHttp: usa os helpers de SapHttpCore (_apiGet, httpGet etc.) via self."""
from .sapHttpCore import TIMEOUT


class SapEstruturaApi(object):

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
    
    def getPhases(self):
        return self._apiGet('projeto/fases')

    def getSubphases(self):
        return self._apiGet('projeto/subfases')

    def getActiveSubphases(self):
        return self._apiGet('projeto/subfases?status=ativo')

    def getSteps(self):
        return self._apiGet('projeto/etapas')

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

    def updateLinhaProducao(self, data):
        return self._apiUpdate('projeto/linha_producao', 'linhas_producao', data)

    def getProjects(self):
        return self._apiGet('projeto/projetos?status=execucao')

    def getAllProjects(self):
        return self._apiGet('projeto/projetos')

    def getBlocks(self):
        return self._apiGet('projeto/bloco?status=execucao')

    def getAllBlocks(self):
        return self._apiGet('projeto/bloco')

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

    def deleteProducts(self, productsIds):
        return self._apiDelete('projeto/produto', 'produto_ids', productsIds)

    def getSituacaoSubfasesLote(self, loteId):
        return self._apiGet('projeto/lote/{0}/subfases'.format(int(loteId)))
