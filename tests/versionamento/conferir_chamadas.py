# -*- coding: utf-8 -*-
# Conferidor das chamadas que a fumaça registrou (`fumaca_painel.py --saida`)
# contra o servidor SAP 3.0 de verdade (o roteador e os Joi, por
# `conferir_rotas.cjs`) e, para as rotas do versionamento que o servidor ainda
# não tiver, contra o contrato (`versionamento/docs/contrato-sap.md`, seção 5).
#
# Uso:
#   python conferir_chamadas.py --fumaca <saida da fumaça> --servidor <pasta server do controle_acervo>
#
# Reprova (código 1): chamada sem rota no servidor, corpo/query recusado pelo
# Joi da rota, chamada sem `authorization`, ou chamada do versionamento fora do
# contrato. Rota do repasse fora da lista do gerente sai como AVISO.

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile

AQUI = os.path.dirname(os.path.abspath(__file__))


def _corpoLote(corpo, query):
    if not ( isinstance(corpo, dict) and set(corpo) == {'dado_producao_id'} ):
        return 'corpo deve ser {dado_producao_id}, veio %r' % (corpo,)
    if not isinstance(corpo['dado_producao_id'], int):
        return 'dado_producao_id deve ser inteiro'
    return None


def _queryRepositorios(corpo, query):
    # Só o lote filtra desde a 3.57.0 (o `bloco_id` saiu com o bloco).
    chaves = {par.split('=')[0] for par in (query or '').split('&') if par}
    if not chaves <= {'lote_id'}:
        return 'query fora do contrato: %s' % sorted(chaves)
    return None


def _corpoDescartar(corpo, query):
    if not ( isinstance(corpo, dict) and set(corpo) == {'motivo'} and isinstance(corpo['motivo'], str)
             and corpo['motivo'].strip() ):
        return 'corpo deve ser {motivo: texto}, veio %r' % (corpo,)
    return None


def _ehBinario(corpo):
    # O servidor falso registra corpo binário pelo tamanho e pelo SHA-256.
    return isinstance(corpo, dict) and isinstance(corpo.get('binario'), int)


def _corpoBinario(corpo, query):
    # Contrato 9.2: `POST .../campo` leva o GeoPackage, binário, em fluxo.
    if not _ehBinario(corpo) or corpo['binario'] <= 0:
        return 'o corpo deve ser o arquivo de campo (binário), veio %r' % (corpo,)
    if corpo.get('content_type') in (None, '', 'application/json'):
        return 'o arquivo de campo não pode ir como JSON (content-type %r)' % (corpo.get('content_type'),)
    return None


def _semCorpo(corpo, query):
    if corpo not in (None, {}):
        return 'o contrato não define corpo para esta rota, veio %r' % (corpo,)
    return None


def _corpoIntegracaoLote(corpo, query):
    if not (isinstance(corpo, dict) and 'subfase_id' in corpo
            and set(corpo) <= {'subfase_id', 'dado_producao_id'}):
        return 'corpo deve ser {subfase_id, dado_producao_id?}, veio %r' % (corpo,)
    if not all(isinstance(v, int) for v in corpo.values()):
        return 'subfase_id e dado_producao_id devem ser inteiros'
    return None


