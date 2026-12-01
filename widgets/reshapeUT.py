# -*- coding: utf-8 -*-
from SAP_Gerente.widgets.mEdicaoUTBase import MEdicaoUTBase


class ReshapeUT(MEdicaoUTBase):
    TITULO = 'Redesenhar Unidade de Trabalho'
    UI = 'reshapeUT.ui'
    METODO_SAP = 'reshapeUT'
    MSG_FEICAO = "Selecione apenas uma feição de reshape!"
