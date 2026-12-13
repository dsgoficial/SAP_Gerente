# Constantes do contrato do SAP 3.0 que o plugin inteiro usa. Módulo sem
# dependência nenhuma, para os widgets importarem sem puxar o cliente HTTP.
#
# O plugin fala SÓ com o SAP 3.0: sem alias e sem tradução de nome antigo,
# porque o validador do servidor é ESTRITO (chave desconhecida no corpo vira 400).

import json
import re

# dominio.tipo_status_execucao do SAP 3.0 (lote, projeto). "Encerrado" é
# 3 e 4; pausado (5) NÃO é encerrado. O "Previsto / Em Execução" (code 1 de
# dominio.status) do SAP 2.3.5 corresponde a tudo o que não está encerrado.
STATUS_NAO_INICIADO = 1
STATUS_EM_EXECUCAO = 2
STATUS_ENCERRADO = (3, 4)

# dominio.tipo_perfil do SAP 3.0, e o nome_abrev dos módulos na chave de `perfis`
# da resposta do login.
PERFIL_CONSULTA = 1
PERFIL_GERENTE = 3
MODULO_PRODUCAO = 'producao'
MODULO_ACERVO = 'acervo'

# Marca das funções cuja rota NÃO existe no SAP 3.0. O script de prova do porte
# conta as funções que chamam `naoDisponivel` como desabilitadas de propósito.
NAO_DISPONIVEL_SAP3 = 'Não disponível no SAP 3.0: {0}'


def naoDisponivel(motivo):
    raise Exception(NAO_DISPONIVEL_SAP3.format(motivo))


def emAndamento(item, chave='status_execucao_id'):
    return item.get(chave) not in STATUS_ENCERRADO


# No SAP 3.0 toda produção é BASE VERSIONADA (decisão do chefe, 2026-10-15): o
# tipo 4 de dominio.tipo_dado_producao é a base no serviço de versionamento, e
# `configuracao_producao` guarda o `repo_id` da BASE, sem servidor, porta nem
# credencial (contrato do versionamento, seção 4). Os tipos 1 a 3 (não
# controlado e PostGIS) saíram do SAP Gerente na 2.4.0: o plugin não cria, não
# edita, não lista nem opera dado deles. O cadastro não manda o tipo: o servidor
# grava o 4 e, desde 2026-12-05, recusa a chave `tipo_dado_producao_id` (o
# Gerente a mandava fixa, e ela ficava aceita por uma versão). A constante serve
# para ler a lista `GET /producao/dado_producao`, que continua trazendo o tipo.
TIPO_DADO_BASE_VERSIONADA = 4

# Pacote de campo da base versionada (contrato, seções 9.1, 9.2 e 9.4): no modo
# local do tipo 4 o Gerente baixa o clone da atividade em GeoPackage, que vai a
# campo com o pacote DENTRO (tabela `sap_campo`), e o devolve antes de
# `finalizar_modo_local`.
CODIGO_CAMPO_PENDENTE = 'campo_pendente'
CODIGO_CONFLITO = 'conflito_versionamento'
CODIGO_CAMPO_DIVERGIU = 'field_diverged'
CODIGO_CAMPO_ADULTERADO = 'field_tampered'
# O PREPARO DO CAMPO RETOMADO (decisão do chefe de 2026-12-05, contrato do
# versionamento, seção 15): o arquivo de campo desta ida já foi entregue, e
# outro só sai pela retomada (`campo_ja_entregue`); depois da retomada, o
# arquivo da exportação anterior é recusado na devolução (`campo_substituido`).
CODIGO_CAMPO_JA_ENTREGUE = 'campo_ja_entregue'
CODIGO_CAMPO_SUBSTITUIDO = 'campo_substituido'
# O clone vivo não está em campo e o servidor não tem arquivo devolvido desta
# ida (`campo.js` do servidor): o campo foi cancelado ("Cancelar campo"), ou a
# atividade não foi levada a campo. Com um arquivo já devolvido, a recusa de
# outro arquivo é `campo_ja_devolvido`, e o mesmo arquivo de novo é aceito como
# foi (contrato do versionamento, seção 15, decisão do chefe de 2026-12-05).
CODIGO_NAO_EM_CAMPO = 'nao_em_campo'
CODIGO_CAMPO_JA_DEVOLVIDO = 'campo_ja_devolvido'
# A atividade está em campo, e a operação descartaria o clone e o trabalho de
# campo que não voltou: reiniciar, pausar e soltar pela zona de perigo (seção
# 15). Nada foi feito; o gerente devolve o arquivo ou cancela o campo antes.
CODIGO_EM_CAMPO = 'em_campo'

# A ação que finaliza a atividade com o arquivo de campo que o servidor JÁ
# recebeu, sem arquivo na mão (decisão do chefe de 2026-12-05): o devolvido se
# perdeu ou foi alterado depois da devolução. Quem chama é
# `sapHttp.finishFieldWithServerCopy`; a tela é `widgets/finalizarCampoServidor.py`.
ACAO_FINALIZAR_COM_SERVIDOR = 'Finalizar com o que o servidor recebeu'
# As recusas da rota dela (`campo.finalizarComServidor` do servidor, contrato
# do versionamento, seção 15), além de `campo_pendente` e do conflito.
CODIGO_ATIVIDADE_FINALIZADA = 'atividade_finalizada'
CODIGO_NAO_FOI_A_CAMPO = 'nao_foi_a_campo'
CODIGO_CAMPO_NAO_DEVOLVIDO = 'campo_nao_devolvido'