def _corpoBancoEdicao(corpo, query):
    # `criarBancoEdicao` do `versionamento_schema.js` (3.61.0): `{lote_id, mi:
    # [..] | null, srid (31965 a 31985), nome?, dado_producao_id_extracao?}`,
    # sem `modelo`: o tipo do banco sai do lote (decisão do chefe, 2026-12-12).
    chaves = {'lote_id', 'mi', 'srid', 'nome', 'dado_producao_id_extracao'}
    if not (isinstance(corpo, dict) and {'lote_id', 'srid'} <= set(corpo) and set(corpo) <= chaves):
        return 'corpo deve ser {lote_id, mi?, srid, nome?, dado_producao_id_extracao?}, veio %r' % (corpo,)
    if not (isinstance(corpo['lote_id'], int) and isinstance(corpo['srid'], int)):
        return 'lote_id e srid devem ser inteiros'
    if not 31965 <= corpo['srid'] <= 31985:
        return 'srid fora de 31965 a 31985: %r' % (corpo['srid'],)
    if 'dado_producao_id_extracao' in corpo and not isinstance(corpo['dado_producao_id_extracao'], int):
        return 'dado_producao_id_extracao deve ser inteiro'
    mi = corpo.get('mi')
    if mi is not None and not (isinstance(mi, list) and mi and all(isinstance(m, str) and m for m in mi)):
        return 'mi deve ser null (todos do lote) ou lista de textos não vazia, veio %r' % (mi,)
    if 'nome' in corpo and not (isinstance(corpo['nome'], str) and re.fullmatch(r'[a-z][a-z0-9_]{2,62}', corpo['nome'])):
        return 'nome, quando vai, segue ^[a-z][a-z0-9_]{2,62}$, veio %r' % (corpo['nome'],)
    return None


def _corpoAceitarPerda(corpo, query):
    # Decisão do chefe (03 DEZ 2026), rota do agente S1: `{motivo}` obrigatório.
    if not (isinstance(corpo, dict) and set(corpo) == {'motivo'}):
        return 'corpo deve ser {motivo}, veio %r' % (corpo,)
    if not (isinstance(corpo['motivo'], str) and len(corpo['motivo'].strip()) >= 3):
        return 'motivo é texto de 3 caracteres ou mais'
    return None


FORMATOS_EXPORTACAO = ('geojson', 'csv')


def _queryExportar(corpo, query):
    # `GET .../exportar_conflitos?formato=geojson|csv`. O Joi do servidor
    # (`exportarConflitosQuery`) põe `geojson` quando o formato falta: o
    # plugin tem de mandar o formato que o gerente escolheu, sempre.
    if corpo not in (None, {}):
        return 'a exportação não tem corpo, veio %r' % (corpo,)
    pares = [par.split('=', 1) for par in (query or '').split('&') if par]
    if len(pares) != 1 or pares[0][0] != 'formato' or len(pares[0]) != 2:
        return 'a consulta deve ser só formato=geojson|csv, veio %r' % (query,)
    if pares[0][1] not in FORMATOS_EXPORTACAO:
        return 'formato fora de %s: %r' % (FORMATOS_EXPORTACAO, pares[0][1])
    return None


def _corpoBaseDeOrigem(corpo, query):
    # `POST /base` com a origem de importação (contrato da obra): a origem e o
    # nome; o formato antigo (`dado_producao_id_origem`) não vai junto.
    if not (isinstance(corpo, dict) and set(corpo) == {'origem_importacao_id', 'nome'}):
        return 'corpo deve ser {origem_importacao_id, nome}, veio %r' % (corpo,)
    if not isinstance(corpo['origem_importacao_id'], int):
        return 'origem_importacao_id deve ser inteiro'
    if not (isinstance(corpo['nome'], str) and corpo['nome'].strip()):
        return 'nome é texto não vazio'
    return None


_UUID_CANONICO = r'[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}'


def _queryConsultaFeicao(corpo, query):
    # `GET /qualidade/feicao/:classe/:geocodigo?repo_id=` (repo_id opcional, nada mais).
    if corpo:
        return 'consulta sem corpo, veio %r' % (corpo,)
    chaves = {par.split('=')[0] for par in (query or '').split('&') if par}
    if not chaves <= {'repo_id'}:
        return 'consulta só aceita repo_id, veio %r' % (query,)
    return None


