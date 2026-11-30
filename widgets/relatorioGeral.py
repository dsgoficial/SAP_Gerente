import os, csv
from qgis.PyQt import QtCore, QtWidgets
from SAP_Gerente.widgets.dockWidget import DockWidget
import logging

logger = logging.getLogger(__name__)

class RelatorioGeral(DockWidget):

    def __init__(self, sapCtrl, sap):
        super(RelatorioGeral, self).__init__(controller=sapCtrl)
        self.sap = sap
        self.setWindowTitle('Relatório Geral')

    def getUiPath(self):
        return os.path.join(
            os.path.abspath(os.path.dirname(__file__)),
            '..',
            'uis',
            "addAtividadeGeral.ui"
        )
    
    def clearInput(self):
        self.dataInicioCal.setSelectedDate(QtCore.QDate.currentDate())
        self.dataFimCal.setSelectedDate(QtCore.QDate.currentDate())

    def validInput(self):
        return True
    
    def getDataInicio(self):
        return self.dataInicioCal.selectedDate().toString("yyyy-MM-dd")

    def getDataFim(self):
        return self.dataFimCal.selectedDate().toString("yyyy-MM-dd")

    def runFunction(self):
        if self.dataFimCal.selectedDate() < self.dataInicioCal.selectedDate():
            QtWidgets.QMessageBox.critical(self, 'Erro', 'A data de fim não pode ser menor que a data de início.')
            return
            
        QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.CursorShape.WaitCursor)
        try:
            filePath = QtWidgets.QFileDialog.getSaveFileName(
                self, 
                '',
                "relatorioGeralPorPeriodo.csv",
                '*.csv'
            )
            
            if not filePath[0]:
                return
            
            data_inicio = self.getDataInicio()
            data_fim = self.getDataFim()
            
            dados = self.sap.relatorioByLots(data_inicio, data_fim)
            exportar_para_csv(dados, filePath[0])
            QtWidgets.QMessageBox.information(self, 'Sucesso', 'CSV baixado com sucesso.')
        except Exception as e:
            logger.exception('Falha em RelatorioGeral.runFunction')
            QtWidgets.QMessageBox.critical(self, 'Erro', f'Erro ao gerar relatório: {str(e)}')
        finally:
            QtWidgets.QApplication.restoreOverrideCursor()
            self.close()

def exportar_para_csv(dados, caminho_arquivo):
    cabecalhos = ["ID Lote", "Nome Lote", "Total Atividades",
                 "Percentual Geral (sem filtro)",
                 "Executadas no Período", "Percentual no Período",
                 "Executadas Acumulado", "Percentual Acumulado",
                 "Tempo Médio (horas)", "Desvio Padrão (horas)",
                 "Operadores no Período",
                 "Total Produtos",
                 "Produtos Concluídos no Período",
                 "Produtos Concluídos Acumulado"]

    with open(caminho_arquivo, 'w', newline='', encoding='utf-8') as arquivo_csv:
        escritor = csv.writer(arquivo_csv)

        escritor.writerow(cabecalhos)

        for item in dados:
            if isinstance(item, dict):
                percent_exec = float(item.get('percent_exec') or 0) * 100
                percent_periodo = float(item.get('percent_periodo') or 0) * 100
                percent_acumulado = float(item.get('percent_acumulado') or 0) * 100
                tempo_medio = float(item.get('tempo_medio_horas') or 0)
                desvio_padrao = float(item.get('desvio_padrao_tempo') or 0)

                linha = [
                    item.get('lote_id', 'N/A'),
                    item.get('lote_nome', 'N/A'),
                    item.get('total_atividades', 'N/A'),
                    f"{percent_exec:.2f}%",
                    item.get('exec_no_periodo', 'N/A'),
                    f"{percent_periodo:.2f}%",
                    item.get('exec_acumulado', 'N/A'),
                    f"{percent_acumulado:.2f}%",
                    f"{tempo_medio:.2f}",
                    f"{desvio_padrao:.2f}",
                    item.get('qtd_operadores_periodo', 'N/A'),
                    item.get('total_produtos', 'N/A'),
                    item.get('produtos_no_periodo', 'N/A'),
                    item.get('produtos_acumulado', 'N/A')
                ]
                escritor.writerow(linha)