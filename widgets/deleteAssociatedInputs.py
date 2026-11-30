import os
from SAP_Gerente.widgets.dockWidgetAutoComplete  import DockWidgetAutoComplete
 
class DeleteAssociatedInputs(DockWidgetAutoComplete):

    def getConfirmacao(self):
        try:
            n = len(self.getWorkspacesIds())
        except ValueError:
            return 'Desfazer a associação do grupo de insumos com as unidades de trabalho informadas?'
        return 'Desfazer a associação do grupo "{}" com {} unidade(s) de trabalho?'.format(
            self.inputGroupsCb.currentText(), n
        )

    def __init__(self, inputGroups, sapCtrl):
        super(DeleteAssociatedInputs, self).__init__(controller=sapCtrl)
        self.loadInputGroups(inputGroups)
        self.setWindowTitle('Deletar Insumos Associados a Unidades de Trabalho')

    def getUiPath(self):
        return os.path.join(
            os.path.abspath(os.path.dirname(__file__)),
            '..',
            'uis', 
            "deleteAssociatedInputs.ui"
        )
    
    def loadInputGroups(self, inputGroupsData):
        self.inputGroupsCb.clear()
        #self.inputGroupsCb.addItem('...', None)
        for inputData in inputGroupsData:
            self.inputGroupsCb.addItem(inputData['nome'], inputData['id'])

    def getInputGroupId(self):
        return self.inputGroupsCb.itemData(self.inputGroupsCb.currentIndex())

    def clearInput(self):
        self.workspacesIdLe.setText('')
        #self.inputGroupsCb.setCurrentIndex(0)

    def validInput(self):
        return self.workspacesIdLe.text()

    def getWorkspacesIds(self):
        return [ int(d) for d in self.workspacesIdLe.text().split(',') if d ]

    def runFunction(self):
        self.controller.deleteSapAssociatedInputs(
            self.getWorkspacesIds(),
            self.getInputGroupId()
        )
      
    def autoCompleteInput(self):
        values = self.controller.getValuesFromLayer('deleteAssociatedInputs', 'workUnit')
        self.workspacesIdLe.setText(values)