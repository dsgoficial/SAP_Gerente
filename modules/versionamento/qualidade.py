"""Consulta por feição, gestos do operador e corpos da linhagem nova, sem QGIS
(obra do metadado de qualidade, decisão do chefe da DGEO de 2026-12-12).

A qualidade saiu da feição: a feição tem só geometria, atributos temáticos e
geocódigo (o `dsg_id`), e o estado de qualidade, os eventos, as fontes e as
decisões moram no SAP 3.0 (schema `qualidade`). O operador os vê só na consulta
por feição, nunca numa camada.

Rotas do SAP 3.0 (contrato da obra, seção 6; envelope `{message, dados}`):

- `GET /api/qualidade/feicao/:classe/:geocodigo?repo_id=` (operador e acima):
  `{classe, geocodigo, estado, eventos, fontes, versoes, linhagem, decisoes}`,
  `eventos` e `versoes` do mais recente para o mais antigo, `estado` nulo para a
  feição sem evento, 404 para a desconhecida;
- `POST /api/qualidade/gesto` (operador): `{classe, geocodigo, tipo, atividade_id,
  motivo}`, `tipo` 'duvida', 'duvida_resolvida' ou 'confirmada'; responde o
  estado novo da feição.

O gesto é EXCEÇÃO (regra 2 do contrato): a conclusão da atividade de uma
subfase e etapa configuradas atesta todas as feições das classes da subfase
dentro da UT, menos as que estão em dúvida. Não há percorrer feição a feição.

Linhagem pelo repasse do serviço (`/api/versionamento/servico/repos/:repo/...`):
`lineage/deprecate` `{dataset, id, reason}` (já existia no serviço, sem botão) e
`lineage/reclassify` `{dataset, id, target_dataset, attributes, geometry?,
reason}` (contrato da obra, seção 4, M3), os dois com `expected_generation` e
`request_id` como a divisão e a fusão.

Datas na tela em Brasília (UTC-3 fixo, como o `contrato.horaBrasilia` do SAP
Gerente). Sem import do QGIS: este diretório é copiado igual para o SAP
Gerente, e as provas o usam fora do QGIS.
"""
import datetime
from urllib.parse import quote,urlencode

from . import sapcampo

ROTA_FEICAO='/qualidade/feicao'
ROTA_GESTO='/qualidade/gesto'
ROTA_GESTOS='/qualidade/gestos'
BRASILIA=datetime.timezone(datetime.timedelta(hours=-3))

GESTOS={'duvida':'Marcar em dúvida','duvida_resolvida':'Resolver dúvida','confirmada':'Vista e confirmada'}
TIPOS_LINHAGEM={'split':'divisão','fuse':'fusão','deprecate':'depreciação','reclassify':'reclassificação',
                'redistribute':'substituição','cancel':'cancelamento','other':'outra'}
OPERACOES={'insert':'Inclusão','update':'Alteração','delete':'Exclusão','deprecate':'Depreciação'}
ATRIBUICOES={'declared':'declarada','inferred':'inferida','unattributed':'sem autor',
             # Fase 4: a versão que a migração do modelo criou na raiz (atribuição 4, `model`).
             'model':'migração do modelo'}
RESULTADOS={'composed':'composta automaticamente','mine':'manteve a minha','theirs':'manteve a outra',
            'edit':'editada na resolução','both':'ficou com as duas','delete':'excluída na resolução','state':'estado escolhido'}

COLUNAS_EVENTOS=['Quando','Evento','Atividade','Subfase','Etapa','Operador','Insumos','Lote','UT']
COLUNAS_VERSOES=['Seq','Operação','Autor','Quando','Atribuição','Geometria','Atributos','Atividade','Subfase','Etapa','Modelo']
COLUNAS_FONTES=['Origem','Nome','Fonte','Data de referência','Id externo ou atividade']
COLUNAS_LINHAGEM=['Lado','Classe','Geocódigo','Operação','Motivo','Quando']
COLUNAS_DECISOES=['Quando','Autor','Resultado','Motivo','Método']

