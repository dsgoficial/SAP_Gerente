from qgis.utils import iface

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
            blockId,
            productionDataId
            
        ):
        crsSourceId = self.layersApi.getCrsId()
        temporaryLayer = self.createTemporaryLayerFunction.run(
            'generateUT', 
            'polygon', 
            [
                'nome',
                'epsg',
                'observacao',
                'dado_producao_id',
                'bloco_id',
                'disponivel',
                'prioridade',
                'dificuldade',
                'epsg',
                'bloco_id',
                'dado_producao_id',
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
                    'bloco_id': blockId,
                    'dado_producao_id': productionDataId,
                    'tempo_estimado_minutos': 0
                }, 
                f.geometry()
            )
        self.layersApi.addLayerOnMap(temporaryLayer)
        return temporaryLayer