def _corpoGestos(corpo, query):
    # `POST /qualidade/gestos` `{gestos: [{classe, geocodigo, tipo, atividade_id, motivo?, ocorrido_em}]}`.
    if not (isinstance(corpo, dict) and set(corpo) == {'gestos'} and isinstance(corpo['gestos'], list) and corpo['gestos']):
        return 'corpo deve ser {gestos: [..]} não vazio, veio %r' % (corpo,)
    for gesto in corpo['gestos']:
        chaves = {'classe', 'geocodigo', 'tipo', 'atividade_id', 'ocorrido_em'}
        if not (isinstance(gesto, dict) and chaves <= set(gesto) <= chaves | {'motivo'}):
            return 'gesto deve ser {classe, geocodigo, tipo, atividade_id, motivo?, ocorrido_em}, veio %r' % (gesto,)
        if gesto['tipo'] not in ('duvida', 'duvida_resolvida', 'confirmada'):
            return 'tipo de gesto fora do contrato: %r' % (gesto['tipo'],)
        if not re.fullmatch(_UUID_CANONICO, str(gesto['geocodigo'])):
            return 'geocodigo fora do UUID canônico: %r' % (gesto['geocodigo'],)
        if not isinstance(gesto['atividade_id'], int):
            return 'atividade_id deve ser inteiro'
        if gesto['tipo'] == 'duvida' and not (isinstance(gesto.get('motivo'), str) and gesto['motivo'].strip()):
            return 'a dúvida exige motivo'
    return None


def _querySubfase(corpo, query):
    chaves = {par.split('=')[0] for par in (query or '').split('&') if par}
    return None if chaves <= {'subfase_id'} and not corpo else 'só subfase_id na consulta, veio %r' % (query,)


def _corpoRegrasSubfase(corpo, query):
    # `PUT /qualidade/regras_subfase` `{subfase_id, regras: [{tipo_etapa_id, validacao,
    # confirmacao_geometria, confirmacao_atributos}]}` (Desvios, frente SERVIDOR).
    if not (isinstance(corpo, dict) and set(corpo) == {'subfase_id', 'regras'} and isinstance(corpo['subfase_id'], int)
            and isinstance(corpo['regras'], list)):
        return 'corpo deve ser {subfase_id, regras: [..]}, veio %r' % (corpo,)
    for regra in corpo['regras']:
        if not (isinstance(regra, dict) and set(regra) == {'tipo_etapa_id', 'validacao', 'confirmacao_geometria',
                                                          'confirmacao_atributos'}):
            return 'regra deve ser {tipo_etapa_id, validacao, confirmacao_geometria, confirmacao_atributos}, veio %r' % (regra,)
        if not all(regra[c] is None or isinstance(regra[c], int) for c in regra):
            return 'níveis são inteiros ou nulos, veio %r' % (regra,)
    return None


def _corpoQualidadeInsumo(corpo, query):
    # `PUT /qualidade/insumo/:id` com os CINCO campos (nulo apaga).
    campos = {'acuracia_planimetrica', 'acuracia_altimetrica', 'escala_denominador', 'data_referencia', 'fonte_descricao'}
    if not (isinstance(corpo, dict) and set(corpo) == campos):
        return 'corpo deve ter os cinco campos de qualidade do insumo, veio %r' % (corpo,)
    return None


def _corpoAtualizarModeloLote(corpo, query):
    # `{dado_producao_id?, simular: bool, aceitar_perda: {motivo} | null}`; o motivo
    # com pelo menos 10 caracteres depois de aparar (CHECK do banco).
    if not (isinstance(corpo, dict) and set(corpo) <= {'dado_producao_id', 'simular', 'aceitar_perda'}
            and 'simular' in corpo and isinstance(corpo['simular'], bool)):
        return 'corpo deve ser {dado_producao_id?, simular, aceitar_perda}, veio %r' % (corpo,)
    if 'dado_producao_id' in corpo and not isinstance(corpo['dado_producao_id'], int):
        return 'dado_producao_id deve ser inteiro'
    aceite = corpo.get('aceitar_perda')
    if aceite is not None and not (isinstance(aceite, dict) and set(aceite) == {'motivo'}
                                   and isinstance(aceite['motivo'], str) and len(aceite['motivo'].strip()) >= 10):
        return 'aceitar_perda deve ser null ou {motivo} com 10 caracteres ou mais, veio %r' % (aceite,)
    return None


