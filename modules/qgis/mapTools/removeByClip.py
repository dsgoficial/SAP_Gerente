from qgis.utils import iface
from qgis import gui, core
from qgis.PyQt import QtGui, QtCore

from SAP_Gerente.modules.qgis.interfaces.IMapTool import IMapTool
from SAP_Gerente.modules.qgis.mapTools.edicaoEmArea import (
    areaNaCamada, camadasEditaveis, editar, feicoesNaArea
)

class RemoveByClip(IMapTool):

    def __init__(self):
        super(RemoveByClip, self).__init__()
        self.isEditing = False
        self.tool = None

    def start(self):
        self.tool = gui.QgsMapToolEmitPoint(iface.mapCanvas())
        self.tool.canvasClicked.connect(self.mouseClick)
        self.rubberBand = gui.QgsRubberBand(
            iface.mapCanvas(),
            core.QgsWkbTypes.GeometryType.PolygonGeometry
        )
        color = QtGui.QColor(78, 97, 114)
        color.setAlpha(190)
        self.rubberBand.setColor(color)
        self.rubberBand.setFillColor(QtGui.QColor(255, 0, 0, 40))
        iface.mapCanvas().setMapTool(self.tool)
        iface.mapCanvas().xyCoordinates.connect(self.mouseMove)

    def mouseMove(self, currentPos):
        if not self.isEditing:
            return
        self.rubberBand.movePoint(core.QgsPointXY(currentPos))

    def mouseClick(self, currentPos, clickedButton):
        if clickedButton == QtCore.Qt.MouseButton.LeftButton:
            self.rubberBand.addPoint(core.QgsPointXY(currentPos))
            self.isEditing = True
            return
        if not ( clickedButton == QtCore.Qt.MouseButton.RightButton and self.rubberBand.numberOfVertices() > 2 ):
            return
        self.isEditing = False
        geomRubber = self.rubberBand.asGeometry()
        if not self.checkValidity(geomRubber):
            iface.mapCanvas().refresh()
            self.rubberBand.reset(core.QgsWkbTypes.GeometryType.PolygonGeometry)
            return
        # Só camada que o provedor deixa mudar geometria (fica de fora a de
        # acompanhamento e a só para ver), só o retângulo do desenho, no SRC de
        # cada camada, e só a feição que toca a área (`edicaoEmArea`).
        crsTela = iface.mapCanvas().mapSettings().destinationCrs()
        for layer in camadasEditaveis(core.Qgis.VectorProviderCapability.ChangeGeometries):
            area = areaNaCamada(geomRubber, crsTela, layer)
            feicoes = feicoesNaArea(layer, area)
            if not feicoes or not editar(layer):
                continue
            for feat in feicoes:
                layer.changeGeometry(feat.id(), feat.geometry().difference(area))
        iface.mapCanvas().refresh()
        self.rubberBand.reset(core.QgsWkbTypes.GeometryType.PolygonGeometry)

    def checkValidity(self, geomRubber):
        if geomRubber.isGeosValid():
            return True
        iface.messageBar().pushMessage(
            "Erro", "Geometria inválida", level=core.Qgis.MessageLevel.Critical)
        self.rubberBand.reset(core.QgsWkbTypes.GeometryType.PolygonGeometry)
        return False