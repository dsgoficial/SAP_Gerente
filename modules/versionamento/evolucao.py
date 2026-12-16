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
    # As recusas do roteiro (fase 3): saem na publicação, que é do SAP web; o operador e
    # o gerente só as leem (no detalhe da atualização recusada, por exemplo).
    'script_missing':('A revisão nova do modelo tem mudança que perde dado sem passo no roteiro da migração (revisão '
                      'destrutiva sem roteiro){detalhe}. Nada foi publicado nem atualizado; quem publica a EDGV completa '
                      'o roteiro e publica de novo.'),
    'script_extra':('O roteiro da migração tem passo para uma mudança que o modelo novo não tem{detalhe}. Nada foi '
                    'publicado; quem publica a EDGV corrige o roteiro.'),
    'script_mismatch':('O roteiro da migração é de outro par de versões da EDGV (o "de" e o "para" não casam com a '
                       'base){detalhe}. Nada foi publicado; quem publica a EDGV gera o roteiro do par certo.'),
    'script_invalid':('O roteiro da migração é inválido: fora do esquema, com decisão pendente ("todo") ou com perda sem '
                      'motivo{detalhe}. Nada foi publicado; quem publica a EDGV decide cada pendência no roteiro e '
                      'publica de novo.'),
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
    # Uma parte por feição (decisão do chefe da DGEO de 2026-12-16): a publicação que liga
    # `single_part` numa base com feição de mais de uma parte, também na simulação.
    'multipart_existing':('A revisão nova do modelo liga a regra de uma parte por feição, e a base ainda tem feição de '
                          'mais de uma parte{detalhe}. Nada foi publicado; o gerente divide cada uma em uma feição por '
                          'parte (lineage/split; "producao dividir_multipartes" no CLI do SAP) e publica de novo.'),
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
# A saída de quem não aceitou (regra 4 da fase 3: nenhum estado sem saída para o
# próprio operador): a atividade segue em execução e editável no modelo de antes.
SAIDA_PERDA_NAO_ACEITA={
    'Atualizar':('A atividade segue em execução no modelo de antes: você continua editando e salvando. O "Atualizar" '
                 'repete a medida e o pedido do aceite; na dúvida, fale com o gerente antes de aceitar.'),
    'Finalizar':('A atividade segue em execução no modelo de antes: você continua editando e salvando. A finalização '
                 'só integra no modelo do lote, então o "Finalizar" repete a medida e o pedido do aceite; na dúvida, '
                 'fale com o gerente antes de aceitar.'),
    # Rodada 2 (achado 4 da revisão cruzada): o Gerente, na finalização do campo.
    'Finalizar com o servidor':('A atividade segue como estava, com o arquivo de campo que o servidor recebeu guardado '
                                'nele, e não se finalizou. "Finalizar com o servidor" repete a medida e o pedido do aceite.'),
    'Devolver campo':('O arquivo de campo devolvido ficou no servidor, e a atividade não se finalizou. "Devolver campo" '
                      'com o mesmo arquivo, ou "Finalizar com o servidor", repete a medida e o pedido do aceite.'),
}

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
    # Fase 3: só com `rename_field` no roteiro (o par retirado e novo da mesma classe vira um).
    'field_renamed':('campo renomeado','campos renomeados'),
    'field_nullable':('campo que passou a opcional','campos que passaram a opcionais'),
    'field_required':('campo que passou a obrigatório','campos que passaram a obrigatórios'),
    'kind_changed':('campo com tipo trocado','campos com tipo trocado'),
    # Classe e modelo.
    'class_added':('classe nova','classes novas'),
    'class_retired':('classe retirada','classes retiradas'),
    'class_renamed':('classe renomeada','classes renomeadas'),
    'class_metadata_changed':('classe com metadados trocados','classes com metadados trocados'),
    'identity_changed':('classe com a regra de identidade trocada','classes com a regra de identidade trocada'),
    'geometry_changed':('geometria com o tipo trocado','geometrias com o tipo trocado'),
    'precision_changed':('geometria com a precisão trocada','geometrias com a precisão trocada'),
    'srid_changed':('geometria com o sistema de referência trocado','geometrias com o sistema de referência trocado'),
    'model_relabeled':('rótulo do modelo trocado','rótulos do modelo trocados'),
    # Uma parte por feição (decisão do chefe da DGEO de 2026-12-16; fase 1): o motor passa a
    # recusar, ou deixa de recusar, a geometria de várias partes.
    'single_part_required':('modelo que passa a aceitar uma parte por feição','modelos que passam a aceitar uma parte por feição'),
    'single_part_released':('modelo que deixa de exigir uma parte por feição','modelos que deixam de exigir uma parte por feição'),
    # Campo ou classe que a tabela já tem e que o modelo passa a reger (fase 1, não mexe nos dados).
    'rule_added':('regra nova para campo ou classe que o repositório já tem','regras novas para campos ou classes que o repositório já tem'),
    # Só no detalhe do `phase_unsupported` (o motor não os põe na diferença entre revisões).
    'model_revision':('revisão do modelo que muda os dados','revisões do modelo que mudam os dados'),
    # Fase 3: o passo do roteiro de fase 4 (`detail` diz qual), no `phase_unsupported`.
    'script_step':('passo do roteiro de fase que o motor ainda não executa','passos do roteiro de fase que o motor ainda não executa'),
}
# O tipo que a tabela não conhece: a contagem e o nome cru, para não sumir do resumo.
TIPO_DESCONHECIDO=('mudança de tipo não traduzido','mudanças de tipo não traduzido')
# Os passos do roteiro `dsg-migration/1` (`steps[].op`, contrato seção 3.2), em frase de
# gente, para o relatório da simulação e da subida (fase 3). O passo que a tabela não
# conhece sai pelo nome cru.
PASSOS={
    'retire_value':'retirada de valor do domínio',
    'narrow_allowed':'redução dos valores aceitos',
    'add_field':'campo novo',
    'remove_field':'retirada de campo',
    'rename_field':'renome de campo',
    'swap_domain':'troca de domínio',
    'change_kind':'troca de tipo',
    'require_field':'campo que passa a obrigatório',
    'fill':'preenchimento de valor',
    'rename_class':'renome de classe',
    'retire_class':'retirada de classe',
    'split_class':'divisão de classe',
    'merge_classes':'fusão de classes',
    'change_geometry':'troca de geometria',
    'precision':'troca de precisão',
}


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
    return {'de':de,'para':para,'rotulo':fonte.get('rotulo') or fonte.get('label'),'relatorio':relatorio,
            'atualizacao_id':fonte.get('atualizacao_id'),
            'avisos_de_regra':fonte.get('avisos_de_regra') if isinstance(fonte.get('avisos_de_regra'),list) else None,
            # Fase 4: o destino das classes, como o SAP o diz (`classes_destino`).
            'classes_destino':fonte.get('classes_destino') if isinstance(fonte.get('classes_destino'),list) else None}


def perdas_do_relatorio(relatorio):
    """A perda MEDIDA por classe de um relatório 3.3 (`losses.by_class`), na forma do 409
    `modelo_com_perda`: [{classe, total}] em ordem de classe, só as classes com perda."""
    perdas=(relatorio or {}).get('losses') if isinstance((relatorio or {}).get('losses'),dict) else {}
    por_classe=perdas.get('by_class') if isinstance(perdas.get('by_class'),dict) else {}
    return [{'classe':str(c),'total':n} for c,n in sorted(por_classe.items()) if isinstance(n,int) and n>0]


def texto_por_classe(perdas):
    """'infra_ferrovia_l: 412; cobter_massa_dagua_a: 1' de [{classe, total}]; '' sem nenhuma."""
    return '; '.join(str(p.get('classe') or '?')+': '+str(p.get('total')) for p in perdas or []
                     if isinstance(p,dict) and isinstance(p.get('total'),int))


def texto_perda_aceita(relatorio,recibo=None,motivo=None):
    """O que se perdeu numa subida aplicada e o recibo: "Perda aceita: 3 valores (infra_x:
    2; infra_y: 1), com o motivo "...". Recibo: atualização do modelo nº 77; cada valor
    perdido, com o antes e o depois, fica nele." '' sem perda. A perda aceita é a NÃO
    integrada do clone (rodada 2 da fase 3); a que veio da base, já aceita na publicação,
    sai à parte, como informação, e nunca como aceita aqui."""
    medida=medida_do_aceite(relatorio)
    total=medida['total']
    base=medida['base']
    if total<=0:
        if not base: return ''
        n=base['total']
        return ('A revisão também perdeu '+str(n)+(' valor que veio' if n==1 else ' valores que vieram')+
                ' da base, perda já aceita na publicação do modelo na base; nenhuma edição não integrada deste clone se perdeu, '
                'e por isso não houve aceite aqui.')
    aceite=(relatorio or {}).get('accepted_loss') if isinstance((relatorio or {}).get('accepted_loss'),dict) else {}
    motivo=motivo or aceite.get('reason') or aceite.get('motivo')
    classes=texto_por_classe([{'classe':c,'total':n} for c,n in medida['por_classe'] or []])
    texto=('Perda aceita: '+str(total)+(' valor' if total==1 else ' valores')+(' ('+classes+')' if classes else '')+
           (', com o motivo "'+str(motivo).strip()+'"' if motivo else '')+'.')
    if recibo not in (None,''):
        texto+=' Recibo: atualização do modelo nº '+str(recibo)+'; cada valor perdido, com o antes e o depois, fica nele.'
    else:
        texto+=' Cada valor perdido, com o antes e o depois, fica no recibo da atualização.'
    if base:
        n=base['total']
        texto+=(' A revisão também perdeu '+str(n)+(' valor que veio' if n==1 else ' valores que vieram')+
                ' da base, perda já aceita na publicação do modelo na base, fora deste aceite.')
    return texto