SEM_ATIVIDADE=('O gesto vale para a atividade em execução: abra o painel do versionamento pela atividade '
               '(botão "Versionamento") para marcar a feição.')


class ConsultaError(ValueError):
    """A consulta ou o gesto não puderam ser feitos: a mensagem diz por quê."""


# Rotas ---------------------------------------------------------------------------

def caminho_consulta(classe,geocodigo,repo_id=None):
    """`/qualidade/feicao/<classe>/<geocódigo>` (depois de `/api`), com o `repo_id` do clone quando há."""
    classe=str(classe or '').strip(); geocodigo=str(geocodigo or '').strip().lower()
    if not classe or not geocodigo:
        raise ConsultaError('Selecione uma feição (classe e geocódigo) para consultar.')
    caminho=ROTA_FEICAO+'/'+quote(classe,safe='')+'/'+quote(geocodigo,safe='')
    if repo_id not in (None,''):
        caminho+='?'+urlencode({'repo_id':str(repo_id)})
    return caminho


def normalizar(dados):
    """A resposta da consulta com todas as chaves do contrato (listas vazias e estado nulo
    quando faltam), para a tela não quebrar com um SAP que omita uma seção. `avisos` (lista
    de frases, Desvios do contrato, frente SERVIDOR, (f)) diz o que o SAP não conseguiu ler,
    como as versões com o serviço de versionamento fora do ar."""
    dados=dict(dados or {})
    linhagem=dados.get('linhagem') if isinstance(dados.get('linhagem'),dict) else {}
    avisos=dados.get('avisos')
    avisos=[avisos] if isinstance(avisos,str) else (avisos if isinstance(avisos,(list,tuple)) else [])
    return {'classe':dados.get('classe'),'geocodigo':dados.get('geocodigo'),
            'estado':dados.get('estado') if isinstance(dados.get('estado'),dict) else None,
            'eventos':list(dados.get('eventos') or []),'fontes':list(dados.get('fontes') or []),
            'versoes':list(dados.get('versoes') or []),'decisoes':list(dados.get('decisoes') or []),
            'linhagem':{'antecessoras':list(linhagem.get('antecessoras') or []),
                        'sucessoras':list(linhagem.get('sucessoras') or [])},
            'avisos':[str(a).strip() for a in avisos if a is not None and str(a).strip()],
            # A revisão do modelo em que as versões são lidas (SAP 3.64.0, fase 2).
            'modelo_rev':dados.get('modelo_rev')}


def consultar(client,classe,geocodigo,repo_id=None):
    """A consulta da feição (`client` é o do módulo, `client.Client`), normalizada."""
    return normalizar(client.sap_get(caminho_consulta(classe,geocodigo,repo_id)))


def corpo_gesto(classe,geocodigo,tipo,atividade_id,motivo=None):
    """O corpo do `POST /qualidade/gesto`, com a mesma conferência do gesto de campo
    (`sapcampo.conferirGesto`: dúvida exige motivo, geocódigo é UUID canônico)."""
    if atividade_id in (None,''):
        raise ConsultaError(SEM_ATIVIDADE)
    try:
        classe,geocodigo,tipo,texto=sapcampo.conferirGesto(classe,geocodigo,tipo,motivo)
        atividade=int(atividade_id)
    except (sapcampo.SapCampoError,TypeError,ValueError) as erro:
        raise ConsultaError(str(erro)) from None
    corpo={'classe':classe,'geocodigo':geocodigo,'tipo':tipo,'atividade_id':atividade}
    if texto is not None: corpo['motivo']=texto
    return corpo


def gestuar(client,corpo):
    """Manda o gesto ao SAP 3.0; devolve a resposta (`{estados:[{classe, geocodigo, estado}]}`,
    Desvios do contrato, frente SERVIDOR)."""
    return client.sap_post(ROTA_GESTO,corpo)


def estado_respondido(resposta,classe,geocodigo):
    """O `estado` da feição na resposta de `POST /gesto` ou `/gestos`, ou None."""
    itens=(resposta or {}).get('estados') if isinstance(resposta,dict) else resposta
    for item in itens or []:
        if isinstance(item,dict) and str(item.get('classe'))==str(classe) and str(item.get('geocodigo')).lower()==str(geocodigo).lower():
            return item.get('estado') if isinstance(item.get('estado'),dict) else None
    return None


