"""A revisão do modelo de cada repositório, como o operador e o gerente a leem (sem QGIS).

Obra "o motor de versionamento versiona o modelo", fase 1 (domínio vivo), decisão
do chefe da DGEO de 2026-12-12: o modelo é versionado DENTRO do motor, cada
repositório (base, lote, atividade, arquivo de campo) tem a revisão dele, e a
interface diz qual é e quem está atrás, com o que fazer. O merge só roda entre
repositórios na mesma revisão; o lote sobe só por ordem do gerente; a atividade
sobe sozinha no Atualizar e é forçada no Finalizar, sempre antes de integrar
(resposta P1); a perda em edição não integrada da própria atividade o operador
aceita com motivo, visível ao gerente na trilha (resposta P2).

De onde vem cada número (contrato da obra, seções 2 (j), 5.4 e 6.3):
- o clone e o pai dele: `GET /repos/{id}/status` do serviço, pelo repasse do SAP
  (`model_rev`, `model_label`, `model_digest`, `parent_model_rev`, `model_behind`);
- a base: `GET /api/versionamento/modelo/base/:dado_producao_id` do SAP
  (`base.modelo_rev`, `base.rotulo` e a lista `revisoes` do serviço, que dá o
  rótulo de cada número: a numeração é da família, base e clones);
- a listagem do gerente: `GET /api/versionamento/repositorios`, cada linha com
  `modelo_rev`, `pai_modelo_rev` e `modelo_atrasado`;
- o arquivo de campo: a última linha de `dsg_model_revisions` do próprio
  GeoPackage (sem a tabela, o arquivo é da revisão 1 implícita).

As recusas do motor (`model_behind`, `open_session`, `field_out`,
`phase_unsupported` e as demais da seção 3.4) chegam pelo SAP no 409
`recusa_versionamento` com `dados.codigo_servico`, ou direto pelo repasse no
`code` do serviço; as do SAP (`modelo_atrasado`, `modelo_com_perda`,
`modelo_divergente`) no `codigo` do envelope. `frase_da_recusa` as diz em frase
de gente, com o que fazer, e guarda o código entre colchetes.

Sem import do pacote do plugin (só relativo e biblioteca padrão): este diretório
é copiado igual para o SAP Gerente.
"""
import json
import re
import sqlite3
from datetime import datetime,timedelta,timezone
from pathlib import Path
from urllib.parse import quote

# O motivo do aceite da perda: o mesmo piso do CHECK de
# `versionamento.atualizacao_modelo.aceite_perda_motivo` (length(btrim) >= 10).
MOTIVO_MINIMO=10
SELO_ATRASADO='ATRASADO'
# Os códigos do SAP (envelope `codigo`).
CODIGO_ATRASADO='modelo_atrasado'
CODIGO_PERDA='modelo_com_perda'
CODIGO_DIVERGENTE='modelo_divergente'
CODIGO_RECUSA_SERVICO='recusa_versionamento'
NAO_INFORMADA='não informada'

# As recusas do motor (seção 3.4) e do SAP (seção 6.3), em frase de gente: o que
# houve, que nada mudou e o que fazer.
RECUSAS={
    'model_behind':('O clone está atrás do pai na revisão do modelo{detalhe}, e a integração só roda entre repositórios '
                    'na mesma revisão. Nada foi integrado. Na atividade, o Atualizar e o Finalizar trazem o modelo novo '
                    'sozinhos; o lote só sobe por ordem do gerente ("Atualizar modelo do lote").'),
    'model_ahead':('O clone está à frente do pai na revisão do modelo{detalhe}, o que não deveria acontecer. Nada foi '
                   'integrado; avise o gerente da produção com o código abaixo.'),
    'model_chain_diverged':('A revisão do modelo deste clone não é a do pai, embora o número seja o mesmo (cadeia '
                            'divergente){detalhe}. Nada mudou; o gerente confere a publicação do modelo na base.'),
    'script_missing':('A revisão nova do modelo tem mudança que perde dado sem passo no roteiro da migração. Nada foi '
                      'publicado; quem publica a EDGV completa o roteiro e publica de novo.'),
    'script_extra':('O roteiro da migração tem passo para uma mudança que o modelo novo não tem. Nada foi publicado; '
                    'corrija o roteiro.'),
    'script_mismatch':('O roteiro da migração é de outro par de versões da EDGV (o "de" e o "para" não casam com a base). '
                       'Nada foi publicado.'),
    'script_invalid':('O roteiro da migração é inválido: fora do esquema, com decisão pendente ("todo") ou com perda sem '
                      'motivo. Nada foi publicado.'),
    'class_unknown':('O clone pediu para receber classe que o repositório pai ainda não tem{detalhe}. Nada mudou: '
                     'o gerente atualiza o modelo do lote ("Atualizar modelo do lote") antes, e a classe chega no '
                     'Atualizar seguinte.'),
    'label_reused':('O modelo novo mudou e manteve um rótulo de versão da EDGV que já nomeia uma revisão da base{detalhe}. '
                    'Nada foi publicado; quem publica a EDGV troca a versão.'),
    'phase_unsupported':('A revisão nova do modelo tem mudança que o motor ainda não aplica neste repositório{detalhe}. '
                         'Nada mudou: a mudança espera a fase seguinte do motor (a base e os clones PostGIS '
                         'podem estar numa fase abaixo da dos arquivos GeoPackage).'),
    'model_loss_unaccepted':('A atualização do modelo perderia valores já gravados, e a perda não foi aceita. Nada mudou; '
                             'leia a lista das perdas e aceite com motivo para seguir.'),
    'open_session':('Há sessão de conflito com decisão já gravada neste clone{detalhe}: a atualização do modelo espera a '
                    'integração terminar. Conclua a sessão ("Conflitos pendentes" ou o Finalizar) e repita.'),
    'field_out':('O arquivo de campo deste clone está fora: o clone do servidor fica na revisão do modelo em que o '
                 'arquivo saiu até a devolução, e se atualiza na finalização, depois da volta.'),
    'srid_change_refused':('A revisão nova muda o sistema de referência de uma classe, e isso não se faz por migração. '
                           'Nada foi publicado; o caminho é classe nova no SRID novo e a transferência da antiga.'),
    'rules_out_of_model':('Regra de topologia que bloqueia cita classe, campo ou valor que a revisão nova tira. Nada foi '
                          'publicado; ajuste as regras antes de publicar.'),
    CODIGO_ATRASADO:('O lote está atrás da base na revisão do modelo{detalhe}, e a integração na base espera. Nada foi '
                     'integrado; o gerente atualiza o modelo do lote ("Atualizar modelo do lote") e a integração segue.'),
    CODIGO_PERDA:('A atualização do modelo do clone perderia valores de edições ainda não integradas{detalhe}. Nada mudou: '
                  'leia a lista e aceite a perda com motivo para seguir.'),
    CODIGO_DIVERGENTE:('O banco de edição seria montado num modelo diferente da revisão corrente da base de extração. '
                       'Nada foi criado; o gerente confere a revisão publicada na base antes.'),
}
# O ATRASO É SÓ DO LOTE (chefe, 2026-12-12, P7): a atividade na revisão do lote dela
# está em dia, mesmo com o lote atrás da base, e leva só esta nota, sem selo e sem
# cor de alerta. O selo da atividade é para a que está atrás do PRÓPRIO lote; o do
# lote, para o lote atrás da base. O arquivo de campo segue a mesma regra, contra o lote.
NOTA_LOTE_ATRAS='o lote está atrás da base; o gerente atualiza o lote.'
PERDA_NAO_ACEITA=('Perda não aceita: nada mudou, e o clone continua na revisão do modelo em que estava. Para seguir, '
                  'repita e aceite a perda com o motivo.')

