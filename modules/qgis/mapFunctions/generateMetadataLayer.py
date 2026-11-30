from qgis.utils import iface

class GenerateMetadataLayer:

    def __init__(self,
            createTemporaryLayerFunction,
            layersApi
        ):
        super(GenerateMetadataLayer, self).__init__()
        self.layersApi = layersApi
        self.createTemporaryLayerFunction = createTemporaryLayerFunction

    def run(self):
        crsSourceId = self.layersApi.getMapCrsId()
        temporaryLayer = self.createTemporaryLayerFunction.run(
            'metadado', 
            'polygon', 
            [
                'nome',
                'epsg',
                'caminho'
            ], 
            crsSourceId
        )
        self.layersApi.addLayerOnMap(temporaryLayer)
        return temporaryLayer