# -*- coding: utf-8 -*-
# As rotas FALSAS das camadas de acompanhamento (`/api/camadas_acompanhamento`,
# SAP 3.0), para a fumaça do provedor `sapacompanhamento` do SAP Gerente. A
# forma das respostas é a de `server/src/camadas_acompanhamento/` do
# `controle_acervo` (o roteador, o schema Joi e o controlador de lá são a fonte
# da verdade): catálogo com esquema e extensão, feições em GeoJSON paginadas
# pelo id (`proximo`), cursor só na primeira página sem `ids`, delta com
# `alterados`/`removidos` ou `recarregar`, e QML (null na camada de lotes). O
# bloco saiu na 3.57.0: a camada única `bloco` virou a `lote` (tipo `lotes`),
# a coluna `bloco` da subfase saiu e o filtro do catálogo é `?lote=`.
#
# O CURSOR daqui é `<nome>:<versão>` e o servidor guarda cada versão da camada
# inteira: o delta compara a versão do cursor com a atual, como o servidor real
# compara as impressões dos baldes. Toda rota exige `Authorization` com o token,
# com ou sem `Bearer `, como o validateToken do servidor.
#
# Dados fictícios, em EPSG:4674, numa grade de quadrados de 0,1 grau.

import copy
import json
import re

GRADE_X0 = -51.0
GRADE_Y0 = -30.0
LADO = 0.1

QML_SUBFASE = (
    "<!DOCTYPE qgis PUBLIC 'http://mrcc.com/qgis.dtd' 'SYSTEM'>"
    '<qgis version="3.40.0" styleCategories="Symbology">'
    '<renderer-v2 type="RuleRenderer" symbollevels="0" enableorderby="0" forceraster="0" referencescale="-1">'
    '<rules key="{00000000-0000-4000-8000-000000000001}">'
    '<rule symbol="0" key="{00000000-0000-4000-8000-000000000002}" label="Execução em andamento (falso)" '
    'filter="&quot;s_1_execucao_situacao&quot; = \'Em execução\'"/>'
    '<rule symbol="1" key="{00000000-0000-4000-8000-000000000003}" label="Execução finalizada (falso)" '
    'filter="&quot;s_1_execucao_situacao&quot; = \'Finalizada\'"/>'
    '</rules>'
    '<symbols>'
    '<symbol type="fill" name="0" alpha="1" clip_to_extent="1" force_rhr="0" frame_rate="10" is_animated="0">'
    '<layer class="SimpleFill" enabled="1" locked="0" pass="0">'
    '<Option type="Map"><Option name="color" type="QString" value="255,200,0,255"/></Option>'
    '</layer></symbol>'
    '<symbol type="fill" name="1" alpha="1" clip_to_extent="1" force_rhr="0" frame_rate="10" is_animated="0">'
    '<layer class="SimpleFill" enabled="1" locked="0" pass="0">'
    '<Option type="Map"><Option name="color" type="QString" value="0,160,0,255"/></Option>'
    '</layer></symbol>'
    '</symbols></renderer-v2>'
    '<blendMode>0</blendMode><featureBlendMode>0</featureBlendMode><layerGeometryType>2</layerGeometryType>'
    '</qgis>'
)

ROTULO_DA_REGRA = 'Execução em andamento (falso)'