# Os tipos de mudança do relatório (`changes[].kind`, seção 3.3), no singular e no
# plural: EXATAMENTE os que o motor emite, copiados do código (`versionamento/backend/
# sync/src/evolution.rs`: `diff::model_diff`, os campos e as classes, e `spec_diff`),
# não do contrato; `prova_modelo.py` confere esta tabela contra o Rust quando o
# worktree do SAP 3.0 existe. Tipo que a tabela não conhece entra no resumo pelo nome
# cru (`TIPO_DESCONHECIDO`), e nunca some.
MUDANCAS={
    # Domínio e valores.
    'value_added':('valor novo de domínio','valores novos de domínio'),
    'label_changed':('rótulo de valor trocado','rótulos de valor trocados'),
    'value_extra_changed':('valor com colunas extras trocadas','valores com colunas extras trocadas'),
    'value_reordered':('valor com a posição trocada no domínio','valores com a posição trocada no domínio'),
    'value_retired':('valor retirado do domínio','valores retirados do domínio'),
    'unused_value_removed':('valor retirado de domínio sem uso','valores retirados de domínio sem uso'),
    'domain_added':('domínio novo','domínios novos'),
    'domain_unused':('domínio sem uso retirado','domínios sem uso retirados'),
    # Campo.
    'domain_added_to_field':('campo que passou a exigir domínio','campos que passaram a exigir domínio'),
    'domain_dropped_from_field':('campo que deixou de exigir domínio','campos que deixaram de exigir domínio'),
    'domain_swapped':('campo com domínio trocado','campos com domínio trocado'),
    'allowed_widened':('lista de valores aceitos ampliada','listas de valores aceitos ampliadas'),
    'allowed_narrowed':('lista de valores aceitos reduzida','listas de valores aceitos reduzidas'),
    'check_renamed':('restrição de origem renomeada','restrições de origem renomeadas'),
    'max_length_widened':('texto com tamanho ampliado','textos com tamanho ampliado'),
    'max_length_narrowed':('texto com tamanho reduzido','textos com tamanho reduzido'),
    'range_widened':('faixa numérica ampliada','faixas numéricas ampliadas'),
    'range_narrowed':('faixa numérica reduzida','faixas numéricas reduzidas'),
    'list_changed':('campo de lista trocado','campos de lista trocados'),
    'default_changed':('valor padrão trocado','valores padrão trocados'),
    'source_type_changed':('campo com o tipo de origem trocado','campos com o tipo de origem trocado'),
    'field_added':('campo novo','campos novos'),
    'field_removed':('campo retirado','campos retirados'),
    'field_nullable':('campo que passou a opcional','campos que passaram a opcionais'),
    'field_required':('campo que passou a obrigatório','campos que passaram a obrigatórios'),
    'kind_changed':('campo com tipo trocado','campos com tipo trocado'),
    # Classe e modelo.
    'class_added':('classe nova','classes novas'),
    'class_retired':('classe retirada','classes retiradas'),
    'class_metadata_changed':('classe com metadados trocados','classes com metadados trocados'),
    'identity_changed':('classe com a regra de identidade trocada','classes com a regra de identidade trocada'),
    'geometry_changed':('geometria com o tipo trocado','geometrias com o tipo trocado'),
    'precision_changed':('geometria com a precisão trocada','geometrias com a precisão trocada'),
    'srid_changed':('geometria com o sistema de referência trocado','geometrias com o sistema de referência trocado'),
    'model_relabeled':('rótulo do modelo trocado','rótulos do modelo trocados'),
    # Campo ou classe que a tabela já tem e que o modelo passa a reger (fase 1, não mexe nos dados).
    'rule_added':('regra nova para campo ou classe que o repositório já tem','regras novas para campos ou classes que o repositório já tem'),
    # Só no detalhe do `phase_unsupported` (o motor não os põe na diferença entre revisões).
    'migration_script':('roteiro de migração','roteiros de migração'),
    'model_revision':('revisão do modelo que muda os dados','revisões do modelo que mudam os dados'),
}
# O tipo que a tabela não conhece: a contagem e o nome cru, para não sumir do resumo.
TIPO_DESCONHECIDO=('mudança de tipo não traduzido','mudanças de tipo não traduzido')


# Revisões ------------------------------------------------------------------------

def rev_int(valor):
    """O número da revisão (inteiro de 1 em diante), ou None quando ausente ou inválido."""
    if isinstance(valor,bool): return None
    try: numero=int(valor)
    except (TypeError,ValueError): return None
    return numero if numero>=1 else None


def rotulo(rev,label=None):
    """"r3, EDGV Topo 2.0 0.20.0", "r3", ou "não informada" sem número."""
    numero=rev_int(rev)
    if numero is None: return NAO_INFORMADA
    texto='r'+str(numero)
    label=str(label or '').strip()
    return texto+', '+label if label else texto


def atraso(rev,pai_rev):
    """Quantas revisões o repositório está atrás do pai (0 em dia ou sem os dois números)."""
    a=rev_int(rev); b=rev_int(pai_rev)
    if a is None or b is None or b<=a: return 0
    return b-a


def selo(rev,pai_rev,pai='o pai'):
    """"ATRASADO: o lote está em r2" quando atrás do pai; '' em dia ou sem os números."""
    if not atraso(rev,pai_rev): return ''
    return SELO_ATRASADO+': '+pai+' está em r'+str(rev_int(pai_rev))


def revisao(rev=None,label=None,digest=None,**extra):
    return dict({'rev':rev_int(rev),'rotulo':(str(label).strip() or None) if label else None,'digest':digest},**extra)


def revisao_do_status(status):
    """A revisão do clone e a do pai em `GET /repos/{id}/status` (contrato, seção 5.4)."""
    status=status if isinstance(status,dict) else {}
    clone=revisao(status.get('model_rev'),status.get('model_label'),status.get('model_digest'),
                  informada='model_rev' in status)
    pai=rev_int(status.get('parent_model_rev'))
    return clone,pai


def rotulos_por_rev(revisoes):
    """{rev: rótulo} da lista de revisões do serviço (`revisions` ou `revisoes`)."""
    saida={}
    for linha in revisoes or []:
        if not isinstance(linha,dict): continue
        numero=rev_int(linha.get('model_rev',linha.get('modelo_rev')))
        nome=linha.get('label',linha.get('rotulo'))
        if numero is not None and nome: saida[numero]=str(nome)
    return saida


def revisao_da_base(dados):
    """(revisão da base, {rev: rótulo}) de `GET /modelo/base/:dado_producao_id` (`dados`)."""
    dados=dados if isinstance(dados,dict) else {}
    base=dados.get('base') if isinstance(dados.get('base'),dict) else {}
    nomes=rotulos_por_rev(dados.get('revisoes'))
    rev=rev_int(base.get('modelo_rev'))
    nome=base.get('rotulo') or nomes.get(rev)
    if rev is not None and nome: nomes.setdefault(rev,str(nome))
    return revisao(rev,nome,base.get('digest')),nomes


def ler_revisoes(client,repo,versionamento):
    """A revisão do modelo do clone, do lote e da base, para o painel do versionamento.

    `client` é o cliente do repasse (`client.Client`): o `status` do clone vai
    pelo repasse e a base, pela rota do SAP (o operador tem o perfil de consulta
    da produção). Falha de leitura não sobe: vira aviso na própria linha.
    Devolve {'papel', 'clone', 'lote', 'base', 'avisos'}."""
    versionamento=versionamento if isinstance(versionamento,dict) else {}
    papel='integracao' if versionamento.get('papel')=='integracao' else 'atividade'
    avisos=[]
    clone=revisao(); pai=None
    try:
        clone,pai=revisao_do_status(client.request('/repos/'+quote(str(repo),safe='')+'/status'))
        if not clone.get('informada'):
            avisos.append('O serviço de versionamento desta instalação ainda não informa a revisão do modelo.')
    except Exception as erro:
        avisos.append('Revisão do clone não lida: '+str(erro))
    base=revisao(); nomes={}
    dado=versionamento.get('dado_producao_id')
    if dado not in (None,''):
        try:
            base,nomes=revisao_da_base(client.sap_get('/versionamento/modelo/base/'+quote(str(dado),safe='')))
        except Exception as erro:
            status=getattr(erro,'status',0)
            avisos.append('Revisão da base não lida'+(' (o SAP desta instalação é anterior à 3.63.0)' if status in (404,405,501)
                                                     else ': '+str(erro))+'.')
    if clone.get('rev') is not None and not clone.get('rotulo'): clone['rotulo']=nomes.get(clone['rev'])
    if papel=='integracao':
        # O repositório da integração É o lote, e o pai dele é a base.
        if base.get('rev') is None and pai is not None: base=revisao(pai,nomes.get(pai))
        return {'papel':papel,'clone':clone,'lote':None,'base':base,'avisos':avisos}
    lote=revisao(pai,nomes.get(pai))
    return {'papel':papel,'clone':clone,'lote':lote,'base':base,'avisos':avisos}


