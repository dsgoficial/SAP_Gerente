from SAP_Gerente.modules.qgis.interfaces.IQgisApi import IQgisApi

from qgis import core
from qgis.utils import plugins, iface
from configparser import ConfigParser
from qgis.PyQt.QtWidgets import QMenu
from qgis.PyQt import QtCore, QtXml
from qgis.PyQt.QtGui import QAction, QIcon
import os

import uuid

class QgisApi(IQgisApi):

    tmpFolderPath = os.path.join(
        os.path.abspath(os.path.dirname(__file__)),
        'tmp'
    )

    def __init__(self):
        self.storages = None
        self.layers = None
        self.styles = None

    def isActiveLayer(self, layerName):
        activeLayer = iface.activeLayer()
        if activeLayer and activeLayer.dataProvider().uri().table():
            return activeLayer and layerName in activeLayer.dataProvider().uri().table()
        return activeLayer and layerName in activeLayer.name()

    def getActiveLayerAttribute(self, featureId, fieldName):
        feat = iface.activeLayer().getFeature(featureId)
        return feat[fieldName]

    def getActiveLayerSelections(self):
        if not iface.activeLayer():
            return []
        return iface.activeLayer().selectedFeatures()

    def getCrsId(self):
        return iface.activeLayer().crs().authid()

    def getMapCrsId(self):
        return iface.mapCanvas().mapSettings().destinationCrs().authid()

    def getActiveLayerAllFeatures(self):
        return iface.activeLayer().getFeatures()

    def isPolygon(self):
        for feat in self.getActiveLayerSelections():
            geom = feat.geometry()
            if not ( geom.wkbType() in [3, 6] ):
                return False
        return True

    def getMainWindow(self):
        return iface.mainWindow()

    def getFieldValuesFromSelections(self, fieldName):
        values = []
        for feature in self.getActiveLayerSelections():
            values.append(feature[fieldName])
        return values

    def getFieldsNamesFromSelection(self, filterText=""):
        if not len(self.getActiveLayerSelections()) > 0:
            return []
        feature = self.getActiveLayerSelections()[0]
        if filterText:
            return [ name for name in feature.fields().names() if filterText in name ]
        return [ name for name in feature.fields().names() ]

    def isValidLayer(self, layer, layerSchema, layerName):
        return layer.dataProvider().uri().table() == layerName and layer.dataProvider().uri().schema() == layerSchema

    def findVectorLayer(self, layerSchema, layerName):
        layers = []
        for layer in core.QgsProject.instance().mapLayers().values():
            if self.isValidLayer(layer, layerSchema, layerName):
                layers.append(layer) 
        return layers

    def addLayerGroup(self, groupName, parentGroup=None):
        if parentGroup is None:
            tree = core.QgsProject.instance().layerTreeRoot()
            return tree.addGroup(groupName)
        return parentGroup.addGroup(groupName)

    def getSelectedLayersTreeView(self):
        return iface.layerTreeView().selectedLayers()

    def getUri(self, dbName, dbHost, dbPort, dbUser, dbPassword, dbSchema, dbTable):
        return u"""dbname='{}' host={} port={} user='{}' password='{}' key='id' table="{}"."{}" (geom) sql= """.format(
            dbName, 
            dbHost, 
            dbPort, 
            dbUser,
            dbPassword,
            dbSchema,
            dbTable
        )

    def loadPostgresLayer(self, dbName, dbHost, dbPort, dbUser, dbPassword, dbSchema, dbTable, name, groupParent=None):
        lyr = core.QgsVectorLayer(
            self.getUri(dbName, dbHost, dbPort, dbUser, dbPassword, dbSchema, dbTable), 
            name, 
            u"postgres"
        )
        if groupParent is None:
            return self.addLayerOnMap(lyr)
        layer = core.QgsProject.instance().addMapLayer(lyr, False)
        groupParent.addLayer(layer)
        return layer

    def addLayerOnMap(self, layer):
        return core.QgsProject.instance().addMapLayer(layer)

    def addFeature(self, layer, fieldValues, geometry):
        feat = core.QgsFeature()
        feat.setFields(layer.fields())
        feat.setGeometry(geometry)
        for key in fieldValues:
            feat[key] = fieldValues[key]
        provider = layer.dataProvider()
        provider.addFeature(feat)
    
    def setQmlStyleToLayer(self, layer, qml):
        doc = QtXml.QDomDocument()
        doc.setContent(qml)
        result = layer.importNamedStyle(doc)
        if not result[0]:
            raise Exception('Erro estilo qml: {0}'.format(result[1]))
        layer.triggerRepaint()

    def setSettingsVariable(self, key, value):
        qsettings = QtCore.QSettings()
        qsettings.setValue(key, value)

    def getSettingsVariable(self, key):
        qsettings = QtCore.QSettings()
        return qsettings.value(key)

    def addMenuBar(self, name):
        menu = QMenu(iface.mainWindow())
        menu.setObjectName(name)
        menu.setTitle(name)
        iface.mainWindow().menuBar().insertMenu(iface.firstRightStandardMenu().menuAction(), menu)
        return menu

    def getShortcutKey(self, shortcutKeyName):
        keys = {
            'Y': QtCore.Qt.Key.Key_Y,
            'B': QtCore.Qt.Key.Key_B,
        }
        if not shortcutKeyName in keys:
            return
        return keys[shortcutKeyName]

    def createAction(self, name, iconPath, callback, shortcutKeyName, checkable):
        a = QAction(
            QIcon(iconPath),
            name,
            iface.mainWindow()
        )
        if self.getShortcutKey(shortcutKeyName):
            a.setShortcut(self.getShortcutKey(shortcutKeyName))
        a.setCheckable(checkable)
        a.triggered.connect(callback)
        return a

    def getVersion(self):
        return core.QgsExpressionContextUtils.globalScope().variable('qgis_version').split('-')[0]

    def getPluginsVersions(self):
        pluginsVersions = []
        for name, plugin in plugins.items():
            try:
                metadata_path = os.path.join(
                    plugin.plugin_dir,
                    'metadata.txt'
                )
                with open(metadata_path) as mf:
                    cp = ConfigParser()
                    cp.readfp(mf)
                    pluginsVersions.append(
                        {
                            'nome' : name,
                            'versao' : cp.get('general', 'version').split('-')[0]
                        }
                    )
            except AttributeError:
                pass
        return pluginsVersions

    def addDockWidget(self, dockWidget):
        iface.addDockWidget(QtCore.Qt.DockWidgetArea.RightDockWidgetArea, dockWidget)
    
    def removeDockWidget(self, dockWidget):
        if not dockWidget.isVisible():
            return
        iface.removeDockWidget(dockWidget)