# A ação que destrava a atividade presa no 409 `edicoes_depois_do_merge` do
# finaliza (2026-12-06): o serviço caiu entre o apply do merge no destino e o
# encerramento do clone, e o clone recebeu trabalho depois do merge. Quem
# chama é `sapHttp.concludeMergeWithLoss`; a tela é
# `widgets/concluirMergeComPerda.py`; a rota do servidor é `POST
# /versionamento/atividade/:id/concluir_merge_com_perda` (contrato do
# versionamento, seção 13.1), que guarda o trabalho posterior ao merge num
# arquivo de resgate do servidor antes de encerrar o clone.
ACAO_CONCLUIR_MERGE_COM_PERDA = 'Concluir merge com perda'
CODIGO_EDICOES_DEPOIS_DO_MERGE = 'edicoes_depois_do_merge'
# As recusas da rota dela, além de `campo_pendente`.
CODIGO_SEM_MERGE_PENDENTE = 'sem_merge_pendente'
CODIGO_ATIVIDADE_FORA_DE_EXECUCAO = 'atividade_fora_de_execucao'
CODIGO_INTEGRACAO_LOTE_PELO_PORTAO = 'integracao_lote_pelo_portao'
# A operação que continua no servidor (contrato do versionamento no SAP 3.0,
# seção 20; até 2026-12-06, `integracao_em_andamento`): a camada HTTP repete o
# pedido sozinha, com a barra de progresso (`modules/versionamento/andamento.py`,
# decisão do chefe de 2026-12-06). Só chega a quem chama quando o gerente para
# de esperar (`avisado`: a barra já avisou) ou quando a operação do 409 é outra.
# A recusa do serviço (a tarefa recusada, `dados.codigo_servico`) não se repete:
# é aviso com a frase dele.
CODIGO_OPERACAO_EM_ANDAMENTO = 'operacao_em_andamento'
CODIGO_RECUSA_VERSIONAMENTO = 'recusa_versionamento'
# A subida forçada do modelo do clone na finalização do campo perde edição não
# integrada (SAP 3.65.0): o gerente vê a medida e aceita com motivo, ou não aceita.
# `perda_nao_aceita` é do plugin (o gerente não aceitou: nada foi ao servidor), e
# sai como aviso, com a medida e a saída.
CODIGO_MODELO_COM_PERDA = 'modelo_com_perda'
CODIGO_PERDA_NAO_ACEITA = 'perda_nao_aceita'
# 409 do `POST /qualidade/gestos` (SAP 3.66.0, fase 4): a feição do gesto saiu do modelo sem
# sucessora única (retirada sem destino, cortada em partes); nenhum gesto é gravado.
CODIGO_GESTO_SEM_SUCESSORA = 'gesto_sem_sucessora'


def avisoDoVersionamento(erro, mostrarAviso):
    # True quando `erro` é o 409 de andamento ou a recusa do serviço, que não
    # são erro do plugin: o aviso sai por `mostrarAviso(titulo, texto)`, com a
    # frase do servidor, ou não sai quando a espera já avisou. False para o
    # resto, que quem chama mostra como sempre.
    if getattr(erro, 'codigo', None) not in (CODIGO_OPERACAO_EM_ANDAMENTO, CODIGO_RECUSA_VERSIONAMENTO,
                                             CODIGO_PERDA_NAO_ACEITA):
        return False
    if not getattr(erro, 'avisado', False):
        mostrarAviso('Aviso', getattr(erro, 'mensagem', None) or str(erro))
    return True

# O que fazer no SAP Gerente, acrescentado à frase do servidor no 409
# `em_campo` (a frase dele cita as rotas, e o gerente usa as ações do painel).
DICA_EM_CAMPO = (
    'No SAP Gerente: devolva o arquivo de campo em "Devolver campo"; se o trabalho de campo se '
    'perdeu (o notebook ou o arquivo se perdeu), use "Cancelar campo", que abandona o trabalho de '
    'campo não devolvido, e repita a operação depois.'
)


class ErroVersionamento(Exception):
    # Recusa de uma rota do versionamento com o que o plugin decide: o status
    # HTTP, o código estável (`codigo` do envelope do SAP ou `code` do serviço)
    # e os `dados` (no conflito: `sessao_id`, `repo_id`, `conflitos`).
    def __init__(self, mensagem, status=None, codigo=None, dados=None, avisado=False):
        super(ErroVersionamento, self).__init__(mensagem)
        self.mensagem = mensagem
        self.status = status
        self.codigo = codigo
        self.dados = dados if isinstance(dados, dict) else {}
        # `avisado`: a espera do andamento já mostrou o aviso (o gerente parou
        # de esperar); quem chama não mostra outra caixa.
        self.avisado = avisado


def codigoDaRecusa(corpo):
    # O SAP põe o código da recusa em `codigo` (AppError); o serviço, em `code`
    # (ou `error_code`). A rota pode repassar o corpo do serviço dentro de
    # `dados`: o código é procurado nos dois níveis.
    if not isinstance(corpo, dict):
        return None
    dados = corpo.get('dados') if isinstance(corpo.get('dados'), dict) else {}
    for fonte in (corpo, dados):
        for chave in ('codigo', 'code', 'error_code'):
            if isinstance(fonte.get(chave), str) and fonte.get(chave):
                return fonte[chave]
    return None


def mensagemErroCampo(erro):
    # O texto que o gerente lê para cada recusa do fluxo de campo.
    codigo = getattr(erro, 'codigo', None)
    servidor = getattr(erro, 'mensagem', None) or str(erro)
    if codigo == CODIGO_CAMPO_SUBSTITUIDO:
        return (
            'Este arquivo de campo foi SUBSTITUÍDO (campo_substituido): o preparo do campo desta '
            'atividade foi retomado e um arquivo novo foi gerado depois dele, e só o arquivo gerado por '
            'último volta ao servidor. Nada mudou no servidor; devolva o arquivo novo.\n{0}'
        ).format(servidor)
    if codigo == CODIGO_CAMPO_JA_ENTREGUE:
        return (
            'O arquivo de campo desta atividade já foi entregue (campo_ja_entregue). Se ele não chegou à '
            'pasta, use "Atividades em campo" e "Retomar preparo": o arquivo entregue antes deixa de valer, '
            'e o novo nasce com identidade nova.\n{0}'
        ).format(servidor)
    if codigo == CODIGO_CAMPO_DIVERGIU:
        return (
            'O clone da atividade no servidor recebeu gravações depois que o arquivo de campo '
            'foi baixado (field_diverged), e o arquivo não pode substituí-lo. Nada mudou no '
            'servidor: o clone ficou intocado e a atividade continua em modo local.\n{0}'
        ).format(servidor)
    if codigo == CODIGO_CAMPO_ADULTERADO:
        return (
            'As permissões gravadas no arquivo de campo não são as do clone no servidor '
            '(field_tampered): o arquivo foi alterado fora do SAP Operador. Nada mudou no '
            'servidor e a atividade continua em modo local.\n{0}'
        ).format(servidor)
    if codigo == CODIGO_CAMPO_PENDENTE:
        return (
            'O servidor ainda não recebeu o arquivo de campo desta atividade (campo_pendente), '
            'e por isso não a finaliza. A atividade continua em modo local.\n{0}'
        ).format(servidor)
    if codigo == CODIGO_CONFLITO:
        dados = getattr(erro, 'dados', None) or {}
        return (
            '{0}\nO arquivo de campo já está no servidor e a atividade continua em modo local: '
            'resolva os conflitos da sessão {1} (repositório {2}) e use "Devolver campo" de novo.'
        ).format(servidor, dados.get('sessao_id'), dados.get('repo_id'))
    if codigo == CODIGO_CAMPO_JA_DEVOLVIDO:
        return (
            'O servidor já recebeu OUTRO arquivo de campo desta atividade, e o primeiro devolvido '
            'vale (campo_ja_devolvido): este arquivo não foi aceito, e nada foi finalizado. Para '
            'finalizar com o que o servidor já tem, use "Devolver campo" com o arquivo que foi '
            'devolvido, ou, se ele se perdeu ou foi alterado, "{1}"; o que só existe neste arquivo '
            'não entra.\n{0}'
        ).format(servidor, ACAO_FINALIZAR_COM_SERVIDOR)
    if codigo == CODIGO_EM_CAMPO:
        return mensagemEmCampo(servidor)
    return servidor


