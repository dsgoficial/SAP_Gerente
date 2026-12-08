# -*- coding: utf-8 -*-
"""Abrir uma camada de acompanhamento e aplicar o estilo que o SAP serve.

Sem conexão ao banco não há `layer_styles`: o QML vem de
`GET /camadas_acompanhamento/:nome/estilo` (`null` na camada única `lote`, que
substituiu a de bloco na 2.6.0 e, como ela, nunca teve estilo).
"""
from qgis.PyQt import QtXml
from qgis.core import QgsVectorLayer

from SAP_Gerente.modules.acompanhamento import cliente, provedor
from SAP_Gerente.modules.acompanhamento.cliente import ErroAcompanhamento


def abrirCamada(servidor, nome, rotulo):
    """A camada `nome` do servidor, com o rótulo da árvore. Inválida (com o
    erro do provedor em `erroDaCamada`) quando o servidor recusa."""
    return QgsVectorLayer(provedor.montarUri(servidor, nome), rotulo, provedor.CHAVE_PROVEDOR)


def erroDaCamada(camada):
    fonte = camada.dataProvider()
    mensagem = getattr(fonte, 'erroAbertura', None)
    if mensagem:
        return mensagem
    return camada.error().summary() or 'camada inválida'


def aplicarEstilo(camada):
    """Aplica o QML do servidor. False quando a camada não tem estilo."""
    partes = provedor.lerUri(camada.source())
    dados = cliente.estilo(partes['servidor'], partes['nome']) or {}
    qml = dados.get('estilo')
    if not qml:
        return False
    documento = QtXml.QDomDocument()
    documento.setContent(qml)
    resultado = camada.importNamedStyle(documento)
    ok, mensagem = (resultado if isinstance(resultado, tuple) else (bool(resultado), ''))
    if not ok:
        raise ErroAcompanhamento('o QML do servidor não foi aceito pelo QGIS: {0}'.format(mensagem))
    camada.triggerRepaint()
    return True
