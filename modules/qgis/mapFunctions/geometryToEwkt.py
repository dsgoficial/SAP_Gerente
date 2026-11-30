from qgis.utils import iface

from SAP_Gerente.modules.qgis.interfaces.IMapFunction import IMapFunction

class GeometryToEwkt(IMapFunction):

    def __init__(self, transformGeometryCrsFunction):
        super(GeometryToEwkt, self).__init__()
        self.transformGeometryCrsFunction = transformGeometryCrsFunction

    def run(self, geometry, crsIdFrom, crsIdTo):
        geom = self.transformGeometryCrsFunction.run(geometry, crsIdFrom, crsIdTo)
        return 'SRID={0};{1}'.format(crsIdTo.split(':')[1], geom.asWkt())