def mensagemEmCampo(servidor):
    # O 409 `em_campo` (reiniciar, pausar, soltar em campo): a frase do
    # servidor, que diz que nada foi feito, e o caminho pelas ações do painel.
    return '{0}\n\n{1}'.format(servidor, DICA_EM_CAMPO)


def versionamentoDoPacote(pacote):
    # A seção `versionamento` do pacote da atividade. O servidor a põe em
    # `dados.atividade.versionamento` (`ciclo_atividade.completarPacote`); o
    # contrato (seção 5) a descreve em `dados.versionamento`. Vale a que vier.
    dados = (pacote or {}).get('dados') or {}
    atividade = dados.get('atividade') or {}
    for fonte in (atividade, dados):
        if isinstance(fonte.get('versionamento'), dict):
            return fonte['versionamento']
    return None


def nomeArquivoCampo(contentDisposition, repoId):
    # O nome do arquivo de campo: o de `Content-Disposition` (o serviço manda
    # `<repo_id>.gpkg`), ou `<repo_id>.gpkg`. Só o nome, sem caminho, e só com
    # caracteres seguros: ele vai para o pacote e volta para montar o caminho.
    nome = None
    for parte in (contentDisposition or '').split(';'):
        chave, _, valor = parte.strip().partition('=')
        if chave.lower() == 'filename' and valor:
            nome = valor.strip().strip('"')
    if not nome:
        nome = '{0}.gpkg'.format(repoId or 'campo')
    nome = nome.replace('\\', '/').split('/')[-1]
    nome = ''.join(c if (c.isalnum() or c in '-_.') else '_' for c in nome).lstrip('.')
    if not nome.lower().endswith('.gpkg'):
        nome = nome + '.gpkg'
    return nome


def pacoteParaCampo(pacote, arquivo):
    # A cópia do pacote que vai para a tabela `sap_campo` do GeoPackage de campo
    # (contrato em `modules/versionamento/sapcampo.py`), SEM segredo: o arquivo
    # viaja. `user` e `password` saem por garantia (o `getActivityDataById`
    # deixou de pô-los no pacote na 2.5.0). Sem banco local desde a 2.5.0,
    # não há `local_db`. O FME saiu do SAP 3.0 (2026-10-14), e o servidor deixou
    # de mandar a chave `fme` em 2026-12-05; ela sai daqui também se vier de um
    # servidor anterior. Os insumos não vão a campo.
    # A seção `versionamento` leva o nome do arquivo baixado e NÃO leva o
    # SHA-256, que mede o arquivo com esta tabela dentro e mora ao lado dele.
    copia = json.loads(json.dumps(pacote))
    for chave in ('user', 'password', 'local_db'):
        copia.pop(chave, None)
    dados = copia.get('dados') if isinstance(copia.get('dados'), dict) else {}
    dados.pop('login_info', None)
    atividade = dados.get('atividade') if isinstance(dados.get('atividade'), dict) else {}
    atividade.pop('fme', None)
    atividade.pop('insumos', None)
    versionamento = versionamentoDoPacote(copia)
    if versionamento is not None:
        versionamento['arquivo'] = arquivo
        for chave in ('sha256', 'enviado_sha256', 'enviado_repo_id', 'enviado_seq', 'enviado_divergente'):
            versionamento.pop(chave, None)
    return copia

# Estados finais de uma tarefa do serviço de versionamento (`GET /jobs/:id`).
JOB_TERMINAIS = ('succeeded', 'failed', 'cancelled', 'interrupted')


def ehBaseVersionada(item):
    return item.get('tipo_dado_producao_id') == TIPO_DADO_BASE_VERSIONADA


def basesVersionadas(dados):
    # Só as linhas da base versionada de `GET /producao/dado_producao`: o
    # servidor 3.37.0 ainda devolve as linhas antigas dos tipos 1 a 3.
    return [d for d in (dados or []) if ehBaseVersionada(d)]


def rotuloDadoProducao(item):
    # O rótulo da base versionada nos combos: o tipo e o `repo_id`
    # (`configuracao_producao`), quando o servidor o devolve.
    ident = item.get('id')
    repo = item.get('repo_id') or item.get('configuracao_producao')
    tipo = item.get('tipo_dado_producao') or 'Base versionada'
    if repo:
        return '{0}: {1} (dado de produção {2})'.format(tipo, repo, ident)
    return '{0} (dado de produção {1})'.format(tipo, ident)


def pacoteEhBaseVersionada(pacote):
    # O pacote da atividade (`GET /gerencia_producao/atividade/:id`) da base
    # versionada traz `versionamento` e não traz `configuracao_producao`.
    dados = (pacote or {}).get('dados') or {}
    atividade = dados.get('atividade') or {}
    if dados.get('versionamento') or atividade.get('versionamento'):
        return True
    dado = atividade.get('dado_producao') or {}
    return dado.get('tipo_dado_producao_id') == TIPO_DADO_BASE_VERSIONADA


def _descarteDaResposta(resposta):
    dados = (resposta or {}).get('dados')
    versionamento = dados.get('versionamento') if isinstance(dados, dict) else None
    return versionamento if isinstance(versionamento, dict) else None