def linhas_painel(info):
    """[(texto, atrasado)] das revisões do painel do versionamento, sempre as três
    (na integração, o lote e a base), com o selo e a frase do que fazer."""
    info=info if isinstance(info,dict) else {}
    clone=info.get('clone') or {}; lote=info.get('lote') or {}; base=info.get('base') or {}
    linhas=[]
    if info.get('papel')=='integracao':
        s=selo(clone.get('rev'),base.get('rev'),'a base')
        linhas.append(('Modelo do lote (o clone desta integração): '+rotulo(clone.get('rev'),clone.get('rotulo'))+
                       (' · '+s+'. O gerente atualiza o modelo do lote ("Atualizar modelo do lote"); até lá, o Finalizar '
                        'da integração recusa.' if s else ''),bool(s)))
        linhas.append(('Modelo da base: '+rotulo(base.get('rev'),base.get('rotulo')),False))
        return linhas
    s=selo(clone.get('rev'),lote.get('rev'),'o lote')
    if s:
        nota=' · '+s+'. O Atualizar traz o modelo novo, e o Finalizar o traz sozinho antes de integrar.'
    elif lote_atras_da_base(clone.get('rev'),lote.get('rev'),base.get('rev')):
        nota=' · em dia com o lote; '+NOTA_LOTE_ATRAS
    else:
        nota=''
    linhas.append(('Modelo do clone da atividade: '+rotulo(clone.get('rev'),clone.get('rotulo'))+nota,bool(s)))
    s=selo(lote.get('rev'),base.get('rev'),'a base')
    linhas.append(('Modelo do lote: '+rotulo(lote.get('rev'),lote.get('rotulo'))+
                   (' · '+s+'. Quem sobe o lote é o gerente ("Atualizar modelo do lote"); a atividade acompanha o lote '
                    'depois disso.' if s else ''),bool(s)))
    linhas.append(('Modelo da base: '+rotulo(base.get('rev'),base.get('rotulo')),False))
    return linhas


def texto_painel(info):
    """As linhas do painel e os avisos de leitura, uma por linha."""
    linhas=[texto for texto,_ in linhas_painel(info)]
    return '\n'.join(linhas+list((info or {}).get('avisos') or []))


def algum_atrasado(info):
    return any(atrasado for _,atrasado in linhas_painel(info))


def lote_atras_da_base(rev,lote_rev,base_rev):
    """A atividade (ou o arquivo de campo) em dia com o lote, e o lote atrás da base (P7)."""
    return rev_int(rev) is not None and not atraso(rev,lote_rev) and bool(atraso(lote_rev,base_rev))


def clone_atrasado(info):
    """Se o clone DESTA tela está atrasado (a cor de alerta do painel): a atividade atrás
    do próprio lote, ou, na integração, o lote atrás da base. O lote atrás da base no
    painel da atividade em dia não acende o alerta (P7)."""
    linhas=linhas_painel(info)
    return bool(linhas and linhas[0][1])


# A subida do clone ------------------------------------------------------------------

def resumo_mudancas(changes):
    """O que mudou no modelo, em uma frase ("3 valores novos de domínio e 1 rótulo de
    valor trocado"), contado por tipo; '' sem mudanças. O tipo que `MUDANCAS` não
    conhece sai com o nome cru ('1 mudança de tipo não traduzido ("x")')."""
    contagem={}; ordem=[]
    for mudanca in changes or []:
        tipo=mudanca.get('kind') if isinstance(mudanca,dict) else None
        chave=str(tipo) if tipo not in (None,'') else '?'
        if chave not in contagem: ordem.append(chave)
        contagem[chave]=contagem.get(chave,0)+1
    partes=[]
    for chave in ordem:
        n=contagem[chave]
        if chave in MUDANCAS: partes.append(str(n)+' '+MUDANCAS[chave][0 if n==1 else 1])
        else: partes.append(str(n)+' '+TIPO_DESCONHECIDO[0 if n==1 else 1]+' ("'+chave+'")')
    if not partes: return ''
    return partes[0] if len(partes)==1 else ', '.join(partes[:-1])+' e '+partes[-1]


def modelo_da_resposta(dados):
    """A subida do modelo na resposta de sucesso do SAP (`dados.modelo`, ou
    `dados.versionamento.modelo` no finaliza): {de, para, rotulo, relatorio}, ou None.
    Aceita os nomes do relatório do motor (`from_rev`, `to_rev`)."""
    dados=dados if isinstance(dados,dict) else {}
    fonte=dados.get('modelo')
    if not isinstance(fonte,dict) and isinstance(dados.get('versionamento'),dict):
        fonte=dados['versionamento'].get('modelo')
    if not isinstance(fonte,dict): return None
    relatorio=fonte.get('relatorio') if isinstance(fonte.get('relatorio'),dict) else {}
    de=rev_int(fonte.get('de',fonte.get('modelo_rev_de',relatorio.get('from_rev'))))
    para=rev_int(fonte.get('para',fonte.get('modelo_rev_para',relatorio.get('to_rev'))))
    if de is None or para is None: return None
    return {'de':de,'para':para,'rotulo':fonte.get('rotulo') or fonte.get('label'),'relatorio':relatorio}


def frase_subida(de,para,rotulo_para=None,relatorio=None,quem='clone da atividade',quando=''):
    """"O modelo do clone da atividade subiu de r1 para r2 (EDGV ...): 3 valores novos de
    domínio." ('' quando não subiu). `quando` vai depois do verbo ("antes de integrar")."""
    de=rev_int(de); para=rev_int(para)
    if de is None or para is None or para<=de: return ''
    texto='O modelo do '+quem+' subiu de r'+str(de)+' para r'+str(para)+(' '+quando if quando else '')
    if rotulo_para: texto+=' ('+str(rotulo_para)+')'
    mudou=resumo_mudancas((relatorio or {}).get('changes'))
    perdas=((relatorio or {}).get('losses') or {}).get('total') if isinstance((relatorio or {}).get('losses'),dict) else None
    texto+=(': '+mudou if mudou else '')+'.'
    if isinstance(perdas,int) and perdas>0:
        texto+=' '+str(perdas)+(' valor perdido ficou' if perdas==1 else ' valores perdidos ficaram')+' no recibo, com o motivo do aceite.'
    return texto


def frase_da_resposta(dados,antes=None,depois=None,quem='clone da atividade',quando=''):
    """A frase da subida pela resposta do SAP; sem `dados.modelo`, pelas revisões lidas
    antes e depois (`antes`, `depois`: dicts de `revisao`)."""
    modelo=modelo_da_resposta(dados)
    if modelo:
        return frase_subida(modelo['de'],modelo['para'],modelo.get('rotulo'),modelo.get('relatorio'),quem,quando)
    antes=antes or {}; depois=depois or {}
    return frase_subida(antes.get('rev'),depois.get('rev'),depois.get('rotulo'),None,quem,quando)


# Recusas -------------------------------------------------------------------------

def codigo_e_dados(erro):
    """(código, dados) de uma recusa: `SapHttpError` e `ErroVersionamento` (`codigo`,
    `dados`) e `ServiceError` do repasse (`code`, `answer`). No 409
    `recusa_versionamento` vale o código do serviço (`dados.codigo_servico`)."""
    codigo=getattr(erro,'codigo',None) or getattr(erro,'code',None)
    dados=getattr(erro,'dados',None)
    resposta=getattr(erro,'answer',None)
    if not isinstance(dados,dict):
        dados=resposta.get('dados') if isinstance(resposta,dict) and isinstance(resposta.get('dados'),dict) else {}
    if not codigo and isinstance(resposta,dict):
        codigo=resposta.get('codigo') or resposta.get('code')
    if codigo==CODIGO_RECUSA_SERVICO and dados.get('codigo_servico'):
        codigo=dados.get('codigo_servico')
    return (codigo if isinstance(codigo,str) else None),(dados if isinstance(dados,dict) else {})


# O MODO da sessão no detalhe do `open_session` (`{id, mode, source_id, target_id}`).
MODOS_SESSAO={'pull':'atualização com o pai','merge':'integração no pai'}
# Os códigos do motor cujo resultado traz o detalhe (achado 2 da revisão cruzada): sem
# ele, a frase vem seguida da mensagem do motor, nunca de uma lista vazia.
COM_DETALHE=('open_session','phase_unsupported','label_reused','model_behind','model_ahead','class_unknown')


