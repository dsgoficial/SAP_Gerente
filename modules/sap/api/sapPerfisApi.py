# -*- coding: utf-8 -*-
"""Rotas de /projeto/configuracao dos perfis (estilo, modelo, regra, menu, alias, tema, colunas ocultas, workflow, FME, linhagem, dificuldade, finalizacao) e a copia de configuracao entre lotes.

Mixin do SapHttp: usa os helpers de SapHttpCore (_apiGet, httpGet etc.) via self."""


class SapPerfisApi(object):

    def getFmeProfiles(self):
        return self._apiGet('projeto/configuracao/perfil_fme')

    def createFmeProfiles(self, fmeProfiles):
        return self._apiCreate('projeto/configuracao/perfil_fme', 'perfis_fme', fmeProfiles)

    def updateFmeProfiles(self, fmeProfiles):
        return self._apiUpdate('projeto/configuracao/perfil_fme', 'perfis_fme', fmeProfiles)

    def deleteFmeProfiles(self, fmeProfilesIds):
        return self._apiDelete('projeto/configuracao/perfil_fme', 'perfil_fme_ids', fmeProfilesIds)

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

    def getMenuProfiles(self):
        return self._apiGet('projeto/configuracao/perfil_menu')

    def createMenuProfiles(self, data):
        return self._apiCreate('projeto/configuracao/perfil_menu', 'perfis_menu', data)

    def updateMenuProfiles(self, data):
        return self._apiUpdate('projeto/configuracao/perfil_menu', 'perfis_menu', data)

    def deleteMenuProfiles(self, data):
        return self._apiDelete('projeto/configuracao/perfil_menu', 'perfil_menu_ids', data)

    def getProfileFinalization(self):
        return self._apiGet('projeto/configuracao/perfil_requisito_finalizacao')

    def updateProfileFinalization(self, data):
        return self._apiUpdate('projeto/configuracao/perfil_requisito_finalizacao', 'perfis_requisito', data)

    def createProfileFinalization(self, data):
        return self._apiCreate('projeto/configuracao/perfil_requisito_finalizacao', 'perfis_requisito', data)

    def deleteProfileFinalization(self, data):
        return self._apiDelete('projeto/configuracao/perfil_requisito_finalizacao', 'perfil_requisito_ids', data)

    def getAliasProfile(self):
        return self._apiGet('projeto/configuracao/perfil_alias')

    def updateAliasProfile(self, data):
        return self._apiUpdate('projeto/configuracao/perfil_alias', 'perfis_alias', data)

    def createAliasProfile(self, data):
        return self._apiCreate('projeto/configuracao/perfil_alias', 'perfis_alias', data)

    def deleteAliasProfile(self, data):
        return self._apiDelete('projeto/configuracao/perfil_alias', 'perfis_alias_ids', data)

    def getLineages(self):
        return self._apiGet('projeto/configuracao/perfil_linhagem')

    def updateLineages(self, data):
        return self._apiUpdate('projeto/configuracao/perfil_linhagem', 'perfis_linhagem', data)

    def createLineages(self, data):
        return self._apiCreate('projeto/configuracao/perfil_linhagem', 'perfis_linhagem', data)

    def deleteLineages(self, data):
        return self._apiDelete('projeto/configuracao/perfil_linhagem', 'perfil_linhagem_ids', data)

    def getThemesProfile(self):
        return self._apiGet('projeto/configuracao/perfil_temas')

    def updateThemesProfile(self, data):
        return self._apiUpdate('projeto/configuracao/perfil_temas', 'perfis_temas', data)

    def createThemesProfile(self, data):
        return self._apiCreate('projeto/configuracao/perfil_temas', 'perfis_temas', data)

    def deleteThemesProfile(self, data):
        return self._apiDelete('projeto/configuracao/perfil_temas', 'perfil_temas_ids', data)

    def getHiddenColumnsProfile(self):
        return self._apiGet('projeto/configuracao/perfil_colunas_ocultas')

    def updateHiddenColumnsProfile(self, data):
        return self._apiUpdate('projeto/configuracao/perfil_colunas_ocultas', 'perfis_colunas_ocultas', data)

    def createHiddenColumnsProfile(self, data):
        return self._apiCreate('projeto/configuracao/perfil_colunas_ocultas', 'perfis_colunas_ocultas', data)

    def deleteHiddenColumnsProfile(self, data):
        return self._apiDelete('projeto/configuracao/perfil_colunas_ocultas', 'perfil_colunas_ocultas_ids', data)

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

    def createWorkflowProfiles(self, data):
        return self._apiCreate('projeto/configuracao/perfil_workflow_dsgtools', 'perfil_workflow_dsgtools', data)

    def deleteWorkflowProfiles(self, data):
        return self._apiDelete('projeto/configuracao/perfil_workflow_dsgtools', 'perfil_workflow_dsgtools_ids', data)

    def getWorkflowProfiles(self):
        return self._apiGet('projeto/configuracao/perfil_workflow_dsgtools')

    def updateWorkflowProfiles(self, data):
        return self._apiUpdate('projeto/configuracao/perfil_workflow_dsgtools', 'perfil_workflow_dsgtools', data)
