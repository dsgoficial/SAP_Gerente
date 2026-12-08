# -*- coding: utf-8 -*-
# Prova de que o conferidor REPROVA: pega o registro REAL de uma fumaça que
# passou, degrada cada eixo que o conferidor afirma medir (rota, método, corpo
# no Joi, query no Joi, `authorization`, lista do repasse, e as URLs do
# `sapHttp.py` lidas do fonte) e exige que cada degradação saia reprovada. Se
# alguma passar, o eixo é aprovado por omissão.
#
# Uso:
#   python provar_conferidor.py --fumaca <saida da fumaça que passou> --servidor <pasta server>

import argparse
import copy
import json
import os
import re
import subprocess
import sys
import tempfile

AQUI = os.path.dirname(os.path.abspath(__file__))


def achar(chamadas, metodo, prefixo):
    for c in chamadas:
        if c['metodo'] == metodo and c['caminho'].startswith(prefixo):
            return c
    raise SystemExit('o registro não tem {0} {1}: rode a fumaça atual'.format(metodo, prefixo))


def acharRe(chamadas, metodo, padrao):
    for c in chamadas:
        if c['metodo'] == metodo and re.fullmatch(padrao, c['caminho']):
            return c
    raise SystemExit('o registro não tem {0} {1}: rode a fumaça atual'.format(metodo, padrao))


def _degradacoesRetomar(chamadas):
    # O preparo do campo retomado (decisão do chefe de 2026-12-05): a lista e
    # a retomada passam pelo roteador e pelo Joi reais (`retomarCampo`).
    import copy as _copia
    retomar = acharRe(chamadas, 'POST', r'/api/versionamento/atividade/\d+/campo/retomar')
    lista = acharRe(chamadas, 'GET', r'/api/versionamento/campo/atividades')

    def com(base, **mudancas):
        c = _copia.deepcopy(base)
        c.update(mudancas)
        return c

    return [
        ('retomada com motivo curto', com(retomar, corpo={'motivo': 'ab'})),
        ('retomada com chave a mais', com(retomar, corpo={'motivo': 'o QGIS caiu', 'arquivo': 'x.gpkg'})),
        ('retomada por PUT', com(retomar, metodo='PUT')),
        ('retomada com atividade texto', com(retomar, caminho='/api/versionamento/atividade/abc/campo/retomar')),
        ('lista do campo por POST', com(lista, metodo='POST')),
    ]


