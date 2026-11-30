from qgis.utils import iface
from qgis.core import QgsGeometry

from SAP_Gerente.modules.qgis.interfaces.IMapFunction import IMapFunction

class UnionGeometries(IMapFunction):

    def __init__(self):
        super(UnionGeometries, self).__init__()

    def run(self, geometries):
        return QgsGeometry.unaryUnion(geometries)