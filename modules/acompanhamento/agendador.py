# -*- coding: utf-8 -*-
"""O delta de 10 s das camadas de acompanhamento que estão no projeto.

Substitui o `setAutoRefreshInterval(10 s)` sobre a view do PostgreSQL e o
"Atualizar Camadas de Acompanhamento" (`PUT /gerencia_producao/refresh_views`,
que saiu do painel na 2.5.0): o servidor calcula o que mudou desde o cursor de
cada camada (`GET /camadas_acompanhamento/:nome/delta`), e aqui só se aplica.

UM TEMPORIZADOR para todas as camadas (QTimer na linha principal). A cada tique,
cada camada que já foi lida (tem cursor), não tem pedido em andamento e não
está esperando a volta de uma falha ganha uma linha que pede o delta e o aplica
no cache (só Python e SQLite, sob a trava do carregador). O resultado volta à
linha principal por sinal, e só ali se toca em Qt:

- `alterados`/`removidos`: redesenha a camada; com remoção, emite também
  `dataChanged` (a tabela de atributos se relê e a seleção de quem sumiu cai).
  Só com alteração, a seleção fica: o painel lê `id` da seleção, e o fid é o
  próprio id, então a feição selecionada segue a mesma.
- `recarregar` (esquema mudou, volume grande, cursor recusado): relê o
  descritor, zera o cache, atualiza os campos da camada, reaplica o estilo e
  redesenha.
- erro de rede ou do servidor: NENHUMA caixa de mensagem. Loga uma vez no
  painel de mensagens do QGIS (só quando a mensagem muda) e espera em dobro a
  cada falha, até 5 minutos. O 401 renova o login do SAP Gerente uma vez, aqui
  na linha principal (a renovação mostra caixa em erro, e caixa fora da linha
  principal derruba o QGIS).

O temporizador para quando a última camada sai do projeto e quando o plugin
descarrega (`desligar`).
"""
import threading
import time

from qgis.PyQt.QtCore import QObject, QTimer, pyqtSignal
from qgis.core import Qgis, QgsProject, QgsVectorLayer

from SAP_Gerente.modules.acompanhamento import cliente, provedor
from SAP_Gerente.modules.acompanhamento.cliente import ErroAcompanhamento

INTERVALO_MS = 10 * 1000
ESPERA_MAXIMA_S = 5 * 60


def _chave(camada):
    # O nome da camada no servidor (único), e não o rótulo na árvore (o nome
    # da subfase se repete entre lotes).
    partes = getattr(camada.dataProvider(), 'partes', None) or {}
    return partes.get('nome') or camada.id()