CAMPOS_SUBFASE = [
    ('id', 'integer'), ('lote_id', 'bigint'), ('subfase_id', 'integer'), ('disponivel', 'boolean'),
    ('restrito_pre', 'boolean'), ('restrito_exec', 'boolean'),
    ('nome', 'character varying(255)'), ('dificuldade', 'integer'), ('tempo_estimado_minutos', 'integer'),
    ('tipo_dado_producao', 'character varying(255)'), ('prioridade', 'integer'),
    ('geom', 'geometry(Polygon,4674)'),
]
SUFIXOS_ETAPA = ['atividade_id', 'usuario', 'situacao', 'data_inicio', 'data_fim']
CAMPOS_LINHA = [
    ('id', 'bigint'), ('uuid', 'uuid'), ('nome', 'character varying(255)'), ('mi', 'character varying(255)'),
    ('inom', 'character varying(255)'), ('escala', 'character varying(50)'),
    ('subtipo_produto', 'character varying(255)'), ('geom', 'geometry(Polygon,4674)'),
    ('f_1_edicao_data_inicio', 'text'), ('f_1_edicao_data_fim', 'text'),
]
# A família `lote` de `familias.js` (3.57.0): a prioridade nula no lote sem
# linha em `producao.prioridade_lote`, e as contagens por habilitação.
CAMPOS_LOTE = [
    ('id', 'bigint'), ('nome', 'character varying(255)'), ('pit', 'character varying(255)'),
    ('prioridade', 'integer'), ('habilitados', 'bigint'), ('projeto_status', 'character varying(50)'),
    ('lote_status', 'character varying(50)'), ('geom', 'geometry'),
    ('habilitacao_de_teste_operadores', 'bigint'), ('habilitacao_de_teste_atividades', 'bigint'),
]


def quadrado(coluna, linha, multi=False):
    x0 = GRADE_X0 + coluna * LADO
    y0 = GRADE_Y0 + linha * LADO
    anel = [[x0, y0], [x0 + LADO, y0], [x0 + LADO, y0 + LADO], [x0, y0 + LADO], [x0, y0]]
    if multi:
        return {'type': 'MultiPolygon', 'coordinates': [[anel]]}
    return {'type': 'Polygon', 'coordinates': [anel]}


def caixaDe(geometria):
    pontos = []

    def andar(c):
        if isinstance(c[0], (int, float)):
            pontos.append(c)
        else:
            for parte in c:
                andar(parte)
    andar(geometria['coordinates'])
    xs = [p[0] for p in pontos]
    ys = [p[1] for p in pontos]
    return [min(xs), min(ys), max(xs), max(ys)]


def _etapa(n, prefixo='s_1_execucao', situacao='Em execução'):
    return {
        prefixo + '_atividade_id': str(100 + n), prefixo + '_usuario': 'Sd Operador',
        prefixo + '_situacao': situacao, prefixo + '_data_inicio': '2026-12-01 10:00:00',
        prefixo + '_data_fim': '-',
    }


def _ut(n, loteId, subfaseId, coluna, linha):
    propriedades = {
        'id': n, 'lote_id': loteId, 'subfase_id': subfaseId, 'disponivel': True,
        'restrito_pre': False, 'restrito_exec': False,
        'nome': 'UT {0}'.format(n), 'dificuldade': 1, 'tempo_estimado_minutos': 60,
        'tipo_dado_producao': 'Base versionada', 'prioridade': n,
    }
    propriedades.update(_etapa(n))
    return {'type': 'Feature', 'id': n, 'geometry': quadrado(coluna, linha), 'properties': propriedades}


class Camada:
    def __init__(self, nome, tipo, campos, geometria, feicoes, meta, estilo):
        self.nome = nome
        self.tipo = tipo
        self.campos = [{'nome': n, 'tipo': t} for n, t in campos if n != 'geom']
        self.geometria = geometria
        self.feicoes = {f['id']: f for f in feicoes}
        self.meta = meta
        self.estilo = estilo
        self.esquemaVersao = 1
        self.versao = 0
        self.historico = {}
        self.guardar()

    def impressao(self):
        return 'esquema-{0}-{1}'.format(self.nome, self.esquemaVersao)

    def guardar(self):
        self.versao += 1
        self.historico[self.versao] = {
            'esquema': self.impressao(),
            'feicoes': {i: json.dumps(f, sort_keys=True) for i, f in self.feicoes.items()},
        }

    def extensao(self):
        if not self.feicoes:
            return None
        caixas = [caixaDe(f['geometry']) for f in self.feicoes.values()]
        return [min(c[0] for c in caixas), min(c[1] for c in caixas),
                max(c[2] for c in caixas), max(c[3] for c in caixas)]

    def descritor(self):
        entrada = {'nome': self.nome, 'tipo': self.tipo}
        entrada.update(self.meta)
        entrada['esquema'] = {
            'chave': 'id', 'geometria': dict(self.geometria), 'campos': copy.deepcopy(self.campos),
            'impressao': self.impressao(),
        }
        entrada['extensao'] = self.extensao()
        entrada['tem_estilo'] = self.estilo is not None
        return entrada


