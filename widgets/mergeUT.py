# -*- coding: utf-8 -*-
from SAP_Gerente.widgets.mEdicaoUTBase import MEdicaoUTBase


class MergeUT(MEdicaoUTBase):
    TITULO = 'Unir Unidade de Trabalho'
    UI = 'mergeUT.ui'
    METODO_SAP = 'mergeUT'
    VARIAS_UT = True
    MSG_UT = "Selecione no mínimo duas unidade de trabalho!"
    MSG_FEICAO = "Selecione apenas uma feição de merge!"