def frase_subida(de,para,rotulo_para=None,relatorio=None,quem='clone da atividade',quando='',recibo=None,motivo=None,
                 avisos=None):
    """"O modelo do clone da atividade subiu de r1 para r2 (EDGV ...): 3 valores novos de
    domínio." ('' quando não subiu). `quando` vai depois do verbo ("antes de integrar").
    Com perda (fase 3), o que se perdeu por classe, o motivo e o recibo (`recibo`, o
    `atualizacao_id` da trilha do SAP)."""
    de=rev_int(de); para=rev_int(para)
    if de is None or para is None or para<=de: return ''
    texto='O modelo do '+quem+' subiu de r'+str(de)+' para r'+str(para)+(' '+quando if quando else '')
    if rotulo_para: texto+=' ('+str(rotulo_para)+')'
    mudou=resumo_mudancas((relatorio or {}).get('changes'))
    texto+=(': '+mudou if mudou else '')+'.'
    perda=texto_perda_aceita(relatorio,recibo,motivo)
    if perda: texto+=' '+perda
    # Rodada 3: os avisos de regra (`avisos` da linha do SAP; senão, os do relatório).
    regras=avisos_de_regra({'avisos_de_regra':avisos} if isinstance(avisos,list) else relatorio)
    if regras: texto+=' '+' '.join(regras)
    return texto


def frase_da_resposta(dados,antes=None,depois=None,quem='clone da atividade',quando=''):
    """A frase da subida pela resposta do SAP; sem `dados.modelo`, pelas revisões lidas
    antes e depois (`antes`, `depois`: dicts de `revisao`)."""
    modelo=modelo_da_resposta(dados)
    if modelo:
        return frase_subida(modelo['de'],modelo['para'],modelo.get('rotulo'),modelo.get('relatorio'),quem,quando,
                            modelo.get('atualizacao_id'),avisos=modelo.get('avisos_de_regra'))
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
COM_DETALHE=('open_session','phase_unsupported','label_reused','model_behind','model_ahead','class_unknown',
             'script_missing','script_extra','script_mismatch','script_invalid','multipart_existing')


def _alvo_do_passo(passo):
    """'troca de domínio em infra_ferrovia_l.limite_legal' de um passo (do roteiro, do
    esqueleto ou do `todo`), com o que houver."""
    op=passo.get('op')
    nome=PASSOS.get(op,str(op)) if op else ''
    classes=passo.get('class') or passo.get('classes') or passo.get('from')
    if isinstance(classes,list): classes=', '.join(str(c) for c in classes)
    campo=passo.get('field')
    alvo=(str(classes) if classes else '')+(('.' if classes else '')+str(campo) if campo else '')
    return (nome+(' em '+alvo if alvo and nome else alvo)).strip()


def _detalhe_roteiro(codigo,dados):
    """O detalhe das recusas do roteiro: as pendências `todo` (passo e texto), o
    esqueleto dos passos que faltam, os passos a mais e o par de versões."""
    if codigo=='script_invalid':
        todos=dados.get('todo') if dados.get('todo') is not None else dados.get('todos')
        if isinstance(todos,(str,dict)): todos=[todos]
        partes=[]
        for item in todos if isinstance(todos,list) else []:
            if isinstance(item,dict):
                passo=item.get('step',item.get('index',item.get('passo')))
                texto=item.get('todo') or item.get('text') or item.get('texto') or item.get('note') or ''
                alvo=_alvo_do_passo(item)
                partes.append(('passo '+str(passo) if passo is not None else 'passo')+(' ('+alvo+')' if alvo else '')+
                              (': '+str(texto) if texto else ''))
            elif item not in (None,''):
                partes.append(str(item))
        # `errors` (as falhas de esquema e de regra, texto ou {index, message}), depois dos `todo`.
        erros=dados.get('errors') if dados.get('errors') is not None else dados.get('erros')
        if isinstance(erros,(str,dict)): erros=[erros]
        falhas=[]
        for item in erros if isinstance(erros,list) else []:
            if isinstance(item,dict):
                passo=item.get('index',item.get('step'))
                texto=item.get('message') or item.get('mensagem') or ''
                if texto or passo is not None:
                    falhas.append(('passo '+str(passo)+': ' if passo is not None else '')+str(texto))
            elif item not in (None,''):
                falhas.append(str(item))
        blocos=(['pendências: '+'; '.join(partes)] if partes else [])+(['erros: '+'; '.join(falhas)] if falhas else [])
        return (' ('+'; '.join(blocos)+')') if blocos else ''
    if codigo=='script_missing':
        esqueleto=dados.get('steps_skeleton') or dados.get('esqueleto')
        if isinstance(esqueleto,dict): esqueleto=esqueleto.get('steps')
        passos=[p for p in esqueleto if isinstance(p,dict)] if isinstance(esqueleto,list) else []
        if not passos: return ''
        return (' ('+str(len(passos))+(' passo falta: ' if len(passos)==1 else ' passos faltam: ')+
                '; '.join(_alvo_do_passo(p) or '?' for p in passos)+')')
    if codigo=='script_extra':
        passos=dados.get('steps') or dados.get('extra')
        passos=[p for p in passos if isinstance(p,(dict,int))] if isinstance(passos,list) else []
        if not passos: return ''
        def um(p):
            if isinstance(p,int): return 'passo '+str(p)
            indice=p.get('index',p.get('step')); alvo=_alvo_do_passo(p)
            return ('passo '+str(indice) if indice is not None else 'passo')+(' ('+alvo+')' if alvo else '')
        return ' (passo a mais: '+'; '.join(um(p) for p in passos)+')'
    if codigo=='script_mismatch':
        # A forma da MOTOR (fase 3): `from` e `to` com `expected` (o rótulo da revisão
        # corrente e o `version` do documento novo) e `got` (o que o roteiro declara).
        de=dados.get('from') or dados.get('de'); para=dados.get('to') or dados.get('para')
        if isinstance(de,dict) and ('got' in de or 'expected' in de) or isinstance(para,dict) and ('got' in para or 'expected' in para):
            de=de if isinstance(de,dict) else {}; para=para if isinstance(para,dict) else {}
            # MOTOR, fase 3, rodada 2: `model` `{expected, got}`, o nome da modelagem.
            modelo=dados.get('model') if isinstance(dados.get('model'),dict) else {}
            outro=modelo.get('got') and modelo.get('expected') and modelo.get('got')!=modelo.get('expected')
            return (' (o roteiro'+(' é da modelagem "'+str(modelo['got'])+'" e' if outro else '')+
                    ' vai de "'+str(de.get('got') or '?')+'" para "'+str(para.get('got') or '?')+
                    '", e a passagem é '+('da "'+str(modelo['expected'])+'", ' if outro else '')+
                    'de "'+str(de.get('expected') or '?')+'" para "'+str(para.get('expected') or '?')+'")')
        esperado=dados.get('expected') or dados.get('esperado')
        de=de.get('version') if isinstance(de,dict) else de
        para=para.get('version') if isinstance(para,dict) else para
        if not (de or para): return ''
        return (' (o roteiro vai de "'+str(de or '?')+'" para "'+str(para or '?')+'"'+
                (', e a base pede '+json.dumps(esperado,ensure_ascii=False) if esperado else '')+')')
    return ''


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
    if codigo.startswith('script_'): return _detalhe_roteiro(codigo,dados)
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
    if codigo=='multipart_existing':
        listadas=[l for l in (dados.get('listed') or []) if isinstance(l,dict)]
        total=dados.get('total')
        if not isinstance(total,int) or total<1: return ''
        nomes=[str(l.get('class'))+'/'+str(l.get('id'))+' ('+str(l.get('parts'))+' partes)' for l in listadas[:5]]
        resto=total-len(nomes)
        return (' ('+str(total)+(' feição' if total==1 else ' feições')+(': '+'; '.join(nomes) if nomes else '')+
                ('; e mais '+str(resto) if nomes and resto>0 else '')+')')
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


# A perda (fase 3, roteiro declarado): medida antes, aceita com motivo, com recibo ---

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
        linhas.append({'classe':perda.get('class',perda.get('classe')),
                       'feicao':perda.get('dsg_id',perda.get('feicao',perda.get('geocodigo'))),
                       'passo':perda.get('step',perda.get('passo')),'campo':perda.get('field',perda.get('campo')) or '',
                       'antes':perda.get('before',perda.get('antes')),'depois':perda.get('after',perda.get('depois')),
                       'nao_integrada':bool(perda.get('unintegrated',perda.get('nao_integrada')))})
    total=dados.get('total') if isinstance(dados.get('total'),int) else len(linhas)
    return linhas,total,dados.get('atualizacao_id')


def amostra_da_recusa(dados):
    """As linhas de amostra do 409 `modelo_com_perda` (SAP 3.65.0: `dados.amostra`, até 50
    linhas `{classe, geocodigo, passo, campo, antes, depois, nao_integrada}`, o
    `losses.sample` do motor nos nomes do SAP), na forma das linhas de `perdas_da_recusa`;
    [] sem elas."""
    lista=(dados or {}).get('amostra') if isinstance(dados,dict) else None
    if not isinstance(lista,list): return []
    return [l for l in perdas_da_recusa({'perdas':[p for p in lista if isinstance(p,dict)]})[0] if not l.get('resumo')]