def dominio(dados,chave):
    """[(código, nome)] de um domínio de `GET /qualidade/dominios` (`{chave: [{code, nome}]}`; aceita
    também `code_name`, `name` e `id`, de leitura flexível, e a lista com `dominio` em cada item)."""
    if isinstance(dados,dict):
        itens=dados.get(chave) or []
    else:
        itens=[d for d in dados or [] if isinstance(d,dict) and d.get('dominio')==chave]
    saida=[]
    for item in itens:
        if not isinstance(item,dict): continue
        codigo=item.get('code',item.get('codigo',item.get('id')))
        nome=item.get('nome',item.get('code_name',item.get('name')))
        if codigo is None: continue
        saida.append((codigo,str(nome if nome is not None else codigo)))
    return saida


def gestos_permitidos(estado):
    """Os gestos que a tela oferece para o estado: marcar em dúvida só fora de dúvida,
    resolver só em dúvida, e vista e confirmada fora de dúvida (a dúvida se resolve antes)."""
    em_duvida=bool((estado or {}).get('em_duvida'))
    return ('duvida_resolvida',) if em_duvida else ('duvida','confirmada')


# Linhagem nova -------------------------------------------------------------------

def corpo_depreciacao(dataset,identidade,motivo):
    """`lineage/deprecate`: a feição deixou de existir sem sucessora (não é a exclusão de um erro)."""
    texto=str(motivo or '').strip()
    if not texto:
        raise ConsultaError('Informe o motivo da depreciação: ele fica na linhagem, porque a feição deixa de existir.')
    return {'dataset':str(dataset),'id':str(identidade),'reason':texto}


def corpo_reclassificacao(dataset,identidade,destino,atributos,motivo,geometria_hex=None):
    """`lineage/reclassify` (contrato da obra, M3): a origem se deprecia e a sucessora nasce
    na outra classe com geocódigo novo; `geometria_hex` (WKB) vai quando o tipo muda ou
    quando a geometria é a redesenhada."""
    texto=str(motivo or '').strip()
    if not texto:
        raise ConsultaError('Informe o motivo da mudança de classe: ele fica na linhagem.')
    if not destino or str(destino)==str(dataset):
        raise ConsultaError('Escolha uma classe de destino diferente da classe da feição.')
    corpo={'dataset':str(dataset),'id':str(identidade),'target_dataset':str(destino),
           'attributes':dict(atributos or {}),'reason':texto}
    if geometria_hex:
        corpo['geometry']=str(geometria_hex)
    return corpo


def sucessora(resposta):
    """(classe, geocódigo) da sucessora na resposta da reclassificação, ou ConsultaError."""
    nova=(resposta or {}).get('successor') if isinstance(resposta,dict) else None
    if not isinstance(nova,dict) or not nova.get('id'):
        raise ConsultaError('O serviço não devolveu a sucessora da reclassificação.')
    return str(nova.get('dataset') or ''),str(nova['id'])


# Texto da tela --------------------------------------------------------------------

def hora_brasilia(texto):
    """'dd/mm/aaaa hh:mm' em Brasília de um instante ISO (data sem hora fica 'dd/mm/aaaa'); o texto
    como veio quando não se lê."""
    bruto=str(texto or '').strip()
    if not bruto: return ''
    try:
        if len(bruto)==10:
            return datetime.date.fromisoformat(bruto).strftime('%d/%m/%Y')
        valor=datetime.datetime.fromisoformat(bruto[:-1]+'+00:00' if bruto.endswith(('Z','z')) else bruto)
    except ValueError:
        return bruto
    if valor.tzinfo is None: valor=valor.replace(tzinfo=datetime.timezone.utc)
    return valor.astimezone(BRASILIA).strftime('%d/%m/%Y %H:%M')


def _nivel(estado,chave):
    codigo=estado.get(chave)
    nome=estado.get(chave+'_nome')
    if codigo is None: return 'sem registro'
    return str(nome) if nome else str(codigo)