def _fonte(dados):
    """Os dados da recusa com o detalhe do motor (o `result` da tarefa recusada) por cima:
    o SAP o repassa solto em `dados` (`sessions`, `changes`...) ou inteiro em `detalhe`."""
    dados=dict(dados) if isinstance(dados,dict) else {}
    for chave in ('detalhe','result'):
        if isinstance(dados.get(chave),dict): dados=dict(dados,**dados[chave])
    return dados


def texto_sessao(sessao):
    """'s-9 (atualização com o pai, de lote-10 para atividade-90)', ou o id quando vem texto."""
    if not isinstance(sessao,dict): return str(sessao)
    partes=[MODOS_SESSAO.get(sessao.get('mode'),str(sessao.get('mode') or '')).strip()]
    if sessao.get('source_id') or sessao.get('target_id'):
        partes.append('de '+str(sessao.get('source_id') or '?')+' para '+str(sessao.get('target_id') or '?'))
    partes=[p for p in partes if p]
    return str(sessao.get('id') or '?')+(' ('+', '.join(partes)+')' if partes else '')


def _detalhe(codigo,dados):
    dados=_fonte(dados)
    if codigo=='open_session':
        sessoes=dados.get('sessions') or dados.get('sessoes') or ([dados['sessao_id']] if dados.get('sessao_id') else [])
        if not isinstance(sessoes,list) or not sessoes: return ''
        return ' ('+('sessão ' if len(sessoes)==1 else 'sessões ')+'; '.join(texto_sessao(s) for s in sessoes)+')'
    if codigo=='phase_unsupported':
        mudancas=dados.get('changes') or dados.get('mudancas')
        texto=resumo_mudancas(mudancas) if isinstance(mudancas,list) else ''
        fase=rev_int(dados.get('phase')); teto=rev_int(dados.get('max_phase'))
        if not texto: return ''
        # `max_phase` (Desvios da MOTOR, fase 2): o teto do armazenamento do repositório.
        cabeca=('fase '+str(fase) if fase else '')+((', e este repositório aplica até a fase '+str(teto)) if teto else '')
        return ' ('+(cabeca+': ' if cabeca else '')+texto+')'
    if codigo=='class_unknown':
        classes=_lista_classes(dados.get('classes'))
        return ' ('+', '.join(classes)+')' if classes else ''
    if codigo=='label_reused':
        rotulo_usado=dados.get('label'); usada=rev_int(dados.get('model_rev'))
        if not rotulo_usado: return ''
        return ' ("'+str(rotulo_usado)+'"'+(', o da r'+str(usada) if usada else '')+')'
    if codigo==CODIGO_PERDA:
        total=dados.get('total')
        if not isinstance(total,int) and isinstance(dados.get('perdas'),list): total=len(dados['perdas'])
        return ' ('+str(total)+(' valor' if total==1 else ' valores')+')' if isinstance(total,int) and total>0 else ''
    rev=rev_int(dados.get('modelo_rev',dados.get('model_rev',dados.get('rev_filho',dados.get('child_rev')))))
    pai=rev_int(dados.get('pai_modelo_rev',dados.get('parent_model_rev',dados.get('rev_pai',dados.get('parent_rev')))))
    if rev is not None and pai is not None: return ' (r'+str(rev)+', e o pai em r'+str(pai)+')'
    return ''


def mensagem_do_servico(mensagem,codigo=None):
    """A mensagem do motor sem o "(código)" do fim; '' quando vazia ou já traduzida."""
    texto=str(mensagem or '').strip()
    if not texto or (codigo and '['+codigo+']' in texto): return ''
    return re.sub(r'\s*\(\s*[a-z][a-z0-9_]*\s*\)\s*$','',texto).strip()


def frase_da_recusa(codigo,mensagem=None,dados=None):
    """A recusa em frase de gente, com o código entre colchetes; None quando o código
    não é do modelo (quem chama mostra a frase do servidor). Com o detalhe do motor, as
    sessões e as mudanças entram com nome de gente; sem ele (ausente ou vazio), a frase
    vem seguida da mensagem do motor, nunca de uma lista vazia."""
    if codigo not in RECUSAS: return None
    detalhe=_detalhe(codigo,dados)
    frase=RECUSAS[codigo].format(detalhe=detalhe)
    if codigo in COM_DETALHE and not detalhe:
        extra=mensagem_do_servico(mensagem,codigo)
        if extra and extra not in frase: frase+=' Mensagem do serviço: '+extra+('' if extra[-1] in '.!?' else '.')
    return frase+' ['+codigo+']'


def traduzir(codigo,mensagem,dados=None):
    """A frase da recusa do modelo, ou `mensagem` como veio (para a camada HTTP)."""
    if codigo==CODIGO_RECUSA_SERVICO and isinstance(dados,dict) and dados.get('codigo_servico'):
        codigo=dados['codigo_servico']
    return frase_propria_do_sap(codigo,mensagem,dados) or frase_da_recusa(codigo,mensagem,dados) or mensagem


def frase_do_erro(erro):
    """A frase de gente de uma exceção de recusa do modelo, ou None."""
    codigo,dados=codigo_e_dados(erro)
    return frase_propria_do_sap(codigo,str(erro),dados) or frase_da_recusa(codigo,str(erro),dados)


# A perda (fase 3; na fase 1 a lista vem vazia) -------------------------------------

def perdas_da_recusa(dados):
    """(linhas, total, atualizacao_id) do 409 `modelo_com_perda` (`dados: {atualizacao_id,
    perdas, total}`). Cada linha: {classe, feicao, passo, campo, antes, depois, nao_integrada};
    a contagem por classe que o SAP 3.63.0 manda (`[{classe, total}]`, porque o relatório
    da atualização recusada não traz as linhas, só o recibo as guarda) vira
    {classe, quantidade, resumo: True}."""
    dados=dados if isinstance(dados,dict) else {}
    linhas=[]
    for perda in dados.get('perdas') or []:
        if not isinstance(perda,dict): continue
        if 'total' in perda and not any(k in perda for k in ('dsg_id','feicao','field','campo','before','antes')):
            linhas.append({'classe':perda.get('classe',perda.get('class')),'quantidade':perda.get('total'),'resumo':True})
            continue
        linhas.append({'classe':perda.get('class',perda.get('classe')),'feicao':perda.get('dsg_id',perda.get('feicao')),
                       'passo':perda.get('step',perda.get('passo')),'campo':perda.get('field',perda.get('campo')) or '',
                       'antes':perda.get('before',perda.get('antes')),'depois':perda.get('after',perda.get('depois')),
                       'nao_integrada':bool(perda.get('unintegrated',perda.get('nao_integrada')))})
    total=dados.get('total') if isinstance(dados.get('total'),int) else len(linhas)
    return linhas,total,dados.get('atualizacao_id')


def valor_texto(valor):
    if valor is None: return '(sem valor)'
    if isinstance(valor,str):
        try: valor=json.loads(valor)
        except ValueError: return valor
    return valor if isinstance(valor,str) else json.dumps(valor,ensure_ascii=False)


def linha_perda(perda):
    """(classe, feição, campo, antes, depois, edição) de uma perda, para a tabela do diálogo."""
    if perda.get('resumo'):
        n=perda.get('quantidade')
        return (str(perda.get('classe') or ''),'','','','',
                (str(n)+(' valor perdido na classe' if n==1 else ' valores perdidos na classe')) if isinstance(n,int) else '')
    return (str(perda.get('classe') or ''),str(perda.get('feicao') or ''),str(perda.get('campo') or ''),
            valor_texto(perda.get('antes')),valor_texto(perda.get('depois')),
            'não integrada' if perda.get('nao_integrada') else 'veio do pai')


def texto_perdas(total,mostradas,acao='Atualizar',por_classe=False):
    """O cabeçalho do diálogo de perda (`por_classe`: a lista é a contagem por classe)."""
    if not total:
        return ('O SAP pediu o aceite de perda, mas não mandou a lista. Nesta fase do motor nenhuma revisão perde '
                'valor; se o pedido se repetir, avise o gerente antes de aceitar.')
    texto=(str(total)+(' valor de edição não integrada se perde' if total==1 else ' valores de edições não integradas se perdem')+
           ' na revisão nova do modelo. O "'+acao+'" só segue com o aceite, e o motivo fica na trilha, visível ao gerente.')
    if por_classe: texto+=' A lista conta os valores por classe; cada valor fica no recibo da atualização.'
    elif mostradas<total: texto+=' A lista mostra '+str(mostradas)+' de '+str(total)+'.'
    return texto