# A perda da revisão que a base já aceitou na publicação, que o SAP manda à parte no 409
# (rodada 2 da fase 3, achado 2 da revisão cruzada). As chaves que o plugin lê, na ordem.
CHAVES_PERDA_DA_BASE=('ja_aceita_na_base','perda_ja_aceita','perda_da_base','ja_aceita')


def _contagem_por_classe(valor):
    """[(classe, n)] em ordem de classe, só n > 0, de [{classe, total}] ou de {classe: n};
    None quando não se lê nada."""
    pares=[]
    if isinstance(valor,dict):
        pares=[(str(c),n) for c,n in valor.items()]
    elif isinstance(valor,list):
        for item in valor:
            if not isinstance(item,dict): return None
            if any(k in item for k in ('dsg_id','feicao','geocodigo','field','campo','before','antes')): return None
            pares.append((str(item.get('classe',item.get('class')) or '?'),item.get('total',item.get('quantidade'))))
    else:
        return None
    return sorted((c,n) for c,n in pares if isinstance(n,int) and not isinstance(n,bool) and n>0)


def _soma(pares):
    return sum(n for _,n in pares or [])


def _amostra_do_relatorio(relatorio):
    perdas=relatorio.get('losses') if isinstance(relatorio.get('losses'),dict) else {}
    lista=perdas.get('sample')
    if not isinstance(lista,list): return []
    return [l for l in perdas_da_recusa({'perdas':[p for p in lista if isinstance(p,dict)]})[0] if not l.get('resumo')]


def medida_do_aceite(fonte):
    """A perda que o aceite cobre e a que só se informa (rodada 2 da fase 3, achados 2 e 3 da
    revisão cruzada). Na subida de um clone, o aceite cobre só a perda NÃO integrada do
    próprio clone (o motor exige o aceite só dela, `losses.unintegrated`); a perda dos
    valores que vieram do pai já foi aceita na publicação da base e não se soma.

    `fonte` é o 409 `modelo_com_perda` (`dados`) ou o relatório 3.3 (com `losses`).
    Devolve {total, por_classe, amostra, linhas, base}: `total` a perda não integrada,
    `por_classe` [(classe, n)] dela ou None quando não se sabe por classe, `amostra` as
    linhas dela (até 50), `linhas` True quando o 409 trouxe as linhas do motor no lugar da
    contagem, e `base` {total, por_classe, por, em, motivo} da perda já aceita na base, ou
    None. O 409 da 3.65.0 mandava por classe a perda inteira e no total só a não
    integrada: a classe só vale como a do aceite quando soma o total."""
    fonte=fonte if isinstance(fonte,dict) else {}
    base=None
    if isinstance(fonte.get('losses'),dict):
        perdas=fonte['losses']
        total_revisao=perdas.get('total') if isinstance(perdas.get('total'),int) else 0
        propria=perdas.get('unintegrated') if isinstance(perdas.get('unintegrated'),int) else total_revisao
        todas=_contagem_por_classe(perdas.get('by_class')) or []
        amostra=[l for l in _amostra_do_relatorio(fonte) if l.get('nao_integrada')]
        linhas=False
        sobra=max(total_revisao-propria,0)
        # Rodada 3: o motor dá a não integrada por classe (`unintegrated_by_class`): exata.
        exatas=(_contagem_por_classe(perdas.get('unintegrated_by_class'))
                if isinstance(perdas.get('unintegrated_by_class'),dict) else None)
    else:
        exatas=None
        lidas,total,_=perdas_da_recusa(fonte)
        linhas=bool(lidas) and not any(l.get('resumo') for l in lidas)
        if linhas:
            amostra=[l for l in lidas if l.get('nao_integrada')]
            por={}
            for l in lidas: por[str(l.get('classe') or '?')]=por.get(str(l.get('classe') or '?'),0)+1
            todas=sorted(por.items())
            propria=total if isinstance(total,int) else len(amostra)
        else:
            todas=_contagem_por_classe(fonte.get('perdas')) or []
            amostra=[l for l in amostra_da_recusa(fonte) if l.get('nao_integrada')]
            propria=total if isinstance(total,int) else _soma(todas)
        sobra=max(_soma(todas)-propria,0)
        for chave in CHAVES_PERDA_DA_BASE:
            if isinstance(fonte.get(chave),dict):
                lida=fonte[chave]
                base_classes=_contagem_por_classe(lida.get('perdas',lida.get('por_classe',lida.get('by_class'))))
                base_total=lida.get('total') if isinstance(lida.get('total'),int) else _soma(base_classes)
                base={'total':base_total,'por_classe':base_classes,
                      'por':lida.get('por',lida.get('aceita_por',lida.get('by'))),
                      'em':lida.get('em',lida.get('at')),'motivo':lida.get('motivo',lida.get('reason')),
                      # SAP 3.65.0, rodada 2: quem aceitou, publicação a publicação.
                      'aceites':[a for a in lida.get('aceites') or [] if isinstance(a,dict)]}
                break
    # A perda do aceite por classe: a lista que soma o total; senão, a amostra que a cobre inteira.
    # `por_classe_parcial` (SAP 3.65.0, rodada 2): a classe saiu da amostra e não cobre a perda.
    if propria<=0:
        por_classe=[]
    elif exatas is not None and _soma(exatas)==propria:
        por_classe=exatas
    elif fonte.get('por_classe_parcial') is True and len(amostra)!=propria:
        por_classe=None
    elif todas and _soma(todas)==propria and (base is not None or not sobra):
        por_classe=todas
    elif len(amostra)==propria:
        contagem={}
        for l in amostra: contagem[str(l.get('classe') or '?')]=contagem.get(str(l.get('classe') or '?'),0)+1
        por_classe=sorted(contagem.items())
    else:
        por_classe=None
    if base is None and sobra>0:
        restante=None
        if por_classe is not None and todas:
            mapa=dict(por_classe)
            restante=[(c,n-mapa.get(c,0)) for c,n in todas if n-mapa.get(c,0)>0]
        base={'total':sobra,'por_classe':restante,'por':None,'em':None,'motivo':None}
    if base is not None and not base.get('total'): base=None
    return {'total':propria,'por_classe':por_classe,'amostra':amostra,'linhas':linhas,'base':base}


def exige_aceite(linha=None,relatorio=None):
    """Se a subida pede o aceite da perda (rodada 3 da fase 3): a chave de decisão do SAP
    (`exige_aceite` na linha da trilha e na simulação: no clone, a perda NÃO integrada
    medida); sem ela (o SAP de antes), a medida do aceite do relatório."""
    if isinstance(linha,dict) and isinstance(linha.get('exige_aceite'),bool):
        return linha['exige_aceite']
    return medida_do_aceite(relatorio if relatorio is not None else linha)['total']>0


def avisos_de_regra(fonte):
    """Os avisos de regra de topologia (regra que cita código que sai do domínio, que não
    bloqueia), rodada 3 da fase 3: `avisos_de_regra` do SAP (`[{regra, classe, campo,
    codigo, mensagem}]`) ou, no relatório do motor, `rules.warnings` (`{rule, class, field,
    code, message}`; o texto do serviço anterior vale como a mensagem). Uma frase por aviso."""
    fonte=fonte if isinstance(fonte,dict) else {}
    lista=fonte.get('avisos_de_regra')
    if not isinstance(lista,list):
        regras=fonte.get('rules') if isinstance(fonte.get('rules'),dict) else {}
        lista=regras.get('warnings') if isinstance(regras.get('warnings'),list) else []
    frases=[]
    for aviso in lista:
        if not isinstance(aviso,dict): aviso={'mensagem':aviso}
        um=lambda *chaves:next((aviso[k] for k in chaves if aviso.get(k) not in (None,'')),None)
        regra,classe,campo,codigo,mensagem=(um('regra','rule'),um('classe','class'),um('campo','field'),
                                            um('codigo','code'),um('mensagem','message'))
        if isinstance(codigo,list): codigo=', '.join(str(c) for c in codigo)
        onde=('.'.join(str(x) for x in (classe,campo) if x))
        detalhe='; '.join(x for x in (('regra '+str(regra)) if regra else '',onde,('código '+str(codigo)) if codigo else '') if x)
        texto=str(mensagem) if mensagem else ('a regra cita código que sai do domínio' if (regra or onde) else '')
        if not texto: continue
        frases.append('Aviso de regra (não bloqueia): '+texto+(' ('+detalhe+')' if detalhe else '')+'.')
    return frases


def texto_perda_da_base(base,gerente=False):
    """A perda já aceita na base, só como informação: ela não entra no aceite."""
    if not isinstance(base,dict) or not base.get('total'): return ''
    n=base['total']
    # A classe só quando soma o total (a do SAP sai da amostra, que pode não cobrir a perda).
    classes=(texto_por_classe([{'classe':c,'total':k} for c,k in base.get('por_classe') or []])
             if _soma(base.get('por_classe'))==n else '')
    def um(por,em,motivo):
        return ((' por '+str(por) if por else '')+(' em '+hora_brasilia(em) if em else '')+
                (', com o motivo "'+str(motivo).strip()+'"' if motivo else ''))
    aceites=base.get('aceites') or []
    if aceites:
        # SAP 3.65.0, rodada 2: cada publicação da base que perdeu valor, com quem aceitou.
        quem=' ('+'; '.join(('r'+str(a.get('modelo_rev')) if a.get('modelo_rev') is not None else 'publicação')+
                            (', '+str(a['rotulo']) if a.get('rotulo') else '')+
                            (': '+str(a['total'])+(' valor' if a.get('total')==1 else ' valores') if isinstance(a.get('total'),int) else '')+
                            um(a.get('por'),a.get('em'),a.get('motivo')) for a in aceites)+')'
    else:
        quem=um(base.get('por'),base.get('em'),base.get('motivo'))
    return ('Só para informação: a revisão também perde '+str(n)+(' valor' if n==1 else ' valores')+
            (' ('+classes+')' if classes else '')+' que '+('veio' if n==1 else 'vieram')+' da base, e essa perda '
            'já foi aceita na publicação do modelo na base'+quem+'. Ela não entra neste aceite nem nesta contagem.')


