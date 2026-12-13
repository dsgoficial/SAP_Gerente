# -*- coding: utf-8 -*-
# Servidor FALSO do SAP 3.0 para a fumaça do SAP Gerente: responde as rotas que
# o painel chama ao abrir cada ação e as rotas novas do versionamento (contrato
# do versionamento no SAP 3.0, seção 5), e REGISTRA toda chamada (método,
# caminho, corpo) para o conferidor comparar com o roteador do servidor Node.
#
# Só escuta em 127.0.0.1 e numa porta livre escolhida pelo sistema. Os dados são
# fictícios. Rota GET não modelada responde `dados: []` e fica marcada como
# `padrao` no registro: quem diz se ela existe no servidor é o conferidor.

import hashlib
import json
import os
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

import servidor_falso_acompanhamento


def envelope(dados=None, message='ok'):
    return {'version': '3.32.0', 'success': True, 'message': message, 'dados': dados}


DADO_PRODUCAO = [
    {'id': 1, 'tipo_dado_producao_id': 2, 'tipo_dado_producao': 'PostGIS com controle de permissão',
     'configuracao_producao': 'servidor-ficticio:0/banco_a', 'lote_status_execucao_id': 2},
    {'id': 2, 'tipo_dado_producao_id': 3, 'tipo_dado_producao': 'PostGIS',
     'configuracao_producao': 'servidor-ficticio:0/banco_b', 'lote_status_execucao_id': 2},
    {'id': 4, 'tipo_dado_producao_id': 4, 'tipo_dado_producao': 'Base versionada',
     'configuracao_producao': 'base-edgv-1', 'lote_status_execucao_id': 1},
    # Tipo 1 'Não controlado': o SAP só aponta, `configuracao_producao` nula
    # (a coluna é anulável por causa dele, `trabalho_schema.js`).
    {'id': 5, 'tipo_dado_producao_id': 1, 'tipo_dado_producao': 'Não controlado',
     'configuracao_producao': None, 'lote_status_execucao_id': 2},
]

SUBFASES = [
    {'linha_producao_id': 1, 'linha_producao': 'Carta topográfica', 'fase_id': 1, 'fase': 'Edição',
     'subfase_id': 31, 'subfase': 'Edição da base', 'lote_id': 10, 'lote': 'Lote 10'},
    {'linha_producao_id': 1, 'linha_producao': 'Carta topográfica', 'fase_id': 2, 'fase': 'Integração',
     'subfase_id': 32, 'subfase': 'Integração na base', 'lote_id': 10, 'lote': 'Lote 10'},
    {'linha_producao_id': 1, 'linha_producao': 'Carta topográfica', 'fase_id': 1, 'fase': 'Edição',
     'subfase_id': 41, 'subfase': 'Edição de outro lote', 'lote_id': 11, 'lote': 'Lote 11'},
]

# As versões dos produtos do lote 10 (`GET /gerencia_producao/lote/:id/versoes`):
# duas folhas no fuso 22S (uma com duas versões) e uma no 23S, para a sugestão
# do SRID do banco de edição ver os dois casos.
VERSOES_LOTE = {
    10: [
        {'id': 1, 'produto_id': 101, 'mi': '2965-2-NE', 'inom': 'SF-22-Y-D-II-2-NE', 'nome': 'Folha A'},
        {'id': 2, 'produto_id': 101, 'mi': '2965-2-NE', 'inom': 'SF-22-Y-D-II-2-NE', 'nome': 'Folha A'},
        {'id': 3, 'produto_id': 102, 'mi': '2965-2-NO', 'inom': 'SF-22-Y-D-II-2-NO', 'nome': 'Folha B'},
        {'id': 4, 'produto_id': 103, 'mi': '2966-1-NO', 'inom': 'SF-23-V-C-I-1-NO', 'nome': 'Folha C'},
    ],
}

# As tarefas do banco de edição: o id é UUID v4 (`jobParams` do Joi). A 1 é a
# criação que termina 'pronta', a 2 a que termina 'com_perda', e a 9 a tarefa
# já terminada da origem 9, que guarda o relatório de perda.
JOB_BANCO_1 = 'a0000000-0000-4000-8000-000000000001'
JOB_BANCO_2 = 'a0000000-0000-4000-8000-000000000002'
JOB_ORIGEM_7 = 'a0000000-0000-4000-8000-000000000007'
JOB_ORIGEM_9 = 'a0000000-0000-4000-8000-000000000009'
FIM_DO_JOB = {JOB_BANCO_1: 'pronta', JOB_BANCO_2: 'com_perda', JOB_ORIGEM_7: 'pronta', JOB_ORIGEM_9: 'com_perda'}

# O relatório de perda do conversor (`resumoDaPerda` de `banco_edicao.js`).
PERDA = {
    'classes_sem_mapeamento': {'infra_obstaculo_vertical_p': 12},
    'escrita_incompleta': {},
    'descartadas_por_filtro': {'cobter_massa_dagua_a': 3},
    'erros': 1,
    'amostra': [{'classe': 'infra_obstaculo_vertical_p', 'tipo': 'sem_mapeamento',
                 'mensagem': 'classe sem par no mapa do corte'}],
}

# Desde o SAP 3.61.0 (decisão do chefe, 2026-12-12) o `POST
# /versionamento/banco_edicao` não aceita `modelo`: o modelo é sempre a EDGV Topo
# 2.0, e o servidor tira do lote se aplica o corte da Carta Ortoimagem. Nas
# respostas, `modelo` é sempre `edgv_topo_20` (a migração da 3.61.0 regrava as
# origens antigas que diziam `edgv_topo_20_orto`).
MODELO_EDICAO = 'edgv_topo_20'

# As origens de importação registradas (`GET /versionamento/origens_importacao`,
# a forma de `be.listar`): a 7 e a 8 prontas, a 9 com perda ainda não aceita e
# a 6 removida (o diálogo não a mostra).
ORIGENS_IMPORTACAO = [
    {'id': 9, 'nome': 'edicao_lote_10_orto', 'srid': 31982, 'modelo': 'edgv_topo_20', 'lote_id': 10,
     'mi': None, 'estado': 'com_perda', 'job_id': JOB_ORIGEM_9, 'criado_em': '2026-12-03T23:00:00Z',
     'data_fim': '2026-12-03T23:20:00Z', 'erro': None, 'com_perda': True, 'dado_producao_extracao_id': 4,
     'bases': None},
    {'id': 8, 'nome': 'origem_sem_base', 'srid': 31983, 'modelo': 'edgv_topo_20', 'lote_id': 10,
     'mi': ['2966-1-NO'], 'estado': 'pronta', 'job_id': None, 'criado_em': '2026-12-03T22:30:00Z',
     'data_fim': '2026-12-03T22:40:00Z', 'erro': None, 'com_perda': False, 'dado_producao_extracao_id': 4,
     'bases': None},
    {'id': 7, 'nome': 'edicao_lote_10_31982', 'srid': 31982, 'modelo': 'edgv_topo_20', 'lote_id': 10,
     'mi': None, 'estado': 'pronta', 'job_id': JOB_ORIGEM_7, 'criado_em': '2026-12-03T22:00:00Z',
     'data_fim': '2026-12-03T22:10:00Z', 'erro': None, 'com_perda': False, 'dado_producao_extracao_id': 4,
     'bases': None},
    {'id': 6, 'nome': 'edicao_removida', 'srid': 31982, 'modelo': 'edgv_topo_20', 'lote_id': 10,
     'mi': None, 'estado': 'removida', 'job_id': None, 'criado_em': '2026-12-02T10:00:00Z',
     'data_fim': None, 'erro': None, 'com_perda': False, 'dado_producao_extracao_id': 4, 'bases': None},
]

# A segunda base versionada (o lote 10 com duas bases de extração).
SEGUNDA_BASE = {'id': 6, 'tipo_dado_producao_id': 4, 'tipo_dado_producao': 'Base versionada',
                'configuracao_producao': 'base-extracao-2', 'lote_status_execucao_id': 1}

# A base que a importação da origem 7 cadastra (dado de produção tipo 4).
DADO_IMPORTADO = {'id': 40, 'tipo_dado_producao_id': 4, 'tipo_dado_producao': 'Base versionada',
                  'configuracao_producao': 'base-importada-7', 'lote_status_execucao_id': 1}


def _arquivoCampo():
    # O arquivo de campo do clone da atividade 77 (contrato 9.1): um SQLite de
    # verdade, com a parte do repositório do versionamento que a devolução lê
    # (`dsg_meta`, `dsg_seq`, `dsg_revisions`), porque o "Preparar campo" grava
    # a tabela `sap_campo` nele. Passa de 3 MiB, para o download em fluxo passar
    # por vários pedaços. Uma versão capturada, já registrada.
    import sqlite3
    import tempfile
    caminho = os.path.join(tempfile.mkdtemp(prefix='falso_clone_'), 'atividade-77.gpkg')
    conexao = sqlite3.connect(caminho, isolation_level=None)
    try:
        conexao.executescript('''
            CREATE TABLE dsg_meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
            CREATE TABLE dsg_seq (k INTEGER PRIMARY KEY CHECK (k = 1), last INTEGER NOT NULL);
            INSERT INTO dsg_seq VALUES (1, 1);
            CREATE TABLE dsg_revisions (rev_seq INTEGER PRIMARY KEY, id TEXT NOT NULL UNIQUE,
              seq_first INTEGER, seq_last INTEGER);
            INSERT INTO dsg_revisions VALUES (1, 'rev-1', 1, 1);
            CREATE TABLE f_teste (dsg_id TEXT PRIMARY KEY, nome TEXT);
            INSERT INTO f_teste VALUES ('f-1', 'do servidor');
            CREATE TABLE dsg_enchimento (k INTEGER PRIMARY KEY, dados BLOB);
        ''')
        conexao.executemany('INSERT INTO dsg_meta VALUES (?, ?)', [
            ('family', 'dsg-versioning'), ('repo_id', 'atividade-77'), ('parent_id', 'lote-10'),
            ('schema_generation', '0')])
        conexao.executemany('INSERT INTO dsg_enchimento VALUES (?, ?)',
                            [(i, bytes(range(256)) * 1024) for i in range(13)])
    finally:
        conexao.close()
    with open(caminho, 'rb') as f:
        return f.read()


ARQUIVO_CAMPO = _arquivoCampo()


# A IDENTIDADE DE CADA EXPORTAÇÃO (decisão do chefe de 2026-12-05, contrato do
# versionamento, seção 15): o serviço grava na cópia a tabela `dsg_field_trip`
# (`field_file.rs`), e o download leva `X-Dsg-Field-Trip`. O falso faz o mesmo
# sobre o `ARQUIVO_CAMPO`, e lê a identidade do arquivo devolvido.
def arquivoDaIda(ida, instante):
    import sqlite3
    import tempfile
    caminho = os.path.join(tempfile.mkdtemp(prefix='falso_ida_'), 'ida.gpkg')
    with open(caminho, 'wb') as f:
        f.write(ARQUIVO_CAMPO)
    conexao = sqlite3.connect(caminho, isolation_level=None)
    try:
        conexao.executescript('''
            CREATE TABLE dsg_field_trip (k INTEGER PRIMARY KEY CHECK (k = 1), trip TEXT NOT NULL, at TEXT NOT NULL);
        ''')
        conexao.execute('INSERT INTO dsg_field_trip VALUES (1, ?, ?)', (ida, instante))
    finally:
        conexao.close()
    with open(caminho, 'rb') as f:
        return f.read()


def idaDoCorpo(bruto):
    # A identidade da exportação gravada no arquivo, ou None (sem a tabela,
    # ou corpo que não é SQLite).
    import sqlite3
    import tempfile
    caminho = os.path.join(tempfile.mkdtemp(prefix='falso_ida_lida_'), 'recebido.gpkg')
    with open(caminho, 'wb') as f:
        f.write(bruto or b'')
    try:
        conexao = sqlite3.connect(caminho)
        try:
            linha = conexao.execute('SELECT trip FROM dsg_field_trip WHERE k = 1').fetchone()
        finally:
            conexao.close()
    except sqlite3.Error:
        return None
    return linha[0] if linha else None


# --- Conflitos do versionamento para o Gerente (obra F3 e F4, 2026-12-03) ----
# A forma das rotas do servidor 3.56.0 (`server/src/versionamento/conflitos.js`
# do `controle_acervo`, `conflitos.resumo`, `presenca`, `decisoes`, `exportar`;
# o histórico é o `decision_brief` do serviço): datas em ISO UTC; `nome` ao lado
# do login, nulo quando o SAP não conhece a pessoa. A sessão nova vem primeiro
# de propósito, para provar que a tela ordena pela idade; o operador dela não
# é usuário do SAP (nome nulo), para provar que a tela mostra o login.
SESSAO_VELHA = 'sessao-velha-1'
SESSAO_NOVA = 'sessao-nova-2'
CLASSE_CONFLITO = 'edgv.cobter_area_construida_a'
LOGIN_SEM_NOME = 'cb.beltrano'


def _isoHa(**delta):
    from datetime import datetime, timedelta, timezone
    return (datetime.now(timezone.utc) - timedelta(**delta)).strftime('%Y-%m-%dT%H:%M:%SZ')


def conflitosDoNivel(nivel, alvoId):
    return {
        '{0}_id'.format(nivel): alvoId, 'total_conflitos': 5,
        'por_tipo': {'concurrent_update': 3, 'concurrent_insert': 1, 'delete_update': 1},
        # `conflitos.resumo`: por nome, o login quando o SAP não conhece a pessoa.
        'por_operador': {'Sgt Fulano': 3, LOGIN_SEM_NOME: 2},
        'sessao_mais_velha_em': _isoHa(days=3, hours=2),
        'sessoes': [
            # A sessão do merge da atividade mora no lote (o pai do clone,
            # desde a 3.57.0; até ali, o bloco).
            {'sessao_id': SESSAO_NOVA, 'repo_id': 'lote-10',
             'atividade_id': None, 'operador_nome': None, 'operador_login': LOGIN_SEM_NOME,
             'aberta_em': _isoHa(hours=5), 'conflitos': 2,
             'por_tipo': {'concurrent_insert': 1, 'delete_update': 1}, 'truncado': True},
            {'sessao_id': SESSAO_VELHA, 'repo_id': 'lote-10', 'atividade_id': 90,
             'operador_nome': 'Sgt Fulano', 'operador_login': 'sgt.fulano', 'aberta_em': _isoHa(days=3, hours=2),
             'conflitos': 3, 'por_tipo': {'concurrent_update': 3}, 'truncado': False},
        ],
    }


ITENS_SESSAO_VELHA = [
    {'dataset': CLASSE_CONFLITO, 'feature_id': 'f-11', 'status': 'conflict',
     'conflicts': [{'field': 'nome', 'reason': 'concurrent_update', 'kind': 'concurrent_update'}],
     'base': {'properties': {'nome': 'Original', 'tipo': 1}, 'geometry': None},
     'ours': {'properties': {'nome': 'Do lote', 'tipo': 1}, 'geometry': None},
     'theirs': {'properties': {'nome': 'Do operador', 'tipo': 2}, 'geometry': None},
     'result': None,
     'ours_meta': {'actor': LOGIN_SEM_NOME, 'nome': None, 'at': '2026-12-01T13:05:00Z'},
     'theirs_meta': {'actor': 'sgt.fulano', 'nome': 'Sgt Fulano', 'at': '2026-12-02T18:30:00Z'},
     'review': {'reviewed': True, 'note': 'Conferir com a imagem de 2025', 'by': 'sgt.fulano',
                'nome': 'Sgt Fulano', 'at': '2026-12-02T19:00:00Z'}},
    {'dataset': CLASSE_CONFLITO, 'feature_id': 'f-12', 'status': 'conflict',
     'conflicts': [{'field': '$feature', 'reason': 'concurrent_insert', 'kind': 'concurrent_insert'}],
     'base': None, 'ours': {'properties': {'nome': 'Nova no lote'}, 'geometry': None},
     'theirs': {'properties': {'nome': 'Nova do operador'}, 'geometry': None}, 'result': None,
     'ours_meta': None,
     'theirs_meta': {'actor': 'sgt.fulano', 'nome': 'Sgt Fulano', 'at': '2026-12-02T18:30:00Z'},
     'review': None},
]