def mensagemComDescarte(resposta):
    # Reiniciar e voltar descartam o clone vivo das atividades encerradas
    # DEPOIS do commit, e devolvem `dados.versionamento {ok, descartados,
    # falhas, providencia}` (`ciclo_atividade.descartarDasAtividades` do
    # servidor, desde a 3.38.0; pausar devolve `dados` nulo, porque o clone
    # passa para a pausada). `ok: false` diz que a operação valeu, mas o clone
    # ficou vivo no serviço: nada disso pode virar "sucesso" calado. A
    # `revogacao` do banco de produção saiu do servidor na 3.38.0.
    if not resposta:
        return None
    partes = [resposta.get('message') or 'Executado.']
    descarte = _descarteDaResposta(resposta)
    if descarte:
        if descarte.get('ok'):
            partes.append(
                'Clone do versionamento descartado em {0} atividade(s).'.format(
                    descarte.get('descartados', 0)
                )
            )
        else:
            falhas = descarte.get('falhas') or []
            emAndamento = descarte.get('em_andamento') or []
            if falhas or not emAndamento:
                partes.append(
                    'ATENÇÃO: o descarte do clone do versionamento FALHOU '
                    '(descartados: {0}).'.format(descarte.get('descartados', 0))
                )
            for falha in falhas:
                partes.append('Atividade {0} (repositório {1}): {2}'.format(
                    falha.get('atividade_id'), falha.get('repositorio_id'), falha.get('mensagem')
                ))
            if emAndamento:
                # O descarte que segue no serviço (servidor, obra retomável 3)
                # não falhou: o clone continua vivo até o descarte repetido.
                partes.append(
                    'O descarte do clone continua no serviço de versionamento em {0} atividade(s) ({1}). '
                    'O clone segue vivo até o descarte terminar: repita pelo "Descartar" do repositório em '
                    '"Acompanhar Versionamento", que confere a mesma tarefa.'.format(
                        len(emAndamento),
                        ', '.join('atividade {0}, repositório {1}'.format(
                            e.get('atividade_id'), e.get('repositorio_id')) for e in emAndamento))
                )
            if descarte.get('providencia') and falhas:
                partes.append(descarte['providencia'])
    return '\n'.join(partes)


def descartesEmAndamento(resposta):
    # Os descartes de clone que seguem no serviço depois de reiniciar ou voltar
    # (`dados.versionamento.em_andamento`, obra retomável 3): `[{repositorio_id,
    # atividade_id, ...}]`. O gerente os repete pelo descarte do repositório.
    descarte = _descarteDaResposta(resposta)
    lista = (descarte or {}).get('em_andamento') or []
    return [e for e in lista if isinstance(e, dict) and e.get('repositorio_id') is not None]


def semDescartesConcluidos(resposta, concluidos):
    # A resposta com os descartes `concluidos` (ids de repositório) tirados do
    # `em_andamento` e somados aos `descartados`; sem falha nem andamento que
    # sobre, `ok` volta a ser verdadeiro.
    if not concluidos:
        return resposta
    novo = json.loads(json.dumps(resposta))
    descarte = _descarteDaResposta(novo)
    if not descarte:
        return novo
    restantes = [e for e in descarte.get('em_andamento') or [] if e.get('repositorio_id') not in concluidos]
    descarte['em_andamento'] = restantes
    descarte['descartados'] = (descarte.get('descartados') or 0) + len(concluidos)
    if not restantes and not (descarte.get('falhas') or []):
        descarte['ok'] = True
    return novo


def descarteFalhou(resposta):
    descarte = _descarteDaResposta(resposta)
    return bool(descarte) and not descarte.get('ok')


def jobIdDaResposta(resposta):
    # `POST /api/versionamento/lote/:id` responde 202 com o `job_id` (seção 5
    # do contrato). O envelope do SAP põe a carga em `dados`.
    if not resposta:
        return None
    dados = resposta.get('dados')
    for fonte in (dados if isinstance(dados, dict) else {}, resposta):
        if fonte.get('job_id'):
            return fonte['job_id']
        repositorio = fonte.get('repositorio')
        if isinstance(repositorio, dict) and repositorio.get('job_id'):
            return repositorio['job_id']
    return None


def resumoJob(job):
    # Uma linha legível de uma tarefa. Aceita a tarefa do serviço (`state`,
    # `progress`, `error`, de `GET /servico/jobs/:id`) e o resumo que o SAP põe
    # em cada linha de `GET /versionamento/repositorios` (`tarefa: {id, estado,
    # progresso, erro}`). `progress` é `{completed, phase}`, e `completed` é
    # contagem, não porcentagem (`Progress::report` do dsg-service).
    if not job:
        return ''
    estado = job.get('state') or job.get('estado') or '?'
    progresso = job.get('progress') or job.get('progresso')
    erro = job.get('error') or job.get('erro')
    texto = estado
    if isinstance(progresso, dict) and progresso.get('phase'):
        texto = '{0}: {1} ({2}{3})'.format(estado, progresso['phase'], progresso.get('completed', 0),
                                           '%' if progresso.get('percentual') else '')
    if erro:
        texto = '{0} - {1}'.format(texto, erro)
    return texto


def datasetParaCamada(nome):
    # O importador EDGV nomeia o dataset `schema.tabela` (dsg-import,
    # `ClassPlan.name`); a camada do SAP é o par (schema, nome).
    if '.' in nome:
        schema, tabela = nome.split('.', 1)
        return {'schema': schema, 'nome': tabela}
    return {'schema': '', 'nome': nome}


# --- Acompanhar Versionamento: pendência -------------------------------------
#
# A integração do lote na base (`versionamento.integracao_base`, portão da
# 3.40.0) aberta ou malsucedida, a sessão de conflito aberta num repositório
# (`sessao_id`) e a tarefa que falhou são o que pede a mão do gerente.
INTEGRACAO_PENDENTE = ('andamento', 'conflito', 'recusada', 'falhou')


def integracaoDoLote(integracoes, repositorioId):
    # A integração mais nova cujo repositório do lote é este (a rota devolve as
    # mais novas primeiro, mas a ordem é refeita pelo id).
    doLote = [i for i in (integracoes or []) if i.get('lote_repositorio_id') == repositorioId]
    return max(doLote, key=lambda i: i.get('id') or 0) if doLote else None


def resumoIntegracao(integracao):
    if not integracao:
        return ''
    texto = '{0} ({1})'.format(integracao.get('estado') or '?', integracao.get('etapa') or '?')
    if integracao.get('sessao_id'):
        texto = '{0}, sessão {1}'.format(texto, integracao['sessao_id'])
    if integracao.get('erro'):
        texto = '{0} - {1}'.format(texto, integracao['erro'])
    return texto


def repositorioComPendencia(repo, integracao=None):
    if repo.get('sessao_id'):
        return True
    tarefa = repo.get('tarefa')
    if isinstance(tarefa, dict) and tarefa.get('erro'):
        return True
    return bool(integracao) and integracao.get('estado') in INTEGRACAO_PENDENTE