class Agendador(QObject):

    # (id da camada, resultado do delta). Emitido pela linha de trabalho e
    # entregue na linha principal (conexão enfileirada, porque o objeto vive
    # na linha principal).
    resultado = pyqtSignal(str, object)
    # Depois de tratado o resultado, na linha principal: (id da camada, resultado).
    tratado = pyqtSignal(str, object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._temporizador = QTimer(self)
        self._temporizador.setInterval(INTERVALO_MS)
        self._temporizador.timeout.connect(self.tique)
        self._camadas = {}
        self._ligado = False
        self.resultado.connect(self._aoResultado)

    # --- Projeto ------------------------------------------------------------------

    def ligar(self):
        if self._ligado:
            return
        projeto = QgsProject.instance()
        projeto.layersAdded.connect(self._adicionadas)
        projeto.layersWillBeRemoved.connect(self._removidas)
        self._ligado = True
        self._adicionadas(list(projeto.mapLayers().values()))

    def desligar(self):
        self._temporizador.stop()
        if self._ligado:
            projeto = QgsProject.instance()
            for sinal, alvo in ((projeto.layersAdded, self._adicionadas),
                                (projeto.layersWillBeRemoved, self._removidas)):
                try:
                    sinal.disconnect(alvo)
                except (TypeError, RuntimeError):
                    pass
            self._ligado = False
        self._camadas.clear()

    def ativo(self):
        return self._temporizador.isActive()

    def intervalo(self):
        return self._temporizador.interval()

    def camadas(self):
        return list(self._camadas)

    def _adicionadas(self, camadas):
        for camada in camadas:
            self.acompanhar(camada)

    def _removidas(self, ids):
        for idCamada in ids:
            self.esquecer(idCamada)

    def acompanhar(self, camada):
        if not isinstance(camada, QgsVectorLayer) or camada.providerType() != provedor.CHAVE_PROVEDOR:
            return False
        if not camada.isValid() or camada.id() in self._camadas:
            return False
        self._camadas[camada.id()] = {'ocupada': False, 'falhas': 0, 'proxima': 0.0, 'reautenticou': False}
        camada.willBeDeleted.connect(lambda idCamada=camada.id(): self.esquecer(idCamada))
        if not self._temporizador.isActive():
            self._temporizador.start()
        return True

    def esquecer(self, idCamada):
        self._camadas.pop(idCamada, None)
        if not self._camadas:
            self._temporizador.stop()

    # --- O tique ------------------------------------------------------------------

    def tique(self):
        agora = time.monotonic()
        projeto = QgsProject.instance()
        for idCamada, estado in list(self._camadas.items()):
            camada = projeto.mapLayer(idCamada)
            if camada is None:
                self.esquecer(idCamada)
                continue
            if estado['ocupada'] or agora < estado['proxima']:
                continue
            carregador = getattr(camada.dataProvider(), 'carregador', None)
            if carregador is None or not carregador.cursor:
                continue
            estado['ocupada'] = True
            linha = threading.Thread(target=self._trabalhar, args=(idCamada, carregador),
                                     name='sap-acompanhamento-delta', daemon=True)
            linha.start()

    def _trabalhar(self, idCamada, carregador):
        # Fora da linha principal: nada de Qt além de emitir o sinal.
        try:
            saida = carregador.atualizarPeloDelta() or {}
        except ErroAcompanhamento as erro:
            saida = {'erro': str(erro), 'status': erro.status}
        except Exception as erro:
            saida = {'erro': '{0}: {1}'.format(type(erro).__name__, erro), 'status': -1}
        self.resultado.emit(idCamada, saida)

    def _aoResultado(self, idCamada, saida):
        estado = self._camadas.get(idCamada)
        if estado is not None:
            estado['ocupada'] = False
        camada = QgsProject.instance().mapLayer(idCamada)
        if estado is None or camada is None:
            return
        try:
            if 'erro' in saida:
                self._falhou(camada, estado, saida)
            else:
                self._deuCerto(camada, estado)
                if saida.get('recarregar'):
                    self.recarregar(camada)
                elif saida.get('alterados') or saida.get('removidos'):
                    if saida.get('removidos'):
                        camada.dataProvider().emitirMudanca()
                    camada.triggerRepaint()
        finally:
            self.tratado.emit(idCamada, saida)

    def _deuCerto(self, camada, estado):
        estado['falhas'] = 0
        estado['proxima'] = 0.0
        estado['reautenticou'] = False
        if provedor.esquecerErro(_chave(camada)):
            provedor.registrarUmaVez(_chave(camada), 'leitura do servidor restabelecida.', Qgis.MessageLevel.Info)
            provedor.esquecerErro(_chave(camada))

    def _falhou(self, camada, estado, saida):
        status = saida.get('status')
        if status == 401 and not estado['reautenticou']:
            estado['reautenticou'] = True
            if cliente.reautenticar():
                estado['proxima'] = 0.0
                return
        estado['falhas'] += 1
        espera = min((INTERVALO_MS / 1000.0) * (2 ** estado['falhas']), ESPERA_MAXIMA_S)
        estado['proxima'] = time.monotonic() + espera
        provedor.registrarUmaVez(
            _chave(camada),
            'a atualização pelo SAP falhou ({0}); nova tentativa em até {1:.0f} s.'.format(
                saida.get('erro'), ESPERA_MAXIMA_S if espera >= ESPERA_MAXIMA_S else espera)
            if status != 404 else
            'a camada não existe mais no SAP; ela fica como está até ser removida do projeto.'
        )

    def recarregar(self, camada):
        """Relê o descritor e o estilo e zera o cache (linha principal)."""
        fonte = camada.dataProvider()
        try:
            fonte.recarregar()
        except ErroAcompanhamento as erro:
            estado = self._camadas.get(camada.id())
            if estado is not None:
                self._falhou(camada, estado, {'erro': str(erro), 'status': erro.status})
            return False
        camada.updateFields()
        from SAP_Gerente.modules.acompanhamento import camadas
        try:
            camadas.aplicarEstilo(camada)
        except ErroAcompanhamento as erro:
            provedor.registrarUmaVez(_chave(camada), 'estilo não relido: {0}'.format(erro))
        fonte.emitirMudanca()
        camada.updateExtents()
        camada.triggerRepaint()
        return True
