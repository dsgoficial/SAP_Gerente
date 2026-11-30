# -*- coding: utf-8 -*-
"""Cliente REST do SAP.

O codigo vive em modulos por dominio (mixins) e no nucleo `SapHttpCore`; esta classe
apenas os compoe. O caminho de importacao `modules.sap.api.sapHttp.SapHttp` nao muda."""
from .sapProjetoApi import SapProjetoApi
from .sapGerenciaApi import SapGerenciaApi
from .sapMetadadosApi import SapMetadadosApi
from .sapCampoApi import SapCampoApi
from .sapModoLocalApi import SapModoLocalApi
from .sapOutrasApi import SapOutrasApi
from .sapHttpCore import SapHttpCore, SSL_VERIFY, TIMEOUT  # noqa: F401 (reexportados)


class SapHttp(SapProjetoApi, SapGerenciaApi, SapMetadadosApi, SapCampoApi, SapModoLocalApi, SapOutrasApi, SapHttpCore):
    """Cliente REST do SAP (composicao dos mixins por dominio)."""