UUID_RENUMERADA = '7d3c2a10-5b1e-4f7a-9c2d-0e1f2a3b4c5d'


def decisoesFalsas(nome='Sgt Fulano', truncada=False):
    # `{decisions, truncated}`, cada decisão como o `decision_brief` do
    # serviço, com o `nome` que o SAP põe ao lado do `actor`.
    linhas = [
        {'id': 'd-1', 'session_id': SESSAO_VELHA, 'dataset': CLASSE_CONFLITO, 'feature_id': 'f-10',
         'actor': 'sgt.fulano', 'nome': nome, 'at': '2026-12-02T20:15:00Z',
         'reason': 'A edição do lote é a da imagem nova', 'outcome': 'resolved', 'result_kind': 'theirs',
         'renumbered': None,
         'conflicts': [{'field': 'nome', 'reason': 'concurrent_update', 'kind': 'concurrent_update'}],
         'revision': None, 'received_from': None},
        {'id': 'd-2', 'session_id': SESSAO_VELHA, 'dataset': CLASSE_CONFLITO, 'feature_id': 'f-13',
         'actor': 'sgt.fulano', 'nome': nome, 'at': '2026-12-02T21:00:00Z',
         'reason': 'São duas edificações distintas', 'outcome': 'both', 'result_kind': 'both',
         'renumbered': {'from': 'f-13', 'to': UUID_RENUMERADA},
         'conflicts': [{'field': '$feature', 'reason': 'concurrent_insert', 'kind': 'concurrent_insert'}],
         'revision': 'rev-77', 'received_from': None},
    ]
    return {'decisions': linhas, 'truncated': truncada}


def _quadrado(x, y, lado=0.001):
    return {'type': 'MultiPolygon', 'coordinates': [[[[x, y], [x, y + lado], [x + lado, y + lado],
                                                        [x + lado, y], [x, y]]]]}


def _feicao(identidade, **propriedades):
    # Um estado de item de sessão como o serviço manda (`feature_json` em
    # service/src/sync_ops.rs): `{id, properties, geometry}`, nunca o dicionário
    # chato dos campos.
    return {'id': identidade, 'properties': propriedades, 'geometry': None}


# `?estados=1` (servidor 3.56.0, histórico com os estados): `base`, `ours`,
# `theirs`, `result` = `{id, properties, geometry}`, GeoJSON no SRID da classe
# (4674 no `datasets` falso); nulo quando o lado não existe. Em d-1 o nome e a
# geometria mudaram dos dois lados e o resultado ficou com a origem; em d-2
# (inclusão concorrente, "ficar com as duas") não há Original e o resultado é
# a feição renumerada.
ESTADOS_DECISAO = {
    'd-1': {
        'base': {'id': 'f-10', 'properties': {'nome': 'A', 'tipo': 1}, 'geometry': _quadrado(-51.0, -25.0)},
        'ours': {'id': 'f-10', 'properties': {'nome': 'B', 'tipo': 1}, 'geometry': _quadrado(-51.0005, -25.0)},
        'theirs': {'id': 'f-10', 'properties': {'nome': 'C', 'tipo': 1}, 'geometry': _quadrado(-51.0, -25.0005)},
        'result': {'id': 'f-10', 'properties': {'nome': 'C', 'tipo': 1}, 'geometry': _quadrado(-51.0, -25.0005)},
    },
    'd-2': {
        'base': None,
        'ours': {'id': 'f-13', 'properties': {'nome': 'Casa'}, 'geometry': _quadrado(-50.99, -25.0)},
        'theirs': {'id': 'f-13', 'properties': {'nome': 'Galpão'}, 'geometry': _quadrado(-50.98, -25.0)},
        'result': {'id': UUID_RENUMERADA, 'properties': {'nome': 'Galpão'},
                   'geometry': _quadrado(-50.98, -25.0)},
    },
}


# Os itens da sessão do 409 do "Devolver campo": `dsg_id` UUID, porque o
# servidor real valida o corpo do cursor e do revisado (Joi `dsg_id` UUID) e o
# `conferir_chamadas` repete o corpo contra ele.
ITEM_CONFLITO = '0b6f2c1e-7c51-4f0a-9d7e-3a1c2b4d5e61'
ITEM_DEPRECIADO = '0b6f2c1e-7c51-4f0a-9d7e-3a1c2b4d5e62'


def _comEstados(estado, corpo):
    # Os estados só com `?estados=1`, como o serviço.
    from urllib.parse import parse_qs
    if (parse_qs(getattr(estado.pedido, 'query', '') or '').get('estados') or [None])[0] != '1':
        return corpo
    return dict(corpo, decisions=[dict(d, **ESTADOS_DECISAO.get(d['id'], {}))
                                  for d in corpo.get('decisions') or []])


# A sessão do merge da atividade 90, que mora no clone do lote (o pai) e fica
# gravada na linha da atividade (`sessao_id`).
SESSAO_DA_ATIVIDADE = 'sessao-atividade-1'

# A forma de `GET /versionamento/lote/:id/presenca` (SAP 3.57.0; era a do bloco).
PRESENCA_LOTE = {
    'type': 'FeatureCollection', 'lote_id': 10, 'nao_lidos': 1,
    'features': [
        {'type': 'Feature', 'geometry': {'type': 'Polygon', 'coordinates': [
            [[-51.0, -25.0], [-51.0, -24.9], [-50.9, -24.9], [-50.9, -25.0], [-51.0, -25.0]]]},
         'properties': {'ut_id': 801, 'atividade_id': 90, 'repo_id': 'atividade-90', 'operador': 'Sgt Fulano',
                        'operador_login': 'sgt.fulano', 'n_salvamentos': 4,
                        'ultimo_salvamento': '2026-12-02T18:30:00Z'}},
        {'type': 'Feature', 'geometry': {'type': 'MultiPolygon', 'coordinates': [[
            [[-50.9, -25.0], [-50.9, -24.9], [-50.8, -24.9], [-50.8, -25.0], [-50.9, -25.0]]]]},
         'properties': {'ut_id': 802, 'atividade_id': 91, 'repo_id': 'atividade-91', 'operador': None,
                        'operador_login': LOGIN_SEM_NOME, 'n_salvamentos': 1,
                        'ultimo_salvamento': '2026-12-03T11:00:00Z'}},
    ],
}


def exportacaoFalsa(nivel, alvoId, formato):
    # O arquivo de `conflitos.exportar`, fora do envelope (uma amostra das
    # colunas de `COLUNAS_CSV`; o CSV com ponto e vírgula).
    if formato == 'geojson':
        corpo = {'type': 'FeatureCollection', 'features': [
            {'type': 'Feature', 'geometry': None,
             'properties': {'sessao_id': SESSAO_VELHA, 'dataset': CLASSE_CONFLITO, 'feature_id': 'f-11',
                            'tipos': 'concurrent_update', 'operador_nome': 'Sgt Fulano'}}]}
        return json.dumps(corpo, ensure_ascii=False).encode('utf-8'), 'application/geo+json; charset=utf-8'
    texto = ('sessao_id;dataset;feature_id;tipos;operador_nome;operador_login\n'
             '{0};{1};f-11;concurrent_update;Sgt Fulano;sgt.fulano\n'
             '{2};{1};f-12;concurrent_insert;;{3}\n').format(SESSAO_VELHA, CLASSE_CONFLITO, SESSAO_NOVA,
                                                             LOGIN_SEM_NOME)
    return texto.encode('utf-8'), 'text/csv; charset=utf-8'


def _rotaExportar(estado, m):
    # `?formato=geojson|csv`; outro formato (ou nenhum) é 400, como o Joi.
    from urllib.parse import parse_qs
    formato = (parse_qs(getattr(estado.pedido, 'query', '') or '').get('formato') or [None])[0]
    if formato not in ('geojson', 'csv'):
        return 400, {'version': '3.32.0', 'success': False,
                     'message': 'formato deve ser geojson ou csv', 'dados': None}
    corpo, tipo = exportacaoFalsa(m.group(1), int(m.group(2)), formato)
    nome = 'conflitos_{0}_{1}.{2}'.format(m.group(1), m.group(2), formato)
    return 200, corpo, {'Content-Type': tipo, 'Content-Disposition': 'attachment; filename="{0}"'.format(nome)}


def _itensDaSessaoVelha(estado):
    so = 'conflicts=false' not in (getattr(estado.pedido, 'query', '') or '')
    itens = [dict(i) for i in ITENS_SESSAO_VELHA]
    if not so:
        itens.append({'dataset': CLASSE_CONFLITO, 'feature_id': 'f-10', 'status': 'resolved', 'conflicts': [],
                      'base': {'properties': {'nome': 'A'}}, 'ours': {'properties': {'nome': 'B'}},
                      'theirs': {'properties': {'nome': 'C'}}, 'result': {'properties': {'nome': 'C'}},
                      'ours_meta': None, 'theirs_meta': None, 'review': None})
    return 200, {'items': itens, 'next': None, 'counts': {'conflict': 2, 'resolved': 1}}

PACOTE_BASE = {
    'usuario_uuid': 'u-1', 'login': 'operador', 'usuario_nome': 'Operador',
    'atividade': {
        'id': 0, 'epsg': '31982', 'lote': 'Lote 10',
        'geom': 'SRID=4326;POLYGON((0 0,0 1,1 1,1 0,0 0))',
        'camadas': [], 'fme': [], 'insumos': [],
    },
}


class Estado:
    def __init__(self):
        self.chamadas = []
        self.lock = threading.Lock()
        self.reposProibido = False
        self.leiturasJob = {}
        self.leiturasAteFim = 3
        # Campo da base versionada (contrato 9.2).
        self.iniciadas = set()
        self.emCampo = set()
        self.campoRecusa = None
        self.campoRecebido = {}
        # Cancelar campo (decisão do chefe de 2026-12-05, contrato seção 15):
        # as atividades cujo campo foi cancelado, com o motivo.
        self.campoCancelado = {}
        # A devolução registrada no serviço (`field_returned` do `status`,
        # `{at, versions, actor}`, `ops.rs`): gravada quando o arquivo de campo
        # é aceito, e apagada por uma exportação nova (`iniciar_modo_local`).
        self.devolucao = {}
        # As atividades finalizadas pelo `finalizar_modo_local`, com o corpo:
        # a segunda finalização é 400, como no servidor real.
        self.finalizadas = {}
        # Fase 3, rodada 2 (achado 4 da revisão cruzada): `perdaCampo` ({atividade: dados do
        # 409}) faz a finalização do campo (`finalizar_modo_local` e `campo/finalizar_com_servidor`)
        # recusar `modelo_com_perda` sem `aceitar_perda`, como a subida forçada do SAP 3.65.0;
        # com o aceite, ela passa e fica em `aceitesCampo`.
        self.perdaCampo = {}
        self.aceitesCampo = []
        # O reinício e a soltura pela zona de perigo de atividade em campo:
        # 409 `em_campo`, com a frase do servidor (`recusaEmCampo`).
        self.reiniciarEmCampo = False
        self.soltarEmCampo = False
        self.conflitosFinalizar = 0
        # "Concluir merge com perda" (2026-12-06): as atividades presas no 409
        # `edicoes_depois_do_merge` (o destino registra o merge, o clone está
        # aberto e andou depois dele) e as concluídas, com o corpo.
        self.mergePreso = set()
        # A conclusão cuja aplicação passa do teto (contrato, seção 20): o
        # número de 409 `operacao_em_andamento` que a atividade ainda devolve
        # antes da resposta final; e a recusa do serviço (`recusa_versionamento`).
        self.mergeEmAndamento = {}
        self.mergeRecusado = set()
        self.mergesConcluidos = {}
        self.campoPendenteSempre = False
        self.sessaoResolvida = False
        # A sessão do conflito oferece o item contra depreciação (`only_absent`,
        # o único resultado aceito é a feição ausente) em vez do conflito comum.
        self.itemDepreciado = False
        # Os bytes do último corpo binário, para o cenário do WAL abrir o
        # arquivo que de fato chegou.
        self.ultimoBinario = None
        # Força o `pending_versions` da resposta da devolução (o servidor que
        # recebeu menos versões capturadas que o arquivo tem).
        self.pendentesServidor = None
        # Geração do clone de cada atividade no serviço (`status`), relida do
        # último arquivo de campo aceito, como o serviço a conta.
        self.geracaoClone = {}
        # O PREPARO DO CAMPO RETOMADO (decisão do chefe de 2026-12-05): a
        # entrega do arquivo de campo de cada atividade (`campo_entregue_em`,
        # gravada no download), a identidade da última exportação, as
        # retomadas com o motivo, e a recusa forçada da retomada (o código).
        self.campoEntregue = {}
        self.seqIda = 0
        self.idaAtual = {}
        self.retomadas = {}
        self.retomarRecusa = None
        # Camadas de acompanhamento (provedor `sapacompanhamento`, 2.5.0).
        self.acompanhamento = servidor_falso_acompanhamento.EstadoAcompanhamento()
        # Acompanhar Versionamento com pendência: o lote com sessão de
        # conflito aberta (o merge da atividade) e a integração dele na base
        # em conflito, e uma linha de atividade sem pendência nenhuma.
        self.repositoriosComPendencia = False
        # A revisão do modelo (obra "o motor de versionamento versiona o modelo",
        # fase 1, SAP 3.63.0; contrato da obra, seção 6.3): a da base, a do lote
        # 10 e a do clone da atividade 90. `modeloServidor` False é o SAP
        # anterior (sem as colunas e 404 nas rotas do modelo). A atualização do
        # lote pelo gerente (`atualizacoesModelo`, por id) simula e aplica em
        # tarefa lida por `GET /modelo/atualizacao/:id` (`leiturasModelo` leituras
        # em andamento antes do fim); `perdasModelo` > 0 faz a aplicação sem
        # aceite terminar `recusada`. `revArquivoCampo` e `revLoteCampo` vão em
        # `dados.modelo` da devolução de campo.
        self.modeloServidor = True
        self.revBase = 2
        self.revLote = 1
        self.revAtividade = 1
        self.perdasModelo = 0
        self.leiturasModelo = 1
        self.atualizacoesModelo = {}
        self.revArquivoCampo = 1
        self.revLoteCampo = 2
        # Preparo da base de edição (2.5.0): as origens de importação, a
        # leitura da tarefa do banco de edição e a base importada.
        self.origens = [dict(o) for o in ORIGENS_IMPORTACAO]
        # Plugins exigidos no login, por cliente (2.5.0): a linha sem
        # `cliente` é do `sap_fp`, como a do servidor de antes da mudança.
        self.plugins = [
            {'id': 1, 'nome': 'SAP_Operador', 'versao_minima': '4.5.0', 'cliente': 'sap_fp'},
            {'id': 2, 'nome': 'DsgTools', 'versao_minima': '4.10.0'},
            {'id': 3, 'nome': 'ferramentas_edicao', 'versao_minima': '2.1.0', 'cliente': 'ferramentas_edicao'},
            {'id': 4, 'nome': 'SAP_Gerente', 'versao_minima': '2.6.0', 'cliente': 'sap_fg'},
        ]
        # O QGIS mínimo (`qgis.versao_qgis`), que o SAP Gerente também obedece
        # desde a decisão do chefe de 2026-12-05.
        self.versaoQgis = '4.0.0'
        self.leiturasBancoEdicao = {}
        self.criacoesBancoEdicao = 0
        # O lote 10 com duas bases versionadas nas UTs: sem
        # `dado_producao_id_extracao`, o `POST /banco_edicao` dá 400.
        self.loteDuasBases = False
        self.segundaBase = False
        self.baseImportada = False
        # O bloco saiu do SAP 3.0 (3.57.0): a prioridade do lote na fila
        # (`producao.prioridade_lote`, o lote 11 sem linha vai para o fim), a
        # habilitação por lote e os insumos associados por lote.
        self.prioridadesLote = {10: 1, 12: 3}
        self.habilitacoesLote = [
            {'id': 1, 'usuario_uuid': OPERADOR_HABILITADO, 'lote_id': 10},
        ]
        self.seqHabilitacaoLote = 1
        self.insumosLote = []
        # A consulta e o `authorization` do pedido em curso, por linha (o
        # servidor atende em várias): as rotas do acompanhamento os leem.
        self.pedido = threading.local()