# --- Plugins exigidos no login, por cliente ----------------------------------
#
# Os plugins exigidos no login são POR CLIENTE (decisão do chefe, 2026-12-03):
# o SAP Operador (`sap_fp`), o SAP Gerente (`sap_fg`, este plugin, desde a
# decisão do chefe de 2026-12-05) e o Ferramentas de Edição
# (`ferramentas_edicao`), os nomes de cliente do login
# (`CLIENTES_COM_GATE` em `login/login_schema.js`). Cada linha de
# `GET /gerencia_producao/plugins` traz `cliente`; a linha sem ele é do
# `sap_fp`, que era o único cliente travado pela versão até a 3.56.0.
CLIENTES_PLUGIN = (
    ('SAP Operador', 'sap_fp'),
    ('SAP Gerente', 'sap_fg'),
    ('Ferramentas de Edição', 'ferramentas_edicao'),
)
CLIENTE_PLUGIN_PADRAO = 'sap_fp'

# --- O gerente que se tranca fora (decisão do chefe, 2026-12-05) -------------
#
# O SAP 3.0 cobra do SAP Gerente a lista do `sap_fg` e o QGIS mínimo. Gravar
# aqui um piso acima do que está aberto NESTA máquina recusa o próximo login
# deste Gerente: o gerente se tranca fora do QGIS. A gravação pede confirmação
# explícita, e a correção, depois, é pela tela web do SAP, que não depende do
# QGIS (`TELA_DAS_VERSOES_MINIMAS` em `login/login_ctrl.js`).
CLIENTE_DO_GERENTE = 'sap_fg'
PLUGIN_DO_GERENTE = 'SAP_Gerente'
TELA_WEB_VERSOES_MINIMAS = 'Produção > Versões mínimas (#/producao/versoes_minimas)'


def _partesVersao(texto):
    # Como o `semver.coerce` do servidor: a primeira sequência numérica de até
    # três partes ('3.22.2-Białowieża' é 3.22.2; '4.2' é 4.2.0).
    achado = re.search(r'(\d+)(?:\.(\d+))?(?:\.(\d+))?', texto or '')
    if not achado:
        return None
    return tuple(int(parte or 0) for parte in achado.groups())


def versaoAbaixoDoPiso(atual, piso):
    # Como o `versaoAtende` do login: sem piso legível não há o que cobrar, e a
    # versão ilegível (ou ausente) conta como ABAIXO, que é o lado seguro.
    minimo = _partesVersao(piso)
    if minimo is None:
        return False
    versao = _partesVersao(atual)
    return versao is None or versao < minimo


def avisoPisoDoGerente(nome, versaoMinima, versoesInstaladas):
    # O piso de um plugin do `sap_fg` acima da versão dele aberta aqui (ou o
    # plugin que nem está habilitado aqui). Devolve o texto da confirmação, ou
    # None quando o piso não tranca este Gerente.
    instalada = (versoesInstaladas or {}).get(nome)
    if not versaoAbaixoDoPiso(instalada, versaoMinima):
        return None
    aberta = (
        'a versão aberta nesta máquina é a {0}'.format(instalada) if instalada
        else 'o plugin não está habilitado nesta máquina'
    )
    return (
        'O piso de {0} {1} na lista do SAP Gerente fica acima do que este SAP Gerente tem ({2}). '
        'Ao gravar, o próximo login deste SAP Gerente é recusado: você pode se trancar fora do QGIS.\n\n'
        'A correção, depois, é pelo navegador, na interface web do SAP: {3}.\n\n'
        'Gravar mesmo assim?'
    ).format(nome, versaoMinima, aberta, TELA_WEB_VERSOES_MINIMAS)


def avisoQgisMinimo(versaoMinima, versaoQgis):
    # O QGIS mínimo acima do QGIS em uso: o SAP Gerente também é cobrado por ele.
    if not versaoAbaixoDoPiso(versaoQgis, versaoMinima):
        return None
    return (
        'O QGIS mínimo {0} fica acima do QGIS em uso nesta máquina ({1}). O SAP Gerente também é '
        'cobrado pelo QGIS mínimo: ao gravar, o próximo login deste SAP Gerente é recusado, e você pode '
        'se trancar fora do QGIS.\n\n'
        'A correção, depois, é pelo navegador, na interface web do SAP: {2}.\n\n'
        'Gravar mesmo assim?'
    ).format(versaoMinima, versaoQgis or 'desconhecido', TELA_WEB_VERSOES_MINIMAS)


def clienteDoPlugin(plugin):
    return (plugin or {}).get('cliente') or CLIENTE_PLUGIN_PADRAO


def pluginsDoCliente(plugins, cliente):
    return [p for p in (plugins or []) if clienteDoPlugin(p) == cliente]


# --- Preparo da base de edição (decisão do chefe, 2026-12-03) ----------------
#
# O banco de edição é UTM, SIRGAS 2000, no fuso das folhas: uma base de edição
# por lote. O fuso sai do INOM da folha (`SF-22-...`: hemisfério S, fuso 22).
# Os códigos EPSG foram lidos do `proj.db` do QGIS 4.2.1 (03 DEZ 2026): não há
# fórmula única, porque 23N e 24N (6210, 6211) e 26S (5396) fogem da série.
# O modelo é sempre a EDGV Topo 2.0 (a EDGV Orto 3.0 deixou de existir em
# 2026-12-07), e desde o SAP 3.61.0 (decisão do chefe, 2026-12-12) o tipo do
# banco sai do LOTE: o servidor aplica o mapa de corte da carta ortoimagem ao
# lote de Carta Ortoimagem. O corpo do POST não leva `modelo`, que o servidor
# recusa, e `modelo` nas respostas é sempre `edgv_topo_20`.
TEXTO_TIPO_BANCO_EDICAO = (
    'Modelo: EDGV Topo 2.0. O tipo de carta sai do lote: o lote de Carta Ortoimagem '
    'recebe o corte do produto, e o de Carta Topográfica, a extração inteira.'
)
SIRGAS_UTM = {
    ('N', 11): 31965, ('N', 12): 31966, ('N', 13): 31967, ('N', 14): 31968,
    ('N', 15): 31969, ('N', 16): 31970, ('N', 17): 31971, ('N', 18): 31972,
    ('N', 19): 31973, ('N', 20): 31974, ('N', 21): 31975, ('N', 22): 31976,
    ('N', 23): 6210, ('N', 24): 6211,
    ('S', 17): 31977, ('S', 18): 31978, ('S', 19): 31979, ('S', 20): 31980,
    ('S', 21): 31981, ('S', 22): 31982, ('S', 23): 31983, ('S', 24): 31984,
    ('S', 25): 31985, ('S', 26): 5396,
}
# A faixa que o servidor aceita no banco de edição (`criarBancoEdicao` do
# `versionamento_schema.js`, 3.56.0): 31965 a 31985. Os fusos 23N, 24N e 26S
# (6210, 6211, 5396) ficam fora dela, e o diálogo não os oferece.
SRID_EDICAO_MIN, SRID_EDICAO_MAX = 31965, 31985
SIRGAS_UTM_EDICAO = {f: s for f, s in SIRGAS_UTM.items() if SRID_EDICAO_MIN <= s <= SRID_EDICAO_MAX}
# O nome do banco no servidor de edição (o CHECK `origem_importacao_nome`):
# minúsculas, dígitos e sublinhado, começando por letra, 3 a 63 caracteres.
NOME_BANCO_EDICAO = re.compile(r'^[a-z][a-z0-9_]{2,62}$')


