# -*- coding: utf-8 -*-
"""Rotas de /metadados: informacoes de produto e de edicao, sensores, imagens, classes.

Mixin do SapHttp: usa os helpers de SapHttpCore (_apiGet, httpGet etc.) via self."""


class SapMetadadosApi(object):

    
    ## Metadados (alimentam o JSON de edicao da carta)
    def getInformacoesEdicao(self):
        return self._apiGet('metadados/informacoes_edicao')

    def criaInformacoesEdicao(self, data):
        return self._apiCreate('metadados/informacoes_edicao', 'informacoes_edicao', data)

    def atualizaInformacoesEdicao(self, data):
        return self._apiUpdate('metadados/informacoes_edicao', 'informacoes_edicao', data)

    def deletaInformacoesEdicao(self, ids):
        return self._apiDelete('metadados/informacoes_edicao', 'informacoes_edicao_ids', ids)

    def getSensorCartaOrtoimagem(self):
        return self._apiGet('metadados/sensor_carta_ortoimagem')

    def criaSensorCartaOrtoimagem(self, data):
        return self._apiCreate('metadados/sensor_carta_ortoimagem', 'sensor_carta_ortoimagem', data)

    def atualizaSensorCartaOrtoimagem(self, data):
        return self._apiUpdate('metadados/sensor_carta_ortoimagem', 'sensor_carta_ortoimagem', data)

    def deletaSensorCartaOrtoimagem(self, ids):
        return self._apiDelete('metadados/sensor_carta_ortoimagem', 'sensor_carta_ortoimagem_ids', ids)

    def getImagensCartaOrtoimagem(self):
        return self._apiGet('metadados/imagens_carta_ortoimagem')

    def criaImagensCartaOrtoimagem(self, data):
        return self._apiCreate('metadados/imagens_carta_ortoimagem', 'imagens_carta_ortoimagem', data)

    def atualizaImagensCartaOrtoimagem(self, data):
        return self._apiUpdate('metadados/imagens_carta_ortoimagem', 'imagens_carta_ortoimagem', data)

    def deletaImagensCartaOrtoimagem(self, ids):
        return self._apiDelete('metadados/imagens_carta_ortoimagem', 'imagens_carta_ortoimagem_ids', ids)

    def getClassesComplementaresOrto(self):
        return self._apiGet('metadados/classes_complementares_orto')

    def criaClassesComplementaresOrto(self, data):
        return self._apiCreate('metadados/classes_complementares_orto', 'classes_complementares_orto', data)

    def atualizaClassesComplementaresOrto(self, data):
        return self._apiUpdate('metadados/classes_complementares_orto', 'classes_complementares_orto', data)

    def deletaClassesComplementaresOrto(self, ids):
        return self._apiDelete('metadados/classes_complementares_orto', 'classes_complementares_orto_ids', ids)

    def getPerfilClassesComplementaresOrto(self):
        return self._apiGet('metadados/perfil_classes_complementares_orto')

    def criaPerfilClassesComplementaresOrto(self, data):
        return self._apiCreate('metadados/perfil_classes_complementares_orto', 'perfil_classes_complementares_orto', data)

    def atualizaPerfilClassesComplementaresOrto(self, data):
        return self._apiUpdate('metadados/perfil_classes_complementares_orto', 'perfil_classes_complementares_orto', data)

    def deletaPerfilClassesComplementaresOrto(self, ids):
        return self._apiDelete('metadados/perfil_classes_complementares_orto', 'perfil_classes_complementares_orto_ids', ids)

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

    def getMetadadoXmlLote(self, loteId):
        response = self.httpGet(
            url="{0}/metadados/xml/lote/{1}".format(self.getServer(), loteId)
        )
        if response:
            return response.json()['dados']
        return []

    def getMetadadoXmlProduto(self, uuid):
        response = self.httpGet(
            url="{0}/metadados/xml/produto/{1}".format(self.getServer(), uuid)
        )
        if response:
            return response.json()['dados']
        return None

    def getInformacoesProduto(self):
        return self._apiGet('metadados/informacoes_produto')

    def criaInformacoesProduto(self, data):
        return self._apiCreate('metadados/informacoes_produto', 'informacoes_produto', data)

    def atualizaInformacoesProduto(self, data):
        return self._apiUpdate('metadados/informacoes_produto', 'informacoes_produto', data)

    def deletaInformacoesProduto(self, ids):
        return self._apiDelete('metadados/informacoes_produto', 'informacoes_produto_ids', ids)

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

    def atualizaMetadadoUsuarios(self, data):
        return self._apiUpdate('metadados/usuario', 'usuario', data)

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

    def updatePalavraChaveProduto(self, data):
        return self._apiUpdate('metadados/palavra_chave_produto', 'palavras_chave_produto', data)

    def updateResponsavelFaseProduto(self, data):
        return self._apiUpdate('metadados/responsavel_fase_produto', 'responsavel_fase_produto', data)