def identidadeDoCorpo(bruto):
    # O que o serviço relê do clone depois de trocar o arquivo (D047,
    # `field_file.rs`): `repo_id` do `dsg_meta` e as versões capturadas a
    # registrar. None quando o corpo não é um repositório do versionamento.
    import sqlite3
    import tempfile
    pasta = tempfile.mkdtemp(prefix='falso_campo_')
    caminho = os.path.join(pasta, 'recebido.gpkg')
    with open(caminho, 'wb') as f:
        f.write(bruto or b'')
    try:
        conexao = sqlite3.connect(caminho)
        try:
            repo = conexao.execute("SELECT value FROM dsg_meta WHERE key = 'repo_id'").fetchone()
            schema = conexao.execute("SELECT value FROM dsg_meta WHERE key = 'schema_generation'").fetchone()
            last = conexao.execute('SELECT last FROM dsg_seq WHERE k = 1').fetchone()[0]
            feito = conexao.execute(
                'SELECT coalesce(max(seq_last), 0) FROM dsg_revisions WHERE seq_last IS NOT NULL').fetchone()[0]
        finally:
            conexao.close()
    except sqlite3.Error:
        return None
    # `generation` do `status` de um clone GeoPackage: `dsg_seq.last` mais o
    # `schema_generation` (`storage-gpkg`, `repo.rs`, e `ops::api_generation`).
    return {'repo_id': repo[0] if repo else None, 'pending_versions': last - feito,
            'generation': last + int(schema[0] if schema else 0)}


def pacote(atividadeId, tipo, iniciada=False):
    dados = json.loads(json.dumps(PACOTE_BASE))
    dados['atividade']['id'] = atividadeId
    if tipo == 4:
        # Contrato, seção 5: sem `login_info` e sem `configuracao_producao`, e
        # com `versionamento`, que o servidor põe em `dados.atividade`
        # (`ciclo_atividade.completarPacote`). O `repo_id` é o do clone da
        # atividade, que só existe depois do `inicia` (aqui, do
        # `iniciar_modo_local`): antes dele, nulo.
        dados['atividade']['dado_producao'] = {'tipo_dado_producao_id': 4}
        dados['atividade']['versionamento'] = {
            'repo_id': 'atividade-{0}'.format(atividadeId) if iniciada else None,
            'servico': '/api/versionamento/servico',
            'papel': 'atividade',
            'datasets': [{'schema': 'edgv', 'nome': 'cobter_area_construida_a',
                          'dataset': 'edgv.cobter_area_construida_a'}],
        }
    else:
        dados['atividade']['dado_producao'] = {
            'tipo_dado_producao_id': tipo,
            'configuracao_producao': 'servidor-ficticio:0/banco_a',
        }
    return envelope(dados, 'Atividade retornada')


# Quem executou o campo: o `EXECUTOR` da fumaça (UUID v4), que o gerente acha
# na lista de usuários sem habilitação (`acompanhamento/usuarios_sem_perfil`).
# O `finalizar_modo_local` recusa o executor que não existe (400).
EXECUTOR_CAMPO = '00000000-0000-4000-8000-000000000001'
# Quem tem habilitação (`habilitacao_usuario`) e está habilitado no lote 10
# (`habilitacao_lote`): UUID v4, porque o Joi da habilitação por lote recusa
# outro formato (`usuarioUuid` de `gerencia_producao_schema.js`).
OPERADOR_HABILITADO = '00000000-0000-4000-8000-000000000002'
USUARIOS_CONHECIDOS = {EXECUTOR_CAMPO}
# O instante da devolução, no formato do serviço (`log::now_utc`, UTC com
# microssegundos): 11:10 em Brasília.
DEVOLVIDO_EM = '2026-12-05T14:10:00.000000Z'

UUID_V4 = re.compile(r'[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}', re.I)


def _instanteIso(valor):
    from datetime import datetime, timezone
    if not (isinstance(valor, str) and re.fullmatch(r'\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2}(\.\d+)?)?(Z|[+-]\d{2}:\d{2})', valor)):
        return None
    try:
        instante = datetime.fromisoformat(re.sub(r'(\.\d{6})\d+', r'\1', valor.replace('Z', '+00:00')))
    except ValueError:
        return None
    return instante if instante.tzinfo else instante.replace(tzinfo=timezone.utc)


def aceitePerdaInvalido(corpo):
    # `aceitar_perda` (SAP 3.65.0): `{motivo}` de 10 a 1000 caracteres aparados, ou nulo.
    if 'aceitar_perda' not in corpo or corpo['aceitar_perda'] is None:
        return None
    aceite = corpo['aceitar_perda']
    if not (isinstance(aceite, dict) and set(aceite) == {'motivo'} and isinstance(aceite['motivo'], str)
            and 10 <= len(aceite['motivo'].strip()) <= 1000):
        return '"aceitar_perda.motivo" length must be at least 10 characters long'
    return None


def corpoDaFinalizacaoInvalido(corpo):
    # O Joi `finalizaAtividadeModoLocal`, na mesma ordem das mensagens.
    if not isinstance(corpo, dict):
        return '"value" must be of type object'
    if set(corpo) - {'atividade_id', 'usuario_uuid', 'data_inicio', 'data_fim', 'aceitar_perda'}:
        return '"{0}" is not allowed'.format(sorted(set(corpo) - {'atividade_id', 'usuario_uuid', 'data_inicio', 'data_fim', 'aceitar_perda'})[0])
    erro = aceitePerdaInvalido(corpo)
    if erro:
        return erro
    if not (isinstance(corpo.get('atividade_id'), int) and not isinstance(corpo.get('atividade_id'), bool)):
        return '"atividade_id" is required'
    if not (isinstance(corpo.get('usuario_uuid'), str) and UUID_V4.fullmatch(corpo['usuario_uuid'])):
        return '"usuario_uuid" must be a valid GUID'
    inicio = _instanteIso(corpo.get('data_inicio'))
    if inicio is None:
        return '"data_inicio" must be in ISO 8601 date format'
    fim = _instanteIso(corpo.get('data_fim'))
    if fim is None:
        return '"data_fim" must be in ISO 8601 date format'
    if fim < inicio:
        return 'A data de fim deve ser igual ou posterior à data de início'
    return None


# --- O lote no lugar do bloco (SAP 3.57.0) ------------------------------------
#
# Os lotes que a produção conhece: o 10 e o 11 em execução e o 12 concluído,
# que só aparece com `?status=encerrado` ou sem filtro. As formas são as de
# `trabalhoCtrl.getPrioridadesLote`, `gerenciaProducaoCtrl.getHabilitacaoLote`
# e `insumoCtrl.associaInsumosLote` do `controle_acervo`, e a escrita recusa o
# corpo como o Joi estrito de lá (chave desconhecida, tipo errado, lista
# vazia ou dupla repetida dá 400).
LOTES_PRODUCAO = [
    {'lote_id': 10, 'lote': 'Lote 10', 'pit': 2026, 'status_execucao_id': 2, 'status_execucao': 'Em execução'},
    {'lote_id': 11, 'lote': 'Lote 11', 'pit': 2026, 'status_execucao_id': 5, 'status_execucao': 'Pausado'},
    {'lote_id': 12, 'lote': 'Lote 12', 'pit': 2025, 'status_execucao_id': 3, 'status_execucao': 'Concluído'},
]
STATUS_ENCERRADO = (3, 4)
NOMES_USUARIOS = {OPERADOR_HABILITADO: 'Sd Operador', EXECUTOR_CAMPO: 'Cb Executor de Campo'}


def _recusa400(mensagem):
    return 400, {'version': '3.57.0', 'success': False, 'message': mensagem, 'dados': None}


def _inteiro(valor):
    return isinstance(valor, int) and not isinstance(valor, bool)


def prioridadesLote(estado):
    from urllib.parse import parse_qs
    status = (parse_qs(getattr(estado.pedido, 'query', '') or '').get('status') or [None])[0]
    linhas = []
    for lote in LOTES_PRODUCAO:
        encerrado = lote['status_execucao_id'] in STATUS_ENCERRADO
        if (status == 'execucao' and encerrado) or (status == 'encerrado' and not encerrado):
            continue
        linhas.append(dict(lote, prioridade=estado.prioridadesLote.get(lote['lote_id']),
                           data_cadastramento=None, usuario_cadastramento_uuid=None,
                           data_modificacao=None, usuario_modificacao_uuid=None))
    # A ordem da fila: menor primeiro, o lote sem linha no fim.
    return sorted(linhas, key=lambda l: (2147483647 if l['prioridade'] is None else l['prioridade'],
                                         l['lote'], l['lote_id']))


def gravarPrioridades(estado, corpo):
    if not (isinstance(corpo, dict) and set(corpo) == {'prioridades'}):
        return _recusa400('"prioridades" is required')
    itens = corpo['prioridades']
    if not (isinstance(itens, list) and itens):
        return _recusa400('"prioridades" must contain at least 1 items')
    for item in itens:
        if not (isinstance(item, dict) and set(item) == {'lote_id', 'prioridade'}):
            return _recusa400('"prioridades[0]" deve ter só lote_id e prioridade')
        if not (_inteiro(item['lote_id']) and item['lote_id'] > 0):
            return _recusa400('"lote_id" must be a number')
        if not (_inteiro(item['prioridade']) and -2147483648 <= item['prioridade'] <= 2147483647):
            return _recusa400('"prioridade" must be a number')
    if len({i['lote_id'] for i in itens}) != len(itens):
        return _recusa400('"prioridades[1]" contains a duplicate value')
    for item in itens:
        estado.prioridadesLote[item['lote_id']] = item['prioridade']
    return 200, envelope(None, 'Prioridades dos lotes gravadas com sucesso')


def apagarPrioridades(estado, corpo):
    if not (isinstance(corpo, dict) and set(corpo) == {'lote_ids'}):
        return _recusa400('"lote_ids" is required')
    ids = corpo['lote_ids']
    if not (isinstance(ids, list) and ids and all(_inteiro(i) for i in ids)):
        return _recusa400('"lote_ids" must contain at least 1 items')
    for loteId in ids:
        if loteId not in estado.prioridadesLote:
            return 404, {'version': '3.57.0', 'success': False,
                         'message': 'Prioridade do lote não encontrada', 'dados': None}
    for loteId in ids:
        estado.prioridadesLote.pop(loteId, None)
    return 200, envelope(None, 'Prioridades dos lotes excluídas com sucesso')


def habilitacoesLote(estado):
    nomes = {l['lote_id']: l for l in LOTES_PRODUCAO}
    return [dict(h, usuario=NOMES_USUARIOS.get(h['usuario_uuid'], h['usuario_uuid']),
                 lote=nomes[h['lote_id']]['lote'], pit=nomes[h['lote_id']]['pit'],
                 prioridade=estado.prioridadesLote.get(h['lote_id']))
            for h in estado.habilitacoesLote]


def _itensHabilitacao(corpo, chaves):
    if not (isinstance(corpo, dict) and set(corpo) == {'habilitacao_lote'}):
        return None, _recusa400('"habilitacao_lote" is required')
    itens = corpo['habilitacao_lote']
    if not (isinstance(itens, list) and itens):
        return None, _recusa400('"habilitacao_lote" must contain at least 1 items')
    for item in itens:
        if not (isinstance(item, dict) and set(item) == chaves):
            return None, _recusa400('"habilitacao_lote[0]" deve ter só {0}'.format(', '.join(sorted(chaves))))
        if not (_inteiro(item['lote_id']) and item['lote_id'] > 0 and isinstance(item['usuario_uuid'], str)):
            return None, _recusa400('"lote_id" must be a number')
    if len({(i['usuario_uuid'], i['lote_id']) for i in itens}) != len(itens):
        return None, _recusa400('"habilitacao_lote[1]" contains a duplicate value')
    return itens, None


def criarHabilitacoes(estado, corpo):
    itens, erro = _itensHabilitacao(corpo, {'usuario_uuid', 'lote_id'})
    if erro:
        return erro
    existentes = {(h['usuario_uuid'], h['lote_id']) for h in estado.habilitacoesLote}
    if any((i['usuario_uuid'], i['lote_id']) in existentes for i in itens):
        return _recusa400('A pessoa já está habilitada neste lote')
    for item in itens:
        estado.seqHabilitacaoLote += 1
        estado.habilitacoesLote.append(dict(item, id=estado.seqHabilitacaoLote))
    return 201, envelope(None, 'Habilitações de lote criadas com sucesso')


def atualizarHabilitacoes(estado, corpo):
    itens, erro = _itensHabilitacao(corpo, {'id', 'usuario_uuid', 'lote_id'})
    if erro:
        return erro
    porId = {h['id']: h for h in estado.habilitacoesLote}
    if any(i['id'] not in porId for i in itens):
        return 404, {'version': '3.57.0', 'success': False,
                     'message': 'Habilitação de lote não encontrada', 'dados': None}
    for item in itens:
        porId[item['id']].update(item)
    return 200, envelope(None, 'Habilitações de lote atualizadas com sucesso')


def apagarHabilitacoes(estado, corpo):
    if not (isinstance(corpo, dict) and set(corpo) == {'habilitacao_lote_ids'}):
        return _recusa400('"habilitacao_lote_ids" is required')
    ids = corpo['habilitacao_lote_ids']
    if not (isinstance(ids, list) and ids and all(_inteiro(i) for i in ids)):
        return _recusa400('"habilitacao_lote_ids" must contain at least 1 items')
    estado.habilitacoesLote = [h for h in estado.habilitacoesLote if h['id'] not in ids]
    return 200, envelope(None, 'Habilitações de lote deletadas com sucesso')


