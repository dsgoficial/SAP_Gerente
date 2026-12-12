# -*- coding: utf-8 -*-
# As URLs que o `sapHttp.py` monta, lidas do FONTE (sem importar o plugin), para
# o `conferir_chamadas.py` conferir CADA UMA contra o roteador real do servidor,
# e não só as que a fumaça exercitou. Método: o do helper (`_apiGet` é GET,
# `httpPostJson` é POST...); parâmetro de caminho vira '1'; consulta sai.
#
# A leitura é do fonte INTEIRO, e não linha a linha: o endereço escrito na
# linha seguinte à chamada (`self._apiPostEnvelope(` e, embaixo, o caminho,
# como em pausar, reiniciar, voltar, versionar e integrar; o verbo de
# `_requestSemCaixa(` na linha de baixo) ficava de fora até a 2.5.0. Entram
# também os caminhos do repasse do serviço (`_servicoUrl('...')` e
# `versionamentoServicoGet('...')`) e as rotas do cliente das camadas de
# acompanhamento (`modules/acompanhamento/cliente.py`, `extrairAcompanhamento`).
#
# Uso isolado (lista o que extraiu):
#   python urls_sap_http.py <caminho do sapHttp.py> [<caminho do cliente.py do acompanhamento>]

import re
import sys

METODO = {
    '_apiGet': 'GET', '_apiCreate': 'POST', '_apiUpdate': 'PUT', '_apiDelete': 'DELETE',
    '_apiPostEnvelope': 'POST', '_apiGetSemCaixa': 'GET',
    'httpGet': 'GET', 'httpPost': 'POST', 'httpPostJson': 'POST', 'httpPut': 'PUT',
    'httpPutJson': 'PUT', 'httpDelete': 'DELETE', 'httpDeleteJson': 'DELETE',
    '_getSemCaixa': 'GET', 'versionamentoServicoGet': 'GET',
}
# Os helpers que montam a URL a partir do endpoint que recebem: o endpoint é
# conferido onde o helper é chamado.
# `qualidade/{1}` é o `_qualidade` da tela de consulta copiada (2.10.0): cada
# rota da qualidade tem o seu endereço explícito no método que a chama.
GENERICOS = {"{1}", "api", "versionamento/servico/{1}", "qualidade/{1}"}
SERVICO = 'versionamento/servico/'


def _caminho(bruto):
    caminho = bruto.split('?')[0]
    # Placeholder colado em texto é a consulta montada à parte
    # (`view_acompanhamento{1}`, `usuario/{1}{2}`): sai.
    caminho = re.sub(r'(?<=[^/])\{\d+\}', '', caminho)
    caminho = re.sub(r'\{\d+\}', '1', caminho)
    return '/api/' + caminho.strip('/')


def _linha(fonte, posicao):
    return fonte.count('\n', 0, posicao) + 1


def _metodoAntes(fonte, posicao):
    """O verbo do helper que envolve a URL: a última chamada a um helper HTTP
    antes dela, dentro do mesmo `def` (o verbo pode estar na linha de baixo da
    chamada, `_requestSemCaixa(\\n 'put', ...`)."""
    inicio = fonte.rfind('\n    def ', 0, posicao)
    trecho = fonte[max(inicio, 0):posicao]
    ultimo = None
    for m in re.finditer(r"self\.(http\w+|_requestWithRetry|_requestSemCaixa|_getSemCaixa)\(\s*(?:'(\w+)')?", trecho):
        ultimo = m
    if ultimo is None:
        return None
    if ultimo.group(1) in METODO:
        return METODO[ultimo.group(1)]
    return ultimo.group(2).upper() if ultimo.group(2) else None


def extrair(fonte):
    """Lista de {metodo, caminho, linha, bruto}; `metodo` None quando a URL é
    montada num helper e o verbo vem de quem o chama (confere-se em todos)."""
    saida = []
    for m in re.finditer(r"self\.(_api\w+)\(\s*'([^']+)'", fonte):
        if m.group(1) in METODO:
            saida.append({'metodo': METODO[m.group(1)], 'caminho': _caminho(m.group(2)),
                          'linha': _linha(fonte, m.start(2)), 'bruto': m.group(2)})
    for m in re.finditer(r"[\"']\{0\}/([^\"']*)[\"']\s*\.format\(\s*self\.(getServer\(\)|server)", fonte):
        bruto = m.group(1)
        if bruto in GENERICOS:
            continue
        saida.append({'metodo': _metodoAntes(fonte, m.start()), 'caminho': _caminho(bruto),
                      'linha': _linha(fonte, m.start(1)), 'bruto': bruto})
    # O repasse do serviço: o caminho vai a `_servicoUrl` ou a
    # `versionamentoServicoGet`, que põem `versionamento/servico/` na frente.
    for m in re.finditer(r"self\.(_servicoUrl|versionamentoServicoGet)\(\s*'([^']+)'", fonte):
        bruto = SERVICO + m.group(2)
        metodo = 'GET' if m.group(1) == 'versionamentoServicoGet' else _metodoAntes(fonte, m.start())
        saida.append({'metodo': metodo, 'caminho': _caminho(bruto),
                      'linha': _linha(fonte, m.start(2)), 'bruto': bruto})
    return saida


def extrairAcompanhamento(fonte):
    """As rotas do cliente do provedor `sapacompanhamento`: `pedir(servidor,
    <caminho>)` sob `ROTA`, sempre GET, com o servidor já terminado em `/api`."""
    rota = re.search(r"^ROTA\s*=\s*'([^']+)'", fonte, re.M)
    if not rota:
        return []
    base = rota.group(1).strip('/')
    saida = []
    padrao = r"pedir\(\s*servidor,\s*(?:caminhoDa\(\s*\w+\s*(?:,\s*'([^']*)')?\s*\)|'([^']*)')"
    for m in re.finditer(padrao, fonte):
        if m.group(2) is not None:
            bruto = base + m.group(2)
        else:
            bruto = base + '/{0}' + (m.group(1) or '')
        saida.append({'metodo': 'GET', 'caminho': _caminho(bruto),
                      'linha': _linha(fonte, m.start()), 'bruto': bruto})
    return saida


if __name__ == '__main__':
    with open(sys.argv[1], encoding='utf-8') as f:
        itens = extrair(f.read())
    if len(sys.argv) > 2:
        with open(sys.argv[2], encoding='utf-8') as f:
            itens += extrairAcompanhamento(f.read())
    for item in itens:
        print('{0:5} {1:7} {2}  ({3})'.format(item['linha'], item['metodo'] or '*', item['caminho'], item['bruto']))