def fusoDoInom(inom):
    # (hemisfério, fuso) do INOM, ou None quando o texto não é um INOM.
    achou = re.match(r'^\s*([NS])[A-Z]-(\d{1,2})\b', str(inom or '').upper())
    if not achou:
        return None
    return achou.group(1), int(achou.group(2))


def rotuloFuso(fuso):
    return '{0}{1}'.format(fuso[1], fuso[0])


def sridDoFuso(fuso):
    return SIRGAS_UTM.get(fuso) if fuso else None


def sugestaoSrid(inoms):
    # `(srid, fusos)`: o SRID quando todas as folhas caem num fuso só, e a
    # lista ordenada dos fusos vistos (o que não é INOM fica de fora).
    fusos = sorted({f for f in (fusoDoInom(i) for i in inoms) if f}, key=lambda f: (f[0], f[1]))
    srid = sridDoFuso(fusos[0]) if len(fusos) == 1 else None
    return srid, fusos


# A tarefa do banco de edição (`GET /api/versionamento/banco_edicao/job/:id`)
# fala português e é do SAP, não do serviço. O acompanhamento a traz para a
# forma da tarefa do serviço (`state`, `progress`, `error`), que o
# `AcompanhadorJob` já entende, e guarda a resposta original em `_bruto`.
_ESTADOS_JOB = {
    'succeeded': ('concluido', 'concluida', 'sucesso', 'succeeded', 'finalizado', 'finalizada', 'pronto', 'ok'),
    'failed': ('falhou', 'falha', 'erro', 'failed', 'error'),
    'cancelled': ('cancelado', 'cancelada', 'cancelled', 'canceled'),
    'interrupted': ('interrompido', 'interrompida', 'interrupted'),
}


def _semAcento(texto):
    import unicodedata
    return ''.join(c for c in unicodedata.normalize('NFD', str(texto or '')) if unicodedata.category(c) != 'Mn')


def jobBancoEdicao(job):
    if not isinstance(job, dict):
        return job
    estado = _semAcento(job.get('estado') or job.get('state') or '').strip().lower()
    state = 'running'
    for chave, nomes in _ESTADOS_JOB.items():
        if estado in nomes:
            state = chave
    progresso = job.get('progresso', job.get('progress'))
    if isinstance(progresso, dict):
        # `feito` é PERCENTUAL, de 0 a 100, pelo peso da etapa (`progressoDe`
        # de `banco_edicao.js`): `percentual` faz o resumo escrever o `%`.
        progress = {
            'phase': progresso.get('etapa') or progresso.get('fase') or progresso.get('phase') or estado,
            'completed': progresso.get('feito', progresso.get('feitas', progresso.get('completed', progresso.get('atual', 0)))),
            'percentual': 'feito' in progresso
        }
    elif isinstance(progresso, (int, float)):
        progress = {'phase': job.get('etapa') or estado, 'completed': progresso}
    else:
        progress = {'phase': job.get('etapa') or estado, 'completed': 0} if (job.get('etapa') or estado) else None
    return {
        'id': job.get('id') or job.get('job_id'),
        'state': state,
        'progress': progress,
        'error': job.get('erro') or job.get('error'),
        '_bruto': job,
    }


def _numero(item, *chaves):
    for chave in chaves:
        if chave in item and item[chave] is not None:
            return item[chave]
    return None


def contagensBancoEdicao(job):
    # As contagens por classe, da origem (extração) ao destino (banco de
    # edição): lista de `(classe de origem, classe de destino, n na origem, n
    # no destino)`. Aceita a lista de linhas ou o mapa por classe.
    bruto = (job or {}).get('_bruto', job) or {}
    contagens = bruto.get('contagens') or bruto.get('contagem') or []
    linhas = []
    if isinstance(contagens, dict):
        for classe, valor in contagens.items():
            valor = valor if isinstance(valor, dict) else {'destino': valor}
            linhas.append((classe, valor.get('classe_destino') or classe,
                           _numero(valor, 'n_origem', 'origem', 'quantidade_origem'),
                           _numero(valor, 'n_destino', 'destino', 'quantidade_destino')))
        return linhas
    for item in contagens:
        if not isinstance(item, dict):
            continue
        origem = item.get('classe_origem') or item.get('origem_classe') or item.get('classe')
        destino = item.get('classe_destino') or item.get('destino_classe') or origem
        if isinstance(item.get('origem'), str) and not origem:
            origem = item['origem']
        if isinstance(item.get('destino'), str):
            destino = item['destino']
        nOrigem = _numero(item, 'n_origem', 'quantidade_origem', 'feicoes_origem')
        nDestino = _numero(item, 'n_destino', 'quantidade_destino', 'feicoes_destino')
        if nOrigem is None and isinstance(item.get('origem'), (int, float)):
            nOrigem = item['origem']
        if nDestino is None and isinstance(item.get('destino'), (int, float)):
            nDestino = item['destino']
        linhas.append((origem, destino, nOrigem, nDestino))
    return linhas


# O estado da ORIGEM de importação (`estado_origem` na tarefa, `estado` na
# lista): só a 'pronta' vira base. A 'com_perda' (decisão do chefe,
# 2026-12-03) é o banco em que o conversor relatou perda: não se importa até um
# gerente aceitar a perda com motivo
# (`POST /origens_importacao/:id/aceitar_perda`), e `POST /base` com ela dá 409.
ORIGEM_IMPORTAVEL = 'pronta'
ORIGEM_COM_PERDA = 'com_perda'
ORIGEM_REMOVIDA = 'removida'


def origemComPerdaPendente(origem):
    return (origem or {}).get('estado') == ORIGEM_COM_PERDA


def estadoOrigemDoJob(job):
    bruto = (job or {}).get('_bruto', job) or {}
    return bruto.get('estado_origem')


def _itensDaPerda(valor):
    # As partes do relatório vêm do conversor (`resumoDaPerda` de
    # `banco_edicao.js`): mapa por classe ou tabela, com contagem ou detalhe.
    if isinstance(valor, dict):
        return ['{0}: {1}'.format(k, v if not isinstance(v, (dict, list)) else _json(v)) for k, v in sorted(valor.items())]
    if isinstance(valor, list):
        return [str(v) if not isinstance(v, (dict, list)) else _json(v) for v in valor]
    return [str(valor)] if valor else []