def _sim(valor):
    return 'sim' if valor else 'não'


def linhas_estado(estado):
    """[(rótulo, valor)] do estado de qualidade; uma linha só quando a feição nunca teve evento."""
    if not estado:
        return [('Estado','A feição ainda não tem evento de qualidade no SAP.')]
    acuracia=lambda chave:('' if estado.get(chave) is None else str(estado.get(chave))+' m')
    linhas=[('Na base',_sim(estado.get('na_base'))),('Ativa',_sim(estado.get('ativo'))),
            ('Validação',_nivel(estado,'validacao')),
            ('Confirmação da geometria',_nivel(estado,'confirmacao_geometria')+(' (caduca)' if estado.get('caduca_geometria') else '')),
            ('Confirmação dos atributos',_nivel(estado,'confirmacao_atributos')+(' (caduca)' if estado.get('caduca_atributos') else '')),
            ('Acurácia planimétrica',acuracia('acuracia_planimetrica') or 'sem registro'),
            ('Acurácia altimétrica',acuracia('acuracia_altimetrica') or 'sem registro'),
            # As duas pontas da confirmação (Desvios, frente SERVIDOR, rodada de conserto, (2)):
            # a mais antiga entre as dimensões confirmadas e a mais recente.
            ('Confirmação mais antiga',hora_brasilia(estado.get('data_confirmacao')) or 'sem confirmação'),
            ('Última confirmação',hora_brasilia(estado.get('data_ultima_confirmacao')) or 'sem confirmação'),
            ('Última edição',hora_brasilia(estado.get('data_ultima_edicao')) or 'sem registro'),
            ('Em dúvida',_sim(estado.get('em_duvida'))),
            ('Confiabilidade',str(estado.get('confiabilidade') or 'não calculada')),
            ('Escala máxima',('1:'+format(int(estado['escala_maxima']),',d').replace(',','.')) if estado.get('escala_maxima') else 'não apta'),
            ('MI 1:25.000',str(estado.get('mi_25k') or '')),('Célula',str(estado.get('celula') or ''))]
    return linhas


def _autor(autor):
    if isinstance(autor,dict):
        return str(autor.get('nome') or autor.get('login') or '')
    return str(autor or '')


def linha_evento(evento):
    insumos=', '.join(str(i.get('nome') or i.get('id')) for i in evento.get('insumos') or [] if isinstance(i,dict))
    return [hora_brasilia(evento.get('ocorrido_em')),str(evento.get('tipo_nome') or evento.get('tipo') or ''),
            '' if evento.get('atividade_id') is None else str(evento['atividade_id']),str(evento.get('subfase') or ''),
            str(evento.get('etapa') or ''),_autor(evento.get('autor')),insumos,str(evento.get('lote') or ''),
            str(evento.get('unidade_trabalho') or '')]


def _rev(valor):
    if valor is None or isinstance(valor,bool): return None
    try: valor=int(valor)
    except (TypeError,ValueError): return None
    return valor if valor>=1 else None


def modelo_da_versao(versao,corrente=None):
    """A revisão do modelo em que a versão nasceu e se ela é lida projetada na revisão
    corrente (fase 2 da evolução do modelo: o SAP 3.64.0 traz em cada versão `modelo_rev`,
    `projetada` e `campos_projetados`, e no topo a `modelo_rev` em que se lê; aceita os
    nomes do motor, `model_rev` e `projected`). 'r1, projetada em r2 (valor inicial, sem
    edição: situacao_fisica)' para a projetada, 'r2' para a nativa, '' sem a informação."""
    def pegar(*chaves):
        for chave in chaves:
            if versao.get(chave) is not None: return versao.get(chave)
        return None
    rev=_rev(pegar('modelo_rev','model_rev'))
    projetada=pegar('projetada','projected') is True
    if rev is None: return 'projetada' if projetada else ''
    if not projetada: return 'r'+str(rev)
    texto='r'+str(rev)+', projetada'+(' em r'+str(_rev(corrente)) if _rev(corrente) and _rev(corrente)!=rev else '')
    campos=[str(c) for c in pegar('campos_projetados') or [] if c]
    return texto+(' (valor inicial, sem edição: '+', '.join(campos)+')' if campos else '')