def associarInsumosLote(estado, corpo):
    chaves = {'lote_id', 'subfase_ids', 'grupo_insumo_id', 'estrategia_id', 'caminho_padrao'}
    if not (isinstance(corpo, dict) and set(corpo) <= chaves
            and {'lote_id', 'subfase_ids', 'grupo_insumo_id', 'estrategia_id'} <= set(corpo)):
        return _recusa400('O corpo deve ter lote_id, subfase_ids, grupo_insumo_id e estrategia_id')
    if not (_inteiro(corpo['lote_id']) and _inteiro(corpo['grupo_insumo_id']) and _inteiro(corpo['estrategia_id'])):
        return _recusa400('"lote_id" must be a number')
    if not (isinstance(corpo['subfase_ids'], list) and corpo['subfase_ids']
            and all(_inteiro(i) for i in corpo['subfase_ids'])):
        return _recusa400('"subfase_ids" must contain at least 1 items')
    estado.insumosLote.append(dict(corpo))
    return 201, envelope({'ids': [1, 2]}, 'Insumos associados com sucesso')


# Metadado de qualidade (2.10.0, SAP 3.62.0) -----------------------------------
DOMINIOS_QUALIDADE = {
    'validacao': [{'code': 1, 'nome': 'Validada'}, {'code': 2, 'nome': 'Validada com ressalva'}],
    'confirmacao_geometria': [{'code': 1, 'nome': 'Confirmada em campo'}, {'code': 2, 'nome': 'Confirmada na imagem'}],
    'confirmacao_atributos': [{'code': 1, 'nome': 'Confirmados em campo'}, {'code': 2, 'nome': 'Confirmados em fonte'}],
    'nivel_completude': [], 'confiabilidade': [], 'tipo_evento': [],
}
CAMPOS_INSUMO = ('acuracia_planimetrica', 'acuracia_altimetrica', 'escala_denominador', 'data_referencia',
                 'fonte_descricao')


def gravarRegrasQualidade(estado, corpo):
    # O Joi do servidor: `{subfase_id, regras: [{tipo_etapa_id, validacao,
    # confirmacao_geometria, confirmacao_atributos}]}`, chave a mais é 400.
    chaves = {'tipo_etapa_id', 'validacao', 'confirmacao_geometria', 'confirmacao_atributos'}
    if not (isinstance(corpo, dict) and set(corpo) == {'subfase_id', 'regras'} and isinstance(corpo['regras'], list)
            and all(isinstance(r, dict) and set(r) == chaves for r in corpo['regras'])):
        return _recusa400('Regras de qualidade inválidas.')
    subfase = corpo['subfase_id']
    outras = [r for r in getattr(estado, 'regrasQualidade', []) if r['subfase_id'] != subfase]
    novas = [dict(r, id=i + 1, subfase_id=subfase, subfase='Subfase {0}'.format(subfase), tipo_etapa='Etapa')
             for i, r in enumerate(corpo['regras'])]
    estado.regrasQualidade = outras + novas
    return 200, envelope(novas, 'Regras de qualidade gravadas')


def gravarQualidadeInsumo(estado, insumoId, corpo):
    if not (isinstance(corpo, dict) and set(corpo) == set(CAMPOS_INSUMO)):
        return _recusa400('Os cinco campos de qualidade do insumo são obrigatórios.')
    if not hasattr(estado, 'qualidadeInsumo'):
        estado.qualidadeInsumo = {}
    estado.qualidadeInsumo[insumoId] = dict(corpo)
    return 200, envelope(dict(corpo, id=insumoId), 'Qualidade do insumo gravada')


def gravarGestosQualidade(estado, corpo):
    gestos = (corpo or {}).get('gestos') if isinstance(corpo, dict) else None
    if not (isinstance(gestos, list) and gestos):
        return _recusa400('Gestos inválidos.')
    if not hasattr(estado, 'gestosQualidade'):
        estado.gestosQualidade = []
    # Fase 4 (SAP 3.66.0, `qualidade_ctrl`): o gesto segue a linhagem até a sucessora única;
    # sem ela (retirada sem destino, dividida), 409 `gesto_sem_sucessora` e nenhum se grava.
    semSucessora = set(getattr(estado, 'classesSemSucessora', None) or ())
    recusas = ['a feição {0} da classe {1} não tem sucessora única'.format(g.get('geocodigo'), g.get('classe'))
               for g in gestos if g.get('classe') in semSucessora]
    if recusas:
        return 409, {'version': '3.66.0', 'success': False, 'error': None, 'codigo': 'gesto_sem_sucessora',
                     'message': 'Nenhum gesto foi gravado: {0}. Atualize o arquivo de campo para a revisão corrente do '
                                'modelo e refaça esses gestos na feição de destino; os outros se devolvem de novo como '
                                'estão.'.format('; '.join(recusas)),
                     'dados': {'recusas': recusas}}
    estado.gestosQualidade.extend(gestos)
    return 200, envelope({'estados': [{'classe': g.get('classe'), 'geocodigo': g.get('geocodigo'),
                                       'estado': {'gestos': [g]}} for g in gestos]}, 'Gestos gravados')