def _json(valor):
    import json
    return json.dumps(valor, ensure_ascii=False, sort_keys=True)


def resumoPerda(perda):
    # O relatório de perda do conversor, por classe, em texto: classes sem
    # mapeamento, tabelas com escrita incompleta, feições descartadas por
    # filtro, o número de erros e a amostra deles.
    if not isinstance(perda, dict) or not perda:
        return ''
    linhas = []
    for chave, titulo in (('classes_sem_mapeamento', 'Classes sem mapeamento'),
                          ('escrita_incompleta', 'Escrita incompleta'),
                          ('descartadas_por_filtro', 'Descartadas por filtro')):
        itens = _itensDaPerda(perda.get(chave))
        if itens:
            linhas.append('{0}:'.format(titulo))
            linhas.extend('  ' + i for i in itens)
    if perda.get('erros'):
        linhas.append('Erros do conversor: {0}'.format(perda['erros']))
        for erro in perda.get('amostra') or []:
            if isinstance(erro, dict):
                linhas.append('  {0} ({1}): {2}'.format(erro.get('classe') or '?', erro.get('tipo') or '?',
                                                       erro.get('mensagem') or ''))
    return '\n'.join(linhas)


# --- Conflitos do versionamento para o Gerente (obra F3 e F4, 2026-12-03) ----
#
# O Gerente não resolve o conflito do operador: vê, destrava e audita. As rotas
# são do SAP (`GET /versionamento/lote/:id/conflitos`,
# `.../exportar_conflitos?formato=`, `lote/:id/presenca`,
# `atividade/:id/sessao/decisoes`) e do repasse (itens e decisões da sessão,
# decisões da feição). Datas chegam em ISO UTC e se mostram no horário de
# Brasília. As formas abaixo aceitam as chaves em português do SAP e as do
# serviço, porque as rotas do servidor nascem em paralelo (contrato da obra).

# A sessão parada há mais que isto é o que trava a integração (plano "SAP 3.0:
# conflitos", seção "O Gerente"): a linha sai destacada.
IDADE_ALERTA_DIAS = 2

# Brasília não tem horário de verão desde 2019: UTC-3 fixo, sem depender do
# `tzdata`, que o Python do QGIS no Windows não traz.
_BRASILIA = None


def _fusoBrasilia():
    global _BRASILIA
    if _BRASILIA is None:
        from datetime import timedelta, timezone
        _BRASILIA = timezone(timedelta(hours=-3), 'BRT')
    return _BRASILIA


def instanteUtc(texto):
    # `datetime` com fuso de um ISO 8601 (com `Z`, com deslocamento, ou sem
    # nenhum, lido como UTC), ou None.
    from datetime import datetime, timezone
    if not texto:
        return None
    if isinstance(texto, datetime):
        instante = texto
    else:
        bruto = str(texto).strip().replace(' ', 'T', 1)
        if bruto.endswith(('Z', 'z')):
            bruto = bruto[:-1] + '+00:00'
        # Frações com mais de seis casas (o PostgreSQL e o Rust mandam até nove).
        bruto = re.sub(r'(\.\d{6})\d+', r'\1', bruto)
        try:
            instante = datetime.fromisoformat(bruto)
        except ValueError:
            return None
    if instante.tzinfo is None:
        instante = instante.replace(tzinfo=timezone.utc)
    return instante


def horaBrasilia(texto):
    # 'dd/mm/aaaa hh:mm' no horário de Brasília, ou '' quando não há data.
    instante = instanteUtc(texto)
    if instante is None:
        return '' if not texto else str(texto)
    return instante.astimezone(_fusoBrasilia()).strftime('%d/%m/%Y %H:%M')


def idadeDias(texto, agora=None):
    from datetime import datetime, timezone
    instante = instanteUtc(texto)
    if instante is None:
        return None
    agora = agora or datetime.now(timezone.utc)
    return max((agora - instante).total_seconds(), 0) / 86400.0