def perda_da_linha(linha):
    """A perda de uma linha da trilha da subida (`GET /modelo/atualizacao/:id`, SAP 3.65.0,
    rodada 2) na forma do 409: `perdas`, `amostra` e `perdas_nao_integradas_medidas` da
    perda NÃO integrada, `ja_aceita_na_base` com quem aceitou; None sem a chave (o SAP de
    antes: quem chama lê o relatório)."""
    linha=linha if isinstance(linha,dict) else {}
    if not isinstance(linha.get('ja_aceita_na_base'),dict): return None
    total=linha.get('perdas_nao_integradas_medidas')
    return {'atualizacao_id':linha.get('id'),'total':total if isinstance(total,int) else 0,
            'perdas':linha.get('perdas') if isinstance(linha.get('perdas'),list) else [],
            'amostra':linha.get('amostra') if isinstance(linha.get('amostra'),list) else [],
            'por_classe_parcial':linha.get('por_classe_parcial'),'ja_aceita_na_base':linha['ja_aceita_na_base'],
            # Fase 4 (regra 15): as feições que mudam de classe e as sem destino, e o destino.
            **{k:linha[k] for k in ('identidade','identity','reclassificadas','sem_destino','classes_destino') if k in linha}}


def texto_amostra(mostradas,total):
    """A legenda da tabela da amostra no diálogo da perda."""
    if not mostradas: return ''
    return ('Amostra: '+str(mostradas)+(' valor' if mostradas==1 else ' valores')+
            (' de '+str(total) if isinstance(total,int) and total>mostradas else '')+', com o antes e o depois.')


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


def texto_perdas(total,mostradas,acao='Atualizar',por_classe=False,gerente=False,mudou=False,identidade=None):
    """O cabeçalho do diálogo de perda (`por_classe`: a lista é a contagem por classe;
    `gerente`: o aceite é do gerente, na atualização do lote; `mudou`: a medida é nova,
    o SAP mediu de novo depois do aceite anterior). A medida vem ANTES: nada mudou ainda."""
    if not total and identidade:
        # Fase 4 (regra 15): nenhum valor se perde, mas feição muda de classe ou fica sem destino.
        return ('Nada mudou ainda. '+('A medida mudou desde o aceite anterior: ' if mudou else '')+'Nenhum valor de '
                'edição se perde, mas a revisão nova do modelo muda feições de classe ou as deixa sem destino (abaixo). '
                'O "'+acao+'" só segue com o aceite, e o motivo fica na trilha'+('.' if gerente else ', visível ao gerente.'))
    if not total:
        return ('O SAP pediu o aceite de perda, mas não mandou a medida. Nada mudou ainda; não aceite sem a lista: '
                'avise o '+('responsável pela publicação do modelo' if gerente else 'gerente')+' com o código da recusa.')
    # `gerente` em texto: de quem é a edição (rodada 2: "da atividade levada a campo", no
    # Gerente, na finalização do campo); True, a do lote.
    quem=(' '+gerente.strip()) if isinstance(gerente,str) and gerente.strip() else (' do lote' if gerente else '')
    texto=('Nada mudou ainda. '+('A medida mudou desde o aceite anterior: ' if mudou else '')+
           str(total)+(' valor de edição não integrada'+quem+' se perde' if total==1 else
                       ' valores de edições não integradas'+quem+' se perdem')+
           ' na revisão nova do modelo. O "'+acao+'" só segue com o aceite, e o motivo fica na trilha'+
           ('.' if gerente else ', visível ao gerente.'))
    if por_classe: texto+=' A lista conta os valores por classe; cada valor, com o antes e o depois, fica no recibo da atualização.'
    elif mostradas<total: texto+=' A lista mostra '+str(mostradas)+' de '+str(total)+'.'
    return texto


def medida_da_perda(dados):
    """A medida de um 409 `modelo_com_perda` para comparar duas medidas: (total, [(classe,
    quantidade)...]) da perda NÃO integrada que o aceite cobre (`medida_do_aceite`); a
    lista vazia quando não se sabe por classe."""
    medida=medida_do_aceite(dados)
    return medida['total'],list(medida['por_classe'] or [])


def medida_para_comparar(dados):
    """O que decide se a recusa repetida do 409 `modelo_com_perda` é medida NOVA (pergunta
    de novo) ou a mesma (sobe como veio): os valores (`medida_da_perda`) e, da fase 4, as
    feições que saem da classe (`medida_identidade`, sem a amostra, que é exemplo e não
    medida). O SAP ("A identidade também mudou") e o motor (`expected.identity`) tratam a
    identidade que mudou, com os mesmos valores, como medida nova (revisão cruzada da
    fase 4, achado 9)."""
    identidade=medida_identidade(dados) if isinstance(dados,dict) else None
    if identidade:
        identidade=json.dumps({k:v for k,v in identidade.items() if k!='amostra'},sort_keys=True,default=str)
    return medida_da_perda(dados),identidade


def texto_perda_nao_aceita(dados=None,acao='Atualizar'):
    """A frase de quem não aceitou a perda: nada mudou, o que se perderia (a medida por
    classe) e a saída (regra 4: a atividade segue em execução no modelo de antes)."""
    total,por_classe=medida_da_perda(dados)
    classes=texto_por_classe([{'classe':c,'total':n} for c,n in por_classe])
    medida=(' (perderia '+str(total)+(' valor' if total==1 else ' valores')+(': '+classes if classes else '')+')'
            if isinstance(total,int) and total>0 else '')
    return (PERDA_NAO_ACEITA.replace('nada mudou,','nada mudou'+medida+',',1)+' '+
            SAIDA_PERDA_NAO_ACEITA.get(acao,SAIDA_PERDA_NAO_ACEITA['Atualizar']))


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


def resumo_relatorio(relatorio,de=None,para=None,avisos=None):
    """O relatório da simulação ou da atualização (seção 3.3) em linhas para o gerente ler.
    `avisos`: os `avisos_de_regra` da linha do SAP (senão, os `rules.warnings` do relatório)."""
    relatorio=relatorio if isinstance(relatorio,dict) else {}
    de=rev_int(relatorio.get('from_rev',de)); para=rev_int(relatorio.get('to_rev',para))
    linhas=['De '+('r'+str(de) if de else '?')+' para '+('r'+str(para) if para else '?')+
            (' (simulação: nada mudou).' if relatorio.get('dry_run') else '.')]
    mudou=resumo_mudancas(relatorio.get('changes'))
    linhas.append('Mudanças: '+(mudou if mudou else 'nenhuma informada')+'.')
    novas=classes_novas(relatorio)
    if novas: linhas.append('Classes novas: '+', '.join(novas)+'.')
    perdas=relatorio.get('losses') if isinstance(relatorio.get('losses'),dict) else {}
    total=perdas.get('total') or 0
    linhas.append('Perdas na revisão: '+str(total)+'.')
    # Fase 3: a perda medida por classe e os passos do roteiro, com as linhas regravadas.
    classes=texto_por_classe(perdas_do_relatorio(relatorio))
    if classes: linhas.append('Perdas por classe na revisão: '+classes+'.')
    # Rodada 2: o aceite cobre só a perda não integrada; a que veio da base já foi aceita lá.
    if total:
        medida=medida_do_aceite(relatorio)
        propria=texto_por_classe([{'classe':c,'total':n} for c,n in medida['por_classe'] or []])
        linhas.append('Em edição não integrada deste clone, a perda que pede o aceite: '+str(medida['total'])+
                      (' ('+propria+')' if propria else '')+'.')
        if medida['base']:
            linhas.append('Já aceitas na publicação do modelo na base (só informação, fora do aceite): '+
                          str(medida['base']['total'])+'.')
    passos=resumo_passos(relatorio)
    if passos: linhas.append('Passos do roteiro: '+passos+'.')
    # Fase 4: o destino das classes e as feições que mudam de classe ou ficam sem destino.
    destinos=destinos_de_classe(relatorio)
    if destinos:
        linhas.append('Classes: '+'; '.join(texto_destino(c,d) for c,d in sorted(destinos.items()))+'.')
    geometrias=geometrias_trocadas(relatorio)
    if geometrias:
        linhas.append('Tipo geométrico: '+'; '.join(c+' para '+str(g.get('para') or '?')+
                                                     (' ('+str(g['regra'])+')' if g.get('regra') else '')
                                                     for c,g in sorted(geometrias.items()))+'.')
    identidade=texto_identidade(medida_identidade(relatorio))
    if identidade: linhas.append(identidade)
    for aviso in relatorio.get('warnings') or []:
        linhas.append('Aviso: '+str(aviso))
    # Rodada 3: os avisos de regra de topologia, que não bloqueiam.
    linhas.extend(avisos_de_regra({'avisos_de_regra':avisos} if isinstance(avisos,list) else relatorio))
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
    if not chaves and not linha.get('classes_destino'): return ''
    sem=_classes_da_linha(linha,'classes_sem_camada'); receber=_classes_da_linha(linha,'classes_a_receber')
    partes=[]
    if sem: partes.append('sem camada: '+', '.join(sem))
    if receber: partes.append('a receber: '+', '.join(receber))
    # Fase 4: as classes que a última revisão renomeou ou tirou (`classes_destino` da linha).
    mexidas=classes_mexidas(linha)
    if mexidas: partes.append(mexidas)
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
    # Fase 4: a camada que seguiu a classe renomeada, saiu do projeto ou se recriou.
    camadas=texto_camadas_de_classe(relidas)
    if camadas: partes.append(camadas)
    return ' '.join(partes)