def _queryAtrasados(corpo, query):
    chaves = {par.split('=')[0] for par in (query or '').split('&') if par}
    if not chaves <= {'lote_id', 'dado_producao_id'}:
        return 'query fora do contrato: %s' % sorted(chaves)
    return None


# Seção 5 e 9.2 do contrato, e as rotas do preparo da base de edição (contrato
# da obra SAP 3.0, 03 DEZ 2026). (método, caminho, conferência, aviso)
CONTRATO = [
    ('POST', r'/api/versionamento/banco_edicao', _corpoBancoEdicao, None),
    ('GET', r'/api/versionamento/banco_edicao/job/[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}', _semCorpo, None),
    ('POST', r'/api/versionamento/origens_importacao/\d+/aceitar_perda', _corpoAceitarPerda, None),
    ('GET', r'/api/versionamento/origens_importacao', _semCorpo, None),
    ('DELETE', r'/api/versionamento/origens_importacao/\d+', _semCorpo, None),
    ('POST', r'/api/versionamento/base', _corpoBaseDeOrigem, None),
    ('GET', r'/api/versionamento/atividade/\d+/campo', _semCorpo, None),
    ('POST', r'/api/versionamento/atividade/\d+/campo', _corpoBinario, None),
    ('POST', r'/api/versionamento/lote/\d+/integracao', _corpoIntegracaoLote, None),
    ('POST', r'/api/versionamento/lote/\d+', _corpoLote, None),
    ('GET', r'/api/versionamento/repositorios', _queryRepositorios, None),
    ('POST', r'/api/versionamento/repositorio/\d+/descartar', _corpoDescartar, None),
    # Repasse: lista do gerente = as do operador em qualquer repositório
    # registrado, mais children, coverage, releases, GET /jobs/:id e cancel.
    ('GET', r'/api/versionamento/servico/repos/[^/]+/datasets', None, None),
    ('GET', r'/api/versionamento/servico/jobs/[^/]+', None, None),
    ('GET', r'/api/versionamento/servico/repos', None,
     'GET /repos não está na lista do repasse (contrato, seção 5, e `repasse.classificar`): '
     'responde 403, e o plugin cai para o repo_id digitado, sem caixa de erro'),
    # As rotas dos conflitos para o Gerente (obra F3 e F4) NÃO estão aqui: o
    # servidor 3.56.0 as tem (`versionamento_route.js`, `conflitos.js`), e a
    # chamada vale pelo roteador e pelo Joi reais; sem a rota no servidor, ela
    # reprova como fora do contrato.
    # Metadado de qualidade (2.10.0, SAP 3.62.0; contrato da obra de 2026-12-12,
    # seção 6, e Desvios da frente SERVIDOR): valem pelo contrato enquanto o
    # servidor apontado não tem `server/src/qualidade`.
    ('GET', r'/api/qualidade/feicao/[^/]+/[^/]+', _queryConsultaFeicao, None),
    ('POST', r'/api/qualidade/gestos', _corpoGestos, None),
    ('GET', r'/api/qualidade/regras_subfase', _querySubfase, None),
    ('PUT', r'/api/qualidade/regras_subfase', _corpoRegrasSubfase, None),
    ('GET', r'/api/qualidade/insumo/\d+', _semCorpo, None),
    ('PUT', r'/api/qualidade/insumo/\d+', _corpoQualidadeInsumo, None),
    ('GET', r'/api/qualidade/dominios', _semCorpo, None),
    # A revisão do modelo (2.11.0, SAP 3.63.0; contrato da obra "o motor de
    # versionamento versiona o modelo", seção 6.3): valem pelo contrato enquanto o
    # servidor apontado não tem `server/src/versionamento/modelo.js`.
    ('GET', r'/api/versionamento/modelo/base/\d+', _semCorpo, None),
    ('POST', r'/api/versionamento/modelo/lote/\d+/atualizar', _corpoAtualizarModeloLote, None),
    ('GET', r'/api/versionamento/modelo/atualizacao/\d+', _semCorpo, None),
    ('GET', r'/api/versionamento/modelo/atrasados', _queryAtrasados, None),
]


