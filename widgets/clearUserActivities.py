import os
from SAP_Gerente.widgets.dockWidget  import DockWidget
 
class ClearUserActivities(DockWidget):

    def getConfirmacao(self):
        return (
            'Devolver ao início TODAS as atividades de {}? Elas ficam sem usuário e sem datas, e voltam '
            'para "Não iniciada", inclusive as já finalizadas.'.format(self.usersCb.currentText())
        )

    def __init__(self, users, sapCtrl):
        super(ClearUserActivities, self).__init__(controller=sapCtrl)
        self.loadUsers( users )
        self.setWindowTitle('Limpar Atividades de Usuário')

    def loadUsers(self, users):
        for user in sorted(
                    users, 
                    key=lambda user: '{0} {1}'.format(user['tipo_posto_grad'], user['nome_guerra'])
                ):
            self.usersCb.addItem(
                '{0} {1}'.format(user['tipo_posto_grad'], user['nome_guerra']), 
                user['id']
            )

    def getUiPath(self):
        return os.path.join(
            os.path.abspath(os.path.dirname(__file__)),
            '..',
            'uis', 
            "clearUserActivities.ui"
        )

    def clearInput(self):
        pass

    def validInput(self):
        return  self.getUserId() != None

    def getUserId(self):
        return self.usersCb.itemData(self.usersCb.currentIndex())

    def runFunction(self):
        self.controller.deleteSapUserActivities(
            self.getUserId()
        )