def total_perdas(relatorio):
    perdas=(relatorio or {}).get('losses') if isinstance((relatorio or {}).get('losses'),dict) else {}
    total=perdas.get('total')
    return total if isinstance(total,int) else 0


def resumo_passos(relatorio):
    """Os passos do roteiro de um relatório 3.3 (`steps`, ligados às mudanças por `step`):
    'troca de domínio em infra_ferrovia_l.limite_legal (1834 linhas regravadas, 412 valores
    perdidos)'; '' sem passos."""
    relatorio=relatorio if isinstance(relatorio,dict) else {}
    mudancas=[m for m in relatorio.get('changes') or [] if isinstance(m,dict)]
    partes=[]
    for passo in relatorio.get('steps') or []:
        if not isinstance(passo,dict): continue
        indice=passo.get('index')
        alvos=[]
        for m in mudancas:
            if m.get('step')!=indice or indice is None: continue
            alvo=(str(m.get('class') or '')+('.'+str(m['field']) if m.get('field') else '')).strip('.')
            if alvo and alvo not in alvos: alvos.append(alvo)
        nome=PASSOS.get(passo.get('op'),str(passo.get('op') or '?'))
        numeros=[]
        if isinstance(passo.get('rows_rewritten'),int):
            n=passo['rows_rewritten']; numeros.append(str(n)+(' linha regravada' if n==1 else ' linhas regravadas'))
        if isinstance(passo.get('losses'),int):
            n=passo['losses']; numeros.append(str(n)+(' valor perdido' if n==1 else ' valores perdidos'))
        partes.append(nome+(' em '+', '.join(alvos) if alvos else '')+(' ('+', '.join(numeros)+')' if numeros else ''))
    return '; '.join(partes)


def perdas_aceitas_da_linha(linha):
    """As perdas aceitas de uma linha de `GET /versionamento/repositorios` (`perdas_aceitas`,
    pedido da PLUGINS nos Desvios da fase 3), cada uma {atualizacao_id, de, para, total,
    por_classe, motivo, por, em, origem}; a linha que traz só os campos soltos da trilha
    (`aceite_perda_motivo`) vira uma entrada. None quando o SAP não manda nada disso."""
    linha=linha if isinstance(linha,dict) else {}
    lista=linha.get('perdas_aceitas')
    if lista is None and isinstance(linha.get('perda_aceita'),dict): lista=[linha['perda_aceita']]
    if lista is None and linha.get('aceite_perda_motivo'):
        lista=[{'motivo':linha.get('aceite_perda_motivo'),'por':linha.get('aceite_perda_por'),
                'total':linha.get('perdas_nao_integradas')}]
    if lista is None: return None
    return [p for p in lista if isinstance(p,dict)]


def coluna_perda(linha):
    """A coluna "Perda aceita" do Acompanhar Versionamento: '' sem perda aceita, "não
    informada" quando o SAP não manda a chave, senão '12 valores, por Cb Silva' (a última;
    com mais de uma, o número delas)."""
    if isinstance(linha,dict) and linha.get('papel')=='base': return ''
    perdas=perdas_aceitas_da_linha(linha)
    if perdas is None: return NAO_INFORMADA
    if not perdas: return ''
    ultima=perdas[-1]
    total=sum(p.get('total') for p in perdas if isinstance(p.get('total'),int))
    texto=(str(total)+(' valor' if total==1 else ' valores')) if total else 'perda aceita'
    if ultima.get('por'): texto+=', por '+str(ultima['por'])
    if len(perdas)>1: texto+=' ('+str(len(perdas))+' aceites)'
    return texto


def dica_perda(linha):
    """A dica da coluna "Perda aceita": cada aceite com a revisão, quem, quando (Brasília),
    o motivo, a medida por classe e o recibo."""
    linhas=[]
    for p in perdas_aceitas_da_linha(linha) or []:
        de=rev_int(p.get('de')); para=rev_int(p.get('para'))
        cabeca=('r'+str(de)+' para r'+str(para)+': ' if de is not None and para is not None else '')
        total=p.get('total')
        texto=cabeca+((str(total)+(' valor perdido' if total==1 else ' valores perdidos')) if isinstance(total,int) else 'perda')
        if p.get('por'): texto+=', aceita por '+str(p['por'])
        if p.get('em'): texto+=' em '+hora_brasilia(p['em'])
        classes=texto_por_classe(p.get('por_classe'))
        if classes: texto+=' ('+classes+')'
        if p.get('motivo'): texto+='. Motivo: "'+str(p['motivo']).strip()+'"'
        if p.get('atualizacao_id') is not None: texto+='. Recibo: atualização do modelo nº '+str(p['atualizacao_id'])
        linhas.append(texto+'.')
    return '\n'.join(linhas)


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
        # Fase 4 (2.14.0): as classes que a publicação renomeou ou tirou, o que o SAP
        # acompanhou e o que ficou para o gerente (`identidade` da linha, SAP 3.66.0).
        mexidas=texto_classes_para_o_gerente(p)
        if mexidas: texto+=' '+mexidas
    texto+=' A publicação de revisão nova é feita no SAP web, que mostra o relatório inteiro.'
    classes=texto_classes_da_base(dados)
    return texto+(' '+classes if classes else '')


# Fase 4: classe e geometria (FASE4-REGRAS; o que o plugin lê está nos "Desvios",
# linha "PLUGINS (fase 4)") ---------------------------------------------------------

# O que acontece com a classe na revisão nova, em português, e a palavra da camada.
ACOES_CLASSE={'renomeada':'renomeada','retirada':'retirada','transferida':'retirada e transferida',
              'dividida':'dividida','fundida':'fundida'}
# Os passos do roteiro de identidade, pelo `op`, e a ação que cada um dá à classe de origem.
PASSOS_IDENTIDADE=('rename_class','retire_class','split_class','merge_classes')


def _lista(valor):
    if valor is None: return []
    if isinstance(valor,(list,tuple)): return [str(v) for v in valor if v not in (None,'')]
    return [str(valor)] if str(valor) else []


def _destino_do_passo(passo):
    """[(classe de origem, {acao, para, motivo})] de um passo do roteiro, na forma do
    `dsg-migration/1` (seção 3.2) ou na do relatório do motor (fase 4: cada passo traz
    também `from` e `to` em listas); [] sem os membros do passo."""
    op=passo.get('op'); motivo=passo.get('reason')
    origem=_lista(passo.get('class')) or _lista(passo.get('from'))
    if op=='rename_class' and origem and _lista(passo.get('to')):
        return [(origem[0],{'acao':'renomeada','para':_lista(passo['to'])[:1],'motivo':None})]
    if op=='retire_class' and origem:
        transfere=passo.get('disposition')=='transfer' or (passo.get('disposition') is None and bool(_lista(passo.get('to'))))
        return [(origem[0],{'acao':'transferida' if transfere else 'retirada',
                            'para':_lista(passo.get('to')) if transfere else [],'motivo':motivo})]
    if op=='split_class' and origem:
        para=[]
        for regra in passo.get('rules') or []:
            if isinstance(regra,dict): para.extend(c for c in _lista(regra.get('to')) if c not in para)
        senao=passo.get('else') if isinstance(passo.get('else'),dict) else {}
        para.extend(c for c in _lista(senao.get('to')) if c not in para)
        para.extend(c for c in _lista(passo.get('to')) if c not in para and c!=origem[0])
        return [(origem[0],{'acao':'dividida','para':para,'motivo':motivo})]
    if op=='merge_classes' and origem and _lista(passo.get('to')):
        para=_lista(passo['to'])
        return [(c,{'acao':'fundida','para':para,'motivo':motivo}) for c in origem if c not in para]
    return []


def _relatorio_de(fonte):
    fonte=fonte if isinstance(fonte,dict) else {}
    if isinstance(fonte.get('relatorio'),dict): return fonte['relatorio']
    return fonte