# Conferências do contrato que valem MESMO com a rota no servidor: a rota do
# arquivo de campo não tem schema de corpo (o corpo é o arquivo, em fluxo), e o
# Joi não diria nada de um JSON mandado no lugar dele. A exportação dos
# conflitos responde arquivo, e o formato tem de ser um dos dois do contrato
# mesmo que o Joi do servidor aceite outro.
SEMPRE = [
    ('POST', r'/api/versionamento/atividade/\d+/campo', _corpoBinario),
    ('GET', r'/api/versionamento/lote/\d+/exportar_conflitos', _queryExportar),
]


def conferirSempre(chamada):
    for metodo, padrao, conferencia in SEMPRE:
        if chamada['metodo'] == metodo and re.fullmatch(padrao, chamada['caminho']):
            return conferencia(chamada.get('corpo'), chamada.get('query'))
    return None


def conferirContrato(chamada):
    for metodo, padrao, conferencia, aviso in CONTRATO:
        if chamada['metodo'] == metodo and re.fullmatch(padrao, chamada['caminho']):
            erro = conferencia(chamada.get('corpo'), chamada.get('query')) if conferencia else None
            return padrao, erro, aviso
    return None, 'rota do versionamento fora do contrato', None


SAP_HTTP_PADRAO = os.path.abspath(os.path.join(AQUI, '..', '..', 'modules', 'sap', 'api', 'sapHttp.py'))


def _rodarRotas(node, servidor, chamadas):
    pasta = tempfile.mkdtemp(prefix='conferir_sap_')
    entrada = os.path.join(pasta, 'chamadas.json')
    saida = os.path.join(pasta, 'saida.json')
    with open(entrada, 'w', encoding='utf-8') as f:
        json.dump(chamadas, f)
    proc = subprocess.run(
        [node, os.path.join(AQUI, 'conferir_rotas.cjs'), servidor, entrada, saida],
        capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=180
    )
    if proc.returncode != 0 or not os.path.exists(saida):
        sys.exit('conferir_rotas.cjs falhou:\n' + proc.stderr[-3000:])
    with open(saida, encoding='utf-8') as f:
        return json.load(f)


ACOMPANHAMENTO_PADRAO = os.path.abspath(os.path.join(AQUI, '..', '..', 'modules', 'acompanhamento', 'cliente.py'))


def _rotaAceita(c):
    """A URL tem rota: no roteador (e, no repasse do serviço, na lista dele, ou
    com o aviso do contrato), ou, se é do versionamento e o servidor ainda não
    a tem, no contrato. Devolve (aceita, origem)."""
    if c.get('rota') and 'repasse' in c:
        if c['repasse'] is not None:
            return True, 'repasse ({0})'.format(c['repasse'])
        padrao, erro, aviso = conferirContrato(c)
        return bool(aviso), 'repasse recusa (403)'
    if c.get('rota'):
        return True, 'servidor'
    if c['caminho'].startswith(('/api/versionamento/', '/api/qualidade/')):
        padrao, erro, aviso = conferirContrato(c)
        return padrao is not None, 'contrato ' + (padrao or '?')
    return False, 'SEM ROTA'


