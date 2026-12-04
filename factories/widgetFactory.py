
from SAP_Gerente.factories.mDockBuilder import MDockBuilder
from SAP_Gerente.factories.dockDirector import DockDirector
from SAP_Gerente.widgets.addProfileProductionSetting import AddProfileProductionSetting
from SAP_Gerente.widgets.createProfileProduction import CreateProfileProduction
from SAP_Gerente.widgets.productionProfileEditor import ProductionProfileEditor

class WidgetFactory:

    def create(self, widgetName, *args):
        widgets = {
            'DockSap': lambda *args: self.createDockSap(*args),
            'AddProfileProductionSetting': lambda *args: AddProfileProductionSetting(*args),
            'CreateProfileProduction': lambda *args: CreateProfileProduction(*args),
            'ProductionProfileEditor': lambda *args: ProductionProfileEditor(*args)
        }
        return widgets[widgetName](*args) if widgetName in widgets else None

    def createDockSap(self, *args):
        dockDirector = DockDirector()
        mDockBuilder = MDockBuilder()
        dockDirector.constructSapMDock(mDockBuilder, *args)
        return mDockBuilder.getResult()