from qgis.PyQt import QtGui, QtCore
from qgis.utils import iface
from qgis.core import Qgis, QgsWkbTypes, QgsFeature, QgsVectorLayer, QgsProject, QgsCoordinateTransform, QgsCoordinateReferenceSystem, QgsRectangle, QgsGeometry, QgsField
from qgis.PyQt.QtCore import QVariant
import math

class GenerateUTSimple:

    def __init__(self,
            createTemporaryLayerFunction,
            transformGeometryCrsFunction,
            unionGeometriesFunction,
            deagregatorFunction,
            buildGridFunction,
            layersApi
        ):
        super(GenerateUTSimple, self).__init__()
        self.layersApi = layersApi
        self.createTemporaryLayerFunction = createTemporaryLayerFunction
        self.transformGeometryCrsFunction = transformGeometryCrsFunction
        self.unionGeometriesFunction = unionGeometriesFunction
        self.deagregatorFunction = deagregatorFunction
        self.buildGridFunction = buildGridFunction

    def run(
            self,
            layer,
            epsg,
            productionDataId
        ):
        crsSourceId = self.layersApi.getCrsId()
        temporaryLayer = self.createTemporaryLayerFunction.run(
            'generateUT', 
            'polygon', 
            # Os campos que "Carregar Unidades de Trabalho" mapeia (2.6.0: sem o
            # `bloco_id`, porque o bloco saiu do SAP 3.0 e o lote vai no nível
            # de cima do POST; sem a repetição de `epsg` e `dado_producao_id`).
            [
                'nome',
                'epsg',
                'observacao',
                'dado_producao_id',
                'disponivel',
                'prioridade',
                'dificuldade',
                'tempo_estimado_minutos'
            ], 
            crsSourceId
        )
        for f in layer.getFeatures():
            if f.geometry().isEmpty():
                continue
            self.layersApi.addFeature(
                temporaryLayer, 
                {
                    'nome': f['priority'],
                    'disponivel': True,
                    'dificuldade': 0,
                    'prioridade': f['priority'],
                    'epsg': epsg,
                    'dado_producao_id': productionDataId,
                    'tempo_estimado_minutos': 0
                }, 
                f.geometry()
            )
        self.layersApi.addLayerOnMap(temporaryLayer)
        return temporaryLayer