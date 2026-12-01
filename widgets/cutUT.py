# -*- coding: utf-8 -*-
from SAP_Gerente.widgets.mEdicaoUTBase import MEdicaoUTBase


class CutUT(MEdicaoUTBase):
    TITULO = 'Cortar Unidade de Trabalho'
    UI = 'cutUT.ui'
    METODO_SAP = 'cutUT'
    VARIAS_FEICOES = True
    MSG_FEICAO = "Selecione no mínimo duas feições de reshape!"