def conferirSapHttp(node, servidor, caminhoSapHttp, caminhoAcompanhamento=None):
    """Toda URL que o `sapHttp.py` monta, e as do cliente das camadas de
    acompanhamento (e não só as que a fumaça chamou), tem de ter rota no
    roteador real; o caminho do repasse, nível na lista do repasse. Só a
    EXISTÊNCIA da rota: o corpo de cada uma é conferido pelo registro da
    fumaça. Devolve as URLs sem rota."""
    import urls_sap_http
    with open(caminhoSapHttp, encoding='utf-8') as f:
        urls = [dict(u, arquivo='sapHttp.py') for u in urls_sap_http.extrair(f.read())]
    if caminhoAcompanhamento:
        with open(caminhoAcompanhamento, encoding='utf-8') as f:
            urls += [dict(u, arquivo='cliente.py') for u in urls_sap_http.extrairAcompanhamento(f.read())]
    chamadas, donos = [], []
    for indice, item in enumerate(urls):
        metodos = [item['metodo']] if item['metodo'] else ['GET', 'POST', 'PUT', 'DELETE']
        for metodo in metodos:
            chamadas.append({'metodo': metodo, 'caminho': item['caminho'], 'query': '', 'corpo': None,
                             'autorizacao': True})
            donos.append(indice)
    conferidas = _rodarRotas(node, servidor, chamadas)
    achadas, peloContrato = set(), set()
    for i, c in enumerate(conferidas):
        aceita, origem = _rotaAceita(c)
        if aceita:
            achadas.add(donos[i])
            if origem.startswith('contrato'):
                peloContrato.add(donos[i])
    faltam = []
    for indice, item in enumerate(urls):
        if indice not in achadas:
            faltam.append('{0}:{1} {2} {3}'.format(item['arquivo'], item['linha'], item['metodo'] or '*', item['caminho']))
    print('sapHttp.py e cliente.py: {0} URLs extraídas, {1} sem rota no servidor, {2} só no contrato'.format(
        len(urls), len(faltam), len(peloContrato)))
    for indice in sorted(peloContrato):
        item = urls[indice]
        print('CONTRATO {0}:{1} {2} {3}  <- AUSENTE do servidor: conferida pelo contrato'.format(
            item['arquivo'], item['linha'], item['metodo'] or '*', item['caminho']))
    for linha in faltam:
        print('FALHA ' + linha + '  <- SEM ROTA no servidor')
    return faltam


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--fumaca', required=True)
    p.add_argument('--servidor', default=os.environ.get('SAP_SERVIDOR_DIR'))
    p.add_argument('--node', default='node')
    # Toda URL do sapHttp.py contra o roteador (padrão: o sapHttp.py deste
    # plugin). `--sem-sap-http` desliga, para a prova que degrada uma chamada só.
    p.add_argument('--sap-http', default=SAP_HTTP_PADRAO)
    p.add_argument('--sem-sap-http', action='store_true')
    # O cliente das camadas de acompanhamento entra na mesma conferência.
    p.add_argument('--acompanhamento', default=ACOMPANHAMENTO_PADRAO)
    args = p.parse_args()
    if not args.servidor:
        sys.exit('informe --servidor (ou SAP_SERVIDOR_DIR): a pasta server do controle_acervo')

    semRota = [] if args.sem_sap_http else conferirSapHttp(
        args.node, args.servidor, args.sap_http, args.acompanhamento)

    with open(args.fumaca, encoding='utf-8') as f:
        fumaca = json.load(f)

    unicas, vistas = [], set()
    for c in fumaca['chamadas']:
        chave = (c['metodo'], c['caminho'], c.get('query') or '', json.dumps(c.get('corpo'), sort_keys=True))
        if chave in vistas:
            continue
        vistas.add(chave)
        unicas.append({k: c.get(k) for k in ('metodo', 'caminho', 'query', 'corpo', 'autorizacao')})

    # O corpo binário (registrado pelo tamanho e pelo SHA-256) não vai ao Joi
    # como se fosse JSON: para o roteador ele é fluxo, sem corpo lido.
    paraNode = [dict(c, corpo=None) if _ehBinario(c.get('corpo')) else c for c in unicas]
    conferidas = _rodarRotas(args.node, args.servidor, paraNode)

    temRotasVersionamento = os.path.isdir(os.path.join(args.servidor, 'src', 'versionamento'))
    reprovadas, avisos, linhas = [], [], []
    porContrato = 0
    for original, c in zip(unicas, conferidas):
        c['corpo'] = original.get('corpo')
        rotulo = '{0} {1}{2}'.format(c['metodo'], c['caminho'], '?' + c['query'] if c.get('query') else '')
        problema = None
        if not c.get('autorizacao'):
            problema = 'sem authorization'
        problema = problema or conferirSempre(c)
        versionamento = c['caminho'].startswith(('/api/versionamento/', '/api/qualidade/'))
        if c.get('rota') and 'repasse' in c:
            # O repasse do servidor: a lista dele diz o nível (livre, gerente,
            # repositorio) ou recusa (null = 403).
            origem = 'servidor repasse ' + c['rota'] + ' (nível: {0})'.format(c['repasse'])
            if c['repasse'] is None:
                padrao, erro, aviso = conferirContrato(c)
                if aviso:
                    avisos.append('{0}: {1}'.format(rotulo, aviso))
                else:
                    problema = problema or 'o repasse do servidor recusa (403) esta rota'
        elif c.get('rota'):
            origem = 'servidor ' + c['rota'] + (' (Joi)' if c.get('joi') else ' (sem Joi)')
            problema = problema or c.get('erro')
        elif versionamento:
            porContrato += 1
            padrao, erro, aviso = conferirContrato(c)
            origem = 'contrato ' + (padrao or '?')
            problema = problema or erro
            if aviso:
                avisos.append('{0}: {1}'.format(rotulo, aviso))
        else:
            origem = 'SEM ROTA no servidor'
            problema = problema or 'chamada sem rota'
        linhas.append(('FALHA' if problema else 'ok', rotulo, origem, problema or ''))
        if problema:
            reprovadas.append(rotulo)

    for estado, rotulo, origem, problema in linhas:
        print('{0:5} {1}  <- {2}{3}'.format(estado, rotulo, origem, ('  !! ' + problema) if problema else ''))
    print()
    print('chamadas únicas: {0}; conferidas no servidor: {1}; pelo contrato: {2}; reprovadas: {3}'.format(
        len(conferidas), sum(1 for c in conferidas if c.get('rota')), porContrato, len(reprovadas)))
    print('rotas do versionamento no servidor: {0}'.format(
        'SIM (server/src/versionamento existe)' if temRotasVersionamento
        else 'NÃO (server/src/versionamento ausente): versionamento conferido pelo contrato'))
    # As rotas da onda 2 (contrato 9.2): no roteador do disco ou só no contrato.
    for grupo, metodo, padrao in ([('onda 2',) + r for r in ONDA2] + [('preparo',) + r for r in PREPARO]
                                  + [('conflitos',) + r for r in CONFLITOS]
                                  + [('campo sem arquivo',) + r for r in CAMPO_SEM_ARQUIVO]
                                  + [('merge com perda',) + r for r in MERGE_COM_PERDA]
                                  + [('lote no lugar do bloco',) + r for r in LOTE_NO_LUGAR_DO_BLOCO]):
        vistas_ = [c for c in conferidas if c['metodo'] == metodo and re.fullmatch(padrao, c['caminho'])]
        if not vistas_:
            situacao = 'nenhuma chamada na fumaça'
        elif all(c.get('rota') for c in vistas_):
            situacao = 'no servidor ({0})'.format(vistas_[0]['rota'])
        else:
            situacao = 'AUSENTE do servidor: conferida pelo contrato'
        print('{0}: {1} {2}: {3}'.format(grupo, metodo, padrao, situacao))
    for aviso in avisos:
        print('AVISO ' + aviso)
    sys.exit(1 if (reprovadas or semRota) else 0)


