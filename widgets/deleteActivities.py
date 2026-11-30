import os
from SAP_Gerente.widgets.dockWidgetAutoComplete  import DockWidgetAutoComplete
 
class DeleteActivities(DockWidgetAutoComplete):

    def getConfirmacao(self):
        try:
            n = len(self.getLayersIds())
        except ValueError:
            return 'Apagar as atividades informadas?'
        return 'Apagar {} atividade(s)? As atividades de correção não podem ser apagadas.'.format(n)

    def __init__(self, sapCtrl):
        super(DeleteActivities, self).__init__(controller=sapCtrl)
        self.setWindowTitle('Deletar Atividades Não Iniciadas')

    def getUiPath(self):
        return os.path.join(
            os.path.abspath(os.path.dirname(__file__)),
            '..',
            'uis', 
            "deleteActivities.ui"
        )

    def clearInput(self):
        self.activityIdLe.setText('')

    def validInput(self):
        return self.activityIdLe.text()

    def getLayersIds(self):
        return [ int(d) for d in self.activityIdLe.text().split(',') if d ]

    def runFunction(self):
        self.controller.deleteSapActivities(
            self.getLayersIds()
        )
    
    def autoCompleteInput(self):
        values = self.controller.getValuesFromLayer('deleteActivities', 'activity')
        self.activityIdLe.setText(values)
        