import inspect

from qgis.utils import plugins, iface

from SAP_Gerente.modules.qgis.interfaces.IPlugin import IPlugin

# Decisão do chefe, 2026-12-03: o Gerente abre a atividade versionada do
# operador SÓ PARA VER, no SAP Operador, com a sessão do GERENTE (servidor,
# token lido a cada pedido e o re-login do Gerente num 401). O Operador que não
# aceita `sessao` é anterior a esse contrato e abriria a atividade com o login
# dele, para editar: não se abre.
VERSAO_MINIMA_OPERADOR = '4.5.0'
OPERADOR_ANTIGO = (
    'O SAP Operador instalado não abre a atividade só para ver com a sessão do Gerente. '
    'Atualize o SAP Operador para a {0} ou mais nova.'.format(VERSAO_MINIMA_OPERADOR)
)


def aceitaSessao(funcao):
    """True se `startPluginExternally` aceita `sessao`; None se não dá para saber."""
    try:
        parametros = inspect.signature(funcao).parameters
    except (TypeError, ValueError):
        return None
    if 'sessao' in parametros:
        return True
    return any(p.kind == inspect.Parameter.VAR_KEYWORD for p in parametros.values())


class FerramentaProducao(IPlugin):

    def __init__(self):
        super(FerramentaProducao, self).__init__()

    def run(self, activityData, sessao=None):
        prodTools = plugins.get('SAP_Operador')
        if prodTools is None:
            raise Exception('O plugin SAP Operador não está instalado ou ativo neste QGIS.')
        if not (isinstance(sessao, dict) and callable(sessao.get('token')) and sessao.get('somente_leitura') is True):
            raise Exception('A atividade só se abre para ver, com a sessão do Gerente.')
        if aceitaSessao(prodTools.startPluginExternally) is False:
            raise Exception(OPERADOR_ANTIGO)
        try:
            prodTools.startPluginExternally(activityData, sessao=sessao)
        except TypeError as e:
            if 'sessao' in str(e):
                raise Exception(OPERADOR_ANTIGO) from None
            raise
