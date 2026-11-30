# -*- coding: utf-8 -*-
"""Rotas de /projeto da biblioteca de configuracoes: estilos, modelos, regras, menus, alias, temas, colunas ocultas, workflows e servidores FME.

Mixin do SapHttp: usa os helpers de SapHttpCore (_apiGet, httpGet etc.) via self."""


class SapBibliotecaApi(object):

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

    def getFmeServers(self):
        return self._apiGet('projeto/configuracao/gerenciador_fme')

    def createFmeServers(self, fmeServers):
        return self._apiCreate('projeto/configuracao/gerenciador_fme', 'gerenciador_fme', fmeServers)

    def updateFmeServers(self, fmeServers):
        return self._apiUpdate('projeto/configuracao/gerenciador_fme', 'gerenciador_fme', fmeServers)

    def deleteFmeServers(self, fmeServersIds):
        return self._apiDelete('projeto/configuracao/gerenciador_fme', 'servidores_id', fmeServersIds)

    def createMenus(self, data):
        return self._apiCreate('projeto/menus', 'menus', data)

    def updateMenus(self, data):
        return self._apiUpdate('projeto/menus', 'menus', data)

    def deleteMenus(self, data):
        return self._apiDelete('projeto/menus', 'menus_ids', data)

    def getMenus(self):
        return self._apiGet('projeto/menus')

    def getAlias(self):
        return self._apiGet('projeto/alias')

    def updateAlias(self, data):
        return self._apiUpdate('projeto/alias', 'alias', data)

    def createAlias(self, data):
        return self._apiCreate('projeto/alias', 'alias', data)

    def deleteAlias(self, data):
        return self._apiDelete('projeto/alias', 'alias_ids', data)

    def getThemes(self):
        return self._apiGet('projeto/temas')

    def updateThemes(self, data):
        return self._apiUpdate('projeto/temas', 'temas', data)

    def createThemes(self, data):
        return self._apiCreate('projeto/temas', 'temas', data)

    def deleteThemes(self, data):
        return self._apiDelete('projeto/temas', 'temas_ids', data)

    def getHiddenColumns(self):
        return self._apiGet('projeto/colunas_ocultas')

    def updateHiddenColumns(self, data):
        return self._apiUpdate('projeto/colunas_ocultas', 'colunas_ocultas', data)

    def createHiddenColumns(self, data):
        return self._apiCreate('projeto/colunas_ocultas', 'colunas_ocultas', data)

    def deleteHiddenColumns(self, data):
        return self._apiDelete('projeto/colunas_ocultas', 'colunas_ocultas_ids', data)

    def createWorkflows(self, data):
        return self._apiCreate('projeto/workflow', 'workflows', data)

    def deleteWorkflows(self, data):
        return self._apiDelete('projeto/workflow', 'workflows_ids', data)

    def getWorkflows(self):
        return self._apiGet('projeto/workflow')

    def updateWorkflows(self, data):
        return self._apiUpdate('projeto/workflow', 'workflows', data)
