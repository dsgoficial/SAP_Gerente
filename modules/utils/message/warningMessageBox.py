from qgis.PyQt import QtWidgets
from SAP_Gerente.modules.utils.interfaces.IMessage  import IMessage


class WarningMessageBox(IMessage):
    # O aviso (amarelo) do que não é erro: a operação que continua no servidor
    # depois de o gerente parar de esperar a barra (o 409
    # `operacao_em_andamento`, que o mesmo botão retoma) e a recusa do serviço
    # (`recusa_versionamento`).

    def __init__(self):
        super(WarningMessageBox, self).__init__()

    def show(self, parent, title, text):
        QtWidgets.QMessageBox.warning(
            parent,
            title,
            text
        )