def rotuloIdade(dias):
    if dias is None:
        return ''
    horas = int(round(dias * 24))
    if horas < 24:
        return '{0} h'.format(horas)
    return '{0} d {1} h'.format(horas // 24, horas % 24)


# Os tipos de conflito do serviço (`versionamento/docs/contrato-sap.md` do
# `controle_acervo`, "tipos de conflito"): o `kind` de cada conflito, ou o
# `reason` até o primeiro ':'. A chave crua aparece só quando o tipo é novo.
TIPOS_CONFLITO = {
    'concurrent_update': 'edição concorrente do mesmo campo',
    'concurrent_insert': 'inclusão concorrente',
    'delete_update': 'exclusão contra edição',
    'concurrent_geometry_update': 'geometria concorrente',
    'point_position_conflict': 'posição do ponto em conflito',
    'overlapping_segment_edits': 'edições sobrepostas no mesmo trecho',
    'geometry_type_conflict': 'tipo de geometria em conflito',
    'concurrent_hole_insert': 'furo incluído nos dois lados',
    'hole_delete_update': 'furo excluído contra furo editado',
    'no_common_anchor': 'sem vértice comum para compor a geometria',
    'ambiguous_orientation': 'orientação ambígua',
    'deprecate_update': 'depreciação contra edição',
    'deprecate_delete': 'depreciação contra exclusão',
    'concurrent_deprecation': 'depreciação concorrente',
    'parent_left_selection': 'feição saiu da seleção do clone (edição do pai)',
    'merge_left_selection': 'feição saiu da seleção do clone (composição)',
    'direction_reversed': 'sentido da linha invertido',
    'direction_conflict': 'sentido da linha em conflito',
    'direction_unverifiable': 'sentido da linha não comprovado',
    'invalid_input_geometry': 'geometria inválida num dos lados',
    'invalid_result_geometry': 'geometria inválida no resultado',
    'invalid_result_precision': 'precisão inválida no resultado',
    'core_error': 'falha do núcleo de merge',
}


def tipoDoConflito(conflito):
    # O `kind` do serviço, ou o `reason` até o primeiro ':' (como o
    # `tipoDe` de `conflitos.js` do servidor).
    if isinstance(conflito, dict):
        return conflito.get('kind') or str(conflito.get('reason') or '').split(':')[0] or 'desconhecido'
    return str(conflito or '').split(':')[0] or 'desconhecido'


def rotuloTipoConflito(chave):
    chave = str(chave or '')
    return TIPOS_CONFLITO.get(chave) or TIPOS_CONFLITO.get(chave.split(':')[0]) or chave or '(sem tipo)'


def nomeOperador(item):
    # O nome que o SAP conhece (`operador_nome` no resumo, `operador` na
    # presença); quando ele é nulo (login que o SAP não conhece), o login.
    item = item or {}
    for chave in ('operador_nome', 'operador', 'operador_login'):
        if item.get(chave) not in (None, ''):
            return str(item[chave])
    return ''


def _n(valor):
    try:
        return int(valor or 0)
    except (TypeError, ValueError):
        return 0


def _somarPorRotulo(mapa):
    # `{tipo: n}` do servidor vira `{rótulo: n}`; dois tipos sem rótulo
    # próprio não se confundem, porque o rótulo de fallback é a chave crua.
    somado = {}
    for tipo, n in (mapa or {}).items():
        rotulo = rotuloTipoConflito(tipo)
        somado[rotulo] = somado.get(rotulo, 0) + _n(n)
    return somado


def resumoConflitos(dados, agora=None):
    # `GET /versionamento/lote/:id/conflitos` (`conflitos.resumo` do
    # servidor, por lote desde a 3.57.0): `{lote_id, total_conflitos, por_tipo,
    # por_operador, sessao_mais_velha_em, sessoes: [{sessao_id, repo_id,
    # atividade_id, operador_nome, operador_login, aberta_em, conflitos,
    # por_tipo, truncado}]}`. Na forma da tela: `total`, `por_tipo`
    # [(rótulo, n)], `por_operador` [(nome, sessões, conflitos)],
    # `mais_velha` (dias), `truncadas` e `sessoes`, cada uma com `idade` em
    # dias e `parada` (acima de IDADE_ALERTA_DIAS), da mais velha para a mais
    # nova.
    dados = dados if isinstance(dados, dict) else {}
    sessoes = []
    for bruta in dados.get('sessoes') or []:
        if not isinstance(bruta, dict):
            continue
        idade = idadeDias(bruta.get('aberta_em'), agora)
        sessoes.append(dict(
            bruta,
            operador_rotulo=nomeOperador(bruta) or 'desconhecido',
            idade=idade,
            parada=idade is not None and idade > IDADE_ALERTA_DIAS,
            conflitos=_n(bruta.get('conflitos')),
            tipos=sorted(_somarPorRotulo(bruta.get('por_tipo')).items(), key=lambda t: (-t[1], t[0])),
        ))
    sessoes.sort(key=lambda s: (s['idade'] is None, -(s['idade'] or 0)))

    # `por_operador` do servidor é `{nome (ou login): conflitos}`; as sessões
    # de cada um se contam na lista.
    sessoesPorOperador = {}
    for sessao in sessoes:
        sessoesPorOperador[sessao['operador_rotulo']] = sessoesPorOperador.get(sessao['operador_rotulo'], 0) + 1
    porOperador = [(nome, sessoesPorOperador.get(nome, 0), _n(n))
                   for nome, n in (dados.get('por_operador') or {}).items()]
    porOperador.sort(key=lambda o: (-o[2], str(o[0])))

    maisVelha = idadeDias(dados.get('sessao_mais_velha_em'), agora)
    return {
        'total': _n(dados.get('total_conflitos')),
        'por_tipo': sorted(_somarPorRotulo(dados.get('por_tipo')).items(), key=lambda t: (-t[1], t[0])),
        'por_operador': porOperador,
        'mais_velha': maisVelha,
        'truncadas': [s['sessao_id'] for s in sessoes if s.get('truncado')],
        'sessoes': sessoes,
    }


# O histórico de decisões (append-only no serviço, `decision_brief` de
# `service/src/sync_ops.rs`): `{decisions: [{id, session_id, dataset,
# feature_id, actor, nome, at, reason, outcome, result_kind, renumbered,
# conflicts, revision, received_from}], truncated}`. `nome` vem do SAP (nulo
# quando ele não conhece o login). `result_kind`: o lado que ficou, a feição
# ausente, um estado editado (ou um lado que o repositório já não guarda) ou
# "ficar com as duas" (decisão do chefe de 2026-12-03, `renumbered {from, to}`).
ESCOLHAS_DECISAO = {
    'ours': 'Manter a edição do destino',
    'theirs': 'Manter a edição da origem',
    'absent': 'Feição ausente (exclusão)',
    'state': 'Resultado editado',
    'both': 'Ficar com as duas',
}


def decisoesDaResposta(corpo):
    # `(decisões, truncada)`. A rota da atividade responde nulo quando não há
    # sessão pendente.
    if not isinstance(corpo, dict):
        return [], False
    decisoes = [d for d in (corpo.get('decisions') or []) if isinstance(d, dict)]
    return decisoes, bool(corpo.get('truncated'))


def linhaDecisao(decisao):
    d = decisao or {}
    tipo = d.get('result_kind')
    renumerada = d.get('renumbered')
    textoRenumerada = ''
    if isinstance(renumerada, dict) and (renumerada.get('from') or renumerada.get('to')):
        textoRenumerada = '{0} -> {1}'.format(renumerada.get('from') or '?', renumerada.get('to') or '?')
    return {
        'classe': d.get('dataset') or '',
        'feicao': d.get('feature_id') or '',
        'quem': str(d.get('nome') or d.get('actor') or ''),
        'quando': horaBrasilia(d.get('at')),
        'escolha': ESCOLHAS_DECISAO.get(str(tipo), str(tipo or '')),
        'justificativa': d.get('reason') or '',
        'renumerada': textoRenumerada,
        'tipos': ', '.join(sorted({rotuloTipoConflito(tipoDoConflito(c)) for c in d.get('conflicts') or []})),
        'sessao': d.get('session_id') or '',
    }


def rotuloLadoDaEdicao(meta, lado):
    # Rótulo que não inverte: o lado pelo papel no merge, com o autor e a data
    # do salvamento que o produziu (`ours_meta`/`theirs_meta` do item da
    # sessão; o SAP põe `nome` ao lado do `actor`, nulo quando não conhece o
    # login, e aí vale o login).
    papel = {'ours': 'destino', 'theirs': 'origem'}.get(lado, lado)
    if not isinstance(meta, dict) or not (meta.get('nome') or meta.get('actor') or meta.get('at')):
        return 'Edição {0} {1}'.format('do' if papel == 'destino' else 'da', papel)
    quem = meta.get('nome') or meta.get('actor') or 'autor não informado'
    quando = horaBrasilia(meta.get('at'))
    return 'Edição de {0} em {1} ({2})'.format(quem, quando, papel) if quando else \
        'Edição de {0} ({1})'.format(quem, papel)


FORMATOS_EXPORTACAO_CONFLITOS = ('geojson', 'csv')