def linha_versao(versao,corrente=None):
    def mudou(valor): return '' if valor is None else _sim(valor)
    return ['' if versao.get('seq') is None else str(versao['seq']),OPERACOES.get(versao.get('operacao'),str(versao.get('operacao') or '')),
            _autor(versao.get('autor')),hora_brasilia(versao.get('quando')),
            ATRIBUICOES.get(versao.get('atribuicao'),str(versao.get('atribuicao') or '')),
            mudou(versao.get('geometria_mudou')),mudou(versao.get('atributos_mudaram')),
            '' if versao.get('atividade_id') is None else str(versao['atividade_id']),str(versao.get('subfase') or ''),
            str(versao.get('etapa') or ''),modelo_da_versao(versao,corrente)]


def linha_fonte(fonte):
    origem={'carga':'carga de fonte externa','insumo':'insumo da UT'}.get(fonte.get('origem'),str(fonte.get('origem') or ''))
    extra=fonte.get('id_externo') if fonte.get('origem')=='carga' else fonte.get('atividade_id')
    return [origem,str(fonte.get('nome') or ''),str(fonte.get('fonte') or ''),hora_brasilia(fonte.get('data_referencia')),
            '' if extra is None else str(extra)]


def itens_linhagem(linhagem):
    """[{lado, classe, geocodigo, linha}] das antecessoras e das sucessoras; `classe` e
    `geocodigo` levam à consulta da outra feição (a tela navega por elas)."""
    saida=[]
    for lado,chave in (('antecessora','antecessoras'),('sucessora','sucessoras')):
        for item in (linhagem or {}).get(chave) or []:
            if not isinstance(item,dict): continue
            tipo=TIPOS_LINHAGEM.get(item.get('tipo'),str(item.get('tipo') or ''))
            saida.append({'lado':lado,'classe':item.get('classe'),'geocodigo':item.get('geocodigo'),
                          'linha':[lado,str(item.get('classe') or ''),str(item.get('geocodigo') or ''),tipo,
                                   str(item.get('motivo') or ''),hora_brasilia(item.get('quando'))]})
    return saida


def linha_decisao(decisao):
    return [hora_brasilia(decisao.get('quando')),_autor(decisao.get('autor')),
            RESULTADOS.get(decisao.get('resultado'),str(decisao.get('resultado') or '')),
            str(decisao.get('motivo') or ''),str(decisao.get('metodo') or '')]


def resumo(consulta):
    """Uma linha para o topo da tela: classe, geocódigo e o essencial do estado."""
    estado=consulta.get('estado')
    base=str(consulta.get('classe') or '')+' · '+str(consulta.get('geocodigo') or '')
    if not estado: return base+' · sem evento de qualidade'+parentes(consulta)
    partes=['validação '+_nivel(estado,'validacao'),'geometria '+_nivel(estado,'confirmacao_geometria'),
            'atributos '+_nivel(estado,'confirmacao_atributos')]
    if estado.get('em_duvida'): partes.append('EM DÚVIDA')
    if estado.get('caduca_geometria') or estado.get('caduca_atributos'): partes.append('confirmação caduca')
    return base+' · '+', '.join(partes)+parentes(consulta)


def parentes(consulta):
    """A antecessora e a sucessora da linhagem no topo da tela (fase 4: a feição que a
    migração do modelo mudou de classe): ' · antecessora: classe geocódigo; sucessora: ...'."""
    linhagem=(consulta or {}).get('linhagem') or {}
    partes=[]
    for lado,chave in (('antecessora','antecessoras'),('sucessora','sucessoras')):
        itens=[i for i in linhagem.get(chave) or [] if isinstance(i,dict)]
        if itens:
            partes.append(lado+(' ' if len(itens)==1 else 's ')+', '.join(
                str(i.get('classe') or '?')+' '+str(i.get('geocodigo') or '?') for i in itens))
    return (' · '+'; '.join(partes)) if partes else ''