def degradacoes(chamadas):
    lote = acharRe(chamadas, 'POST', r'/api/versionamento/lote/\d+')
    descarte = achar(chamadas, 'POST', '/api/versionamento/repositorio/')
    pausa = achar(chamadas, 'POST', '/api/gerencia_producao/atividade/pausar')
    repositorios = achar(chamadas, 'GET', '/api/versionamento/repositorios')
    datasets = achar(chamadas, 'GET', '/api/versionamento/servico/repos/')
    # Onda 2 (contrato 9.2).
    integracao = acharRe(chamadas, 'POST', r'/api/versionamento/lote/\d+/integracao')

    subir = acharRe(chamadas, 'POST', r'/api/versionamento/atividade/\d+/campo')
    baixar = acharRe(chamadas, 'GET', r'/api/versionamento/atividade/\d+/campo')
    finalizar = acharRe(chamadas, 'PUT', r'/api/gerencia_producao/finalizar_modo_local')
    finalizarServidor = acharRe(chamadas, 'POST', r'/api/versionamento/atividade/\d+/campo/finalizar_com_servidor')
    resolver = acharRe(chamadas, 'POST', r'/api/versionamento/servico/repos/[^/]+/sessions/[^/]+/resolve')
    # Camadas de acompanhamento (provedor `sapacompanhamento`, 2.5.0).
    catalogo = acharRe(chamadas, 'GET', r'/api/camadas_acompanhamento')
    feicoes = acharRe(chamadas, 'GET', r'/api/camadas_acompanhamento/[^/]+/feicoes')
    delta = acharRe(chamadas, 'GET', r'/api/camadas_acompanhamento/[^/]+/delta')
    # Preparo da base de edição (2.5.0, decisão do chefe de 2026-12-03).
    bancoEdicao = acharRe(chamadas, 'POST', r'/api/versionamento/banco_edicao')
    baseDeOrigem = acharRe(chamadas, 'POST', r'/api/versionamento/base')
    excluirOrigem = acharRe(chamadas, 'DELETE', r'/api/versionamento/origens_importacao/\d+')
    aceitarPerda = acharRe(chamadas, 'POST', r'/api/versionamento/origens_importacao/\d+/aceitar_perda')
    tarefaBanco = acharRe(chamadas, 'GET', r'/api/versionamento/banco_edicao/job/[^/]+')
    # Conflitos para o Gerente (obra F3 e F4, 2026-12-03).
    conflitosLote = acharRe(chamadas, 'GET', r'/api/versionamento/lote/\d+/conflitos')
    exportar = acharRe(chamadas, 'GET', r'/api/versionamento/lote/\d+/exportar_conflitos')
    presenca = acharRe(chamadas, 'GET', r'/api/versionamento/lote/\d+/presenca')
    # O lote no lugar do bloco (SAP 3.57.0, decisão do chefe de 2026-12-07).
    prioridades = acharRe(chamadas, 'GET', r'/api/producao/prioridade_lote')
    gravarPrioridade = acharRe(chamadas, 'PUT', r'/api/producao/prioridade_lote')
    apagarPrioridade = acharRe(chamadas, 'DELETE', r'/api/producao/prioridade_lote')
    criarHabilitacao = acharRe(chamadas, 'POST', r'/api/gerencia_producao/habilitacao_lote')
    editarHabilitacao = acharRe(chamadas, 'PUT', r'/api/gerencia_producao/habilitacao_lote')
    apagarHabilitacao = acharRe(chamadas, 'DELETE', r'/api/gerencia_producao/habilitacao_lote')
    insumosLote = acharRe(chamadas, 'POST', r'/api/producao/lote/insumos')
    decisoesAtividade = acharRe(chamadas, 'GET', r'/api/versionamento/atividade/\d+/sessao/decisoes')
    decisoesFeicao = acharRe(chamadas, 'GET',
                             r'/api/versionamento/servico/repos/[^/]+/features/[^/]+/[^/]+/decisions')
    decisoesSessao = acharRe(chamadas, 'GET', r'/api/versionamento/servico/repos/[^/]+/sessions/[^/]+/decisions')

    def com(base, **mudancas):
        c = copy.deepcopy(base)
        c.update(mudancas)
        return c

    return _degradacoesRetomar(chamadas) + [
        ('chave do corpo trocada (Joi estrito)', com(lote, corpo={'dado_producao': lote['corpo']['dado_producao_id']})),
        ('chave a mais no corpo', com(lote, corpo=dict(lote['corpo'], actor='x'))),
        ('motivo vazio no descarte', com(descarte, corpo={'motivo': ''})),
        ('método trocado', com(pausa, metodo='PUT')),
        ('caminho inexistente', com(pausa, caminho='/api/gerencia_producao/atividade/pausa')),
        ('query fora do Joi', com(repositorios, query='lote=10')),
        ('sem authorization', com(datasets, autorizacao=False)),
        ('rota do repasse fora da lista', com(datasets, metodo='POST', caminho='/api/versionamento/servico/repos/x/drop')),
        ('integração do lote sem subfase_id', com(integracao, corpo={'dado_producao_id': 4})),
        ('integração do lote com subfase_id texto', com(integracao, corpo={'subfase_id': '32'})),
        ('integração do lote com chave a mais', com(integracao, corpo=dict(integracao['corpo'], bloco_id=20))),
        # A rota do bloco saiu do servidor na 3.57.0: a 2.5.0 que a chamasse reprova.
        ('integração pela rota do bloco, que saiu', com(integracao, caminho='/api/versionamento/bloco/20/integracao')),
        ('clone pela rota do bloco, que saiu', com(lote, caminho='/api/versionamento/bloco/20', corpo=None)),
        ('campo devolvido como JSON', com(subir, corpo={'arquivo': 'atividade-77.gpkg'})),
        ('campo devolvido vazio', com(subir, corpo=None)),
        ('campo pela rota de arquivo do serviço', com(baixar, caminho='/api/versionamento/servico/repos/atividade-77/file')),
        ('finalizar modo local sem usuario_uuid', com(finalizar, corpo={
            k: v for k, v in finalizar['corpo'].items() if k != 'usuario_uuid'})),
        # O `finalizar_modo_local` não tem motivo, e o Joi estrito do servidor o
        # recusa: prova que a conferência pega a chave que o servidor não aceita.
        ('finalizar modo local com motivo, que a rota não tem', com(finalizar, corpo=dict(
            finalizar['corpo'], motivo='arquivo de campo devolvido perdido'))),
        ('finalizar modo local com o fim antes do início', com(finalizar, corpo=dict(
            finalizar['corpo'], data_inicio='2026-12-05T15:00:00Z', data_fim='2026-12-05T14:00:00Z'))),
        # "Finalizar com o que o servidor recebeu" (decisão do chefe de
        # 2026-12-05), a rota própria: cada eixo do Joi estrito dela, e a rota
        # que só existe no servidor da obra.
        ('finalizar com o servidor sem motivo', com(finalizarServidor, corpo={
            'usuario_uuid': finalizarServidor['corpo']['usuario_uuid']})),
        ('finalizar com o servidor com motivo só de espaços', com(finalizarServidor, corpo=dict(
            finalizarServidor['corpo'], motivo='   '))),
        ('finalizar com o servidor com uuid fora do v4', com(finalizarServidor, corpo=dict(
            finalizarServidor['corpo'], usuario_uuid='u-1'))),
        ('finalizar com o servidor com datas, que a rota não tem', com(finalizarServidor, corpo=dict(
            finalizarServidor['corpo'], data_fim='2026-12-05T15:00:00Z'))),
        ('finalizar com o servidor por PUT', com(finalizarServidor, metodo='PUT')),
        ('finalizar com o servidor com atividade texto', com(
            finalizarServidor, caminho='/api/versionamento/atividade/abc/campo/finalizar_com_servidor')),
        ('decisão de sessão por PUT', com(resolver, metodo='PUT')),
        ('catálogo com filtro fora do Joi', com(catalogo, query='lote=abc')),
        ('catálogo com o filtro do bloco, que saiu', com(catalogo, query='bloco=20')),
        ('feições com limite acima de 5000', com(feicoes, query='limite=6000')),
        ('feições com bbox invertido', com(feicoes, query='bbox=10,10,0,0')),
        ('delta sem cursor', com(delta, query='')),
        ('camada de acompanhamento com nome fora do padrão', com(
            feicoes, caminho='/api/camadas_acompanhamento/lote_x_subfase_1/feicoes')),
        ('banco de edição com modelo fora da lista', com(bancoEdicao, corpo=dict(bancoEdicao['corpo'], modelo='edgv_topo_14'))),
        # A EDGV Orto 3.0 deixou de existir (2026-12-07) e o campo `produto` era
        # do desenho descartado: o Joi do servidor recusa os dois.
        ('banco de edição com o modelo extinto da Orto 3.0', com(bancoEdicao, corpo=dict(bancoEdicao['corpo'], modelo='edgv_orto_30'))),
        ('banco de edição com campo produto', com(bancoEdicao, corpo=dict(bancoEdicao['corpo'], produto='carta_ortoimagem'))),
        ('banco de edição sem srid', com(bancoEdicao, corpo={
            k: v for k, v in bancoEdicao['corpo'].items() if k != 'srid'})),
        ('banco de edição com mi texto', com(bancoEdicao, corpo=dict(bancoEdicao['corpo'], mi='2965-2-NE'))),
        ('base de origem com chave a mais', com(baseDeOrigem, corpo=dict(baseDeOrigem['corpo'], srid=31982))),
        ('base de origem com id texto', com(baseDeOrigem, corpo=dict(baseDeOrigem['corpo'], origem_importacao_id='x'))),
        ('exclusão de origem com id texto', com(excluirOrigem, caminho='/api/versionamento/origens_importacao/abc')),
        ('banco de edição com SRID fora da faixa do servidor', com(bancoEdicao, corpo=dict(bancoEdicao['corpo'], srid=6210))),
        ('banco de edição com nome fora do padrão', com(bancoEdicao, corpo=dict(bancoEdicao['corpo'], nome='Edição 10'))),
        ('banco de edição com base de extração texto', com(bancoEdicao, corpo=dict(
            bancoEdicao['corpo'], dado_producao_id_extracao='4'))),
        ('tarefa do banco de edição com id que não é UUID', com(tarefaBanco, caminho='/api/versionamento/banco_edicao/job/banco-1')),
        ('aceitar perda sem motivo', com(aceitarPerda, corpo={})),
        ('aceitar perda com motivo vazio', com(aceitarPerda, corpo={'motivo': '  '})),
        ('aceitar perda por PUT', com(aceitarPerda, metodo='PUT')),
        ('conflitos num nível fora do contrato', com(conflitosLote, caminho='/api/versionamento/atividade/90/conflitos')),
        ('conflitos pela rota do bloco, que saiu', com(conflitosLote, caminho='/api/versionamento/bloco/20/conflitos')),
        # Só o Joi real (`loteParams`, `atividadeParams`) reprova estas duas:
        # provam que a conferência dos conflitos passa pelo Joi do servidor.
        ('conflitos do lote com id texto', com(conflitosLote, caminho='/api/versionamento/lote/abc/conflitos')),
        ('decisões da sessão com atividade texto', com(
            decisoesAtividade, caminho='/api/versionamento/atividade/abc/sessao/decisoes')),
        ('exportação dos conflitos sem formato', com(exportar, query='')),
        ('exportação dos conflitos em formato fora do contrato', com(exportar, query='formato=shp')),
        ('exportação dos conflitos com consulta a mais', com(exportar, query=exportar['query'] + '&tudo=1')),
        ('presença no lote por POST', com(presenca, metodo='POST')),
        ('presença pela rota do bloco, que saiu', com(presenca, caminho='/api/versionamento/bloco/20/presenca')),
        # O lote no lugar do bloco: cada eixo do Joi estrito das rotas novas,
        # e as rotas do bloco que a 2.5.0 chamava.
        ('prioridade dos lotes com status fora do Joi', com(prioridades, query='status=ativo')),
        ('prioridade do lote como texto', com(gravarPrioridade, corpo={
            'prioridades': [dict(gravarPrioridade['corpo']['prioridades'][0], prioridade='2')]})),
        ('prioridade do lote fora de 32 bits', com(gravarPrioridade, corpo={
            'prioridades': [dict(gravarPrioridade['corpo']['prioridades'][0], prioridade=2147483648)]})),
        ('prioridade do lote com chave a mais', com(gravarPrioridade, corpo={
            'prioridades': [dict(gravarPrioridade['corpo']['prioridades'][0], nome='Lote 11')]})),
        ('prioridade com lista vazia', com(gravarPrioridade, corpo={'prioridades': []})),
        ('prioridade do lote repetido', com(gravarPrioridade, corpo={
            'prioridades': gravarPrioridade['corpo']['prioridades'] * 2})),
        ('prioridade pela rota do bloco, que saiu', com(gravarPrioridade, caminho='/api/producao/bloco',
                                                        corpo={'bloco': [{'id': 20, 'prioridade': 1}]})),
        ('exclusão de prioridade sem lote', com(apagarPrioridade, corpo={'lote_ids': []})),
        ('exclusão de prioridade com id texto', com(apagarPrioridade, corpo={'lote_ids': ['10']})),
        ('habilitação com bloco_id no lugar do lote', com(criarHabilitacao, corpo={'habilitacao_lote': [{
            'usuario_uuid': criarHabilitacao['corpo']['habilitacao_lote'][0]['usuario_uuid'], 'bloco_id': 20}]})),
        ('habilitação com a mesma dupla duas vezes', com(criarHabilitacao, corpo={
            'habilitacao_lote': criarHabilitacao['corpo']['habilitacao_lote'] * 2})),
        ('habilitação com a chave antiga do corpo', com(criarHabilitacao, corpo={
            'habilitacao_bloco': criarHabilitacao['corpo']['habilitacao_lote']})),
        ('habilitação pela rota do bloco, que saiu', com(criarHabilitacao,
                                                         caminho='/api/gerencia_producao/habilitacao_bloco')),
        ('edição da habilitação sem id', com(editarHabilitacao, corpo={'habilitacao_lote': [{
            k: v for k, v in editarHabilitacao['corpo']['habilitacao_lote'][0].items() if k != 'id'}]})),
        ('exclusão da habilitação com a chave antiga', com(apagarHabilitacao, corpo={
            'habilitacao_bloco_ids': apagarHabilitacao['corpo']['habilitacao_lote_ids']})),
        ('insumos do lote sem lote_id', com(insumosLote, corpo={
            k: v for k, v in insumosLote['corpo'].items() if k != 'lote_id'})),
        ('insumos do lote com bloco_id', com(insumosLote, corpo=dict(
            {k: v for k, v in insumosLote['corpo'].items() if k != 'lote_id'}, bloco_id=20))),
        ('insumos pela rota do bloco, que saiu', com(insumosLote, caminho='/api/producao/bloco/insumos')),
        ('decisões da sessão da atividade por PUT', com(decisoesAtividade, metodo='PUT')),
        ('histórico da feição por DELETE no repasse', com(decisoesFeicao, metodo='DELETE')),
        ('histórico da sessão por POST no repasse', com(decisoesSessao, metodo='POST')),
    ]