class EstadoAcompanhamento:
    def __init__(self):
        self.camadas = {}
        # O teto de página do servidor real é 5000; a fumaça o baixa para
        # forçar a leitura em várias páginas.
        self.limiteMaximo = 5000
        # Falha forçada no delta (status HTTP), para o recuo do agendador.
        self.falhaDelta = None
        meta10 = {'lote_id': '10', 'lote': 'Lote 10', 'lote_status': 2, 'projeto': 'Projeto X', 'projeto_status': 2}
        geomPoligono = {'coluna': 'geom', 'tipo': 'Polygon', 'srid': 4674}
        # 12 UTs numa grade de 4 colunas por 3 linhas.
        uts = [_ut(n, 10, 31, (n - 1) % 4, (n - 1) // 4) for n in range(1, 13)]
        self.camadas['lote_10_subfase_31'] = Camada(
            'lote_10_subfase_31', 'subfase', CAMPOS_SUBFASE + [
                ('s_1_execucao_' + s, 'text') for s in SUFIXOS_ETAPA],
            geomPoligono, uts, dict(meta10, subfase_id=31), QML_SUBFASE)
        self.camadas['lote_10_subfase_32'] = Camada(
            'lote_10_subfase_32', 'subfase', CAMPOS_SUBFASE + [
                ('s_1_execucao_' + s, 'text') for s in SUFIXOS_ETAPA],
            geomPoligono, [_ut(n, 10, 32, n - 20, 5) for n in range(21, 24)], dict(meta10, subfase_id=32),
            QML_SUBFASE)
        self.camadas['lote_10_linha_1'] = Camada(
            'lote_10_linha_1', 'lote', CAMPOS_LINHA, geomPoligono, [
                {'type': 'Feature', 'id': 900 + n, 'geometry': quadrado(n, 8), 'properties': {
                    'id': 900 + n, 'uuid': '00000000-0000-4000-8000-00000000090{0}'.format(n),
                    'nome': 'Carta {0}'.format(n), 'mi': '29{0}0'.format(n), 'inom': 'SH-22-X-{0}'.format(n),
                    'escala': '1:25.000', 'subtipo_produto': 'Carta topográfica',
                    'f_1_edicao_data_inicio': '2026-11-30 08:00:00', 'f_1_edicao_data_fim': None}}
                for n in (1, 2)],
            dict(meta10, linha_producao_id=1), QML_SUBFASE)
        # O lote 10 em execução, com prioridade, e o 11 concluído, sem linha na
        # prioridade (nula): o filtro do painel deixa só o 10.
        self.camadas['lote'] = Camada(
            'lote', 'lotes', CAMPOS_LOTE, {'coluna': 'geom', 'tipo': 'MultiPolygon', 'srid': 4674}, [
                {'type': 'Feature', 'id': l, 'geometry': quadrado(l - 10, 10, multi=True), 'properties': {
                    'id': l, 'nome': 'Lote {0}'.format(l), 'pit': '2026',
                    'prioridade': 1 if l == 10 else None, 'habilitados': 2 if l == 10 else 0,
                    'projeto_status': 'Em execução',
                    'lote_status': 'Em execução' if l == 10 else 'Concluído',
                    'habilitacao_de_teste_operadores': 2, 'habilitacao_de_teste_atividades': 5}}
                for l in (10, 11)],
            {}, None)

    # --- O que a fumaça muda no "servidor" -------------------------------------

    def alterar(self, nome, fid, **propriedades):
        camada = self.camadas[nome]
        camada.feicoes[fid]['properties'].update(propriedades)
        camada.guardar()

    def inserir(self, nome, fid, coluna, linha):
        camada = self.camadas[nome]
        modelo = next(iter(camada.feicoes.values()))
        nova = copy.deepcopy(modelo)
        nova['id'] = fid
        nova['properties']['id'] = fid
        nova['properties']['nome'] = 'UT {0}'.format(fid)
        nova['geometry'] = quadrado(coluna, linha, multi=modelo['geometry']['type'] == 'MultiPolygon')
        camada.feicoes[fid] = nova
        camada.guardar()

    def remover(self, nome, fid):
        camada = self.camadas[nome]
        del camada.feicoes[fid]
        camada.guardar()

    def novaEtapa(self, nome, prefixo='s_2_revisao'):
        """Etapa nova na subfase: colunas novas, o esquema muda (`recarregar`)."""
        camada = self.camadas[nome]
        camada.campos += [{'nome': prefixo + '_' + s, 'tipo': 'text'} for s in SUFIXOS_ETAPA]
        for n, feicao in camada.feicoes.items():
            feicao['properties'].update(_etapa(n, prefixo, 'Não iniciada'))
        camada.esquemaVersao += 1
        camada.guardar()


def _envelope(dados, message='ok'):
    return {'version': '3.40.0', 'success': True, 'message': message, 'dados': dados, 'error': None}


def _recusa(status, message):
    return status, {'version': '3.40.0', 'success': False, 'message': message, 'dados': None, 'error': None}


def _query(texto):
    pares = {}
    for par in (texto or '').split('&'):
        if not par:
            continue
        chave, _, valor = par.partition('=')
        from urllib.parse import unquote_plus
        pares[unquote_plus(chave)] = unquote_plus(valor)
    return pares


def rotas(estado):
    acomp = estado.acompanhamento

    def autorizado():
        # Como o validateToken do servidor (server/src/login/validate_token.js):
        # o token com ou sem o prefixo `Bearer `. O catálogo vem pelo sapHttp,
        # que manda o token cru como em toda rota do SAP; o provedor manda Bearer.
        valor = (getattr(estado.pedido, 'autorizacao', '') or '').strip()
        if valor.startswith('Bearer '):
            valor = valor[7:].strip()
        return bool(valor)

    def camadaOu404(nome):
        if not re.fullmatch(r'lote|lote_\d+_subfase_\d+|lote_\d+_linha_\d+', nome):
            return None, _recusa(400, 'Nome de camada de acompanhamento inválido.')
        camada = acomp.camadas.get(nome)
        if camada is None:
            return None, _recusa(404, 'A camada de acompanhamento "{0}" ainda não existe.'.format(nome))
        return camada, None

    def catalogo(m, corpo):
        if not autorizado():
            return _recusa(401, 'Token inválido')
        q = _query(estado.pedido.query)
        if set(q) - {'em_andamento_projeto', 'em_andamento_lote', 'lote'}:
            return _recusa(400, 'Query inválida')
        loteId = q.get('lote')
        if loteId is not None and not re.fullmatch(r'[1-9]\d*', loteId):
            return _recusa(400, '"lote" must be a number')
        # `?lote=`: só as camadas de subfase e de linha daquele lote, e a
        # camada única `lote`, que é de todos (`listarCamadas`).
        return 200, _envelope({'srid': 4674, 'camadas': [
            c.descritor() for c in acomp.camadas.values()
            if loteId is None or c.tipo == 'lotes' or c.meta.get('lote_id') == loteId]})

    def descritor(m, corpo):
        if not autorizado():
            return _recusa(401, 'Token inválido')
        camada, erro = camadaOu404(m.group(1))
        if erro:
            return erro
        return 200, _envelope(camada.descritor())

    def feicoes(m, corpo):
        if not autorizado():
            return _recusa(401, 'Token inválido')
        camada, erro = camadaOu404(m.group(1))
        if erro:
            return erro
        q = _query(estado.pedido.query)
        try:
            bbox = [float(v) for v in q['bbox'].split(',')] if 'bbox' in q else None
            if bbox is not None and (len(bbox) != 4 or bbox[0] > bbox[2] or bbox[1] > bbox[3]):
                raise ValueError('bbox')
            ids = [int(v) for v in q['ids'].split(',') if v] if 'ids' in q else None
            apos = int(q['apos']) if 'apos' in q else None
            limite = int(q.get('limite', 1000))
            if not 1 <= limite <= 5000:
                raise ValueError('limite')
        except (ValueError, KeyError) as e:
            return _recusa(400, 'Parâmetro inválido: {0}'.format(e))
        teto = min(limite, acomp.limiteMaximo)
        escolhidas = []
        for fid in sorted(camada.feicoes):
            feicao = camada.feicoes[fid]
            if apos is not None and fid <= apos:
                continue
            if ids is not None and fid not in ids:
                continue
            if bbox is not None:
                c = caixaDe(feicao['geometry'])
                if c[2] < bbox[0] or c[0] > bbox[2] or c[3] < bbox[1] or c[1] > bbox[3]:
                    continue
            escolhidas.append(feicao)
        pagina = escolhidas[:teto]
        resposta = {
            'camada': camada.nome, 'type': 'FeatureCollection', 'features': copy.deepcopy(pagina),
            'proximo': pagina[-1]['id'] if len(escolhidas) > teto else None,
        }
        if apos is None and ids is None:
            resposta['cursor'] = '{0}:{1}'.format(camada.nome, camada.versao)
        return 200, _envelope(resposta)

    def delta(m, corpo):
        if not autorizado():
            return _recusa(401, 'Token inválido')
        camada, erro = camadaOu404(m.group(1))
        if erro:
            return erro
        if acomp.falhaDelta:
            return _recusa(acomp.falhaDelta, 'Falha forçada do servidor falso')
        cursor = _query(estado.pedido.query).get('cursor', '')
        achou = re.fullmatch(r'(.+):(\d+)', cursor)
        if not achou or achou.group(1) != camada.nome or int(achou.group(2)) not in camada.historico:
            return _recusa(400, 'Cursor inválido')
        antes = camada.historico[int(achou.group(2))]
        if antes['esquema'] != camada.impressao():
            return 200, _envelope({'camada': camada.nome, 'recarregar': True, 'motivo': 'esquema',
                                   'alterados': [], 'removidos': [], 'cursor': None})
        agora = camada.historico[camada.versao]['feicoes']
        alterados = [copy.deepcopy(camada.feicoes[i]) for i in sorted(agora)
                     if antes['feicoes'].get(i) != agora[i]]
        removidos = sorted(i for i in antes['feicoes'] if i not in agora)
        return 200, _envelope({'camada': camada.nome, 'recarregar': False, 'desde': '2026-12-03T12:00:00Z',
                               'alterados': alterados, 'removidos': removidos,
                               'cursor': '{0}:{1}'.format(camada.nome, camada.versao)})

    def estilo(m, corpo):
        if not autorizado():
            return _recusa(401, 'Token inválido')
        camada, erro = camadaOu404(m.group(1))
        if erro:
            return erro
        return 200, _envelope({'camada': camada.nome, 'formato': 'qml', 'estilo': camada.estilo})

    G = 'GET'
    return [
        (G, r'/api/camadas_acompanhamento', catalogo),
        (G, r'/api/camadas_acompanhamento/([^/]+)/feicoes', feicoes),
        (G, r'/api/camadas_acompanhamento/([^/]+)/delta', delta),
        (G, r'/api/camadas_acompanhamento/([^/]+)/estilo', estilo),
        (G, r'/api/camadas_acompanhamento/([^/]+)', descritor),
    ]