def destinos_de_classe(fonte):
    """{classe: {acao, para: [...], motivo}} das classes que a revisão renomeia, retira,
    divide ou funde (fase 4). `fonte` é a linha da trilha, o 409, `dados.modelo` do
    Atualizar ou o relatório 3.3. Lê, na ordem: `classes_destino` do SAP; os passos do
    roteiro com os membros do passo (`steps`, `roteiro.steps`); os `changes` do motor
    (`class_renamed` com `to` ou `detail.to`, `class_retired` com `detail`)."""
    fonte=fonte if isinstance(fonte,dict) else {}
    relatorio=_relatorio_de(fonte)
    saida={}
    for lugar in (fonte,relatorio):
        for item in lugar.get('classes_destino') or []:
            if not isinstance(item,dict) or not item.get('classe'): continue
            acao=str(item.get('acao') or 'retirada')
            saida[str(item['classe'])]={'acao':acao if acao in ACOES_CLASSE else 'retirada',
                                        'para':_lista(item.get('para')),'motivo':item.get('motivo')}
    if saida: return saida
    # O pacote do SAP 3.66.0: as classes da atividade que a base tirou do modelo.
    acoes={'retire_class':'retirada','split_class':'dividida','merge_classes':'fundida'}
    for item in fonte.get('classes_retiradas') or []:
        if isinstance(item,dict) and item.get('classe'):
            para=_lista(item.get('para'))
            acao=acoes.get(item.get('op'),'retirada')
            saida[str(item['classe'])]={'acao':'transferida' if acao=='retirada' and para else acao,'para':para,'motivo':None}
    if saida: return saida
    roteiro=relatorio.get('roteiro') if isinstance(relatorio.get('roteiro'),dict) else {}
    for passos in (relatorio.get('steps'),roteiro.get('steps'),fonte.get('steps')):
        for passo in passos or []:
            if isinstance(passo,dict):
                for classe,destino in _destino_do_passo(passo): saida.setdefault(classe,destino)
    if saida: return saida
    for mudanca in relatorio.get('changes') or []:
        if not isinstance(mudanca,dict) or not mudanca.get('class'): continue
        detalhe=mudanca.get('detail') if isinstance(mudanca.get('detail'),dict) else {}
        kind=mudanca.get('kind')
        if kind=='class_renamed':
            # Fase 4 (MOTOR, "Desvios"): `class` é o nome novo e `detail` diz o velho.
            velho=(mudanca['detail'] if isinstance(mudanca.get('detail'),str) and mudanca['detail'].strip() and
                   ' ' not in mudanca['detail'].strip() else detalhe.get('from') or detalhe.get('old'))
            if velho: saida[str(velho).strip()]={'acao':'renomeada','para':[str(mudanca['class'])],'motivo':None}
        elif kind=='class_retired':
            transfere=detalhe.get('disposition')=='transfer'
            saida.setdefault(str(mudanca['class']),{'acao':'transferida' if transfere else 'retirada',
                                                    'para':_lista(detalhe.get('to')) if transfere else [],
                                                    'motivo':detalhe.get('reason')})
    return saida


def geometrias_trocadas(fonte):
    """{classe: {para, regra}} das classes com o tipo geométrico trocado (`change_geometry`,
    ou `geometry_changed` com `detail.to`)."""
    relatorio=_relatorio_de(fonte); saida={}
    roteiro=relatorio.get('roteiro') if isinstance(relatorio.get('roteiro'),dict) else {}
    for passos in (relatorio.get('steps'),roteiro.get('steps')):
        for passo in passos or []:
            if isinstance(passo,dict) and passo.get('op')=='change_geometry' and passo.get('class'):
                saida[str(passo['class'])]={'para':passo.get('to'),'regra':passo.get('rule')}
    for mudanca in relatorio.get('changes') or []:
        if isinstance(mudanca,dict) and mudanca.get('kind')=='geometry_changed' and mudanca.get('class'):
            detalhe=mudanca.get('detail') if isinstance(mudanca.get('detail'),dict) else {}
            saida.setdefault(str(mudanca['class']),{'para':detalhe.get('to'),'regra':detalhe.get('rule')})
    return saida


def _inteiro(valor):
    if isinstance(valor,dict): valor=valor.get('total')
    return valor if isinstance(valor,int) and not isinstance(valor,bool) else None


def _por_classe_valido(pares,total):
    """O por classe só vale quando soma o total lido junto (regra 13); None senão."""
    if pares is None: return None
    return pares if sum(n for *_,n in pares)==(total or 0) else None


def medida_identidade(fonte):
    """As feições que a revisão tira da classe (regra 15), à parte dos valores, ou None
    sem nenhuma: {total, por_classe, reclassificadas, por_destino: [(de, para, n)],
    depreciadas, depreciadas_por_classe, divididas, divididas_por_classe, sem_destino,
    sem_destino_por_classe, nao_integradas}. Lê o objeto `identity` do relatório do motor
    (ou `identidade` do SAP, a mesma forma: `total`, `by_class`, `reclassified`,
    `reclassified_by_class: {de: {para: n}}`, `deprecated`, `split`, `without_destination`,
    cada um com o `_by_class`, e `unintegrated`), e, sem ele, a forma do pedido da
    PLUGINS nos "Desvios" (`reclassificadas`, `sem_destino`). Renome, `wrap` e precisão
    não entram (projeção). O por classe que não soma o total sai None (regra 13)."""
    fonte=fonte if isinstance(fonte,dict) else {}
    relatorio=_relatorio_de(fonte)
    sap=next((o for o in (fonte.get('identidade'),relatorio.get('identidade')) if isinstance(o,dict) and
              ('mudam_de_classe' in o or 'reclassificadas' in o and not isinstance(o.get('reclassificadas'),dict))),None)
    objeto=next((o for o in (fonte.get('identity'),relatorio.get('identity')) if isinstance(o,dict)),None)
    if sap is not None:
        medida=_medida_do_sap(sap)
    elif objeto is not None:
        def par(chave):
            n=_inteiro(objeto.get(chave)) or 0
            return n,_por_classe_valido(_contagem_por_classe(objeto.get(chave+'_by_class')) or [],n)
        rec=_inteiro(objeto.get('reclassified')) or 0
        mapa=objeto.get('reclassified_by_class') if isinstance(objeto.get('reclassified_by_class'),dict) else {}
        por_destino=[(str(de),str(para),n) for de,destinos in sorted(mapa.items()) if isinstance(destinos,dict)
                     for para,n in sorted(destinos.items()) if isinstance(n,int) and n>0]
        dep,dep_por=par('deprecated'); div,div_por=par('split'); sem,sem_por=par('without_destination')
        total=_inteiro(objeto.get('total'))
        total=total if total is not None else rec+dep+div+sem
        medida={'total':total,'por_classe':_por_classe_valido(_contagem_por_classe(objeto.get('by_class')) or [],total),
                'reclassificadas':rec,'por_destino':_por_classe_valido(por_destino,rec),
                'depreciadas':dep,'depreciadas_por_classe':dep_por,'divididas':div,'divididas_por_classe':div_por,
                'sem_destino':sem,'sem_destino_por_classe':sem_por,'nao_integradas':_inteiro(objeto.get('unintegrated')),
                'amostra':[{'classe':a.get('class'),'geocodigo':a.get('dsg_id'),'destino':a.get('outcome'),'para':a.get('to')}
                           for a in objeto.get('sample') or [] if isinstance(a,dict)],
                'classes_renomeadas':[]}
    else:
        rec=fonte.get('reclassificadas',relatorio.get('reclassificadas'))
        sem=fonte.get('sem_destino',relatorio.get('sem_destino'))
        if rec is None and sem is None: return None
        por_destino=[(str(i.get('de') or '?'),str(i.get('para') or '?'),i['total'])
                     for i in ((rec or {}).get('por_classe') or [] if isinstance(rec,dict) else [])
                     if isinstance(i,dict) and isinstance(i.get('total'),int) and i['total']>0]
        n_rec=_inteiro(rec); n_rec=n_rec if n_rec is not None else sum(n for *_,n in por_destino)
        sem_por=_contagem_por_classe((sem or {}).get('por_classe')) or [] if isinstance(sem,dict) else []
        n_sem=_inteiro(sem); n_sem=n_sem if n_sem is not None else _soma(sem_por)
        medida={'total':n_rec+n_sem,'por_classe':None,'reclassificadas':n_rec,'por_destino':_por_classe_valido(por_destino,n_rec),
                'depreciadas':0,'depreciadas_por_classe':[],'divididas':0,'divididas_por_classe':[],
                'sem_destino':n_sem,'sem_destino_por_classe':_por_classe_valido(sem_por,n_sem),'nao_integradas':None}
    if not medida['total']: return None
    return medida


def _medida_do_sap(sap):
    """A medida da chave `identidade` do SAP 3.66.0 (`identidade.contagem`, na trilha, na
    simulação e no 409 `modelo_com_perda`): `total`, `mudam_de_classe`, `reclassificadas`,
    `divididas`, `depreciadas`, `sem_destino`, `nao_integradas`, `classes_renomeadas:
    [{de, para}]`, `por_classe: [{classe, total, para: [{classe, total}], depreciadas,
    divididas, sem_destino}]` e `amostra: [{classe, geocodigo, destino, para, ...}]`. O
    renome não entra no total (projeção) e vai à parte, pelas classes."""
    n=lambda k:_inteiro(sap.get(k)) or 0
    total=_inteiro(sap.get('total'))
    rec,div,dep,sem=n('reclassificadas'),n('divididas'),n('depreciadas'),n('sem_destino')
    total=total if total is not None else rec+div+dep+sem
    linhas=[c for c in sap.get('por_classe') or [] if isinstance(c,dict) and c.get('classe')]
    def por(chave):
        return [(str(c['classe']),_inteiro(c.get(chave)) or 0) for c in linhas if (_inteiro(c.get(chave)) or 0)>0]
    por_destino=[(str(c['classe']),str(d.get('classe') or '?'),_inteiro(d.get('total')) or 0)
                 for c in linhas for d in c.get('para') or [] if isinstance(d,dict) and (_inteiro(d.get('total')) or 0)>0]
    tem=bool(linhas)
    return {'total':total,'por_classe':_por_classe_valido(por('total'),total) if tem else None,
            'reclassificadas':rec,'por_destino':_por_classe_valido(por_destino,rec) if tem else None,
            'depreciadas':dep,'depreciadas_por_classe':_por_classe_valido(por('depreciadas'),dep) if tem else None,
            'divididas':div,'divididas_por_classe':_por_classe_valido(por('divididas'),div) if tem else None,
            'sem_destino':sem,'sem_destino_por_classe':_por_classe_valido(por('sem_destino'),sem) if tem else None,
            'nao_integradas':_inteiro(sap.get('nao_integradas')),
            'amostra':[a for a in sap.get('amostra') or [] if isinstance(a,dict)],
            'classes_renomeadas':[(str(r.get('de')),str(r.get('para'))) for r in sap.get('classes_renomeadas') or []
                                  if isinstance(r,dict) and r.get('de') and r.get('para')]}


