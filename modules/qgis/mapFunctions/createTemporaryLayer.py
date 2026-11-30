from qgis.utils import iface
from qgis.PyQt.QtCore import QMetaType
from qgis.core import QgsVectorLayer, QgsCoordinateReferenceSystem, QgsField

from SAP_Gerente.modules.qgis.interfaces.IMapFunction import IMapFunction

class CreateTemporaryLayer(IMapFunction):

    def __init__(self):
        super(CreateTemporaryLayer, self).__init__()

    def run(self, layerName, geometryType, fields, crs):
        if geometryType == 'polygon':
            layer = self.buildPolygon(layerName, crs) 
        self.addFields(layer, fields)
        return layer

    def addFields(self, layer, fields):
        provider = layer.dataProvider()
        provider.addAttributes([QgsField(name, QMetaType.Type.QString) for name in fields])
        layer.updateFields()

    def buildPolygon(self, layerName, crs):
        temp_layer_uri = 'Polygon?crs={}'.format(crs)
        temp_layer = QgsVectorLayer(temp_layer_uri, layerName, 'memory')
        temp_layer.setCrs(QgsCoordinateReferenceSystem(crs))
        return temp_layer