from qgis.PyQt import QtWidgets
from SAP_Gerente.modules.utils.interfaces.IMessage  import IMessage


class WarningMessageBox(IMessage):
    # O aviso (amarelo) do que não é erro: a operação continua no servidor e
    # se repete pelo mesmo botão (o 409 `integracao_em_andamento`).

    def __init__(self):
        super(WarningMessageBox, self).__init__()

    def show(self, parent, title, text):
        QtWidgets.QMessageBox.warning(
            parent,
            title,
            text
        )