def corpo_aceite(motivo):
    """{'motivo': ...} do aceite (`aceitar_perda`), com o motivo aparado; ValueError abaixo do piso."""
    texto=str(motivo or '').strip()
    if len(texto)<MOTIVO_MINIMO:
        raise ValueError('Escreva o motivo do aceite da perda, com pelo menos '+str(MOTIVO_MINIMO)+
                         ' caracteres: ele fica na trilha, visível ao gerente.')
    return {'motivo':texto}


def com_aceite(corpo,motivo):
    """O corpo do pedido com `aceitar_perda` quando há motivo (o motivo já conferido)."""
    corpo=dict(corpo or {})
    if motivo: corpo['aceitar_perda']=corpo_aceite(motivo)
    return corpo


# O arquivo de campo ------------------------------------------------------------------

def _tabela(db,nome):
    return db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",(nome,)).fetchone() is not None


def revisao_do_banco(db):
    """A revisão do modelo de um GeoPackage do versionamento aberto (`sqlite3`): a última
    linha de `dsg_model_revisions`; sem a tabela, a revisão 1 implícita, com o rótulo do
    documento de `dsg_model`. None quando o arquivo não tem modelo."""
    try:
        if _tabela(db,'dsg_model_revisions'):
            linha=db.execute('SELECT model_rev,label FROM dsg_model_revisions ORDER BY model_rev DESC LIMIT 1').fetchone()
            if linha: return revisao(linha[0],linha[1],implicita=False)
        if _tabela(db,'dsg_model'):
            linha=db.execute('SELECT document FROM dsg_model WHERE k = 1').fetchone()
            if linha:
                try: documento=json.loads(linha[0])
                except ValueError: documento={}
                nome=' '.join(str(p) for p in (documento.get('name'),documento.get('version')) if p)
                return revisao(1,nome or None,implicita=True)
    except sqlite3.Error:
        return None
    return None


def revisao_do_arquivo(caminho):
    """A revisão do modelo de um GeoPackage de campo, lida só para leitura (`immutable`
    quando o SQLite não abre o WAL só para leitura); None sem modelo."""
    uri=Path(caminho).resolve().as_uri()
    try:
        db=sqlite3.connect(uri+'?mode=ro',uri=True,timeout=5)
        db.execute('SELECT 1 FROM sqlite_master LIMIT 1')
    except sqlite3.Error:
        try: db=sqlite3.connect(uri+'?immutable=1',uri=True)
        except sqlite3.Error: return None
    try:
        return revisao_do_banco(db)
    finally:
        db.close()


def texto_campo(rev):
    """O que o quadro "Modelo" do modo campo diz sobre o arquivo."""
    if not rev or rev.get('rev') is None:
        return 'Revisão do modelo não lida neste arquivo.'
    texto='Este arquivo saiu na revisão '+rotulo(rev.get('rev'),rev.get('rotulo'))+' do modelo'
    if rev.get('implicita'): texto+=' (o arquivo é de antes do modelo versionado, e vale como r1)'
    return (texto+'. O formulário segue esse modelo, e o que se edita aqui sobe nele. Se o lote subir de revisão '
            'enquanto o arquivo está fora, nada muda aqui: o clone do servidor fica nesta revisão até a devolução e se '
            'atualiza na finalização, depois da volta.')


def texto_campo_preparado(rev):
    """A frase do "Preparar campo" do Gerente sobre a revisão do arquivo que saiu."""
    if not rev or rev.get('rev') is None: return ''
    return 'O arquivo sai na revisão '+rotulo(rev.get('rev'),rev.get('rotulo'))+' do modelo, a do lote.'


def texto_campo_devolvido(rev_arquivo,modelo=None):
    """A frase do "Devolver campo" do Gerente: a revisão do arquivo e, com o lote à frente,
    que o clone do servidor se atualiza na finalização. `modelo` é o `dados.modelo` da
    devolução (`{rev_arquivo, rev_lote, atrasado}`, contrato seção 6.2)."""
    modelo=modelo if isinstance(modelo,dict) else {}
    arquivo=rev_int(modelo.get('rev_arquivo')) or (rev_arquivo or {}).get('rev')
    lote=rev_int(modelo.get('rev_lote'))
    if arquivo is None: return ''
    texto='O arquivo voltou na revisão r'+str(arquivo)+' do modelo'
    if lote is not None and (modelo.get('atrasado') or atraso(arquivo,lote)):
        return texto+', e o lote está em r'+str(lote)+': o clone do servidor se atualiza na finalização, antes de integrar.'
    return texto+(', a mesma do lote.' if lote is not None else '.')


# O gerente ------------------------------------------------------------------------

def coluna_modelo(linha,pai=None):
    """A coluna "Modelo" de uma linha de `GET /versionamento/repositorios`: "r2", "r1, atrasado:
    pai em r2", "r1, em dia com o lote (lote atrás da base)" na atividade em dia com o lote
    atrasado (`pai`: a linha do lote, P7), ou "não informada" quando o SAP não manda a revisão."""
    linha=linha if isinstance(linha,dict) else {}
    rev=rev_int(linha.get('modelo_rev'))
    if rev is None: return NAO_INFORMADA
    pai_rev=rev_int(linha.get('pai_modelo_rev'))
    if linha.get('modelo_atrasado') or atraso(rev,pai_rev):
        return 'r'+str(rev)+', atrasado: pai em r'+(str(pai_rev) if pai_rev is not None else '?')
    if nota_do_lote(linha,pai): return 'r'+str(rev)+', em dia com o lote (lote atrás da base)'
    return 'r'+str(rev)


def nota_do_lote(linha,pai):
    """A nota discreta da linha de atividade em dia com o lote quando o lote (`pai`) está
    atrás da base (P7), ou ''. Sem selo e sem cor: quem age é o gerente, no lote."""
    linha=linha if isinstance(linha,dict) else {}
    if linha.get('papel')=='lote' or not isinstance(pai,dict) or pai.get('papel')!='lote': return ''
    if linha_atrasada(linha) or not linha_atrasada(pai): return ''
    return NOTA_LOTE_ATRAS[0].upper()+NOTA_LOTE_ATRAS[1:]


def linha_atrasada(linha):
    linha=linha if isinstance(linha,dict) else {}
    return bool(linha.get('modelo_atrasado')) or bool(atraso(linha.get('modelo_rev'),linha.get('pai_modelo_rev')))


def o_que_fazer(linha):
    """A frase do que fazer com o repositório atrasado (a do SAP, `o_que_fazer`, quando vem)."""
    linha=linha if isinstance(linha,dict) else {}
    if linha.get('o_que_fazer'): return str(linha['o_que_fazer'])
    if not linha_atrasada(linha): return ''
    if linha.get('papel')=='lote': return 'O gerente atualiza o modelo do lote ("Atualizar modelo do lote").'
    if linha.get('em_campo'): return 'Atualiza na finalização, depois da devolução do arquivo de campo.'
    if linha.get('papel')=='atividade': return 'Atualiza sozinho no próximo Atualizar ou Finalizar da atividade.'
    return ''


ESTADOS_ATUALIZACAO={'andamento':'running','simulada':'succeeded','atualizado':'succeeded','publicada':'succeeded',
                     'recusada':'failed','falhou':'failed'}


def job_da_atualizacao(linha):
    """A linha de `atualizacao_modelo` (ou `publicacao_modelo`) na forma da tarefa do serviço
    (`state`, `progress`, `error`), para o acompanhamento do Gerente; a linha vai em `linha`."""
    linha=linha if isinstance(linha,dict) else {}
    tarefa=linha.get('tarefa') if isinstance(linha.get('tarefa'),dict) else {}
    estado=ESTADOS_ATUALIZACAO.get(linha.get('estado'),'running')
    return {'id':linha.get('job_id') or linha.get('id'),'state':estado,
            'progress':tarefa.get('progress') or tarefa.get('progresso') or {'phase':linha.get('estado') or 'andamento'},
            'error':linha.get('erro'),'linha':linha}


