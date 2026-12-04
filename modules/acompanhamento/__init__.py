# -*- coding: utf-8 -*-
"""Camadas de acompanhamento do SAP 3.0 no QGIS, pelo provedor `sapacompanhamento`.

Desde a 2.5.0 (decisão do chefe, 2026-12-03) o SAP Gerente não abre mais as
views de acompanhamento do PostgreSQL com a credencial de leitura do banco
(`GET /gerencia_producao/banco_dados` e `/view_acompanhamento`): as camadas vêm
das rotas `/api/camadas_acompanhamento` do servidor, por um provedor próprio,
só leitura, no molde do `dsgversioning` (`provedor.py`), com o delta de 10 s
(`agendador.py`).

O plugin chama `registrar(...)` no `initGui` e `desregistrar()` no `unload`.
O QGIS não tem como tirar um provedor do registro pela API Python: o
`desregistrar` para o agendador e esquece a sessão (sem ela, nenhum pedido leva
token, e a camada aberta depois disso recusa com a mensagem de entrar no SAP
Gerente).
"""

_estado = {'agendador': None}


def registrar(servidor, token, reautenticar=None, verificarSsl=False):
    """`servidor` e `token` são funções do `sapHttp` (lidas a cada pedido);
    `reautenticar` renova o login (linha principal). Idempotente."""
    from SAP_Gerente.modules.acompanhamento import cliente, provedor
    from SAP_Gerente.modules.acompanhamento.agendador import Agendador
    cliente.registrarSessao(servidor, token, reautenticar, verificarSsl)
    provedor.registrarProvedor()
    if _estado['agendador'] is None:
        _estado['agendador'] = Agendador()
        _estado['agendador'].ligar()
    return _estado['agendador']


def desregistrar():
    from SAP_Gerente.modules.acompanhamento import cliente
    if _estado['agendador'] is not None:
        _estado['agendador'].desligar()
        _estado['agendador'].deleteLater()
        _estado['agendador'] = None
    cliente.esquecerSessao()


def agendador():
    return _estado['agendador']


def revalidarCamadas():
    """Reabre as camadas de acompanhamento do projeto que abriram inválidas
    (projeto aberto antes do login: sem sessão o pedido vai sem token e o
    servidor recusa). Chamado depois do login. Devolve quantas voltaram."""
    from qgis.core import QgsProject, QgsVectorLayer
    from SAP_Gerente.modules.acompanhamento import provedor
    voltaram = 0
    for camada in list(QgsProject.instance().mapLayers().values()):
        if not isinstance(camada, QgsVectorLayer) or camada.providerType() != provedor.CHAVE_PROVEDOR:
            continue
        if camada.isValid():
            continue
        camada.setDataSource(camada.source(), camada.name(), provedor.CHAVE_PROVEDOR)
        if camada.isValid():
            voltaram += 1
            if _estado['agendador'] is not None:
                _estado['agendador'].acompanhar(camada)
    return voltaram