ONDA2 = [
    ('GET', r'/api/versionamento/atividade/\d+/campo'),
    ('POST', r'/api/versionamento/atividade/\d+/campo'),
    ('POST', r'/api/versionamento/lote/\d+/integracao'),
    ('PUT', r'/api/gerencia_producao/finalizar_modo_local'),
    ('GET', r'/api/versionamento/servico/repos/[^/]+/sessions/[^/]+/items'),
    ('POST', r'/api/versionamento/servico/repos/[^/]+/sessions/[^/]+/resolve'),
]

# O preparo da base de edição (decisão do chefe, 2026-12-03): rotas do agente
# S1 do servidor; enquanto não estiverem no roteador, valem pelo contrato.
PREPARO = [
    ('POST', r'/api/versionamento/banco_edicao'),
    ('GET', r'/api/versionamento/banco_edicao/job/[^/]+'),
    ('POST', r'/api/versionamento/origens_importacao/\d+/aceitar_perda'),
    ('GET', r'/api/versionamento/origens_importacao'),
    ('DELETE', r'/api/versionamento/origens_importacao/\d+'),
    ('POST', r'/api/versionamento/base'),
    ('GET', r'/api/versionamento/integracoes_base'),
]

# Os conflitos para o Gerente (obra F3 e F4, 2026-12-03): rotas do servidor
# 3.56.0, conferidas no roteador e no Joi reais; as do repasse, na lista do
# repasse (`OPERADOR_GET` e `GERENTE_GET` de `repasse.js`), sem aviso: a recusa
# 403 é defeito de verdade, porque a tela não teria de onde ler.
CONFLITOS = [
    ('GET', r'/api/versionamento/lote/\d+/conflitos'),
    ('GET', r'/api/versionamento/lote/\d+/exportar_conflitos'),
    ('GET', r'/api/versionamento/lote/\d+/presenca'),
    ('GET', r'/api/versionamento/atividade/\d+/sessao/decisoes'),
    ('GET', r'/api/versionamento/servico/repos/[^/]+/sessions/[^/]+/decisions'),
    ('GET', r'/api/versionamento/servico/repos/[^/]+/features/[^/]+/[^/]+/decisions'),
]

