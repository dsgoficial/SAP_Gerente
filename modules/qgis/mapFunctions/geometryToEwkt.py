from qgis.utils import iface
from qgis import gui, core
from qgis.PyQt import QtGui, QtCore
from qgis.core import QgsGeometry
from qgis.PyQt.QtCore import QVariant
import math

from SAP_Gerente.modules.qgis.interfaces.IMapFunction import IMapFunction

class GeometryToEwkt(IMapFunction):

    def __init__(self, transformGeometryCrsFunction):
        super(GeometryToEwkt, self).__init__()
        self.transformGeometryCrsFunction = transformGeometryCrsFunction

    def run(self, geometry, crsIdFrom, crsIdTo):
        geom = self.transformGeometryCrsFunction.run(geometry, crsIdFrom, crsIdTo)
        # As colunas do SAP 3.0 que recebem esta geometria (unidade de trabalho,
        # insumo) são POLYGON: a camada do QGIS costuma ser MultiPolygon, e a
        # feição de uma parte vai como a parte. Com mais de uma, o servidor
        # recusaria sem dizer qual feição; a recusa sai aqui.
        if geom.isMultipart():
            partes = geom.asGeometryCollection()
            if len(partes) != 1:
                raise Exception('A feição tem {0} partes; a unidade de trabalho e o insumo aceitam um polígono só.'.format(len(partes)))
            geom = partes[0]
        return 'SRID={0};{1}'.format(crsIdTo.split(':')[1], geom.asWkt())