def rotas(estado):
    def job(m, corpo):
        jobId = m.group(1)
        n = estado.leiturasJob.get(jobId, 0) + 1
        estado.leiturasJob[jobId] = n
        if n < estado.leiturasAteFim:
            return 200, {'id': jobId, 'operation': 'clone', 'state': 'running',
                         'progress': {'completed': n * 10, 'phase': 'Copiando feições'},
                         'error': None, 'error_code': None, 'cancel_requested': 0}
        return 200, {'id': jobId, 'operation': 'clone', 'state': 'succeeded',
                     'progress': {'completed': 30, 'phase': 'Concluído'}, 'result': {},
                     'error': None, 'error_code': None, 'cancel_requested': 0}

    def repos(m, corpo):
        if estado.reposProibido:
            return 403, {'success': False, 'message': 'Rota do serviço não liberada para o perfil.'}
        return 200, {'repositories': [
            {'id': 'base-edgv-1', 'label': 'Base EDGV', 'backend': 'postgis', 'parent_id': None},
            {'id': 'lote-10', 'label': 'Lote 10', 'backend': 'postgis', 'parent_id': 'base-edgv-1'},
        ]}

    def recusa(status, message, codigo=None, dados=None):
        corpo = {'version': '3.33.0', 'success': False, 'message': message, 'dados': dados, 'error': None}
        if codigo:
            corpo['codigo'] = codigo
        return status, corpo

    def iniciarModoLocal(m, corpo):
        atividade = (corpo or {}).get('atividade_id')
        estado.iniciadas.add(atividade)
        # Uma exportação nova é uma nova ida: a devolução anterior deixa de
        # valer (`exported_after` do serviço).
        estado.devolucao.pop(atividade, None)
        if atividade == 77:
            estado.emCampo.add(atividade)
        return 200, envelope(None, 'Atividade iniciada em modo local com sucesso')

    def baixarCampo(m, corpo):
        atividade = int(m.group(1))
        if atividade not in estado.emCampo:
            return recusa(409, 'A atividade não está em campo.', 'nao_em_campo')
        # Entregue nesta ida, outro download só pela retomada (`campo.baixar`).
        if atividade in estado.campoEntregue:
            return recusa(409, 'O arquivo de campo da atividade {0} já foi entregue em {1}, e baixar de novo '
                               'faria outra cópia da mesma ida. Retome o preparo do campo. Nada foi '
                               'baixado.'.format(atividade, estado.campoEntregue[atividade]['at']),
                          'campo_ja_entregue')
        estado.seqIda += 1
        ida = 'ida-{0}'.format(estado.seqIda)
        instante = '2026-12-05T13:3{0}:00.000Z'.format(min(estado.seqIda, 9))
        estado.idaAtual[atividade] = {'id': ida, 'at': instante}
        estado.campoEntregue[atividade] = {'at': instante, 'ida': ida}
        return 200, arquivoDaIda(ida, instante), {
            'Content-Type': 'application/geopackage+sqlite3',
            'Content-Disposition': 'attachment; filename="atividade-{0}.gpkg"'.format(atividade),
            'X-Dsg-Head': '5',
            'X-Dsg-Field-Trip': ida,
        }

    def listarCampo(m, corpo):
        # `campo.listarEmCampo`: as atividades em campo, as sem arquivo
        # entregue primeiro.
        linhas = []
        for atividade in sorted(a for a in estado.emCampo if isinstance(a, int)):
            entregue = estado.campoEntregue.get(atividade)
            linhas.append({
                'atividade_id': atividade, 'repositorio_id': 31, 'repo_id': 'atividade-{0}'.format(atividade),
                'em_campo_desde': '2026-12-05T13:30:00.000Z', 'em_campo_por': '00000000-0000-4000-8000-0000000000aa',
                'em_campo_por_nome': 'Cap Gerente', 'campo_entregue_em': entregue['at'] if entregue else None,
                'sem_arquivo': entregue is None, 'unidade_trabalho_id': 801,
                'unidade_trabalho': 'UT da folha', 'tipo_situacao_atividade_id': 2,
            })
        linhas.sort(key=lambda linha: not linha['sem_arquivo'])
        return 200, envelope(linhas, 'Atividades em campo retornadas')

    def retomarCampo(m, corpo):
        # `campo.retomar` do servidor: gerente, `{motivo}` opcional (de 3 a
        # 1000 caracteres, o Joi), 404 sem clone vivo, 409
        # `campo_ja_devolvido` com o arquivo já devolvido, 409 `nao_em_campo`
        # fora de campo; zera a entrega e responde o registro.
        atividade = int(m.group(1))
        corpo = corpo if corpo is not None else {}
        motivo = corpo.get('motivo') if isinstance(corpo, dict) else None
        if not isinstance(corpo, dict) or set(corpo) - {'motivo'} or (
                'motivo' in corpo and not (isinstance(motivo, str) and 3 <= len(motivo.strip()) <= 1000)):
            return recusa(400, '"motivo", quando vem, tem de 3 a 1000 caracteres.')
        if atividade not in estado.iniciadas:
            return recusa(404, 'Esta atividade não tem clone vivo no versionamento. Nada foi retomado.')
        if estado.retomarRecusa:
            return recusa(409, 'Recusa forçada da retomada ({0}). Nada foi retomado.'.format(estado.retomarRecusa),
                          estado.retomarRecusa)
        if atividade in estado.campoRecebido:
            return recusa(409, 'O arquivo de campo da atividade {0} já voltou ao servidor, e o arquivo devolvido '
                               'vale: o preparo do campo não se retoma. Finalize a atividade. Nada foi '
                               'retomado.'.format(atividade), 'campo_ja_devolvido')
        if atividade not in estado.emCampo:
            return recusa(409, 'A atividade {0} não está em campo: o campo foi cancelado. Nada foi '
                               'retomado.'.format(atividade), 'nao_em_campo')
        anterior = estado.campoEntregue.pop(atividade, None)
        estado.retomadas.setdefault(atividade, []).append(motivo.strip() if motivo else None)
        return 200, envelope({'atividade_id': atividade, 'repositorio_id': 31,
                              'repo_id': 'atividade-{0}'.format(atividade),
                              'em_campo_desde': '2026-12-05T13:30:00.000Z',
                              'entregue_em_anterior': anterior['at'] if anterior else None,
                              'identidade_anterior': anterior['ida'] if anterior else None},
                             'Preparo do campo da atividade retomado')

    def subirCampo(m, corpo):
        atividade = int(m.group(1))
        if not (isinstance(corpo, dict) and corpo.get('binario')):
            return recusa(400, 'O corpo deve ser o arquivo de campo.')
        # O arquivo de uma exportação anterior à última (o preparo foi
        # retomado): 409 `campo_substituido`, também depois de o novo voltar.
        idaAtual = estado.idaAtual.get(atividade)
        declarada = idaDoCorpo(estado.ultimoBinario) if idaAtual else None
        if idaAtual and declarada and declarada != idaAtual['id'] and (
                atividade in estado.emCampo or atividade in estado.campoRecebido):
            return recusa(409, 'O arquivo de campo da atividade {0} foi substituído: o preparo do campo foi '
                               'retomado e um arquivo novo foi gerado depois deste, e só o arquivo novo volta ao '
                               'servidor. Este não entra, e nada foi alterado; devolva o arquivo gerado por '
                               'último.'.format(atividade), 'campo_substituido')
        if atividade not in estado.emCampo:
            # A DEVOLUÇÃO EM ABERTO (`campo.cloneParaDevolver`, contrato seção
            # 15): fora de campo com um arquivo já devolvido desta ida, o
            # serviço decide. O mesmo arquivo, byte a byte, é aceito como foi
            # (`already_returned`); outro é 409 `campo_ja_devolvido`, e o
            # primeiro vale. Sem arquivo devolvido (o campo foi cancelado, ou
            # nunca saiu), `nao_em_campo`, e o arquivo não vai ao serviço.
            anterior = estado.campoRecebido.get(atividade)
            if anterior is None:
                return recusa(409, 'O clone desta atividade não está em campo: o arquivo só sai e só volta '
                                   'enquanto a atividade estiver em modo local (iniciar_modo_local).', 'nao_em_campo')
            if anterior.get('sha256') != corpo.get('sha256'):
                return recusa(
                    409,
                    'A atividade {0} já voltou de campo: um arquivo de campo já foi devolvido, e o primeiro '
                    'devolvido vale. O clone já recebeu um arquivo de campo desde a última exportação; o '
                    'primeiro devolvido vale.'.format(atividade),
                    'campo_ja_devolvido'
                )
            relido = identidadeDoCorpo(estado.ultimoBinario) or {
                'repo_id': 'atividade-{0}'.format(atividade), 'pending_versions': 2}
            return 200, envelope({'repo_id': relido['repo_id'], 'head': 5, 'already_returned': True,
                                  'pending_versions': relido['pending_versions']}, 'Arquivo de campo devolvido ao versionamento')
        if estado.campoRecusa:
            return recusa(409, 'Recusa do serviço: {0}'.format(estado.campoRecusa), estado.campoRecusa)
        estado.campoRecebido[atividade] = corpo
        if not estado.campoPendenteSempre:
            estado.emCampo.discard(atividade)
        relido = identidadeDoCorpo(estado.ultimoBinario) or {
            'repo_id': 'atividade-{0}'.format(atividade), 'pending_versions': 2}
        if estado.pendentesServidor is not None:
            relido['pending_versions'] = estado.pendentesServidor
        if 'generation' in relido:
            estado.geracaoClone[atividade] = relido['generation']
        estado.devolucao[atividade] = {'at': DEVOLVIDO_EM, 'versions': relido['pending_versions'],
                                       'actor': 'gerente'}
        dados = {'repo_id': relido['repo_id'], 'head': 5, 'pending_versions': relido['pending_versions']}
        if estado.modeloServidor:
            # `campo.js devolver` (contrato da obra do modelo, seção 6.2).
            dados['modelo'] = {'rev_arquivo': estado.revArquivoCampo, 'rev_lote': estado.revLoteCampo,
                               'atrasado': estado.revArquivoCampo < estado.revLoteCampo}
        return 200, envelope(dados, 'Arquivo de campo recebido')

    def cancelarCampo(m, corpo):
        # `campo.cancelar` do servidor: gerente, `{motivo}` de 3 a 1000
        # caracteres (o Joi), 404 sem clone vivo, 409 `nao_em_campo` fora de
        # campo; tira a marca sem arquivo e responde o registro.
        atividade = int(m.group(1))
        motivo = (corpo or {}).get('motivo') if isinstance(corpo, dict) else None
        if not (isinstance(motivo, str) and 3 <= len(motivo.strip()) <= 1000) or set(corpo) != {'motivo'}:
            return recusa(400, '"motivo" é obrigatório (de 3 a 1000 caracteres).')
        if atividade not in estado.iniciadas:
            return recusa(404, 'Esta atividade não tem clone vivo no versionamento: o arquivo de campo nasce no '
                               'iniciar_modo_local da atividade de base versionada.')
        if atividade not in estado.emCampo:
            return recusa(409, 'O clone desta atividade não está em campo: o arquivo só sai e só volta enquanto '
                               'a atividade estiver em modo local (iniciar_modo_local).', 'nao_em_campo')
        estado.emCampo.discard(atividade)
        estado.campoCancelado[atividade] = motivo.strip()
        return 200, envelope({'atividade_id': atividade, 'repositorio_id': 31,
                              'repo_id': 'atividade-{0}'.format(atividade),
                              'em_campo_desde': '2026-12-05T13:30:00.000Z'}, 'Campo da atividade cancelado')

    def finalizarComServidor(m, corpo):
        # `campo.finalizarComServidor` do servidor (decisão do chefe de
        # 2026-12-05): Joi estrito `{usuario_uuid (UUID v4), motivo (3 a 1000)}`;
        # 404 sem a atividade; 409 com código para quem não foi a campo, não
        # devolveu ou já finalizou; a marca de campo que sobrou com o arquivo
        # já recebido sai; executor inexistente 400; o conflito é o de sempre.
        atividade = int(m.group(1))
        motivo = corpo.get('motivo') if isinstance(corpo, dict) else None
        if not (isinstance(corpo, dict) and set(corpo) - {'aceitar_perda'} == {'usuario_uuid', 'motivo'}):
            return recusa(400, 'Confira os dados enviados: o corpo é {usuario_uuid, motivo, aceitar_perda}.')
        erro = aceitePerdaInvalido(corpo)
        if erro:
            return recusa(400, erro)
        if not (isinstance(corpo['usuario_uuid'], str) and UUID_V4.fullmatch(corpo['usuario_uuid'])):
            return recusa(400, '"usuario_uuid" must be a valid GUID')
        if not (isinstance(motivo, str) and 3 <= len(motivo.strip()) <= 1000):
            return recusa(400, '"motivo" é obrigatório (de 3 a 1000 caracteres).')
        nada = ' Nada foi finalizado.'
        if atividade not in (77, 78, 79) and atividade not in estado.iniciadas:
            return recusa(404, 'Atividade não encontrada.')
        if atividade in estado.finalizadas:
            return recusa(409, 'A atividade {0} já está finalizada.{1}'.format(atividade, nada), 'atividade_finalizada')
        if atividade not in estado.iniciadas:
            return recusa(409, 'A atividade {0} não tem clone vivo no versionamento: ela não foi levada a campo '
                               '(iniciar_modo_local da base versionada).{1}'.format(atividade, nada), 'nao_foi_a_campo')
        devolvido = estado.devolucao.get(atividade)
        if not devolvido:
            if atividade in estado.emCampo:
                return recusa(409, 'A atividade {0} está em campo desde 2026-12-05T13:30:00.000Z e nenhum arquivo de '
                                   'campo voltou ao servidor: devolva o arquivo, ou cancele o campo se ele se '
                                   'perdeu.{1}'.format(atividade, nada), 'campo_pendente')
            if atividade in estado.campoCancelado:
                return recusa(409, 'A atividade {0} foi a campo, mas nenhum arquivo de campo desta ida voltou ao '
                                   'servidor (o campo foi cancelado sem arquivo): não há o que o servidor tenha '
                                   'recebido.{1}'.format(atividade, nada), 'campo_nao_devolvido')
            return recusa(409, 'A atividade {0} não foi levada a campo: o clone dela nunca foi marcado em '
                               'campo.{1}'.format(atividade, nada), 'nao_foi_a_campo')
        if corpo['usuario_uuid'] not in USUARIOS_CONHECIDOS:
            return recusa(400, 'Usuário da atividade não encontrado. Verifique o UUID')
        if atividade == 77 and estado.conflitosFinalizar > 0:
            estado.conflitosFinalizar -= 1
            return recusa(
                409,
                'Há 1 conflito(s) entre o seu trabalho e o que já foi integrado: resolva-os pela '
                'sessão sessao-1 e chame de novo.',
                'conflito_versionamento',
                {'sessao_id': 'sessao-1', 'repo_id': 'lote-10', 'conflitos': 1}
            )
        recusada = perdaDoCampo(atividade, corpo, 'finalizar_com_servidor')
        if recusada:
            return recusada
        # A marca de campo que sobrou com o arquivo já recebido sai aqui.
        estado.emCampo.discard(atividade)
        estado.finalizadas[atividade] = dict(corpo, motivo=motivo.strip(), sem_arquivo=True)
        return 200, envelope({
            'atividade_id': atividade, 'repositorio_id': 31, 'repo_id': 'atividade-{0}'.format(atividade),
            'campo_devolvido': devolvido,
            'versionamento': {'repositorio_id': 31, 'ja_integrado': False},
        }, 'Atividade finalizada com o arquivo de campo que o servidor recebeu')

    def concluirMergeComPerda(m, corpo):
        # `ciclo.concluirMergeComPerda` do servidor (2026-12-06): Joi estrito
        # `{motivo (3 a 1000), confirmar_perda: true}`; 404 sem a atividade;
        # 409 `sem_merge_pendente` sem merge registrado no destino com o clone
        # aberto; 200 com a perda e o arquivo de resgate.
        atividade = int(m.group(1))
        motivo = corpo.get('motivo') if isinstance(corpo, dict) else None
        if not (isinstance(corpo, dict) and set(corpo) == {'motivo', 'confirmar_perda'}):
            return recusa(400, 'Confira os dados enviados: o corpo é {motivo, confirmar_perda}.')
        if corpo['confirmar_perda'] is not True:
            return recusa(400, '"confirmar_perda" must be [true]')
        if not (isinstance(motivo, str) and 3 <= len(motivo.strip()) <= 1000):
            return recusa(400, '"motivo" é obrigatório (de 3 a 1000 caracteres).')
        if atividade not in (77, 78, 79) and atividade not in estado.iniciadas:
            return recusa(404, 'Atividade não encontrada.')
        if atividade not in estado.mergePreso:
            return recusa(409, 'O repositório de destino não registra merge do clone da atividade {0}: não há '
                               'merge pendente para concluir, e nada se perde. Finalize a atividade pelo caminho '
                               'comum. Nada foi alterado.'.format(atividade), 'sem_merge_pendente')
        if estado.mergeEmAndamento.get(atividade, 0) > 0:
            # O 409 de andamento do contrato, seção 20: a camada HTTP repete.
            estado.mergeEmAndamento[atividade] -= 1
            return recusa(
                409,
                'A aplicação do merge desta conclusão do merge leva mais que 25 s no serviço de versionamento '
                '(tarefa job-7). A operação continua no servidor; repita o pedido em alguns instantes.',
                'operacao_em_andamento',
                {'operacao': 'concluir_merge_com_perda', 'etapa': 'merge_aplicacao', 'etapa_numero': 1,
                 'etapas_total': 1, 'job_id': 'job-7', 'repo_id': 'lote-10', 'estado_da_tarefa': 'running',
                 'progresso': {'phase': 'aplicando', 'completed': 1}}
            )
        if atividade in estado.mergeRecusado:
            return recusa(
                409,
                'A aplicação do merge falhou no serviço de versionamento: o destino mudou (stale_generation). '
                'Nada foi alterado.',
                'recusa_versionamento',
                {'codigo_servico': 'stale_generation', 'job_id': 'job-8'}
            )
        estado.mergePreso.discard(atividade)
        estado.mergesConcluidos[atividade] = dict(corpo, motivo=motivo.strip())
        arquivo = 'resgate-atividade-{0}-merge-sessao-9-geracao-43-pendentes-2.json'.format(atividade)
        return 200, envelope({
            'atividade_id': atividade, 'repositorio_id': 31, 'repo_id': 'atividade-{0}'.format(atividade),
            'merge': 'sessao-9',
            'perda': {'geracao_no_merge': 40, 'geracao_atual': 43, 'edicoes_capturadas_perdidas': 2},
            'resgate': {'arquivo': arquivo, 'eventos': 3, 'classes': 2, 'truncado': False, 'sha256': 'a' * 64},
        }, 'Merge concluído e atividade finalizada')

    def recusaEmCampo(acao, nada):
        # A frase de `ciclo_atividade.recusaEmCampo` do servidor.
        rota = 'POST /api/versionamento/atividade/77/campo'
        return recusa(
            409,
            'A atividade 77 está em campo desde 2026-12-05T13:30:00.000Z: {0} descartaria o clone e o '
            'trabalho de campo que ainda não voltou. Devolva o arquivo de campo ({1}), ou cancele o campo '
            '({1}/cancelar) se o trabalho de campo se perdeu, e {2} depois. {3}'.format(
                acao, rota, 'reinicie' if acao == 'reiniciar' else 'solte', nada),
            'em_campo'
        )

    def reiniciar(m, corpo):
        # Reiniciar em campo é 409 `em_campo`, antes de mexer em qualquer
        # atividade (decisão do chefe de 2026-12-05). Fora de campo, o
        # reinício que falha no descarte (o cenário da 3.38.0).
        if estado.reiniciarEmCampo:
            return recusaEmCampo('reiniciar', 'Nada foi reiniciado.')
        return 201, envelope(
            {'versionamento': {
                'ok': False, 'descartados': 0,
                'falhas': [{'repositorio_id': 31, 'atividade_id': 5,
                            'mensagem': 'O serviço de versionamento não respondeu'}],
                'providencia': 'A operação foi concluída e as atividades foram reiniciadas. Os clones '
                               'acima continuam vivos no serviço de versionamento até que um gerente '
                               'os descarte (POST /api/versionamento/repositorio/:id/descartar).'}},
            'Atividade reiniciada com sucesso')

    def soltarAtividades(m, corpo):
        # A zona de perigo: soltar as atividades de quem tem atividade em
        # campo é 409 `em_campo` (decisão do chefe de 2026-12-05).
        if estado.soltarEmCampo:
            return recusaEmCampo('soltar as atividades da pessoa', 'Nada foi solto.')
        return 200, envelope({'operacao': 'atividades_do_usuario', 'removidos': 1},
                             'Atividades do usuário soltas com sucesso')

    def finalizarModoLocal(m, corpo):
        # O Joi de `finalizaAtividadeModoLocal` (`gerencia_producao_schema.js`):
        # `atividade_id` inteiro, `usuario_uuid` UUID v4, `data_inicio` e
        # `data_fim` ISO 8601, o fim não antes do início. Depois, como o
        # `finalizaAtividadeModoLocal` do controlador: o executor tem de
        # existir (400), a finalizada não se finaliza de novo (400), e só
        # então o versionamento (409 `campo_pendente`, 409 conflito).
        erro = corpoDaFinalizacaoInvalido(corpo)
        if erro:
            return recusa(400, erro)
        atividade = corpo['atividade_id']
        if corpo['usuario_uuid'] not in USUARIOS_CONHECIDOS:
            return recusa(400, 'Usuário da atividade não encontrado. Verifique o UUID')
        if atividade in estado.finalizadas:
            return recusa(400, 'Esta atividade já está finalizada ou foi descartada, e não se finaliza de '
                               'novo. Para desfazer uma entrega, use "voltar atividade"')
        if atividade in estado.emCampo:
            return recusa(409, 'O arquivo de campo ainda não voltou.', 'campo_pendente')
        if atividade == 77 and estado.conflitosFinalizar > 0:
            estado.conflitosFinalizar -= 1
            return recusa(
                409,
                'Há 1 conflito(s) entre o seu trabalho e o que já foi integrado: resolva-os pela '
                'sessão sessao-1 e chame de novo.',
                'conflito_versionamento',
                {'sessao_id': 'sessao-1', 'repo_id': 'lote-10', 'conflitos': 1}
            )
        recusada = perdaDoCampo(atividade, corpo, 'finalizar_modo_local')
        if recusada:
            return recusada
        estado.finalizadas[atividade] = corpo
        return 200, envelope(None, 'Atividade finalizada em modo local com sucesso')

    def perdaDoCampo(atividade, corpo, rota):
        # A subida forçada do modelo do clone na finalização (SAP 3.65.0): sem o aceite, o
        # 409 `modelo_com_perda` com a medida; com ele, passa e fica registrado.
        perda = estado.perdaCampo.get(atividade)
        if not perda:
            return None
        aceite = corpo.get('aceitar_perda')
        if not aceite:
            return recusa(409, 'A atualização do modelo deste clone perde {0} valor(es) de edição ainda não integrada. '
                               'Confira a lista e, se a perda for aceitável, repita o pedido com o motivo do aceite '
                               '(aceitar_perda). Nada foi alterado.'.format(perda.get('total')),
                          'modelo_com_perda', dict(perda))
        estado.aceitesCampo.append({'rota': rota, 'atividade': atividade, 'aceitar_perda': dict(aceite)})
        del estado.perdaCampo[atividade]
        return None

    def statusRepo(m, corpo):
        # `GET status` do clone pelo repasse (gerente): repo_id, geração e a
        # devolução do arquivo de campo (`field_returned`, ou nulo).
        achou = re.fullmatch(r'atividade-(\d+)', m.group(1))
        atividade = int(achou.group(1)) if achou else None
        if atividade not in estado.geracaoClone:
            return 404, {'error': 'Repositório sem clone de campo no servidor falso.'}
        return 200, {'repo_id': m.group(1), 'head': 'rev-1', 'generation': estado.geracaoClone[atividade],
                     'pending_events': 0, 'dirty_identities': 0, 'closed': None,
                     'field_returned': estado.devolucao.get(atividade)}

    def itensSessao(m, corpo):
        if estado.sessaoResolvida:
            return 200, {'items': [], 'next': None, 'counts': {'conflict': 0, 'resolved': 1}}
        if estado.itemDepreciado:
            return 200, {'items': [{
                'dataset': 'edgv.cobter_area_construida_a', 'feature_id': ITEM_DEPRECIADO, 'status': 'conflict',
                'only_absent': True,
                'conflicts': [{'field': '$feature', 'reason': 'deprecated',
                               'message': 'A feição foi depreciada no lote.'}],
                'base': _feicao(ITEM_DEPRECIADO, nome='D'), 'ours': None, 'theirs': _feicao(ITEM_DEPRECIADO, nome='D'), 'result': None,
            }], 'next': None, 'counts': {'conflict': 1}}
        return 200, {'items': [{
            'dataset': 'edgv.cobter_area_construida_a', 'feature_id': ITEM_CONFLITO, 'status': 'conflict',
            'conflicts': [{'field': 'nome', 'reason': 'concurrent_update:nome', 'kind': 'concurrent_update'}],
            'base': _feicao(ITEM_CONFLITO, nome='A'), 'ours': _feicao(ITEM_CONFLITO, nome='B'), 'theirs': _feicao(ITEM_CONFLITO, nome='C'),
            'result': None,
        }], 'next': None, 'counts': {'conflict': 1}}

    def descreverSessao(m, corpo):
        # A sessão do conflito do `finalizar_modo_local` aqui mora no lote
        # (`repo_id` do 409): é a do MERGE (`mode` push), em que o lado do
        # trabalho de campo é a origem (`theirs`). O módulo comum decide "o
        # meu" pelo `mode` (painel.sides).
        return 200, {'id': m.group(2), 'mode': 'push', 'state': 'prepared', 'target_id': m.group(1)}

    def resolverSessao(m, corpo):
        # Como o serviço real (controle_acervo `versionamento/backend`):
        # `reason` ausente é 404 (`service/src/sync_ops.rs`, `resolve`), e o
        # que não é texto, ou é texto em branco (só espaços inclusive), 409
        # "Justificativa obrigatória para resolução." (`sync/src/exchange.rs`,
        # `resolve`, `reason.trim().is_empty()`). Recusado não decide nada.
        corpo = corpo if isinstance(corpo, dict) else {}
        if 'reason' not in corpo:
            return 404, {'error': 'Parâmetro ausente: reason.', 'code': 'missing_parameter'}
        if not isinstance(corpo['reason'], str) or not corpo['reason'].strip():
            return 409, {'error': 'Justificativa obrigatória para resolução.'}
        estado.sessaoResolvida = True
        return 200, {'feature_id': (corpo or {}).get('id'), 'status': 'resolved'}

    def repositorios(m, c):
        linhas = [
            {'id': 1, 'repo_id': 'lote-10', 'papel': 'lote', 'pai_id': None, 'dado_producao_id': 4,
             'lote_id': 10, 'atividade_id': None, 'estado': 'vivo',
             'job_id': 'job-lote-10', 'sessao_id': None,
             # A forma de `versionamento_ctrl.listar`: só a linha viva ainda sem
             # `repo_id` traz a tarefa, com as chaves em português.
             'tarefa': {'id': 'job-lote-10', 'estado': 'running',
                        'progresso': {'completed': 20, 'phase': 'Copiando feições'}, 'erro': None}},
            # O clone da atividade é filho do clone do lote (3.57.0: o papel
            # `bloco`, que ficava no meio, saiu do catálogo).
            {'id': 2, 'repo_id': 'atividade-90', 'papel': 'atividade', 'pai_id': 1, 'dado_producao_id': 4,
             'lote_id': None, 'atividade_id': 90, 'estado': 'vivo',
             'job_id': 'job-atividade-90', 'sessao_id': None, 'tarefa': None},
        ]
        if estado.repositoriosComPendencia:
            # A sessão do MERGE mora no pai (o lote) e é gravada no filho
            # (`sessao_id` da atividade).
            linhas[1]['sessao_id'] = SESSAO_DA_ATIVIDADE
            linhas.append({'id': 3, 'repo_id': 'atividade-91', 'papel': 'atividade', 'pai_id': 1,
                           'dado_producao_id': 4, 'lote_id': None, 'atividade_id': 91,
                           'estado': 'vivo', 'job_id': None, 'sessao_id': None, 'tarefa': None})
        if getattr(estado, 'campoNoLote', False):
            # Fase 4 (2.14.0): o clone da atividade 77, levada a campo, filho do lote.
            linhas.append({'id': 77, 'repo_id': 'atividade-77', 'papel': 'atividade', 'pai_id': 1,
                           'dado_producao_id': 4, 'lote_id': None, 'atividade_id': 77,
                           'estado': 'vivo', 'job_id': None, 'sessao_id': None, 'tarefa': None})
        if estado.baseImportada:
            # O dado tipo 4 nasce na leitura da lista (`reconciliar`).
            linhas.append({'id': 50, 'repo_id': 'base-importada-7', 'papel': 'base', 'pai_id': None,
                           'dado_producao_id': DADO_IMPORTADO['id'], 'lote_id': None,
                           'atividade_id': None, 'estado': 'vivo', 'job_id': 'job-import-7',
                           'sessao_id': None, 'tarefa': None})
        return 200, envelope(modeloDasLinhas(linhas))

    def modeloDasLinhas(linhas):
        if not estado.modeloServidor:
            return linhas
        for linha in linhas:
            if linha.get('papel') == 'lote':
                rev, pai = estado.revLote, estado.revBase
            elif linha.get('papel') == 'atividade':
                rev, pai = estado.revAtividade, estado.revLote
            else:
                rev, pai = estado.revBase, None
            linha.update(modelo_rev=rev, pai_modelo_rev=pai, modelo_atrasado=pai is not None and rev < pai)
            # Fase 2 (P10 e P12): `classesLote` (dict com `classes_sem_camada` e
            # `classes_a_receber`) entra na linha do lote, como o SAP 3.64.0 manda.
            if linha.get('papel') == 'lote' and getattr(estado, 'classesLote', None) is not None:
                linha.update(estado.classesLote)
            # Fase 3 (P2, pedido da PLUGINS nos Desvios): `perdasAceitas` ({repo_id: lista})
            # põe `perdas_aceitas` na linha do lote e da atividade; None é o SAP 3.64.0, sem a chave.
            if linha.get('papel') in ('lote', 'atividade') and getattr(estado, 'perdasAceitas', None) is not None:
                linha['perdas_aceitas'] = list(estado.perdasAceitas.get(linha.get('repo_id')) or [])
        return linhas

    ROTULOS = {1: 'EDGV Topo 2.0 0.20.0', 2: 'EDGV Topo 2.0 0.21.0', 3: 'EDGV Topo 2.0 0.22.0'}

    def modeloBase(m, c):
        if not estado.modeloServidor:
            return 404, {'message': 'Rota ausente no servidor falso.'}
        return 200, envelope({
            'base': dict({'repositorio_id': 9, 'repo_id': 'base-4', 'modelo_rev': estado.revBase,
                          'rotulo': ROTULOS.get(estado.revBase), 'digest': 'e' * 64},
                         # Fase 2 (P10): a lista das classes do modelo sem camada de subfase.
                         **({'classes_sem_camada': estado.classesBase}
                            if getattr(estado, 'classesBase', None) is not None else {})),
            'revisoes': [{'model_rev': n, 'label': ROTULOS.get(n)} for n in range(1, estado.revBase + 1)],
            'publicacoes': [dict({'id': 1, 'repositorio_id': 9, 'modelo_rev_de': 1, 'modelo_rev_para': 2,
                                  'rotulo_para': ROTULOS[2], 'simulacao': False, 'estado': 'publicada',
                                  'pedida_em': '2026-12-12T13:30:00Z'},
                                 # Fase 4 (SAP 3.66.0): `identidadePublicacao` é a `identidade` da linha.
                                 **({'identidade': estado.identidadePublicacao}
                                    if getattr(estado, 'identidadePublicacao', None) else {}))],
            'criador': {'rotulo': ROTULOS.get(estado.revBase), 'roteiro_arquivo': None, 'roteiro_sha256': None}})

    def atualizarModeloLote(m, c):
        # `POST /modelo/lote/:lote_id/atualizar` (gerente): 202 com a trilha.
        if not estado.modeloServidor:
            return 404, {'message': 'Rota ausente no servidor falso.'}
        c = c or {}
        if set(c) - {'dado_producao_id', 'simular', 'aceitar_perda'} or not isinstance(c.get('simular'), bool):
            return recusa(400, 'corpo fora do contrato')
        aceite = c.get('aceitar_perda')
        if aceite is not None and len(str((aceite or {}).get('motivo') or '').strip()) < 10:
            return recusa(400, 'O motivo do aceite precisa de pelo menos 10 caracteres.')
        novo = len(estado.atualizacoesModelo) + 1
        de, para = estado.revLote, estado.revBase
        # P12 (SAP 3.64.0): o lote atrasado com classes a receber sobe e depois as recebe.
        aReceber = list((getattr(estado, 'classesLote', None) or {}).get('classes_a_receber') or [])
        estado.atualizacoesModelo[novo] = {'corpo': c, 'leituras': 0, 'linha': {
            'id': novo, 'repositorio_id': 1, 'modelo_rev_de': de, 'modelo_rev_para': para, 'origem': 'gerente',
            'simulacao': c['simular'], 'perdas_nao_integradas': 0, 'estado': 'andamento', 'job_id': 'job-modelo-{0}'.format(novo),
            'erro': None, 'relatorio': None, 'etapa': 'subida', 'classes_pedidas': aReceber or None,
            'ampliacao': None, 'classes_recebidas': None}}
        return 202, envelope({'atualizacao_id': novo, 'job_id': 'job-modelo-{0}'.format(novo)}, 'Atualização do modelo do lote pedida')

    def receberClassesLote(m, c):
        # `POST /modelo/lote/:lote_id/receber_classes` (SAP 3.64.0, P12): o lote EM DIA
        # recebe as classes a receber; 202 com a trilha (`etapa` 'ampliacao').
        if not estado.modeloServidor:
            return 404, {'message': 'Rota ausente no servidor falso.'}
        c = c or {}
        if set(c) - {'dado_producao_id', 'simular'} or not isinstance(c.get('simular'), bool):
            return recusa(400, 'corpo fora do contrato')
        estado.recepcoesPedidas = getattr(estado, 'recepcoesPedidas', []) + [dict(c, lote_id=int(m.group(1)))]
        if estado.revLote < estado.revBase:
            return 409, {'version': '3.64.0', 'success': False, 'codigo': 'modelo_atrasado',
                         'message': 'O lote está atrás da base: use Atualizar modelo do lote.', 'dados': {}}
        aReceber = list((getattr(estado, 'classesLote', None) or {}).get('classes_a_receber') or [])
        if not aReceber:
            return 409, {'version': '3.64.0', 'success': False, 'codigo': 'nada_a_receber',
                         'message': 'O clone do lote já tem todas as classes: não há o que receber.'}
        novo = len(estado.atualizacoesModelo) + 1
        estado.atualizacoesModelo[novo] = {'corpo': c, 'leituras': 0, 'linha': {
            'id': novo, 'repositorio_id': 1, 'modelo_rev_de': estado.revLote, 'modelo_rev_para': estado.revLote,
            'origem': 'gerente', 'simulacao': c['simular'], 'perdas_nao_integradas': 0, 'estado': 'andamento',
            'job_id': 'job-extend-{0}'.format(novo), 'erro': None, 'relatorio': None, 'etapa': 'ampliacao',
            'classes_pedidas': aReceber, 'ampliacao': None, 'classes_recebidas': None}}
        return 202, envelope({'atualizacao_id': novo, 'job_id': 'job-extend-{0}'.format(novo), 'classes': aReceber},
                             'Recebimento das classes pedido')

    def ampliarNaLinha(linha, simular):
        # A ampliação do motor (`clone_extend`): `added` também na simulação; aplicada,
        # `classes_recebidas` e o lote deixa de ter classe a receber.
        pedidas = list(linha.get('classes_pedidas') or [])
        linha['ampliacao'] = {'added': pedidas, 'already': [], 'rows': 3, 'versions': 3, 'warnings': []}
        if not simular:
            linha['classes_recebidas'] = pedidas
            if getattr(estado, 'classesLote', None):
                estado.classesLote = dict(estado.classesLote, classes_a_receber=[])

    def atualizacaoModelo(m, c):
        registro = estado.atualizacoesModelo.get(int(m.group(1)))
        if registro is None:
            return recusa(404, 'Atualização não encontrada.')
        registro['leituras'] += 1
        linha = registro['linha']
        if linha['estado'] == 'andamento' and registro['leituras'] > estado.leiturasModelo and linha.get('etapa') == 'ampliacao':
            ampliarNaLinha(linha, registro['corpo']['simular'])
            linha['estado'] = 'simulada' if registro['corpo']['simular'] else 'atualizado'
            return 200, envelope(dict(linha))
        if linha['estado'] == 'andamento' and registro['leituras'] > estado.leiturasModelo:
            corpo = registro['corpo']
            naoIntegradas = (estado.perdasModelo if getattr(estado, 'perdasNaoIntegradas', None) is None
                             else estado.perdasNaoIntegradas)
            relatorio = {'from_rev': linha['modelo_rev_de'], 'to_rev': linha['modelo_rev_para'], 'phase': 1,
                         'dry_run': corpo['simular'],
                         # Fase 2: `mudancasModelo` troca a lista (campo e classe acrescentados).
                         'changes': list(getattr(estado, 'mudancasModelo', None) or [
                             {'kind': 'value_added', 'class': 'cobter_massa_dagua_a', 'field': 'tipo', 'destructive': False, 'step': None},
                             {'kind': 'label_changed', 'class': 'cobter_massa_dagua_a', 'field': 'tipo', 'destructive': False, 'step': None}]),
                         # Fase 3: a perda por classe (`perdasPorClasse`, que soma `perdasModelo`)
                         # e os passos do roteiro (`passosModelo`), como o relatório 3.3 do motor.
                         'steps': list(getattr(estado, 'passosModelo', None) or []),
                         # Rodada 2 (achado 3): `perdasNaoIntegradas` (None: todas) é o
                         # `unintegrated`, a única que pede aceite na subida de clone; o
                         # `accepted_loss` só se grava com ela (`upgrade_at` do motor), e
                         # `amostraModelo` é o `sample` (as linhas, com `unintegrated`).
                         # Rodada 3: `perdasNaoIntegradasPorClasse` é o `unintegrated_by_class`
                         # do motor (None: o motor de antes, sem a chave), e `avisosRegra` o
                         # `rules.warnings` (a forma do Rust, `{rule, class, field, code, message}`).
                         'losses': dict({'total': estado.perdasModelo, 'unintegrated': naoIntegradas,
                                         'by_class': dict(getattr(estado, 'perdasPorClasse', None) or {}),
                                         'sample': list(getattr(estado, 'amostraModelo', None) or [])},
                                        **({'unintegrated_by_class': dict(estado.perdasNaoIntegradasPorClasse)}
                                           if getattr(estado, 'perdasNaoIntegradasPorClasse', None) is not None else {})),
                         'rules': {'out_of_model': [], 'warnings': list(getattr(estado, 'avisosRegra', None) or [])},
                         'accepted_loss': ({'by': 'gerente.teste', 'reason': corpo['aceitar_perda']['motivo'].strip(),
                                            'at': '2026-12-13T05:20:00Z'} if corpo.get('aceitar_perda') and naoIntegradas else None),
                         'warnings': []}
            linha['relatorio'] = relatorio
            linha.update(perdaPartida(relatorio))
            linha['aceite_perda_motivo'] = corpo['aceitar_perda']['motivo'].strip() if corpo.get('aceitar_perda') and naoIntegradas else None
            if corpo['simular']:
                linha['estado'] = 'simulada'
            elif naoIntegradas and not corpo.get('aceitar_perda'):
                linha.update(estado='recusada', erro='A atualização perde valores e a perda não foi aceita [model_loss_unaccepted].')
            else:
                linha['estado'] = 'atualizado'
                estado.revLote = linha['modelo_rev_para']
                if linha.get('classes_pedidas'):
                    ampliarNaLinha(linha, False)
        return 200, envelope(dict(linha))

    def perdaPartida(relatorio):
        # `modelo.paraTela` com `perda.daSubida` do SAP 3.65.0 (rodada 2): a perda NÃO
        # integrada em `perdas`, `amostra` e `perdas_nao_integradas_medidas`, e a que veio
        # da base em `ja_aceita_na_base`, com quem a aceitou (`perdaBaseAceita`).
        perdas = relatorio.get('losses') or {}
        total, nao = perdas.get('total') or 0, perdas.get('unintegrated') or 0
        amostra = [{'classe': l['class'], 'geocodigo': l.get('dsg_id'), 'passo': l.get('step'), 'campo': l.get('field'),
                    'antes': l.get('before'), 'depois': l.get('after'), 'nao_integrada': bool(l.get('unintegrated'))}
                   for l in perdas.get('sample') or []]
        def porClasse(linhas):
            n = {}
            for l in linhas:
                n[l['classe']] = n.get(l['classe'], 0) + 1
            return [{'classe': c, 'total': n[c]} for c in sorted(n)]
        doMotor = [{'classe': c, 'total': n} for c, n in sorted((perdas.get('by_class') or {}).items())]
        proprias = [l for l in amostra if l['nao_integrada']]
        ja = [l for l in amostra if not l['nao_integrada']]
        integradas = max(0, total - nao)
        umLado = nao == 0 or integradas == 0
        # Rodada 3: com `unintegrated_by_class`, os dois por classe são exatos.
        exatas = perdas.get('unintegrated_by_class')
        if isinstance(exatas, dict):
            porNao = [{'classe': c, 'total': n} for c, n in sorted(exatas.items()) if n]
            porBase = [{'classe': p['classe'], 'total': p['total'] - (exatas.get(p['classe']) or 0)}
                       for p in doMotor if p['total'] - (exatas.get(p['classe']) or 0) > 0]
            parcial = False
        else:
            porNao = [] if nao == 0 else (doMotor if integradas == 0 else porClasse(proprias))
            porBase = [] if integradas == 0 else (doMotor if nao == 0 else porClasse(ja))
            parcial = (not umLado) and len(amostra) < total
        exige = getattr(estado, 'exigeAceite', None)
        regras = (relatorio.get('rules') or {}).get('warnings') or []
        return {
            'perdas': porNao,
            'amostra': proprias, 'perda_total': total, 'perdas_nao_integradas_medidas': nao,
            'por_classe_parcial': parcial,
            # `perda.exigeAceite` com `base: false` (`exigeAceite` troca a resposta no teste).
            'exige_aceite': (nao > 0) if exige is None else exige,
            'avisos_de_regra': [{'regra': w.get('rule'), 'classe': w.get('class'), 'campo': w.get('field'),
                                 'codigo': w.get('code'), 'mensagem': w.get('message')} if isinstance(w, dict) else
                                {'regra': None, 'classe': None, 'campo': None, 'codigo': None, 'mensagem': str(w)}
                                for w in regras],
            'ja_aceita_na_base': {'total': integradas,
                                  'perdas': porBase,
                                  'amostra': ja,
                                  'aceites': [dict(estado.perdaBaseAceita, total=integradas)]
                                  if integradas and getattr(estado, 'perdaBaseAceita', None) else []}}

    def modelosAtrasados(m, c):
        if not estado.modeloServidor:
            return 404, {'message': 'Rota ausente no servidor falso.'}
        return 200, envelope([l for l in modeloDasLinhas(repositorios(m, c)[1]['dados']) if l.get('modelo_atrasado')])

    def integracoesBase(m, c):
        # `portao.listarIntegracoes`: as mais novas primeiro.
        linhas = [{'id': 1, 'atividade_id': 901, 'lote_id': 10, 'lote_repositorio_id': 1,
                   'base_repositorio_id': 9, 'etapa': 'merge_aplicacao', 'estado': 'integrada',
                   'job_id': None, 'sessao_id': None, 'erro': None}]
        if estado.repositoriosComPendencia:
            linhas.insert(0, {'id': 2, 'atividade_id': 903, 'lote_id': 10, 'lote_repositorio_id': 1,
                              'base_repositorio_id': 9, 'etapa': 'merge_preparo', 'estado': 'conflito',
                              'job_id': None, 'sessao_id': 'sessao-int-2', 'erro': None})
        return 200, envelope(linhas, 'Integrações do lote na base retornadas')

    def bancoEdicao(m, c):
        # `bancoEdicao.criar` do servidor 3.61.0: 202 `{job_id, origem_id}`.
        # O Joi não conhece `produto` nem, desde a 3.61.0, `modelo`: o tipo
        # do banco sai do lote.
        for chave in ('produto', 'modelo'):
            if chave in (c or {}):
                return recusa(400, '"{0}" is not allowed'.format(chave))
        if estado.loteDuasBases and not (c or {}).get('dado_producao_id_extracao'):
            return recusa(400, 'As unidades de trabalho do lote 10 apontam 2 bases versionadas (4, 6): '
                               'informe dado_producao_id_extracao.')
        estado.criacoesBancoEdicao += 1
        jobId = JOB_BANCO_1 if estado.criacoesBancoEdicao == 1 else JOB_BANCO_2
        estado.leiturasBancoEdicao[jobId] = 0
        return 202, envelope({'job_id': jobId, 'origem_id': 20 + estado.criacoesBancoEdicao},
                             'Criação do banco de edição iniciada')

    def jobBancoEdicao(m, c):
        # A forma de `apresentar` em `banco_edicao.js`: `estado` da tarefa
        # (executando, concluido, falhou, cancelado), `estado_origem`, o
        # progresso PERCENTUAL pelo peso da etapa, as contagens por classe e a
        # perda que o conversor relatou.
        jobId = m.group(1)
        if jobId not in FIM_DO_JOB:
            return recusa(404, 'Tarefa de banco de edição não encontrada')
        fim = FIM_DO_JOB[jobId]
        n = estado.leiturasBancoEdicao.get(jobId, 99) + 1
        estado.leiturasBancoEdicao[jobId] = n
        contagens = [
            {'classe_origem': 'cobter_area_construida_a', 'classe_destino': 'cobter_area_construida_a',
             'n_origem': 120, 'n_destino': 118},
            {'classe_origem': 'elemnat_curva_nivel_l', 'classe_destino': 'elemnat_curva_nivel_l',
             'n_origem': 900, 'n_destino': 900},
        ]
        comum = {'job_id': jobId, 'nome': 'edicao_lote_10',
                 'modelo': MODELO_EDICAO, 'srid': 31982,
                 'lote_id': 10, 'mi': None, 'dado_producao_extracao_id': 4, 'avisos': [], 'erro': None,
                 'criado_em': '2026-12-03T22:00:00Z'}
        if n < 3:
            return 200, envelope(dict(comum, estado='executando', estado_origem='criando',
                                      progresso={'etapa': 'leitura' if n == 1 else 'conversao',
                                                 'feito': 30 if n == 1 else 60},
                                      log=['conversão em curso'], contagens=[], totais=None, perda=None,
                                      data_fim=None), 'Tarefa do banco de edição retornada')
        return 200, envelope(dict(comum, estado='concluido', estado_origem=fim,
                                  progresso={'etapa': 'fim', 'feito': 100},
                                  log=['conversão concluída'], contagens=contagens,
                                  totais={'molduras': 2, 'conversor': 1018},
                                  perda=PERDA if fim == 'com_perda' else None,
                                  data_fim='2026-12-03T22:10:00Z'), 'Tarefa do banco de edição retornada')

    def aceitarPerda(m, c):
        # A rota da decisão do chefe (03 DEZ 2026): `motivo` obrigatório; só a
        # origem 'com_perda'; a aceita fica 'pronta'.
        origemId = int(m.group(1))
        motivo = str((c or {}).get('motivo') or '').strip()
        if len(motivo) < 3 or set(c or {}) != {'motivo'}:
            return recusa(400, 'Informe o motivo para aceitar a perda.')
        origem = next((o for o in estado.origens if o['id'] == origemId), None)
        if origem is None:
            return recusa(404, 'Origem de importação não encontrada')
        if origem['estado'] != 'com_perda':
            return recusa(409, 'A origem de importação {0} está {1}, e não com perda.'.format(origemId, origem['estado']))
        origem['estado'] = 'pronta'
        return 200, envelope(None, 'Perda da origem de importação {0} aceita'.format(origemId))

    def excluirOrigem(m, c):
        origemId = int(m.group(1))
        if origemId == 7 and estado.baseImportada:
            return recusa(409, 'A origem 7 já tem base importada.')
        # `be.remover`: a linha fica, no estado 'removida' (o banco é mantido).
        for origem in estado.origens:
            if origem['id'] == origemId:
                origem['estado'] = 'removida'
        return 200, envelope(None, 'Origem de importação removida')

    def importarBase(m, c):
        if not (isinstance(c, dict) and c.get('origem_importacao_id')):
            return recusa(400, 'Informe a origem de importação.')
        origem = next((o for o in estado.origens if o['id'] == c['origem_importacao_id']), None)
        if origem is not None and origem['estado'] != 'pronta':
            return recusa(409, "A origem de importação {0} está '{1}', e só a origem 'pronta' vira base.".format(
                origem['id'], origem['estado']))
        estado.baseImportada = True
        estado.leiturasJob.pop('job-import-7', None)
        return 202, envelope({'repositorio': {'id': 50, 'papel': 'base', 'estado': 'vivo', 'repo_id': None,
                                              'job_id': 'job-import-7'},
                              'job_id': 'job-import-7'}, 'Criação da base pedida ao serviço de versionamento')

    CLIENTES = ('sap_fp', 'sap_fg', 'ferramentas_edicao')

    def atualizarVersaoQgis(m, c):
        # O schema do servidor: só `versao_minima`, no formato do CHECK.
        versao = (c or {}).get('versao_minima')
        if set(c or {}) != {'versao_minima'} or not re.match(r'^\d+(\.\d+){0,2}$', versao or ''):
            return recusa(400, 'A versão mínima precisa ser numérica, no formato 3, 3.22 ou 3.22.2')
        estado.versaoQgis = versao
        return 200, envelope(None, 'Versão mínima do QGIS atualizada com sucesso')

    def gravarPlugins(m, c):
        # A forma assumida da rota do agente S2: cada plugin com `cliente`.
        novos = (c or {}).get('plugins') or []
        if not novos or any(p.get('cliente') not in CLIENTES for p in novos):
            return recusa(400, 'Cada plugin precisa do cliente (sap_fp, sap_fg ou ferramentas_edicao).')
        proximo = max([p['id'] for p in estado.plugins] + [0]) + 1
        for i, p in enumerate(novos):
            estado.plugins.append(dict(p, id=proximo + i))
        return 201, envelope(None, 'Plugins gravados com sucesso')

    def atualizarPlugins(m, c):
        novos = (c or {}).get('plugins') or []
        if not novos or any(p.get('cliente') not in CLIENTES for p in novos):
            return recusa(400, 'Cada plugin precisa do cliente (sap_fp, sap_fg ou ferramentas_edicao).')
        porId = {p['id']: p for p in novos}
        estado.plugins = [dict(porId[p['id']]) if p['id'] in porId else p for p in estado.plugins]
        return 200, envelope(None, 'Plugins atualizados com sucesso')

    def apagarPlugins(m, c):
        ids = set((c or {}).get('plugins_ids') or [])
        estado.plugins = [p for p in estado.plugins if p['id'] not in ids]
        return 200, envelope(None, 'Plugins deletados com sucesso')

    def dadoProducao(m, c):
        return 200, envelope(DADO_PRODUCAO + ([DADO_IMPORTADO] if estado.baseImportada else [])
                             + ([SEGUNDA_BASE] if estado.segundaBase else []))

    G, P, U, D = 'GET', 'POST', 'PUT', 'DELETE'
    return servidor_falso_acompanhamento.rotas(estado) + [
        (G, r'/api/gerencia_producao/lote/(\d+)/versoes', lambda m, c: (200, envelope(
            VERSOES_LOTE.get(int(m.group(1)), []), 'Versões do lote retornadas'))),
        (G, r'/api/gerencia_producao/plugins', lambda m, c: (200, envelope(
            [dict(p) for p in estado.plugins], 'Plugins retornados com sucesso'))),
        (P, r'/api/gerencia_producao/plugins', gravarPlugins),
        (U, r'/api/gerencia_producao/plugins', atualizarPlugins),
        (D, r'/api/gerencia_producao/plugins', apagarPlugins),
        (G, r'/api/versionamento/integracoes_base', integracoesBase),
        (G, r'/api/versionamento/modelo/base/(\d+)', modeloBase),
        (P, r'/api/versionamento/modelo/lote/(\d+)/atualizar', atualizarModeloLote),
        (P, r'/api/versionamento/modelo/lote/(\d+)/receber_classes', receberClassesLote),
        (G, r'/api/versionamento/modelo/atualizacao/(\d+)', atualizacaoModelo),
        (G, r'/api/versionamento/modelo/atrasados', modelosAtrasados),
        (P, r'/api/versionamento/banco_edicao', bancoEdicao),
        (G, r'/api/versionamento/banco_edicao/job/([^/]+)', jobBancoEdicao),
        (G, r'/api/versionamento/origens_importacao', lambda m, c: (200, envelope(estado.origens))),
        (D, r'/api/versionamento/origens_importacao/(\d+)', excluirOrigem),
        (P, r'/api/versionamento/origens_importacao/(\d+)/aceitar_perda', aceitarPerda),
        (P, r'/api/versionamento/base', importarBase),
        (G, r'/api/producao/subfases', lambda m, c: (200, envelope(SUBFASES))),
        (G, r'/api/producao/linha_producao', lambda m, c: (200, envelope([
            # A forma do getLinhasProducao do servidor (producao/fluxo_ctrl.js).
            {'linha_producao_id': 1, 'linha_producao': 'Carta topográfica', 'linha_producao_abrev': 'CT',
             'descricao': 'Linha da fumaça', 'disponivel': True, 'subtipo_produto_id': 1,
             'subtipo_produto': 'Carta topográfica'},
        ]))),
        # "Abrir Atividade do Operador": o pacote da próxima atividade da pessoa.
        (G, r'/api/gerencia_producao/atividade/usuario/([^/]+)', lambda m, c: (200, pacote(79, 4, True))),
        (P, r'/api/versionamento/lote/(\d+)/integracao', lambda m, c: (201, envelope(
            {'atividade_id': 901, 'unidade_trabalho_id': 801, 'etapa_id': 701},
            'Atividade de integração do lote criada'))),

        (G, r'/api/versionamento/campo/atividades', listarCampo),
        (P, r'/api/versionamento/atividade/(\d+)/campo/retomar', retomarCampo),
        (G, r'/api/versionamento/atividade/(\d+)/campo', baixarCampo),
        (P, r'/api/versionamento/atividade/(\d+)/campo', subirCampo),
        (P, r'/api/versionamento/atividade/(\d+)/campo/cancelar', cancelarCampo),
        (P, r'/api/versionamento/atividade/(\d+)/campo/finalizar_com_servidor', finalizarComServidor),
        (P, r'/api/versionamento/atividade/(\d+)/concluir_merge_com_perda', concluirMergeComPerda),
        # Conflitos para o Gerente (obra F3 e F4): antes das rotas genéricas
        # da sessão, porque a primeira que casa responde.
        # Só por lote desde a 3.57.0 (as de bloco saíram do SAP).
        (G, r'/api/versionamento/(lote)/(\d+)/conflitos', lambda m, c: (200, envelope(
            conflitosDoNivel(m.group(1), int(m.group(2))), 'Conflitos retornados'))),
        (G, r'/api/versionamento/(lote)/(\d+)/exportar_conflitos', lambda m, c: _rotaExportar(estado, m)),
        (G, r'/api/versionamento/lote/(\d+)/presenca', lambda m, c: (200, envelope(
            PRESENCA_LOTE, 'Presença no lote retornada'))),
        # `conflitos.decisoes`: o histórico da sessão pendente e o `repo_id`
        # onde ela mora.
        # As rotas da sessão da atividade pelo SAP (3.56.0), que o "Devolver
        # campo" passa a usar: itens com o mesmo conteúdo do repasse, e o
        # revisado e o cursor, que o repasse recusa (só lê).
        (G, r'/api/versionamento/atividade/(\d+)/sessao/itens', lambda m, c: (
            lambda r: (r[0], envelope(r[1], 'Itens da sessão retornados')))(itensSessao(m, c))),
        (U, r'/api/versionamento/atividade/(\d+)/sessao/itens/([^/]+)/([^/]+)/revisao', lambda m, c: (200, envelope(
            {'review': dict(c or {}, by='gerente.teste'), 'class': m.group(2), 'dsg_id': m.group(3)},
            'Revisão gravada'))),
        (U, r'/api/versionamento/atividade/(\d+)/sessao/cursor', lambda m, c: (200, envelope(
            {'cursor': dict(c or {}, by='gerente.teste'), 'repo_id': 'lote-10'}, 'Cursor gravado'))),
        (G, r'/api/versionamento/atividade/(\d+)/sessao/decisoes', lambda m, c: (200, envelope(
            _comEstados(estado, dict(decisoesFalsas(), repo_id='lote-10')), 'Decisões da sessão retornadas'))),
        # Pelo repasse (`COM_NOME` de `repasse.js`): o nome nulo de quem o SAP
        # não conhece e a lista truncada pelo teto do serviço.
        (G, r'/api/versionamento/servico/repos/([^/]+)/sessions/([^/]+)/decisions', lambda m, c: (200,
            _comEstados(estado, decisoesFalsas(nome=None, truncada=True)))),
        (G, r'/api/versionamento/servico/repos/([^/]+)/features/([^/]+)/([^/]+)/decisions',
         lambda m, c: (200, _comEstados(estado, {
            'decisions': [dict(d, dataset=m.group(2), feature_id=m.group(3))
                          for d in decisoesFalsas()['decisions'][:1]], 'truncated': False}))),
        (G, r'/api/versionamento/servico/repos/(lote-10)/sessions/(sessao-velha-1)/items',
         lambda m, c: _itensDaSessaoVelha(estado)),
        # A sessão do merge da atividade 90 mora no lote, e não no clone: o
        # serviço não a acha na atividade, e quem procura tem de ir ao pai.
        (G, r'/api/versionamento/servico/repos/(atividade-90)/sessions/' + SESSAO_DA_ATIVIDADE + r'(/.*)?',
         lambda m, c: (404, {'error': 'Sessão não encontrada neste repositório.', 'code': 'not_found'})),
        (G, r'/api/versionamento/servico/repos/([^/]+)/status', statusRepo),
        (G, r'/api/versionamento/servico/repos/([^/]+)/sessions/([^/]+)', descreverSessao),
        (G, r'/api/versionamento/servico/repos/([^/]+)/sessions/([^/]+)/items', itensSessao),
        (P, r'/api/versionamento/servico/repos/([^/]+)/sessions/([^/]+)/resolve', resolverSessao),
        # Metadado de qualidade (2.10.0, SAP 3.62.0): formas dos Desvios da
        # frente SERVIDOR no contrato da obra de 2026-12-12.
        (G, r'/api/qualidade/dominios', lambda m, c: (200, envelope(DOMINIOS_QUALIDADE))),
        (G, r'/api/qualidade/regras_subfase', lambda m, c: (200, envelope(
            [dict(r) for r in getattr(estado, 'regrasQualidade', [])]))),
        (U, r'/api/qualidade/regras_subfase', lambda m, c: gravarRegrasQualidade(estado, c)),
        (G, r'/api/qualidade/insumo/(\d+)', lambda m, c: (200, envelope(
            dict({'id': int(m.group(1)), 'nome': 'Insumo {0}'.format(m.group(1))},
                 **getattr(estado, 'qualidadeInsumo', {}).get(int(m.group(1)), dict.fromkeys(CAMPOS_INSUMO)))))),
        (U, r'/api/qualidade/insumo/(\d+)', lambda m, c: gravarQualidadeInsumo(estado, int(m.group(1)), c)),
        (G, r'/api/qualidade/feicao/([^/]+)/([^/]+)', lambda m, c: (404, envelope(None, 'Feição desconhecida.'))),
        (P, r'/api/qualidade/gestos', lambda m, c: gravarGestosQualidade(estado, c)),
        (G, r'/api/producao/dado_producao', dadoProducao),
        (P, r'/api/producao/dado_producao', lambda m, c: (201, envelope(None, 'Dado de produção criado'))),
        (G, r'/api/producao/tipo_dado_producao', lambda m, c: (200, envelope([
            {'code': 1, 'nome': 'Não controlado'},
            {'code': 2, 'nome': 'PostGIS com controle de permissão'},
            {'code': 3, 'nome': 'PostGIS'},
            {'code': 4, 'nome': 'Base versionada'},
        ]))),
        (G, r'/api/producao/tipo_etapa', lambda m, c: (200, envelope([
            {'code': 1, 'nome': 'Execução'}, {'code': 2, 'nome': 'Revisão'},
            {'code': 3, 'nome': 'Correção'}, {'code': 4, 'nome': 'Revisão/Correção'},
            {'code': 5, 'nome': 'Revisão final'}, {'code': 6, 'nome': 'Integração'},
        ]))),
        # Padrão 4 FICTÍCIO: prova que a lista do "Criar Etapas Padrão" é a do
        # servidor, e não a fixa no plugin.
        (G, r'/api/producao/tipo_controle_qualidade', lambda m, c: (200, envelope([
            {'code': 1, 'nome': 'Sem controle de qualidade nas subfases'},
            {'code': 2, 'nome': 'Uma Revisão/Correção em todas as subfases'},
            {'code': 3, 'nome': 'Uma Revisão em todas as subfases'},
            {'code': 4, 'nome': 'Padrão de teste com Integração'},
        ]))),
        (G, r'/api/producao/status', lambda m, c: (200, envelope([
            {'code': 1, 'nome': 'Não iniciado'}, {'code': 2, 'nome': 'Em execução'},
            {'code': 3, 'nome': 'Concluído'}, {'code': 4, 'nome': 'Concluído parcialmente'},
            {'code': 5, 'nome': 'Pausado'},
        ]))),
        (G, r'/api/gerencia_producao/lotes', lambda m, c: (200, envelope([
            {'id': 10, 'nome': 'Lote 10', 'projeto': 'Projeto X', 'projeto_id': 1,
             'status_execucao_id': 2, 'ativo': True},
        ]))),
        # A prioridade do lote na fila e a habilitação por lote (SAP 3.57.0),
        # nas formas de `trabalhoCtrl.getPrioridadesLote` e
        # `gerenciaProducaoCtrl.getHabilitacaoLote`; a escrita valida o corpo
        # como o Joi do servidor (chave desconhecida ou tipo errado é 400).
        (G, r'/api/producao/prioridade_lote', lambda m, c: (200, envelope(
            prioridadesLote(estado), 'Prioridades dos lotes retornadas com sucesso'))),
        (U, r'/api/producao/prioridade_lote', lambda m, c: gravarPrioridades(estado, c)),
        (D, r'/api/producao/prioridade_lote', lambda m, c: apagarPrioridades(estado, c)),
        (G, r'/api/gerencia_producao/habilitacao_lote', lambda m, c: (200, envelope(
            habilitacoesLote(estado), 'Habilitações de lote retornadas com sucesso'))),
        (P, r'/api/gerencia_producao/habilitacao_lote', lambda m, c: criarHabilitacoes(estado, c)),
        (U, r'/api/gerencia_producao/habilitacao_lote', lambda m, c: atualizarHabilitacoes(estado, c)),
        (D, r'/api/gerencia_producao/habilitacao_lote', lambda m, c: apagarHabilitacoes(estado, c)),
        (P, r'/api/producao/lote/insumos', lambda m, c: associarInsumosLote(estado, c)),
        # O que "Associar Insumos ao Lote" lê para os combos.
        (G, r'/api/producao/grupo_insumo', lambda m, c: (200, envelope([
            {'id': 3, 'nome': 'Imagens do lote', 'disponivel': True},
        ]))),
        (G, r'/api/producao/tipo_estrategia_associacao', lambda m, c: (200, envelope([
            {'code': 1, 'nome': 'Centroide da unidade de trabalho contido no insumo'},
        ]))),
        (G, r'/api/producao/configuracao/camadas', lambda m, c: (200, envelope([
            {'id': 1, 'schema': 'edgv', 'nome': 'ja_importada_p'},
        ]))),
        (P, r'/api/producao/configuracao/camadas', lambda m, c: (201, envelope(None, 'Camadas importadas com sucesso'))),
        (G, r'/api/gerencia_producao/versao_qgis', lambda m, c: (200, envelope({'versao_minima': estado.versaoQgis}))),
        (U, r'/api/gerencia_producao/versao_qgis', atualizarVersaoQgis),
        (G, r'/api/gerencia_producao/plugin_path', lambda m, c: (200, envelope({'path': 'repositorio-ficticio'}))),
        (G, r'/api/gerencia_producao/habilitacao', lambda m, c: (200, envelope([
            {'id': 1, 'nome': 'Habilitação de teste'},
        ]))),
        (G, r'/api/gerencia_producao/habilitacao_usuario', lambda m, c: (200, envelope([
            {'id': 1, 'usuario_uuid': OPERADOR_HABILITADO, 'usuario': 'Sd Operador', 'habilitacao_id': 1},
        ]))),
        # A forma de `acompanhamentoCtrl.usuariosSemPerfil` do servidor.
        (G, r'/api/acompanhamento/usuarios_sem_perfil', lambda m, c: (200, envelope([
            {'usuario_id': 2, 'usuario_uuid': EXECUTOR_CAMPO, 'usuario': 'Cb Executor de Campo',
             'situacao': 'Usuário sem habilitação de lote'},
        ]))),
        # Máquina de estado (servidor desde a 3.38.0): pausar devolve `dados`
        # nulo (o clone passa para a pausada); reiniciar e voltar devolvem o
        # descarte do clone (`ciclo_atividade.descartarDasAtividades`). Aqui o
        # reinício falha no serviço e a volta descarta dois clones.
        (P, r'/api/gerencia_producao/atividade/pausar', lambda m, c: (201, envelope(
            None, 'Atividade pausada com sucesso'))),
        (P, r'/api/gerencia_producao/atividade/reiniciar', reiniciar),
        (D, r'/api/perigo/atividades/usuario/([^/]+)', soltarAtividades),
        (P, r'/api/gerencia_producao/atividade/voltar', lambda m, c: (201, envelope(
            {'versionamento': {'ok': True, 'descartados': 2}},
            'Atividade voltou para a etapa anterior com sucesso'))),
        (G, r'/api/gerencia_producao/atividade/(77)', lambda m, c: (200, pacote(77, 4, 77 in estado.iniciadas))),
        (G, r'/api/gerencia_producao/atividade/(78)', lambda m, c: (200, pacote(78, 2))),
        (U, r'/api/gerencia_producao/iniciar_modo_local', iniciarModoLocal),
        (U, r'/api/gerencia_producao/finalizar_modo_local', finalizarModoLocal),
        # Versionamento: ciclo (SAP) e repasse (serviço, sem envelope).
        (P, r'/api/versionamento/lote/(\d+)', lambda m, c: (202, envelope(
            {'job_id': 'job-lote-{0}'.format(m.group(1)),
             'repositorio': {'id': 1, 'repo_id': 'lote-{0}'.format(m.group(1)), 'estado': 'vivo'}},
            'Versionamento do lote iniciado'))),

        (G, r'/api/versionamento/repositorios', repositorios),
        (P, r'/api/versionamento/repositorio/(\d+)/descartar', lambda m, c: (201, envelope(
            None, 'Repositório descartado'))),
        (G, r'/api/versionamento/servico/repos', repos),
        (G, r'/api/versionamento/servico/repos/([^/]+)/datasets', lambda m, c: (200, {'datasets': [
            {'name': 'edgv.cobter_area_construida_a', 'fields': [], 'geometry_type': 'MultiPolygon', 'srid': 4674},
            {'name': 'edgv.elemnat_curva_nivel_l', 'fields': [], 'geometry_type': 'MultiLineString', 'srid': 4674},
            {'name': 'edgv.ja_importada_p', 'fields': [], 'geometry_type': 'MultiPoint', 'srid': 4674},
            # Fase 4 (2.14.0): `datasetsExtra` acrescenta classes (a aposentada vem com `retired`).
        ] + list(getattr(estado, 'datasetsExtra', None) or [])})),
        (G, r'/api/versionamento/servico/jobs/([^/]+)', job),
    ]