def resumo_relatorio(relatorio,de=None,para=None):
    """O relatório da simulação ou da atualização (seção 3.3) em linhas para o gerente ler."""
    relatorio=relatorio if isinstance(relatorio,dict) else {}
    de=rev_int(relatorio.get('from_rev',de)); para=rev_int(relatorio.get('to_rev',para))
    linhas=['De '+('r'+str(de) if de else '?')+' para '+('r'+str(para) if para else '?')+
            (' (simulação: nada mudou).' if relatorio.get('dry_run') else '.')]
    mudou=resumo_mudancas(relatorio.get('changes'))
    linhas.append('Mudanças: '+(mudou if mudou else 'nenhuma informada')+'.')
    novas=classes_novas(relatorio)
    if novas: linhas.append('Classes novas: '+', '.join(novas)+'.')
    perdas=relatorio.get('losses') if isinstance(relatorio.get('losses'),dict) else {}
    total=perdas.get('total') or 0; nao_integradas=perdas.get('unintegrated') or 0
    linhas.append('Perdas: '+str(total)+(' (das quais '+str(nao_integradas)+' em edição não integrada)' if nao_integradas else '')+'.')
    for aviso in relatorio.get('warnings') or []:
        linhas.append('Aviso: '+str(aviso))
    return linhas


# Campo e classe acrescentados (fase 2) -------------------------------------------
# A camada aberta refaz os campos sozinha (provider.refresh_model); a classe nova
# só chega ao operador pelo pacote da atividade (`camadas`, das propriedades de
# camada da subfase no SAP), que o gerente configura: importar a camada ("Importar
# camadas" lê os datasets vivos da base) e pô-la na subfase.

def classes_novas(relatorio):
    """As classes que a revisão acrescenta (`changes[].kind` `class_added`), na ordem."""
    relatorio=relatorio if isinstance(relatorio,dict) else {}
    vistas=[]
    for mudanca in relatorio.get('changes') or []:
        if isinstance(mudanca,dict) and mudanca.get('kind')=='class_added':
            nome=mudanca.get('class') or mudanca.get('dataset') or mudanca.get('classe')
            if nome and str(nome) not in vistas: vistas.append(str(nome))
    return vistas


def _no_pacote(classe,camadas):
    for camada in camadas or []:
        if not isinstance(camada,dict): continue
        schema=str(camada.get('schema') or ''); nome=str(camada.get('nome') or '')
        if classe in (nome,schema+'.'+nome if schema else nome): return True
    return False


def _no_clone(classe,datasets):
    """A classe entre os datasets do clone (o nome do serviço é `schema.nome`; aceita o nome só)."""
    nomes={str(d) for d in datasets or []}
    return classe in nomes or classe.split('.')[-1] in {n.split('.')[-1] for n in nomes}


def texto_classes_novas(novas,gerente=True):
    """Ao gerente, o que fazer com a classe nova do modelo: cadastrá-la como camada da
    subfase, com estilo e menu, e fazer o lote recebê-la (P12: as atividades a recebem
    no próximo Atualizar). '' sem classe nova."""
    novas=[str(c) for c in novas or [] if c]
    if not novas: return ''
    return ('Classe nova no modelo: '+', '.join(novas)+'. Para os operadores a carregarem, cadastre-a em '
            '"Importar Camadas" e ponha-a nas propriedades de camada da subfase (a linha de produção carregada '
            'as cria); o estilo dela se cadastra no "Gerenciador de Estilos" e o menu de aquisição no '
            '"Gerenciador de Menus". Depois do cadastro, o lote recebe a classe em "Atualizar modelo do lote", '
            'e cada atividade a recebe no próximo Atualizar (ou no Finalizar).')


def _lista_classes(valor):
    """Lista de nomes de classe de uma chave do SAP ou do motor (texto, ou objeto com
    `classe`, `nome`, `name`, `schema`); [] para o que não é lista."""
    nomes=[]
    for item in valor if isinstance(valor,list) else []:
        if isinstance(item,dict):
            nome=item.get('classe') or item.get('name') or item.get('nome') or item.get('dataset')
            schema=item.get('schema')
            if nome and schema and '.' not in str(nome): nome=str(schema)+'.'+str(nome)
        else:
            nome=item
        if nome and str(nome) not in nomes: nomes.append(str(nome))
    return nomes


def classes_recebidas_da_resposta(dados):
    """As classes que o Atualizar trouxe ao clone pela ampliação (P12), como o SAP 3.64.0
    as devolve em `dados.ampliacao` (`classes_recebidas`; também o resultado do motor,
    `added`) ou no topo de `dados`. None quando a resposta não diz (SAP anterior, ou
    nada a receber)."""
    dados=dados if isinstance(dados,dict) else {}
    ampliacao=dados.get('ampliacao') if isinstance(dados.get('ampliacao'),dict) else None
    if ampliacao is not None:
        for chave in ('classes_recebidas','added'):
            if isinstance(ampliacao.get(chave),list): return _lista_classes(ampliacao[chave])
    if isinstance(dados.get('classes_recebidas'),list): return _lista_classes(dados['classes_recebidas'])
    return None


def classes_aguardando_da_resposta(dados):
    """As classes da subfase que o lote ainda não tem (`dados.ampliacao.aguardando_lote`,
    ou `classes_a_receber`): esperam o gerente atualizar o lote."""
    dados=dados if isinstance(dados,dict) else {}
    ampliacao=dados.get('ampliacao') if isinstance(dados.get('ampliacao'),dict) else {}
    for valor in (ampliacao.get('aguardando_lote'),dados.get('classes_a_receber')):
        if isinstance(valor,list) and valor: return _lista_classes(valor)
    return []


def _ampliacao(dados):
    """O `ampliacao` da resposta do SAP (em `dados`, ou em `dados.versionamento`), ou {}."""
    dados=dados if isinstance(dados,dict) else {}
    for lugar in (dados,dados.get('versionamento') if isinstance(dados.get('versionamento'),dict) else {}):
        if isinstance(lugar.get('ampliacao'),dict): return lugar['ampliacao']
    return {}


def classes_aguardando_sessao_da_resposta(dados):
    """As classes que a ampliação deixou para depois porque o clone tem uma integração em
    curso: `ampliacao.aguardando_sessao`, na forma canônica do SAP 3.64.0 `{sessao_id,
    classes}` (`classes` vazia quando só a subida do modelo espera, e então não há classe
    a dizer); a lista solta também vale. [] quando a ampliação não esperou."""
    valor=_ampliacao(dados).get('aguardando_sessao')
    if isinstance(valor,list): return _lista_classes(valor)
    if isinstance(valor,dict): return _lista_classes(valor.get('classes'))
    return []


def texto_aguardando_sessao(classes,quando='atualizar',merge=False):
    """A frase da classe que espera a integração em curso terminar, no Atualizar
    (`quando` 'atualizar') ou no Finalizar ('finalizar'). Com a sessão de MERGE da
    atividade aberta no lote (`merge`), a classe não chega a este clone: o Finalizar
    aplica o merge e encerra a atividade, e as seguintes a recebem do lote. '' sem classe."""
    classes=[c for c in (classes or []) if c is not None]
    if not classes: return ''
    nomes=[c for c in classes if c]
    alvo=(('A classe '+nomes[0]) if len(nomes)==1 else ('As classes '+', '.join(nomes)) if nomes else 'A classe nova')
    plural=len(nomes)>1
    if merge:
        return (alvo+(' não chegam' if plural else ' não chega')+' a este clone enquanto a integração da atividade estiver '
                'aberta no lote: o Finalizar aplica a integração e encerra a atividade, e as atividades seguintes '+
                ('as' if plural else 'a')+' recebem do lote.')
    if quando=='finalizar':
        return (alvo+(' não foram recebidas' if plural else ' não foi recebida')+' antes de integrar: o clone tem uma '
                'integração em curso (conflito decidido que ainda não se aplicou), e a ampliação espera ela terminar.')
    return (alvo+(' esperam' if plural else ' espera')+' a integração em curso terminar (o conflito decidido que ainda '
            'não se aplicou): '+('elas chegam' if plural else 'ela chega')+' no primeiro Atualizar depois disso.')


