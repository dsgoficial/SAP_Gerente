# -*- coding: utf-8 -*-
"""Retrato do cliente REST `SapHttp`: para cada método público, as requisições que ele faz
(verbo, URL, corpo), o retorno e eventuais exceções, com a sessão HTTP simulada.

    python-qgis.bat tests/golden_sap.py --record     # antes de refatorar
    python-qgis.bat tests/golden_sap.py              # depois: compara
"""
import re
import sys
import json
import inspect

import golden_core as G

GRAVAR = '--record' in sys.argv
app = G.bootstrap(timeout=170)


class FakeResponse:
    status_code = 200
    ok = True
    text = '{}'

    def json(self):
        return {'sucesso': True, 'message': 'ok', 'version': '2.0',
                'dados': [{'id': 1, 'nome': 'n', 'uuid': 'u', 'code': 1}]}


class FakeSession:
    def __init__(self):
        self.calls = []
        self.verify = False
        self.trust_env = False

    def _req(self, metodo, url, **kw):
        kw.pop('timeout', None)
        h = dict(kw.get('headers') or {})
        self.calls.append([metodo, url, G.norm(kw.get('data')), sorted(h.items())])
        return FakeResponse()

    def get(self, url, **kw): return self._req('get', url, **kw)
    def post(self, url, **kw): return self._req('post', url, **kw)
    def put(self, url, **kw): return self._req('put', url, **kw)
    def delete(self, url, **kw): return self._req('delete', url, **kw)
    def close(self): pass


class FakeQgis:
    def __getattr__(self, n):
        return lambda *a, **k: 'x'


class FakeMsg:
    def createMessage(self, n):
        class M:
            def show(self, *a, **k): return True
        return M()


class FakeLoginSingleton:
    @staticmethod
    def getInstance(**kw):
        return object()


def valor(nome):
    n = nome.lower()
    if n in ('ids',) or n.endswith('ids') or n.endswith('_ids'):
        return [1, 2]
    if n in ('data', 'dados') or n.startswith('data') or n.endswith('data'):
        return [{'k': 1}]
    if n in ('id', 'userid', 'campo_id') or n.endswith('id'):
        return 1
    if 'query' in n or 'params' in n:
        return 'a=1'
    return 'x'


def argumentos(func):
    sig = inspect.signature(func)
    args, kwargs = [], {}
    for p in sig.parameters.values():
        if p.name == 'self' or p.kind in (p.VAR_POSITIONAL, p.VAR_KEYWORD):
            continue
        if p.default is not inspect.Parameter.empty:
            continue
        args.append(valor(p.name))
    return args


def run():
    from SAP_Gerente.modules.sap.api.sapHttp import SapHttp
    sap = SapHttp(FakeQgis(), FakeQgis(), loginSingleton=FakeLoginSingleton, messageFactory=FakeMsg())
    sap.setServer('https://srv')
    sap.setToken('tok')
    sessao = FakeSession()
    sap.session = sessao
    retrato = {}
    nomes = sorted(n for n, f in inspect.getmembers(SapHttp, inspect.isfunction))
    for nome in nomes:
        func = getattr(SapHttp, nome)
        info = {'assinatura': re.sub(r'0x[0-9A-Fa-f]+', '0x?', str(inspect.signature(func)))}
        fonte = inspect.getsource(func)
        if any(t in fonte for t in ('Postgresql(', 'open(', 'psycopg2', 'self.session.close', 'time.sleep')) \
                or nome in ('__init__', 'login', 'authUser', 'saveLoginData', 'closeSession', '_reAuth', 'setServer', 'setToken'):
            info['pulado'] = True
            retrato[nome] = info
            continue
        sessao.calls.clear()
        G.EVENTOS.clear()
        try:
            ret = getattr(sap, nome)(*argumentos(func))
            info['retorno'] = G.norm(ret)
        except BaseException as e:
            info['excecao'] = type(e).__name__ + ': ' + str(e)[:80]
        info['requisicoes'] = [list(c) for c in sessao.calls]
        retrato[nome] = info
    return G.comparar('sap', retrato, 'sap.json', GRAVAR)


if __name__ == '__main__':
    sys.exit(run())