DESFECHOS={'reclassified':'muda de classe','deprecated':'se deprecia','split':'se corta em partes',
           'without_destination':'fica sem destino'}


def _texto_amostra(medida):
    """A amostra das feições (até 10 no texto), do mesmo conjunto do total e do por classe
    (regra 13): a amostra com classe fora do por classe não se mostra, e diz-se por quê."""
    amostra=medida.get('amostra') or []
    if not amostra: return ''
    classes={c for c,_ in medida.get('por_classe') or []}
    if classes and any(str(a.get('classe')) not in classes for a in amostra):
        return ' A amostra que veio não é do mesmo conjunto do total e não se mostra.'
    itens=['; '.join(str(a.get('classe') or '?')+' '+str(a.get('geocodigo') or '?')+' '+
                     DESFECHOS.get(str(a.get('destino')),str(a.get('destino') or '?'))+
                     (' ('+str(a['para'])+')' if a.get('para') else '') for a in amostra[:10])]
    return (' Amostra ('+str(min(10,len(amostra)))+' de '+str(medida['total'])+'): '+itens[0]+'.')


def texto_identidade(medida):
    """As feições que saem da classe, à parte dos valores e rotuladas (regras 13 e 15):
    o total por classe de origem e, por desfecho, as que mudam de classe (com o destino),
    as que se depreciam, as que se cortam em partes e as sem destino. '' sem nenhuma."""
    if not medida: return ''
    def lista(pares,de_para=False):
        if pares is None: return ' (por classe, não informado)'
        if not pares: return ''
        return ' ('+'; '.join((p[0]+' para '+p[1]+': '+str(p[2])) if de_para else (p[0]+': '+str(p[1])) for p in pares)+')'
    n=medida['total']
    texto=('Feições, à parte dos valores: '+str(n)+(' feição sai' if n==1 else ' feições saem')+' da classe em que estão'+
           lista(medida.get('por_classe')))
    partes=[]
    if medida['reclassificadas']:
        k=medida['reclassificadas']
        partes.append(str(k)+(' muda' if k==1 else ' mudam')+' de classe, com a linhagem'+lista(medida['por_destino'],True))
    if medida['depreciadas']:
        k=medida['depreciadas']
        partes.append(str(k)+(' se deprecia' if k==1 else ' se depreciam')+', com o motivo'+lista(medida['depreciadas_por_classe']))
    if medida['divididas']:
        k=medida['divididas']
        partes.append(str(k)+(' se corta' if k==1 else ' se cortam')+' em partes'+lista(medida['divididas_por_classe']))
    if medida['sem_destino']:
        k=medida['sem_destino']
        partes.append(str(k)+(' fica' if k==1 else ' ficam')+' sem destino'+lista(medida['sem_destino_por_classe']))
    if partes: texto+=': '+'; '.join(partes)
    if medida.get('classes_renomeadas'):
        texto+=('. À parte, sem aceite, o renome (a mesma feição e o mesmo geocódigo): '+
                '; '.join(de+' para '+para for de,para in medida['classes_renomeadas']))
    if medida.get('nao_integradas'):
        k=medida['nao_integradas']
        texto+='. Destas, '+str(k)+(' tem' if k==1 else ' têm')+' edição deste clone ainda não integrada'
    return texto+'. Nada disso acontece sem o aceite, e cada uma fica no recibo da atualização.'+_texto_amostra(medida)


def texto_destino(classe,destino):
    """'a classe X foi renomeada para Y' (e as outras ações), sem ponto final."""
    destino=destino or {}
    acao=destino.get('acao') or 'retirada'
    para=', '.join(destino.get('para') or [])
    if acao=='renomeada': return 'a classe '+classe+' foi renomeada para '+(para or '?')
    if acao=='transferida': return 'a classe '+classe+' saiu do modelo, e as feições passaram para '+(para or '?')
    if acao=='dividida': return 'a classe '+classe+' foi dividida'+(' em '+para if para else '')
    if acao=='fundida': return 'a classe '+classe+' foi fundida em '+(para or '?')
    return 'a classe '+classe+' saiu do modelo'+(' ('+str(destino['motivo']).strip()+')' if destino.get('motivo') else '')


def texto_camadas_de_classe(relidas):
    """O que aconteceu com as camadas abertas cuja classe a revisão mexeu (fase 4), do
    relato de `refresh_model` (`classe`, `geometria`, `precisao`): '' sem nenhuma."""
    frases=[]
    for nome,relato in (relidas or {}).items():
        relato=relato if isinstance(relato,dict) else {}
        classe=relato.get('classe') if isinstance(relato.get('classe'),dict) else None
        if classe:
            texto=texto_destino(str(classe.get('de') or nome),classe)
            if relato.get('recusa'): continue
            if classe.get('acao')=='renomeada':
                frases.append('A camada '+str(nome)+' segue: '+texto+', a mesma classe com outro nome; o estilo, '
                              'o menu e a edição não salva continuam.')
            else:
                frases.append('A camada '+str(nome)+' saiu do projeto: '+texto+'.')
        geometria=relato.get('geometria') if isinstance(relato.get('geometria'),dict) else None
        if geometria and not relato.get('recusa'):
            frases.append('A camada '+str(nome)+' foi '+('recriada' if relato.get('recriada') else 'relida')+
                          ' com o tipo geométrico novo ('+str(geometria.get('de'))+' para '+str(geometria.get('para'))+')'+
                          ('' if relato.get('recriada') else '; a edição não salva se converte ao salvar, e a camada se '
                           'recria depois')+'.')
        precisao=relato.get('precisao') if isinstance(relato.get('precisao'),dict) else None
        if precisao:
            frases.append('A camada '+str(nome)+' passou à precisão '+str(precisao.get('para'))+': as coordenadas se '
                          'arredondam ao salvar, e a edição não salva não vira alteração a mais.')
    return ' '.join(frases)


def classes_mexidas(linha):
    """'renomeadas: a para b; retiradas: c' das classes que a revisão do modelo mexeu
    (`classes_destino` da linha de `GET /versionamento/repositorios`), ou ''."""
    destinos=destinos_de_classe({'classes_destino':(linha or {}).get('classes_destino')} if isinstance(linha,dict) else {})
    renomeadas=[c+' para '+', '.join(d['para']) for c,d in sorted(destinos.items()) if d['acao']=='renomeada']
    saem=[c+(' ('+ACOES_CLASSE[d['acao']]+(' em '+', '.join(d['para']) if d['para'] else '')+')'
             if d['acao']!='retirada' else '') for c,d in sorted(destinos.items()) if d['acao']!='renomeada']
    partes=[]
    if renomeadas: partes.append('renomeadas: '+'; '.join(renomeadas))
    if saem: partes.append('saíram: '+'; '.join(saem))
    return '; '.join(partes)


def texto_classes_para_o_gerente(linha):
    """Depois da publicação ou da subida com classe renomeada ou que saiu (fase 4): o
    destino das classes, o que o SAP acompanhou dos renomes e o que ficou para o gerente
    (`identidade.acompanhado: {renomes, camadas, estilos, definicoes, para_tras: [{tabela,
    id, nome, classe, motivo}]}` e `identidade.avisos_retirada: [{classe, o_que_fazer}]`
    da linha, SAP 3.66.0). '' sem classe mexida."""
    linha=linha if isinstance(linha,dict) else {}
    identidade=linha.get('identidade') if isinstance(linha.get('identidade'),dict) else {}
    acompanhado=identidade.get('acompanhado') if isinstance(identidade.get('acompanhado'),dict) else None
    destinos=destinos_de_classe(linha)
    for r in (acompanhado or {}).get('renomes') or []:
        if isinstance(r,dict) and r.get('de') and r.get('para'):
            destinos.setdefault(str(r['de']),{'acao':'renomeada','para':[str(r['para'])],'motivo':None})
    partes=[]
    if destinos:
        partes.append('Classes do modelo: '+'; '.join(texto_destino(c,d) for c,d in sorted(destinos.items()))+'.')
    if acompanhado is not None and (acompanhado.get('renomes') or []):
        n=lambda k:acompanhado.get(k) if isinstance(acompanhado.get(k),int) else 0
        partes.append('O SAP passou ao nome novo '+str(n('camadas'))+' camada(s), '+str(n('estilos'))+' estilo(s) e '+
                      str(n('definicoes'))+' definição(ões) (menus, regras, temas, apelidos, colunas ocultas e fluxos).')
    pendentes=[p for p in (acompanhado or {}).get('para_tras') or [] if isinstance(p,dict)]
    if pendentes:
        partes.append('Ficou para o gerente: '+'; '.join(
            ' '.join(x for x in (str(p.get('tabela') or p.get('onde') or '?'),
                                 ('nº '+str(p['id'])) if p.get('id') is not None else '',
                                 ('"'+str(p['nome'])+'"') if p.get('nome') else '') if x)+
            (' ('+str(p['classe'])+')' if p.get('classe') else '')+(': '+str(p['motivo']) if p.get('motivo') else '')
            for p in pendentes)+'.')
    avisos=[a for a in identidade.get('avisos_retirada') or [] if isinstance(a,dict) and a.get('o_que_fazer')]
    partes.extend(str(a['o_que_fazer']) for a in avisos)
    if destinos and not pendentes and acompanhado is None and not avisos:
        partes.append('A classe que saiu não se importa mais em "Importar Camadas".')
    return ' '.join(partes)