# A integração da atividade aberta no lote (SAP 3.64.0, rodada 7 da SERVIDOR) ------------
# Com a sessão de merge da atividade aberta no lote, o Atualizar não puxa (o pull reabriria
# o mesmo conflito): responde 200 com `sessao_id` nulo e `sessao_aberta = {sessao_id,
# repo_id, modo, decidida, aviso, avisos}`. O Finalizar a aplica e devolve as classes a
# receber em `ampliacao.dispensadas`. A sessão que o SAP descartou por superada vem em
# `avisos_sessao`: decisão do operador que precisa ser refeita.

def _lugares(dados):
    """`dados` e `dados.versionamento` (o Finalizar põe a integração lá)."""
    dados=dados if isinstance(dados,dict) else {}
    versionamento=dados.get('versionamento') if isinstance(dados.get('versionamento'),dict) else {}
    return (dados,versionamento)


def sessao_aberta_da_resposta(dados):
    """A `sessao_aberta` da resposta (com `sessao_id`), ou None."""
    for lugar in _lugares(dados):
        aberta=lugar.get('sessao_aberta')
        if isinstance(aberta,dict) and aberta.get('sessao_id'): return aberta
    return None


def texto_sessao_aberta(aberta):
    """O que o operador faz com a integração aberta no lote: a frase do SAP (`aviso`),
    ou, sem ela, a do plugin pelo `decidida`. '' sem sessão."""
    if not isinstance(aberta,dict) or not aberta.get('sessao_id'): return ''
    aviso=str(aberta.get('aviso') or '').strip()
    if aviso: return aviso
    sessao=str(aberta['sessao_id'])
    if aberta.get('decidida'):
        return ('A sessão de merge '+sessao+', que você decidiu, está aberta no lote: clique em Finalizar, que a aplica e '
                'encerra a atividade. O Atualizar não puxa o lote enquanto ela estiver aberta. Nada foi alterado.')
    return ('A sessão de merge '+sessao+' tem conflito aberto no lote: decida-o (Conflitos pendentes) e clique em Finalizar, '
            'que a aplica e encerra a atividade. O Atualizar não puxa o lote enquanto ela estiver aberta. Nada foi alterado.')


def classes_dispensadas_da_resposta(dados):
    """As classes a receber que o Finalizar dispensou (`ampliacao.dispensadas`): o merge
    encerrou o clone. [] sem nenhuma."""
    return _lista_classes(_ampliacao(dados).get('dispensadas'))


def texto_dispensadas(dados):
    """Quais classes este clone não recebeu no Finalizar, e por quê (o `aviso` do SAP
    quando ele nomeia todas; senão a frase do plugin, com o aviso depois). '' sem nenhuma."""
    classes=classes_dispensadas_da_resposta(dados)
    if not classes: return ''
    aviso=str(_ampliacao(dados).get('aviso') or '').strip()
    if aviso and all(c in aviso for c in classes): return aviso
    um=len(classes)==1
    frase=(('A classe '+classes[0]+' não foi recebida') if um else ('As classes '+', '.join(classes)+' não foram recebidas'))+\
        ' por este clone: o Finalizar aplicou a integração da atividade, que encerra o clone, e as atividades seguintes '+\
        ('a' if um else 'as')+' recebem do lote.'
    return frase+(' '+aviso if aviso else '')


def avisos_sessao_da_resposta(dados):
    """As frases das sessões que o SAP descartou ou religou (`avisos_sessao`, e os
    `avisos` da `sessao_aberta`), sem repetir. [] sem nenhuma."""
    frases=[]
    aberta=sessao_aberta_da_resposta(dados) or {}
    for lugar in _lugares(dados):
        for valor in (lugar.get('avisos_sessao'),):
            for frase in valor if isinstance(valor,list) else []:
                if frase and str(frase) not in frases: frases.append(str(frase))
    for frase in aberta.get('avisos') if isinstance(aberta.get('avisos'),list) else []:
        if frase and str(frase) not in frases: frases.append(str(frase))
    return frases


TITULO_AVISOS_SESSAO='Sessão de conflito: decisão a refazer'


def texto_avisos_sessao(avisos):
    """O aviso em destaque da sessão descartada (decisão do operador a refazer). '' sem aviso."""
    avisos=[str(a) for a in (avisos or []) if a]
    if not avisos: return ''
    return ('Leia antes de seguir: o SAP mexeu numa sessão de conflito desta atividade, e a decisão que você gravou nela '
            'pode precisar ser refeita. '+' '.join(avisos))


NADA_ALTERADO='Nada foi alterado.'


def frase_propria_do_sap(codigo,mensagem,dados=None):
    """A recusa do motor que o SAP já reescreveu em frase própria (a `open_session` da
    PRÓPRIA atividade, que diz Finalizar para o merge e Atualizar para o pull, e as recusas
    da ampliação) vale no lugar da frase genérica do plugin, com o código no fim. O SAP a
    marca com `dados.frase_do_sap: true` (3.64.0, Desvios, SERVIDOR rodada 8); sem a chave,
    a reserva é a `open_session` que fecha com "Nada foi alterado.". None quando não é o caso."""
    texto=str(mensagem or '').strip()
    if not texto or not isinstance(codigo,str) or not codigo: return None
    marca=' ['+codigo+']'
    pelo_sap=isinstance(dados,dict) and dados.get('frase_do_sap') is True
    if not pelo_sap and not (codigo=='open_session' and (texto.endswith(NADA_ALTERADO) or texto.endswith(NADA_ALTERADO+marca))):
        return None
    return texto if texto.endswith(marca) else texto+marca


def situacao_classes(novas=None,camadas=None,antes=None,depois=None,recebidas=None,a_receber=None,a_sessao=None):
    """A situação de cada classe nova para o operador depois do Atualizar (P12):
    `chegaram` (no clone agora, e não antes: pela ampliação, ou pela lista do SAP),
    `esperam_sessao` (a ampliação esperou a integração em curso terminar),
    `esperam_lote` (camada da subfase, fora do clone: o gerente ainda não atualizou o
    lote) e `fora` (classe nova do modelo que não é camada desta subfase). `novas` são
    as `class_added` da subida, `camadas` as do pacote relido, `antes` e `depois` os
    datasets do clone (None sem leitura), `recebidas` a lista do SAP, `a_receber` as
    `classes_a_receber` da atividade e `a_sessao` as `aguardando_sessao` da ampliação."""
    sessao=list(a_sessao or [])
    chegaram=list(recebidas or [])
    if antes is not None and depois is not None:
        for nome in depois:
            if not _no_clone(str(nome),antes) and not any(_no_clone(str(nome),[c]) for c in chegaram):
                chegaram.append(str(nome))
    candidatas=[]
    for nome in list(novas or [])+list(a_receber or []):
        if nome and not any(_no_clone(str(nome),[c]) for c in candidatas): candidatas.append(str(nome))
    esperam=[]; fora=[]
    for nome in candidatas:
        if any(_no_clone(nome,[c]) for c in chegaram): continue
        if any(c and _no_clone(nome,[c]) for c in sessao): continue
        if depois is not None and _no_clone(nome,depois): continue
        (esperam if _no_pacote(nome,camadas) or _no_pacote(nome.split('.')[-1],camadas) else fora).append(nome)
    return {'chegaram':chegaram,'esperam_sessao':sessao,'esperam_lote':esperam,'fora':fora}


NAO_SE_SABE='não se sabe'


def _classes_da_linha(linha,chave):
    """A lista `chave` de uma linha do SAP: lista de nomes, [] (nada falta) ou None
    (a chave veio nula: o SAP não sabe; ou não veio)."""
    linha=linha if isinstance(linha,dict) else {}
    if chave not in linha or linha.get(chave) is None: return None
    return _lista_classes(linha.get(chave))


def coluna_classes(linha):
    """A coluna "Classes novas" de uma linha de base ou de lote de `GET /versionamento/
    repositorios` (P10 e P12, o aviso que dura enquanto durar o estado): 'sem camada:
    X' (a classe do modelo que não é camada de subfase nenhuma, ou das subfases do lote),
    'a receber: Y' (camada cadastrada que o clone do lote ainda não tem), 'não se sabe'
    quando o SAP manda nulo, '' sem nada pendente ou fora da base e do lote."""
    linha=linha if isinstance(linha,dict) else {}
    if linha.get('papel') not in ('base','lote'): return ''
    chaves=[c for c in ('classes_sem_camada','classes_a_receber') if c in linha]
    if not chaves: return ''
    sem=_classes_da_linha(linha,'classes_sem_camada'); receber=_classes_da_linha(linha,'classes_a_receber')
    partes=[]
    if sem: partes.append('sem camada: '+', '.join(sem))
    if receber: partes.append('a receber: '+', '.join(receber))
    if partes: return '; '.join(partes)
    if any(linha.get(c) is None for c in chaves): return NAO_SE_SABE
    return ''


