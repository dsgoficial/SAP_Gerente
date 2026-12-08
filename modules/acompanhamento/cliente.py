# -*- coding: utf-8 -*-
"""Cliente HTTP das camadas de acompanhamento do SAP 3.0 (só leitura).

As cinco perguntas são as de `server/src/camadas_acompanhamento/` do
`controle_acervo` (o roteador e o schema Joi de lá são a fonte da verdade):

    GET /api/camadas_acompanhamento[?em_andamento_projeto&em_andamento_lote&lote]
    GET /api/camadas_acompanhamento/:nome
    GET /api/camadas_acompanhamento/:nome/feicoes?bbox=&apos=&limite=  ou  ?ids=
    GET /api/camadas_acompanhamento/:nome/delta?cursor=
    GET /api/camadas_acompanhamento/:nome/estilo

Tudo no envelope de sempre ({version, success, message, dados, error}).

O TOKEN NÃO MORA AQUI. A sessão do plugin (`sessao.registrar`) entrega, a cada
pedido, o servidor e o token do login do SAP Gerente; o endereço da camada
(gravado no projeto) leva só o servidor e o nome. Se o servidor da camada não
for o da sessão, o pedido não leva token nenhum (nunca se manda o token do SAP
para outro endereço) e a resposta é a recusa do servidor.

ESTE CLIENTE RODA FORA DA LINHA PRINCIPAL: os iteradores de feição rodam nas
linhas de desenho do QGIS, e o delta numa linha própria. Por isso ele não usa a
sessão `requests` do `sapHttp` (que mostra caixa de mensagem em erro) e não
renova o login sozinho: um 401 volta como `ErroAcompanhamento(status=401)`, e
quem renova é o agendador, na linha principal (`sessao.reautenticar`).
"""
import json
import threading

import requests

ROTA = '/camadas_acompanhamento'
TIMEOUT_LEITURA = 60
TIMEOUT_DELTA = 20


class ErroAcompanhamento(Exception):
    """Falha de um pedido: `status` HTTP (0 quando o servidor não respondeu)."""

    def __init__(self, mensagem, status=0):
        super().__init__(mensagem)
        self.status = status


# --- A sessão do plugin -----------------------------------------------------------

_sessao = {'servidor': None, 'token': None, 'reautenticar': None, 'verificar': False}
_trava = threading.Lock()


def registrarSessao(servidor, token, reautenticar=None, verificarSsl=False):
    """`servidor` e `token` são funções (lidas a cada pedido); `reautenticar`
    renova o login e diz se conseguiu. Só a linha principal a chama."""
    with _trava:
        _sessao.update(servidor=servidor, token=token, reautenticar=reautenticar,
                       verificar=bool(verificarSsl))


def esquecerSessao():
    with _trava:
        _sessao.update(servidor=None, token=None, reautenticar=None)


def normalizar(servidor):
    return str(servidor or '').strip().rstrip('/')


def servidorDaSessao():
    with _trava:
        funcao = _sessao['servidor']
    valor = funcao() if callable(funcao) else funcao
    return normalizar(valor)


def _tokenPara(servidor):
    with _trava:
        funcao = _sessao['token']
    if normalizar(servidor) != servidorDaSessao():
        return ''
    valor = funcao() if callable(funcao) else funcao
    return (valor or '').strip()


def reautenticar():
    """Renova o login do SAP Gerente (linha principal). True se renovou."""
    with _trava:
        funcao = _sessao['reautenticar']
    if not callable(funcao):
        return False
    try:
        return bool(funcao())
    except Exception:
        return False


# --- O transporte -------------------------------------------------------------------

_local = threading.local()


def _sessaoHttp():
    sessao = getattr(_local, 'sessao', None)
    if sessao is None:
        sessao = requests.Session()
        # Como o `sapHttp`: sem proxy do ambiente.
        sessao.trust_env = False
        _local.sessao = sessao
    with _trava:
        sessao.verify = _sessao['verificar']
    return sessao


def _mensagemDe(resposta):
    try:
        corpo = resposta.json()
        mensagem = corpo.get('message') or corpo.get('error')
        if isinstance(mensagem, str) and mensagem:
            return mensagem
    except ValueError:
        pass
    return 'Falha HTTP {0}'.format(resposta.status_code)


def pedir(servidor, caminho, parametros=None, timeout=TIMEOUT_LEITURA):
    """GET `<servidor>/camadas_acompanhamento<caminho>` e devolve `dados`."""
    base = normalizar(servidor)
    if not base.startswith(('http://', 'https://')):
        raise ErroAcompanhamento('Endereço do servidor do SAP inválido na camada de acompanhamento.')
    cabecalhos = {'Accept': 'application/json'}
    token = _tokenPara(base)
    if token:
        cabecalhos['Authorization'] = 'Bearer ' + token
    try:
        resposta = _sessaoHttp().get(
            base + ROTA + caminho, params=parametros or None, headers=cabecalhos, timeout=timeout
        )
    except requests.RequestException as erro:
        raise ErroAcompanhamento('Servidor do SAP inacessível: {0}'.format(type(erro).__name__)) from None
    if resposta.status_code != 200:
        raise ErroAcompanhamento(_mensagemDe(resposta), resposta.status_code)
    try:
        corpo = resposta.json()
    except ValueError:
        raise ErroAcompanhamento('Resposta do SAP que não é JSON.', resposta.status_code) from None
    if not isinstance(corpo, dict) or 'dados' not in corpo:
        raise ErroAcompanhamento('Resposta do SAP fora do envelope.', resposta.status_code)
    return corpo['dados']


def caminhoDa(nome, sufixo=''):
    return '/' + requests.utils.quote(str(nome), safe='') + sufixo


def catalogo(servidor, emAndamentoProjeto=False, emAndamentoLote=False, loteId=None):
    # O terceiro filtro é o lote desde a 2.6.0 (`?lote=`, SAP 3.57.0; era
    # `?bloco=`, e o bloco saiu do SAP 3.0).
    parametros = {}
    if emAndamentoProjeto:
        parametros['em_andamento_projeto'] = 'true'
    if emAndamentoLote:
        parametros['em_andamento_lote'] = 'true'
    if loteId:
        parametros['lote'] = str(int(loteId))
    return pedir(servidor, '', parametros)


def descritor(servidor, nome):
    return pedir(servidor, caminhoDa(nome))


def feicoes(servidor, nome, bbox=None, apos=None, limite=None, ids=None):
    parametros = {}
    if bbox is not None:
        parametros['bbox'] = ','.join(repr(float(v)) for v in bbox)
    if apos is not None:
        parametros['apos'] = str(int(apos))
    if limite is not None:
        parametros['limite'] = str(int(limite))
    if ids:
        parametros['ids'] = ','.join(str(int(i)) for i in ids)
    return pedir(servidor, caminhoDa(nome, '/feicoes'), parametros)


def delta(servidor, nome, cursor):
    return pedir(servidor, caminhoDa(nome, '/delta'), {'cursor': cursor}, timeout=TIMEOUT_DELTA)


def estilo(servidor, nome):
    return pedir(servidor, caminhoDa(nome, '/estilo'))


def texto(valor):
    return json.dumps(valor, ensure_ascii=False, separators=(',', ':'))
