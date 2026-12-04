import os, sys
from qgis import core, gui
from qgis.PyQt.QtCore import QObject
from qgis.PyQt.QtGui import QAction, QIcon

from SAP_Gerente.modules.qgis.qgisCtrl import QgisCtrl
from SAP_Gerente.modules.sap.api.sapHttp import SapHttp, SSL_VERIFY
from SAP_Gerente.modules import acompanhamento
from SAP_Gerente.config import Config
from SAP_Gerente.controllers.mToolCtrl import MToolCtrl

class Main(QObject):

    def __init__(self, iface):
        super(Main, self).__init__()
        self.plugin_dir = os.path.dirname(__file__)
        self.iface = iface
        
        """ self.action = QAction(
            QIcon(self.path_icon),
            "SAP Gerente",
            self.iface.mainWindow()
        )
        self.action.triggered.connect(
            self.startPlugin
        ) """

        self.qgisCtrl = QgisCtrl()
        self.sapCtrl = SapHttp(
            qgis = self.qgisCtrl
        )

        self.managementToolCtrl = MToolCtrl(
            qgis=self.qgisCtrl,
            sapCtrl=self.sapCtrl
        )

    def initGui(self):
        self.qgisCtrl.load()
        self.action = self.qgisCtrl.createAction(
            Config.NAME,
            self.getPluginIconPath(),
            self.startPlugin
            
        )
        self.qgisCtrl.addActionToolBar(self.action)
        # As camadas de acompanhamento (provedor `sapacompanhamento`, delta de
        # 10 s): o servidor e o token vêm da sessão do login, lidos a cada
        # pedido, e nunca vão para o endereço da camada.
        acompanhamento.registrar(
            servidor=self.sapCtrl.getServer,
            token=self.sapCtrl.getToken,
            reautenticar=self.sapCtrl._reAuth,
            verificarSsl=SSL_VERIFY
        )

    def unload(self):
        acompanhamento.desregistrar()
        self.qgisCtrl.removeActionToolBar(
            self.action
        )
        self.qgisCtrl.removeToolBar()
        self.managementToolCtrl.removeDockSap()
        self.sapCtrl.closeSession()

    def startPlugin(self): 
        if not self.sapCtrl.login():
            return
        acompanhamento.revalidarCamadas()
        self.managementToolCtrl.loadDockSap()

    def getPluginIconPath(self):
        return os.path.join(
            os.path.abspath(os.path.join(
                os.path.dirname(__file__)
            )),
            'icons',
            'icon.png'
        )