SAP_HTTP = os.path.abspath(os.path.join(AQUI, '..', '..', 'modules', 'sap', 'api', 'sapHttp.py'))
CLIENTE_ACOMPANHAMENTO = os.path.abspath(os.path.join(AQUI, '..', '..', 'modules', 'acompanhamento', 'cliente.py'))

# Cada degradação do FONTE que a conferência das URLs tem de reprovar: (nome,
# arquivo degradado, texto acrescentado ao fim, marca que a saída tem de citar).
# As três últimas são o ponto cego da 2.4.x e da 2.5.0 sem esta correção: o
# endereço na linha de baixo da chamada, o caminho do repasse fora da lista e
# a rota do cliente do acompanhamento, que o extrator linha a linha não via.
DEGRADACOES_FONTE = [
    ('URL do sapHttp.py sem rota no servidor', 'sap', (
        '\n\n    def rotaQueNaoExiste(self):\n'
        "        return self._apiGet('gerencia_producao/rota_que_nao_existe')\n"), 'rota_que_nao_existe'),
    ('URL do sapHttp.py na linha de baixo da chamada', 'sap', (
        '\n\n    def rotaNaLinhaDeBaixo(self):\n'
        '        return self._apiPostEnvelope(\n'
        "            'gerencia_producao/rota_na_linha_de_baixo',\n"
        '            {}\n'
        '        )\n'), 'rota_na_linha_de_baixo'),
    ('caminho do repasse fora da lista do repasse', 'sap', (
        '\n\n    def repasseRecusado(self):\n'
        "        return self.httpPost(self._servicoUrl('repos/{0}/drop_repasse_recusado'.format(1)), {}, {})\n"),
     'drop_repasse_recusado'),
    ('rota do cliente do acompanhamento sem rota no servidor', 'acompanhamento', (
        '\n\ndef rotaQueNaoExiste(servidor, nome):\n'
        "    return pedir(servidor, caminhoDa(nome, '/rota_que_nao_existe_acomp'))\n"),
     'rota_que_nao_existe_acomp'),
    # Conflitos para o Gerente (obra F3 e F4): a exportação num nível que o
    # contrato não tem, montada como a do `exportarConflitos`.
    ('exportação dos conflitos em nível fora do contrato', 'sap', (
        '\n\n    def exportarDaAtividade(self):\n'
        '        return self._requestSemCaixa(\n'
        "            'get',\n"
        "            '{0}/versionamento/atividade/{1}/exportar_conflitos?formato=csv'.format(self.getServer(), 1),\n"
        '            stream=True\n'
        '        )\n'), 'atividade/1/exportar_conflitos'),
    # O bloco saiu do SAP 3.0 (3.57.0): a URL do bloco que a 2.5.0 montava.
    ('URL do bloco, que saiu do servidor', 'sap', (
        '\n\n    def getBlocks(self):\n'
        "        return self._apiGet('producao/bloco')\n"), 'producao/bloco'),
]


