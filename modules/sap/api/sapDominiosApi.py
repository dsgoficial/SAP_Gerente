# -*- coding: utf-8 -*-
"""Tabelas de dominio (tipo_*, status) e consultas auxiliares de banco de dados.

Mixin do SapHttp: usa os helpers de SapHttpCore (_apiGet, httpGet etc.) via self."""


class SapDominiosApi(object):

    def getDatabases(self):
        return self._apiGet('projeto/banco_dados')

    def getAuthDatabase(self):
        return self._apiGet('projeto/login')

    def getInputTypes(self):
        return self._apiGet('projeto/tipo_insumo')

    def getRoutines(self):
        return self._apiGet('projeto/tipo_rotina')

    def getAssociationStrategies(self):
        return self._apiGet('projeto/tipo_estrategia_associacao')

    def getProductionDataType(self):
        return self._apiGet('projeto/tipo_dado_producao')

    def getStepType(self):
        return self._apiGet('projeto/tipo_etapa')

    def getStatusDomain(self):
        return self._apiGet('projeto/status')

    def getShowTypes(self):
        return self._apiGet('projeto/tipo_exibicao')

    def getProfileDifficultyType(self):
        return self._apiGet('projeto/tipo_perfil_dificuldade')
