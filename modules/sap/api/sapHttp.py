# -*- coding: utf-8 -*-
"""Cliente REST do SAP.

O codigo vive em modulos por dominio (mixins) e no nucleo `SapHttpCore`; esta classe
apenas os compoe. O caminho de importacao `modules.sap.api.sapHttp.SapHttp` nao muda."""
from .sapEstruturaApi import SapEstruturaApi
from .sapBibliotecaApi import SapBibliotecaApi
from .sapPerfisApi import SapPerfisApi
from .sapDominiosApi import SapDominiosApi
from .sapGerenciaApi import SapGerenciaApi
from .sapMetadadosApi import SapMetadadosApi
from .sapCampoApi import SapCampoApi
from .sapModoLocalApi import SapModoLocalApi
from .sapOutrasApi import SapOutrasApi
from .sapHttpCore import SapHttpCore


class SapHttp(
        SapEstruturaApi, SapBibliotecaApi, SapPerfisApi, SapDominiosApi,   # rotas de /projeto
        SapGerenciaApi, SapMetadadosApi, SapCampoApi, SapModoLocalApi, SapOutrasApi,
        SapHttpCore
    ):
    """Cliente REST do SAP (composicao dos mixins por dominio)."""