def provarFonte(servidor, nome, alvo, acrescimo, marca):
    """A conferência das URLs reprova a cópia degradada do fonte (sapHttp.py ou
    cliente.py do acompanhamento) e cita a URL degradada."""
    original = SAP_HTTP if alvo == 'sap' else CLIENTE_ACOMPANHAMENTO
    with open(original, encoding='utf-8') as f:
        fonte = f.read() + acrescimo
    pasta = tempfile.mkdtemp(prefix='provar_sap_http_')
    copia = os.path.join(pasta, os.path.basename(original))
    with open(copia, 'w', encoding='utf-8') as f:
        f.write(fonte)
    vazio = os.path.join(pasta, 'fumaca.json')
    with open(vazio, 'w', encoding='utf-8') as f:
        json.dump({'chamadas': []}, f)
    argumentos = ['--sap-http', copia] if alvo == 'sap' else ['--acompanhamento', copia]
    proc = subprocess.run(
        [sys.executable, os.path.join(AQUI, 'conferir_chamadas.py'), '--fumaca', vazio, '--servidor', servidor]
        + argumentos,
        capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=300
    )
    return proc.returncode != 0 and marca in proc.stdout


def conferir(chamadas, servidor, comSapHttp=False):
    pasta = tempfile.mkdtemp(prefix='provar_conferidor_')
    arquivo = os.path.join(pasta, 'fumaca.json')
    with open(arquivo, 'w', encoding='utf-8') as f:
        json.dump({'chamadas': chamadas}, f)
    proc = subprocess.run(
        [sys.executable, os.path.join(AQUI, 'conferir_chamadas.py'), '--fumaca', arquivo, '--servidor', servidor]
        + ([] if comSapHttp else ['--sem-sap-http']),
        capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=300
    )
    return proc.returncode, proc.stdout


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--fumaca', required=True)
    p.add_argument('--servidor', default=os.environ.get('SAP_SERVIDOR_DIR'))
    args = p.parse_args()
    with open(args.fumaca, encoding='utf-8') as f:
        chamadas = json.load(f)['chamadas']

    codigo, _ = conferir(chamadas, args.servidor, comSapHttp=True)
    if codigo != 0:
        sys.exit('o registro de base já reprova: a prova precisa partir de uma fumaça aprovada')
    print('base aprovada: {0} chamadas'.format(len(chamadas)))

    aprovadas = []
    for nome, chamada in degradacoes(chamadas):
        codigo, saida = conferir([chamada], args.servidor)
        linha = next((l for l in saida.splitlines() if l.startswith(('FALHA', 'ok'))), '')
        print('{0:6} {1}: {2}'.format('REPROVA' if codigo else 'PASSOU', nome, linha.strip()))
        if codigo == 0:
            aprovadas.append(nome)
    for nome, alvo, acrescimo, marca in DEGRADACOES_FONTE:
        reprovou = provarFonte(args.servidor, nome, alvo, acrescimo, marca)
        print('{0:6} {1}'.format('REPROVA' if reprovou else 'PASSOU', nome))
        if not reprovou:
            aprovadas.append(nome)
    if aprovadas:
        sys.exit('degradações que o conferidor deixou passar: {0}'.format(aprovadas))
    print('todas as degradações reprovadas')


if __name__ == '__main__':
    main()