# "Finalizar com o que o servidor recebeu" (decisão do chefe de 2026-12-05): o
# pacote da atividade, o `status` do clone pelo repasse (`field_returned`, a
# primeira barreira), a lista de quem executou o campo e a rota própria do
# servidor, `POST .../campo/finalizar_com_servidor` com `{usuario_uuid, motivo}`.
# Conferidas no roteador e no Joi reais (o da rota própria é o estrito: chave a
# mais, motivo vazio e uuid fora do v4 são 400, e `provar_conferidor.py` o
# prova). Sem a rota no servidor apontado, a chamada sai SEM ROTA e reprova.
CAMPO_SEM_ARQUIVO = [
    ('GET', r'/api/gerencia_producao/atividade/\d+'),
    ('GET', r'/api/versionamento/servico/repos/[^/]+/status'),
    ('GET', r'/api/acompanhamento/usuarios_sem_perfil'),
    ('POST', r'/api/versionamento/atividade/\d+/campo/finalizar_com_servidor'),
]

# "Concluir merge com perda" (2026-12-06): a rota própria do servidor, `POST
# .../concluir_merge_com_perda` com `{motivo, confirmar_perda: true}`, no
# roteador e no Joi reais (estrito: sem `confirmar_perda` true é 400). Sem a
# rota no servidor apontado, a chamada sai SEM ROTA e reprova.
MERGE_COM_PERDA = [
    ('POST', r'/api/versionamento/atividade/\d+/concluir_merge_com_perda'),
]

# O bloco saiu do SAP 3.0 (3.57.0, decisão do chefe de 2026-12-07): a
# prioridade do lote na fila, a habilitação por lote, os insumos por lote e o
# catálogo das camadas de acompanhamento com `?lote=`. Conferidas no roteador e
# no Joi reais (estritos: a prioridade é inteiro `strict`, a dupla pessoa e lote
# é única no corpo). Sem a rota no servidor apontado (um servidor anterior à
# 3.57.0), a chamada sai SEM ROTA e reprova.
LOTE_NO_LUGAR_DO_BLOCO = [
    ('GET', r'/api/producao/prioridade_lote'),
    ('PUT', r'/api/producao/prioridade_lote'),
    ('DELETE', r'/api/producao/prioridade_lote'),
    ('GET', r'/api/gerencia_producao/habilitacao_lote'),
    ('POST', r'/api/gerencia_producao/habilitacao_lote'),
    ('PUT', r'/api/gerencia_producao/habilitacao_lote'),
    ('DELETE', r'/api/gerencia_producao/habilitacao_lote'),
    ('POST', r'/api/producao/lote/insumos'),
    ('GET', r'/api/camadas_acompanhamento'),
]


if __name__ == '__main__':
    main()