def dica_classes(linha):
    """O que fazer com a classe pendente da linha (a dica da coluna "Classes novas")."""
    linha=linha if isinstance(linha,dict) else {}
    partes=[]
    if _classes_da_linha(linha,'classes_sem_camada'):
        partes.append('Sem camada: cadastre a classe em "Importar Camadas" e ponha-a nas propriedades de camada da '
                      'subfase (a linha de produção carregada as cria).')
    if _classes_da_linha(linha,'classes_a_receber'):
        partes.append('A receber: "Atualizar modelo do lote" traz a classe ao lote; as atividades a recebem no '
                      'próximo Atualizar.')
    if not partes and coluna_classes(linha)==NAO_SE_SABE:
        partes.append('O SAP não conseguiu ler as classes do modelo deste repositório.')
    return ' '.join(partes)


def linha_com_classe_pendente(linha):
    return bool(_classes_da_linha(linha,'classes_sem_camada') or _classes_da_linha(linha,'classes_a_receber'))


def texto_classes_da_base(dados):
    """A linha das classes sem camada da base, de `GET /modelo/base/:id`
    (`dados.base.classes_sem_camada`); '' sem nada a dizer."""
    dados=dados if isinstance(dados,dict) else {}
    base=dados.get('base') if isinstance(dados.get('base'),dict) else {}
    sem=_classes_da_linha(base,'classes_sem_camada')
    if not sem: return ''
    return ('Classes do modelo sem camada de subfase: '+', '.join(sem)+'. Cadastre-as em "Importar Camadas" e '
            'nas propriedades de camada da subfase para os operadores as receberem.')


def classes_da_atualizacao(linha):
    """(pedidas, recebidas, feições) de uma linha de `atualizacao_modelo` (SAP 3.64.0,
    P12): `classes_pedidas` as mandadas ao motor; `classes_recebidas` (ou o `added` do
    resultado `ampliacao` do motor, também na simulação, que diz o que receberia); as
    feições copiadas (`ampliacao.rows`)."""
    linha=linha if isinstance(linha,dict) else {}
    ampliacao=linha.get('ampliacao') if isinstance(linha.get('ampliacao'),dict) else {}
    recebidas=_lista_classes(linha.get('classes_recebidas')) or _lista_classes(ampliacao.get('added'))
    feicoes=ampliacao.get('rows') if isinstance(ampliacao.get('rows'),int) and not isinstance(ampliacao.get('rows'),bool) else None
    return _lista_classes(linha.get('classes_pedidas')),recebidas,feicoes


def _com_feicoes(feicoes):
    if feicoes is None: return ''
    return ', com '+str(feicoes)+(' feição' if feicoes==1 else ' feições')


def texto_recepcao(linha,simulacao,lote=''):
    """A frase do "receber classes" do lote (P12): na simulação, o que o lote receberia;
    aplicada, o que recebeu e que as atividades as recebem no próximo Atualizar."""
    pedidas,recebidas,feicoes=classes_da_atualizacao(linha)
    classes=recebidas or pedidas
    if simulacao:
        if not classes: return 'Simulação (nada mudou): o lote '+str(lote)+' não tem classe a receber.'
        return ('Simulação (nada mudou): o lote '+str(lote)+' recebe '+('a classe ' if len(classes)==1 else 'as classes ')+
                ', '.join(classes)+_com_feicoes(feicoes)+'.')
    if not recebidas: return 'O lote '+str(lote)+' não recebeu classe nova.'
    return ('O lote '+str(lote)+' recebeu '+('a classe ' if len(recebidas)==1 else 'as classes ')+', '.join(recebidas)+
            _com_feicoes(feicoes)+'. As atividades do lote '+('a' if len(recebidas)==1 else 'as')+
            ' recebem no próximo Atualizar ou Finalizar.')


def texto_situacao_classes(situacao):
    """A frase da classe nova ao operador: chegou agora (disponível em "Carregar
    camadas"); está cadastrada, mas o gerente ainda não atualizou o lote; não é camada
    desta subfase. '' sem nada a dizer."""
    situacao=situacao if isinstance(situacao,dict) else {}
    partes=[]
    if situacao.get('chegaram'):
        um=len(situacao['chegaram'])==1
        partes.append(('Classe recebida' if um else 'Classes recebidas')+' neste Atualizar, '+
                      ('disponível' if um else 'disponíveis')+' em "Carregar camadas": '+', '.join(situacao['chegaram'])+'.')
    if situacao.get('esperam_sessao'):
        partes.append(texto_aguardando_sessao(situacao['esperam_sessao']))
    if situacao.get('esperam_lote'):
        um=len(situacao['esperam_lote'])==1
        partes.append(('Cadastrada' if um else 'Cadastradas')+' na subfase, mas o gerente ainda não atualizou o lote: '+
                      ', '.join(situacao['esperam_lote'])+('. Ela chega' if um else '. Elas chegam')+
                      ' no primeiro Atualizar depois disso.')
    if situacao.get('fora'):
        partes.append('Classe nova no modelo que não é camada desta subfase: '+', '.join(situacao['fora'])+'.')
    return ' '.join(partes)


def texto_campos_relidos(relidas):
    """As camadas abertas que refizeram os campos ({nome: relato de `refresh_model`}):
    'Campos novos nas camadas abertas, com o valor inicial nas feições existentes:
    infra_x (situacao_fisica).' e, para a camada com edição pendente que não pôde
    seguir o modelo, a recusa dela. '' sem camada."""
    novos=[]; recusas=[]
    for nome,relato in (relidas or {}).items():
        relato=relato if isinstance(relato,dict) else {}
        if relato.get('recusa'): recusas.append(str(relato['recusa']))
        elif relato.get('novos'): novos.append(str(nome)+' ('+', '.join(str(c) for c in relato['novos'])+')')
    partes=[]
    if novos: partes.append('Campos novos nas camadas abertas, com o valor inicial nas feições existentes: '+'; '.join(novos)+'.')
    partes.extend(recusas)
    return ' '.join(partes)


def total_perdas(relatorio):
    perdas=(relatorio or {}).get('losses') if isinstance((relatorio or {}).get('losses'),dict) else {}
    total=perdas.get('total')
    return total if isinstance(total,int) else 0


def hora_brasilia(texto):
    """'dd/mm/aaaa hh:mm' em Brasília (UTC-3 fixo) de um instante ISO 8601; o texto como veio se não lê."""
    if not texto: return ''
    try:
        instante=datetime.fromisoformat(str(texto).replace('Z','+00:00'))
    except ValueError:
        return str(texto)
    if instante.tzinfo is None: instante=instante.replace(tzinfo=timezone.utc)
    return instante.astimezone(timezone(timedelta(hours=-3))).strftime('%d/%m/%Y %H:%M')


def texto_publicacao(dados):
    """A última publicação de revisão do modelo na base (só para ver no Gerente), de
    `GET /modelo/base/:dado_producao_id`."""
    dados=dados if isinstance(dados,dict) else {}
    base,_=revisao_da_base(dados)
    texto='Base em '+rotulo(base.get('rev'),base.get('rotulo'))+'.'
    publicacoes=[p for p in dados.get('publicacoes') or [] if isinstance(p,dict)]
    if publicacoes:
        p=max(publicacoes,key=lambda linha:(str(linha.get('pedida_em') or ''),linha.get('id') or 0))
        texto+=(' Última publicação: '+str(p.get('rotulo_para') or '?')+' ('+str(p.get('estado') or '?')+
                ('' if rev_int(p.get('modelo_rev_para')) is None else ', r'+str(rev_int(p.get('modelo_rev_para'))))+
                '), pedida em '+(hora_brasilia(p.get('pedida_em')) or '?')+'.')
    texto+=' A publicação de revisão nova é feita no SAP web, que mostra o relatório inteiro.'
    classes=texto_classes_da_base(dados)
    return texto+(' '+classes if classes else '')
