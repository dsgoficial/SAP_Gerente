# -*- coding: utf-8 -*-
"""Rotas de /campo: campos, fotos e tracks.

Mixin do SapHttp: usa os helpers de SapHttpCore (_apiGet, httpGet etc.) via self."""


class SapCampoApi(object):

    def getProdutosDoLote(self, loteId):
        return self._apiGet('campo/produtos/{0}'.format(loteId))

    ## Funções para o módulo de campo
    def getSituacoes(self):
        return self._apiGet('campo/situacao')

    def getCategorias(self):
        return self._apiGet('campo/categoria')
    
    def getProdutosByLot(self, lot_id):
        return self._apiGet('campo/produtos/{0}'.format(lot_id))

    def getCampos(self):
        return self._apiGet('campo/campos')
    
    def criaCampo(self, campo):
        data = {
            "campo": campo 
            }
        response = self.httpPostJson(
            url=f"{self.getServer()}/campo/campos",
            postData=data
            )
        if response:
            return response.json()['dados']
        return []
    
    def atualizaCampo(self, id, campo_data):
        response = self.httpPutJson(
            url="{0}/campo/campos/{1}".format(self.getServer(), id),
            postData={
                'campo': campo_data
            }
        )
        if response:
            return response.json()
        return None
    
    def deletaCampo(self, id):
        return self._apiDelete('campo/campos/{0}'.format(id), 'id', id)

    def getFotos(self):
        return self._apiGet('campo/fotos')
    
    def getFotosByCampo(self, campo_id):
        # Rota do servidor: GET /api/campo/fotos/campos/:uuid (as fotos de um campo).
        return self._apiGet('campo/fotos/campos/{0}'.format(campo_id))
    
    def getFotoById(self, id):
        response = self.httpGet(url="{0}/campo/fotos/{1}".format(self.getServer(), id))
        if response:
            return response.json()['dados']
        return None
    
    def criaFotos(self, fotos):
        response = self.httpPostJson(
            url=f"{self.getServer()}/campo/fotos",
            postData=fotos
        )
        if response:
            return response.json()['dados']
        return []
    
    def atualizaFoto(self, id, foto_data):
        return self._apiUpdate('campo/fotos/{0}'.format(id), 'foto', foto_data)

    def deletaFoto(self, id):
        return self._apiDelete('campo/fotos/{0}'.format(id), 'id', id)

    def getTracks(self):
        return self._apiGet('campo/tracks')
    
    def getTracksByCampo(self, campo_id):
        # Rota do servidor: GET /api/campo/tracks/campos/:uuid (os tracks de um campo).
        return self._apiGet('campo/tracks/campos/{0}'.format(campo_id))
    
    def criaTracker(self, track_data):
        response = self.httpPostJson(
            url="{0}/campo/tracks".format(self.getServer()),
            postData={
                "track": track_data
            }
        )
        if response:
            return response.json()['dados']
        return None

    def atualizaTracker(self, id, track_data):
        return self._apiUpdate('campo/tracks/{0}'.format(id), 'track', track_data)

    def deletaTracker(self, id):
        return self._apiDelete('campo/tracks/{0}'.format(id), 'id', id)
    
    def criaTrackerPonto(self, tracks_ponto):
        """
        Envia pontos de track para o backend.

        Parameters:
        tracks_ponto (list): Lista de dicionários contendo os dados dos pontos do tracker

        Returns:
        list: Lista de IDs dos pontos criados no banco de dados
        """
        # Envia a requisição POST para o backend diretamente com a lista de pontos
        # Sem encapsular em outro objeto
        response = self.httpPostJson(
            url=f"{self.getServer()}/campo/tracks_ponto",
            postData=tracks_ponto
        )

        # Processa a resposta
        if response:
            return response.json()['dados']['ids']
        return []

    def getProdutosCampo(self):
        return self._apiGet('campo/produtos_campo')

    def getProdutosByCampoId(self, campo_id):
        return self._apiGet('campo/produtos_campo/{0}'.format(campo_id))
    
    def criaProdutosCampo(self, associacoes):
        return self._apiCreate('campo/produtos_campo', 'associacoes', associacoes)
    
    def deletaProdutoByCampoId(self, campo_id):
        response = self.httpDelete(
            url = f"{self.getServer()}/campo/produtos_campo/{campo_id}"
        )
        if response:
            return response.json()['message']
        return []
