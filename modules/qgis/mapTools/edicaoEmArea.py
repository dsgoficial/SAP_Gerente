# -*- coding: utf-8 -*-
# O que as duas ferramentas de "Remover Feições em Área" têm em comum: quais
# camadas elas podem tocar e quais feições estão na área desenhada.
#
# Só entra camada vetorial visível que o provedor deixa editar com a capacidade
# que a ferramenta usa (apagar ou mudar geometria): a camada de acompanhamento
# (`sapacompanhamento`) e a versionada só para ver declaram só leitura e ficam
# de fora, e a camada marcada só leitura no projeto também. A área vem do
# desenho na tela, no SRC do mapa, e é levada ao SRC de cada camada antes de
# filtrar: o pedido de feições vai pelo retângulo dela, e nunca pela camada
# inteira (a versionada vem pela rede).

from qgis import core


def camadasEditaveis(capacidade):
    camadas = []
    for no in core.QgsProject.instance().layerTreeRoot().findLayers():
        camada = no.layer()
        if not no.isVisible() or not isinstance(camada, core.QgsVectorLayer) or not camada.isValid():
            continue
        if camada.readOnly() or not camada.supportsEditing():
            continue
        provedor = camada.dataProvider()
        if provedor is None or not (provedor.capabilities() & capacidade):
            continue
        camadas.append(camada)
    return camadas


def areaNaCamada(geomTela, crsTela, camada):
    area = core.QgsGeometry(geomTela)
    crsCamada = camada.crs()
    if crsTela.isValid() and crsCamada.isValid() and crsTela != crsCamada:
        area.transform(core.QgsCoordinateTransform(crsTela, crsCamada, core.QgsProject.instance()))
    return area


def feicoesNaArea(camada, area):
    pedido = core.QgsFeatureRequest().setFilterRect(area.boundingBox())
    saida = []
    for feicao in camada.getFeatures(pedido):
        geom = feicao.geometry()
        if geom is None or geom.isEmpty() or not geom.intersects(area):
            continue
        saida.append(feicao)
    return saida


def editar(camada):
    # Liga a edição só da camada que tem o que mudar; `False` quando o QGIS
    # recusa (a camada não entra).
    if camada.isEditable():
        return True
    return bool(camada.startEditing())