def texto_camadas_carregadas(nomes):
    """'As feições passaram às camadas X, Y, carregadas com o estilo do SAP.' ou ''."""
    if not nomes: return ''
    return ('As feições passaram '+('à camada ' if len(nomes)==1 else 'às camadas ')+', '.join(nomes)+
            ', carregada'+('' if len(nomes)==1 else 's')+' com o estilo e o menu que o SAP mandou.')


def texto_classe_saiu_pendente(camada,classe,destino,rev=None):
    """A camada com edição não salva cuja classe saiu do modelo (retirada, transferida,
    dividida ou fundida): ela fica, e o salvamento recusa, com a saída."""
    return ('O modelo do clone'+(' (r'+str(rev)+')' if rev is not None else '')+' mudou a classe da camada '+camada+': '+
            texto_destino(classe,destino)+'. A camada tem edição não salva, que não se grava, porque nada se grava em '
            'classe que deixou de existir. Saída: copie o que quiser aproveitar para a camada da classe nova, descarte '
            'as edições desta camada e recarregue-a, e ela sai do projeto; nada foi gravado.')


# A classe que perde a escrita (linha de produção editável, SAP 3.67.0) ------------
# O gerente tira a camada da subfase com o lote rodando. A classe não sai do modelo:
# sai da permissão da etapa. Depois da ampliação, o Atualizar e o Finalizar regravam a
# permissão do clone com a da etapa (tarefa `clone_permissions_replace` do motor) e dizem em
# `permissoes = {mudou, somente_leitura, aviso}` (no topo de `dados` no Atualizar e em
# `dados.versionamento` no Finalizar) as classes que tinham escrita e não têm mais. O
# já salvo continua e integra (o merge não confere permissão); nada mais se grava na
# classe. É o simétrico da ampliação (4.11.0): lá a classe chega, aqui a escrita sai.

def permissoes_da_resposta(dados):
    """O `permissoes` da resposta do SAP ({mudou, somente_leitura, aviso}), em `dados` ou
    em `dados.versionamento`; None sem a chave (SAP anterior à 3.67.0, ou nada a dizer)."""
    for lugar in _lugares(dados):
        if isinstance(lugar.get('permissoes'),dict): return lugar['permissoes']
    return None


def classes_sem_escrita(permissoes):
    """As classes que perderam a escrita (`somente_leitura`), só quando a permissão do
    clone mudou neste pedido (`mudou`); [] sem nenhuma."""
    permissoes=permissoes if isinstance(permissoes,dict) else {}
    if not permissoes.get('mudou'): return []
    return _lista_classes(permissoes.get('somente_leitura'))


def classes_sem_escrita_atual(permissoes):
    """As classes do clone que a subfase não lista mais e estão sem escrita AGORA
    (`somente_leitura_atual`, SAP 3.67.0), mudando ou não neste pedido: o pedido que
    mudou a permissão pode se perder (o 409 do pull longo, repetido sozinho), e o
    Atualizar seguinte trava pelo estado. [] sem a chave."""
    permissoes=permissoes if isinstance(permissoes,dict) else {}
    return _lista_classes(permissoes.get('somente_leitura_atual'))


def classe_da_lista(classe,lista):
    """A classe (com ou sem o schema) numa lista de nomes de classe ou de dataset."""
    return _no_clone(str(classe),[str(c) for c in lista or [] if c])


def texto_sem_escrita_pendente(camada):
    """A recusa do salvamento da camada com edição não salva cuja classe perdeu a escrita
    no clone: a camada fica com a edição, e a saída é do operador."""
    return ('A classe da camada '+camada+' ficou somente leitura neste clone: o gerente a tirou desta subfase da '
            'linha de produção, e nada mais se grava nela. O que você já tinha salvo nela continua e integra. Saída: '
            'copie para outra camada o que quiser aproveitar e descarte a edição desta; descartada, ela fica somente '
            'leitura.')


def _nomes(classes):
    return ', '.join(str(c).split('.')[-1] for c in classes)


def texto_somente_leitura(classes,travadas=(),pendentes=(),liberadas=(),aviso=None,quando='atualizar'):
    """A frase da escrita perdida (e da devolvida) depois do Atualizar ou do Finalizar:
    quais classes ficaram somente leitura e por quê, as camadas abertas que saíram do modo
    de edição e travaram (`travadas`), as que têm edição não salva e esperam a decisão do
    operador (`pendentes`) e as que voltaram a aceitar edição (`liberadas`). O `aviso` do
    SAP vem no fim, quando diz algo que a frase não diz, e sozinho quando não há outra
    frase (a recusa do motor: a camada tirada continua editável, e o operador tem de
    saber). '' sem nada a dizer."""
    classes=[c for c in classes or [] if c]
    partes=[]
    if classes:
        um=len(classes)==1
        alvo=('A classe '+_nomes(classes)) if um else ('As classes '+_nomes(classes))
        if quando=='finalizar':
            partes.append(alvo+(' ficou' if um else ' ficaram')+' somente leitura no clone antes de integrar: o gerente '+
                          ('a' if um else 'as')+' tirou desta subfase da linha de produção. O que você já tinha salvo '+
                          ('nela' if um else 'nelas')+' integrou.')
        else:
            partes.append(alvo+(' ficou' if um else ' ficaram')+' somente leitura neste clone: o gerente '+
                          ('a' if um else 'as')+' tirou desta subfase da linha de produção, e nada mais se grava '+
                          ('nela' if um else 'nelas')+'. O que você já tinha salvo continua e integra no Finalizar.')
    travadas=[c for c in travadas or [] if c]
    if travadas:
        um=len(travadas)==1
        partes.append(('A camada '+', '.join(travadas)+' saiu' if um else 'As camadas '+', '.join(travadas)+' saíram')+
                      ' do modo de edição e '+('está' if um else 'estão')+' somente leitura no QGIS.')
    pendentes=[c for c in pendentes or [] if c]
    if pendentes:
        um=len(pendentes)==1
        partes.append(('A camada '+', '.join(pendentes)+' tem' if um else 'As camadas '+', '.join(pendentes)+' têm')+
                      ' edição não salva, que não se grava mais: '+('ela fica' if um else 'elas ficam')+' na tela, e o '
                      'salvamento recusa antes de enviar. Copie para outra camada o que quiser aproveitar e descarte a '
                      'edição; descartada, a camada fica somente leitura.')
    liberadas=[c for c in liberadas or [] if c]
    if liberadas:
        um=len(liberadas)==1
        partes.append(('A camada '+', '.join(liberadas)+' voltou' if um else 'As camadas '+', '.join(liberadas)+' voltaram')+
                      ' a aceitar edição: o gerente pôs a classe de novo nesta subfase.')
    aviso=str(aviso or '').strip()
    if aviso and aviso not in ' '.join(partes): partes.append(aviso)
    return ' '.join(partes)


# O arquivo de campo que atravessa a revisão (fase 4) ---------------------------
# O arquivo vai a campo numa revisão do modelo e volta depois de o lote subir. O
# QGIS não roda o motor: em campo, Abrir e Salvar trabalham na revisão do arquivo,
# coerente com o pacote gravado nele, e a subida do clone é do servidor, na
# finalização da devolução, com o diálogo da perda. Os gestos de qualidade vão ao
# SAP 3.0 antes da finalização, com a classe gravada no arquivo: o SAP 3.66.0 segue
# a linhagem do geocódigo até a sucessora única e recusa todos com o 409
# `gesto_sem_sucessora` quando não há uma; o renome se troca aqui pelo nome novo.

def classes_dos_gestos(gestos,datasets):
    """{classe do arquivo: nome novo} das classes dos gestos de campo que o lote renomeou,
    pelo `/datasets` do clone do lote (fase 4: `former_names`). A classe que saiu de outro
    jeito (transferida, fundida, dividida, retirada) fica como está: o destino é de cada
    feição, e o SAP o acha pela linhagem."""
    curto=lambda nome:str(nome).split('.')[-1]
    vivas=set();antigas={}
    for d in datasets or []:
        if not isinstance(d,dict) or not d.get('name') or d.get('retired'): continue
        vivas.add(curto(d['name']))
        nomes=d.get('former_names') or d.get('renamed_from') or []
        for antigo in ([nomes] if isinstance(nomes,str) else nomes):
            antigas.setdefault(curto(antigo),d['name'])
    mapa={}
    for classe in sorted({str(g.get('classe')) for g in gestos or []}):
        if curto(classe) in vivas or curto(classe) not in antigas: continue
        novo=antigas[curto(classe)]
        if '.' in classe and '.' not in str(novo):
            novo=classe.rsplit('.',1)[0]+'.'+str(novo)
        mapa[classe]=novo
    return mapa