class Manipulador(BaseHTTPRequestHandler):
    estado = None
    tabela = None

    def log_message(self, *args):
        pass

    def _responder(self, metodo):
        partes = urlsplit(self.path)
        tamanho = int(self.headers.get('Content-Length') or 0)
        bruto = self.rfile.read(tamanho) if tamanho else b''
        tipo = (self.headers.get('Content-Type') or '').split(';')[0].strip().lower()
        if bruto and tipo and tipo != 'application/json':
            # Corpo binário (o arquivo de campo): registrado pelo tamanho e
            # pelo SHA-256, nunca inteiro no registro.
            corpo = {'binario': len(bruto), 'sha256': hashlib.sha256(bruto).hexdigest(),
                     'content_type': tipo}
            self.estado.ultimoBinario = bruto
        else:
            try:
                corpo = json.loads(bruto.decode('utf-8')) if bruto else None
            except ValueError:
                corpo = bruto.decode('utf-8', 'replace')
        if partes.path == '/__cenario':
            for chave, valor in (corpo or {}).items():
                setattr(self.estado, chave, valor)
            return self._enviar(200, {'ok': True})
        status, resposta, padrao, cabecalhos = None, None, False, None
        self.estado.pedido.query = partes.query
        self.estado.pedido.autorizacao = self.headers.get('authorization') or ''
        for m_, padraoRota, funcao in self.tabela:
            if m_ != metodo:
                continue
            achou = re.fullmatch(padraoRota, partes.path)
            if achou:
                saida = funcao(achou, corpo)
                status, resposta = saida[0], saida[1]
                cabecalhos = saida[2] if len(saida) > 2 else None
                break
        if status is None:
            padrao = True
            if metodo == 'GET':
                status, resposta = 200, envelope([])
            else:
                status, resposta = 201, envelope(None, 'ok (falso)')
        with self.estado.lock:
            self.estado.chamadas.append({
                'metodo': metodo, 'caminho': partes.path, 'query': partes.query,
                'corpo': corpo, 'status': status, 'padrao': padrao,
                'autorizacao': bool(self.headers.get('authorization')),
                'bearer': (self.headers.get('authorization') or '').startswith('Bearer '),
            })
        self._enviar(status, resposta, cabecalhos)

    def _enviar(self, status, resposta, cabecalhos=None):
        binario = isinstance(resposta, bytes)
        dados = resposta if binario else json.dumps(resposta).encode('utf-8')
        self.send_response(status)
        if not binario:
            self.send_header('Content-Type', 'application/json; charset=utf-8')
        for chave, valor in (cabecalhos or {}).items():
            self.send_header(chave, valor)
        self.send_header('Content-Length', str(len(dados)))
        self.end_headers()
        self.wfile.write(dados)

    def do_GET(self):
        self._responder('GET')

    def do_POST(self):
        self._responder('POST')

    def do_PUT(self):
        self._responder('PUT')

    def do_DELETE(self):
        self._responder('DELETE')


def iniciar():
    estado = Estado()
    manipulador = type('ManipuladorFalso', (Manipulador,), {
        'estado': estado, 'tabela': rotas(estado)
    })
    servidor = ThreadingHTTPServer(('127.0.0.1', 0), manipulador)
    linha = threading.Thread(target=servidor.serve_forever, daemon=True)
    linha.start()
    base = 'http://127.0.0.1:{0}'.format(servidor.server_address[1])
    return servidor, estado, base
