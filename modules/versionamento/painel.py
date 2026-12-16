"""Telas do versionamento no QGIS: conflitos da finalização e da atualização com
o lote, desfazer, dividir, fundir, histórico, as recusas por campo de um
salvamento, a sobreposição de edição sobre geração vencida e o aviso do
salvamento que ficou sem resposta.

Portado do painel do plugin antigo (`dsg_versioning_qgis/plugin.py`): o
desfazer salvamento, a divisão e a fusão com linhagem, o histórico com a
linhagem, a tabela de recusas por campo e o aviso de salvamento com
"Recarregar camada". A tela de resolução (4.5.0) decide CAMPO A CAMPO: para
cada item, a tabela mostra base, meu, deles e o resultado, com a escolha
meu/deles/editar por campo e a da geometria à parte, e o mapa da tela mostra
meu, deles e o resultado em bandas no SRC do mapa; o resultado inteiro
(propriedades e geometria) é composto aqui e vai ao `resolve`. Ficam os atalhos
"Manter tudo o meu" e "Manter tudo o deles", a exclusão no resultado, a
depreciação (só "Aceitar a depreciação"), a paginação, "Finalizar de novo" e
"Fechar". O lado do operador num merge do clone no lote: "meu" é a ORIGEM
(`theirs`, o clone da atividade), "deles" é o DESTINO (`ours`, o lote, ou a
base na integração do lote); no pull é o contrário (`sides`).

A ferramenta de conflito da obra F1 a F4 (dezembro de 2026) mora em
`conflitos/`: a tela (`ConflictDialog`, em `conflitos/dialogo.py`, lida daqui
por `__getattr__`), as regras sem widget (`conflitos/nucleo.py`), o mapa
(`conflitos/mapa.py`) e a prévia e a divergência (`conflitos/atividade.py`).
Os rótulos são "Minha edição", "Edição de <nome>, <data>" e "Original".

"Atualizar com o lote" (4.5.0; com o lote desde a 4.6.0) chama a rota do SAP por uma função que o
controlador entrega (`pull`): este arquivo não importa o cliente do SAP.

As chamadas são síncronas (cursor de espera), e o volume é o de uma sessão de
uma unidade de trabalho. A tela de conflito é um painel encaixado à direita do
mapa principal (decisão do chefe da DGEO de 2026-12-11), que não bloqueia o QGIS. Nenhuma chamada leva `actor`: o SAP
põe o `X-Dsg-Actor` com o login do token.

Sem import do pacote do plugin (só relativo): este diretório é copiado igual
para o SAP Gerente.
"""
import base64
import json
import time
from uuid import uuid4

from qgis.PyQt.QtCore import QSettings,Qt
from qgis.PyQt.QtGui import QColor,QFont
from qgis.PyQt.QtWidgets import (QAbstractItemView,QApplication,QCheckBox,QComboBox,QDialog,QDialogButtonBox,
    QFormLayout,QHBoxLayout,QLabel,QLineEdit,QMessageBox,QPlainTextEdit,QPushButton,QSplitter,QTableWidget,
    QTableWidgetItem,QVBoxLayout,QWidget)
from qgis.core import (Qgis,QgsCoordinateReferenceSystem,QgsCoordinateTransform,QgsCsException,QgsGeometry,
    QgsMessageLog,QgsProject,QgsRectangle,QgsVectorLayer,QgsWkbTypes)

from . import andamento
from . import model as model_rules
from . import provider as versioning
from . import qualidade as quality
from . import values
from .client import ServiceError,query,refusal_message
from .conflitos import nucleo as conflict_rules
from .conflitos.mapa import ComparisonView as ConflictMapView

LOG_TAG=versioning.LOG_TAG
# "Atualizar com o lote" (4.5.0; com o lote desde a 4.6.0): o SAP 3.0 oferece o pull do lote no clone
# da atividade em `POST /api/versionamento/atividade/:id/atualizar`
# (controle_acervo, server/src/versionamento/versionamento_route.js e
# ciclo_atividade.js, `atualizar`), com o mesmo 409 `{sessao_id, repo_id,
# conflitos}` do `finaliza`. O painel recebe do controlador a função que chama
# a rota; sem ela, o botão fica escondido.
#
# Na INTEGRAÇÃO do lote (pacote com `versionamento.papel` 'integracao') o
# repositório é o do lote e o pull vem da base: o botão e as frases dizem
# "a base" (decisão do chefe da DGEO de 2026-12-07, `andamento.pull_parent`).
# As constantes são as das demais atividades; o painel monta as da integração.
PULL_UNSAVED_TEMPLATE=('Salve ou descarte as edições pendentes antes de atualizar com {0}: a atualização relê as camadas, '
                       'e o buffer não salvo ficaria sobre um estado que mudou. Camadas com edição pendente: ')
PULL_UNAVAILABLE_TEMPLATE='A atualização com {0} é pedida pelo SAP: abra o painel pelo botão da atividade em execução.'
PULL_UNSAVED=PULL_UNSAVED_TEMPLATE.format('o lote')
PULL_UNAVAILABLE=PULL_UNAVAILABLE_TEMPLATE.format('o lote')

LINEAGE_OPERATIONS={'split':'divisão','fuse':'fusão','deprecate':'depreciação','reclassify':'reclassificação',
                    'redistribute':'substituição','cancel':'cancelamento'}
CONFLICT_FIELDS={'$geometry':'Geometria','$feature':'Feição'}
CONFLICT_SIDES={'base':'da base','ours':'do destino','theirs':'da origem','result':'do resultado composto'}
GEOMETRY_REASONS={'self_intersection':'autointerseção','ring_self_intersection':'autointerseção de anel',
    'hole_outside_shell':'furo fora do contorno','nested_holes':'furos aninhados','disconnected_interior':'interior desconexo',
    'nested_shells':'contornos aninhados','duplicate_rings':'anéis duplicados','too_few_points':'pontos insuficientes',
    'invalid_coordinate':'coordenada inválida','ring_not_closed':'anel não fechado','repeated_point':'ponto repetido',
    'invalid_other':'outro motivo da GEOS'}
# A justificativa de uma resolução. "Editar resultado" a exige; "Manter o meu",
# "Manter o deles" e aceitar a depreciação a têm opcional (decisão de
# 2026-10-15). O serviço recusa `reason` em branco (409 "Justificativa
# obrigatória para resolução.", controle_acervo
# versionamento/backend/sync/src/exchange.rs, `resolve`), então a opcional
# deixada em branco vai com o nome da decisão, marcada "sem justificativa",
# com os mesmos textos do dsg-edit (src/connectors/sap/session.js, `UNJUSTIFIED`).
UNJUSTIFIED={'mine':'Manter o meu (sem justificativa)','theirs':'Manter o deles (sem justificativa)',
             'absent':'Aceitar a depreciação (sem justificativa)'}
EDIT_REASON_REQUIRED=('Informe a justificativa: um valor digitado em "Editar", ou a exclusão da feição que nenhum '
                      'dos lados fez, fica registrado na decisão com ela.')
# A composição por campo sem valor digitado (cada campo vem de um dos lados,
# mas o resultado não é nenhum dos dois inteiro) não inventa valor: a
# justificativa é opcional, e em branco vai este nome com o resumo das escolhas.
COMPOSED_UNJUSTIFIED='Composição por campo (sem justificativa)'
# "Ficar com as duas" na inclusão concorrente (decisão do chefe de 2026-12-03):
# o serviço guarda a feição de um lado e dá identificador novo à do outro.
BOTH_UNJUSTIFIED='Ficar com as duas (sem justificativa)'
BOTH_UNSUPPORTED=('O serviço desta instalação ainda não aceita "Ficar com as duas" na inclusão concorrente. '
                  'Escolha uma das feições, ou fique com a sua e refaça a outra depois de integrar.')
# As duas inclusões fora da seleção do destino (classe, atributo ou área): o
# serviço recusa o "ficar com as duas" com 409 `selection` e não grava nada
# (decisão do chefe de 2026-12-06, contrato seção 14).
BOTH_SELECTION=('As duas inclusões estão fora da área desta atividade, e "Ficar com as duas" não se aplica: '
                'fique com uma delas. Nada foi gravado.')
# Rota ausente no servidor (versão anterior): a tela segue sem o recurso.
MISSING_ROUTE=(404,405,501)
UNSUPPORTED={'review':'O servidor desta instalação ainda não guarda a marca de revisado: ela não foi gravada.',
             'cursor':'O servidor desta instalação ainda não guarda a posição na fila de conflitos.',
             'decisions':'O servidor desta instalação ainda não oferece a leitura do histórico de decisões.'}


def missing_route(error):
    return getattr(error,'status',0) in MISSING_ROUTE


def resolution_reason(item,choice,reason,summary=None,discarded=None,other_label='a outra edição'):
    """O `reason` de uma resolução: o digitado, sem espaços nas pontas; em branco, o nome
    da decisão (`UNJUSTIFIED`, ou `COMPOSED_UNJUSTIFIED` com o resumo da composição),
    salvo em "Editar" e quando o resultado descarta a edição do outro lado
    (`discarded`, de `conflitos.nucleo.discarded_fields`), que recusam com
    ValueError (decisão do chefe de 2026-12-03)."""
    typed=str(reason or '').strip()
    if typed: return typed
    absent=bool((item or {}).get('only_absent'))
    if choice=='edit' and not absent: raise ValueError(EDIT_REASON_REQUIRED)
    if discarded: raise ValueError(conflict_rules.discard_text(discarded,other_label))
    if choice=='both': return BOTH_UNJUSTIFIED
    if choice=='composed' and not absent:
        return (COMPOSED_UNJUSTIFIED+(': '+summary if summary else ''))[:500]
    return UNJUSTIFIED['absent'] if absent else UNJUSTIFIED['mine' if choice=='mine' else 'theirs']


# O motivo de dividir e fundir é obrigatório: o serviço recusa o ausente ou em
# branco com 409 "Motivo obrigatório: a operação de linhagem registra por que a
# feição original deixou de existir." (controle_acervo
# versionamento/backend/service/src/lineage_ops.rs, `reason`, e
# backend/sync/src/lineage.rs, `operate`). Aqui a recusa vem antes do pedido.
LINEAGE_REASON_REQUIRED={'split':'Informe o motivo da divisão: ele fica registrado na linhagem, porque a feição original deixa de existir.',
                         'fuse':'Informe o motivo da fusão: ele fica registrado na linhagem, porque as feições originais deixam de existir.',
                         'deprecate':'Informe o motivo da depreciação: ele fica registrado na linhagem, porque a feição deixa de existir.',
                         'reclassify':'Informe o motivo da mudança de classe: ele fica registrado na linhagem.'}
# A reclassificação (obra do metadado de qualidade, contrato M3): o motor grava um
# evento `other` com o motivo prefixado por isto.
RECLASSIFY_PREFIX='reclassify: '


def lineage_reason(operation,reason):
    """O motivo de uma operação de linhagem, sem espaços nas pontas; em branco, ValueError."""
    typed=str(reason or '').strip()
    if not typed: raise ValueError(LINEAGE_REASON_REQUIRED[operation])
    return typed
STATUSES={'merged':'composição automática','conflict':'conflito','resolved':'resolvido'}
# Lado do operador numa sessão de MERGE (`mode` push): a sessão mora no pai, e o
# clone da atividade (ou o lote, na integração) é a origem, `theirs`.
MINE='theirs'; THEIRS='ours'


def sides(mode):
    """(meu, deles) de uma sessão pelo `mode` dela. No PULL a sessão mora no
    próprio clone do operador (destino, `ours`), e o pai é a origem; no merge é
    o contrário. Medido contra o serviço real no roteiro de ponta a ponta
    (controle_acervo, versionamento/docker/ponta_a_ponta): o pull do lote no
    clone traz `ours` = o que o operador gravou."""
    return ('ours','theirs') if mode=='pull' else (MINE,THEIRS)


def json_text(value):
    return json.dumps(value,ensure_ascii=False,indent=2,allow_nan=False)


def lineage_text(lineage):
    """Antecessoras e sucessoras de uma identidade (a reclassificação vem com `kind`)."""
    def members(items):
        return ', '.join(m['id']+('' if m.get('alive') else ' (ausente)') for m in items) or 'nenhuma'
    def kind(event):
        operation=event.get('kind') or event['operation']
        return LINEAGE_OPERATIONS.get(operation,operation)
    lines=[]
    for event in lineage.get('predecessors') or []:
        lines.append('Antecessoras: '+members(event['predecessors'])+' · '+kind(event)+
                     ' por '+event['actor']+' em '+event['at']+' · motivo: '+event['reason'])
    for event in lineage.get('successors') or []:
        lines.append(('Sucessoras: '+members(event['successors']) if event['successors'] else 'Sem sucessoras')+' · '+
                     kind(event)+' por '+event['actor']+' em '+event['at']+' · motivo: '+event['reason'])
    return '\n'.join(lines) or 'Sem linhagem: a identidade não veio de divisão ou fusão nem foi depreciada.'


def conflict_text(conflict):
    """Um conflito como o integrador lê (geometria inválida chega como `<tipo>:<lado>:<código>:<texto GEOS>`)."""
    field=CONFLICT_FIELDS.get(conflict.get('field'),conflict.get('field'))
    reason=str(conflict.get('reason'))
    if reason.startswith('direction_reversed:'):
        side=CONFLICT_SIDES.get(reason.split(':')[1],'')
        return str(field)+': o sentido da linha '+side+' foi invertido. Trecho de drenagem e curva de nível exigem direção preservada. Decida pela resolução.'
    if reason.startswith('direction_unverifiable:'):
        return str(field)+': não foi possível comprovar que o sentido da linha foi preservado pelas correspondências de vértices. Decida pela resolução.'
    parts=reason.split(':',3)
    if len(parts)==4 and parts[0] in ('invalid_result_geometry','invalid_input_geometry'):
        kind,side,code,text=parts
        side=CONFLICT_SIDES.get(side,side); why=GEOMETRY_REASONS.get(code,code)+'; GEOS: '+text.strip()
        what=('o estado '+side+' que entraria no destino tem geometria inválida' if kind=='invalid_result_geometry'
              else 'a geometria '+side+' é inválida e não foi composta')
        return str(field)+': '+what+' ('+why+'). Decida pela resolução.'
    if reason=='core_error:vertex_budget_exceeded':
        return str(field)+': validade da geometria não verificada, acima do limite de vértices. Decida pela resolução.'
    if reason.startswith('core_error:'):
        return str(field)+': o núcleo de merge não compôs esta feição ('+reason[11:]+'). Decida pela resolução.'
    # A composição por trechos recusada pela conferência dela (nucleo/src/geometry.rs,
    # `check_composition`): `invalid_result_geometry:<código>`, sem o lado e sem o texto da GEOS.
    if len(parts)==2 and parts[0]=='invalid_result_geometry':
        return str(field)+': '+COMPOSITION_REASONS.get(parts[1],'a composição dos trechos deixaria a geometria inválida ('+
                                                       parts[1]+')')+'. Decida pela resolução.'
    text=KIND_TEXTS.get(str(reason.split(':',1)[0])) or KIND_TEXTS.get(str(conflict.get('kind') or ''))
    if text: return str(field)+': '+text+'.'
    if conflict.get('field')==GEOMETRY:
        # Motivo da geometria que esta versão não conhece: em português, com o código do serviço.
        return (str(field)+': as duas edições mudaram a geometria, e o serviço não a compôs sozinho (motivo '+reason+
                '). Decida pela resolução.')
    return str(field)+': '+reason


COMPOSITION_REASONS={
    'repeated_vertex':'a composição dos trechos repetiria um vértice',
    'not_simple':'a composição dos trechos faria a linha se cruzar',
}


# O `kind` dos conflitos do serviço (o `reason` até o primeiro ':') em português.
KIND_TEXTS={
    'concurrent_update':'as duas edições mudaram este campo',
    'concurrent_insert':'as duas edições incluíram uma feição com a mesma identidade',
    'delete_update':'uma edição excluiu a feição e a outra a alterou',
    'concurrent_geometry_update':'as duas edições mudaram a geometria',
    'point_position_conflict':'as duas edições moveram o ponto para lugares diferentes',
    'overlapping_segment_edits':'as duas edições mudaram o mesmo trecho da geometria',
    'geometry_type_conflict':'as edições deixaram a geometria com tipos diferentes',
    'concurrent_hole_insert':'as duas edições incluíram furos no mesmo polígono',
    'hole_delete_update':'uma edição removeu um furo que a outra alterou',
    'no_common_anchor':'as edições da geometria não têm vértice comum para compor',
    'unsupported_complementary_geometry':('as duas edições mudaram a geometria, e a composição por trechos não se aplica a '
                                          'este tipo (multiparte)'),
    'ambiguous_orientation':'não foi possível decidir a orientação para compor a geometria',
    # As demais recusas do merge complementar (2026-12-11).
    'simplicity_budget_exceeded':'as duas edições mudaram a geometria, e a edição é grande demais para compor sozinho',
    'vertex_budget_exceeded':'as duas edições mudaram a geometria, e ela passa do limite de vértices para compor sozinho',
    'request_budget_exceeded':'as duas edições mudaram a geometria, e ela é grande demais para compor sozinho',
    'no_common_ring_anchor':'as edições do anel não têm vértice comum para compor',
    'insufficient_orientation_anchors':'as edições não deixam vértices comuns suficientes para decidir a orientação',
    'non_monotone_alignment':'os trechos das duas edições não se alinham na mesma ordem para compor',
    'repeated_coordinate_ambiguity':'a geometria repete uma coordenada, e a composição por trechos ficaria ambígua',
    'ambiguous_hole_pairing':'não foi possível casar os furos das duas edições',
    'hole_overlap_budget_exceeded':'os furos das duas edições são numerosos demais para compor sozinho',
    'hole_pair_budget_exceeded':'os furos das duas edições são numerosos demais para compor sozinho',
    'invalid_coordinates':'a geometria tem coordenadas inválidas e não foi composta',
    'invalid_polygon_coordinates':'o polígono tem coordenadas inválidas e não foi composto',
    'invalid_ring_coordinates':'um anel tem coordenadas inválidas e não foi composto',
    'invalid_ring_closure':'um anel não fecha e não foi composto',
    'invalid_ring_area':'um anel tem área nula e não foi composto',
    'too_few_vertices':'a linha tem vértices de menos e não foi composta',
    'too_few_ring_vertices':'um anel tem vértices de menos e não foi composto',
    'empty_ring':'um anel está vazio e não foi composto',
    'empty_polygon':'o polígono está vazio e não foi composto',
    'invalid_position':'um vértice tem posição inválida e não foi composto',
    'invalid_ordinate':'um vértice tem coordenada inválida e não foi composto',
    'invalid_dimension':'os vértices têm dimensão inválida e não foram compostos',
    'mixed_dimension':'os vértices misturam 2D e 3D e não foram compostos',
    'deprecate_update':'a feição foi depreciada (dividida ou fundida) numa edição e alterada na outra',
    'deprecate_delete':'a feição foi depreciada numa edição e excluída na outra',
    'concurrent_deprecation':'as duas edições depreciaram a feição de formas diferentes',
    'parent_left_selection':'a feição saiu da seleção da atividade',
    'merge_left_selection':'a feição saiu da seleção da atividade',
    'direction_conflict':'as edições divergem no sentido da linha',
    'invalid_result_precision':'o resultado fica inválido no arredondamento da precisão',
}


def connection_for(serviceBase):
    connection=versioning.connection_for(serviceBase)
    if connection is None:
        raise ValueError('Sem conexão com o versionamento do SAP.'+versioning.NOT_CONNECTED)
    return connection


def repo_layers(serviceBase,repo):
    """Camadas do provedor abertas no projeto para o repositório `repo`."""
    out=[]
    for layer in QgsProject.instance().mapLayers().values():
        if not isinstance(layer,QgsVectorLayer) or layer.providerType()!=versioning.PROVIDER_KEY: continue
        try: parts=versioning.parse_uri(layer.source())
        except ValueError: continue
        if parts['service']==serviceBase and parts['repo']==repo: out.append(layer)
    return out


# Marcas de revisão pendentes (DsgTools, ReviewToolBar no provedor dsgversioning):
# a barra acumula as marcas no buffer da camada da grade, sem salvar a cada
# clique, e marca a camada com esta propriedade enquanto houver marca pendente;
# ela mesma salva (botão, ao desligar, ao trocar de camada, no Finalizar). O
# desfazer e o "Atualizar com o lote" não esperam por elas: a camada é relida
# só no provedor, e o buffer com as marcas fica como estava.
REVIEW_MARKS_PROPERTY='DsgTools/reviewMarksPending'


def review_marks_pending(layer):
    """Camada da grade com marcas de revisão no buffer, à espera da barra do DsgTools."""
    try:
        flag=layer.customProperty(REVIEW_MARKS_PROPERTY)
        modified=layer.isEditable() and layer.isModified()
    except (AttributeError,RuntimeError):
        return False
    if isinstance(flag,str): flag=flag.strip().lower() in ('1','true','sim','yes')
    return bool(flag) and modified


def unsaved_layers(layers):
    """Camadas com edição pendente que impede reler o clone (as marcas de revisão não contam)."""
    return [layer for layer in layers if layer.isEditable() and layer.isModified() and not review_marks_pending(layer)]


def record_answer_fates(service,repo,dados,extra=None):
    """Fase 4: guarda o destino das classes que a subida do modelo da resposta do SAP
    mexeu (`classes_destino`, o roteiro, os `changes`; `extra`, o que o controle leu do
    pacote relido), antes de reler as camadas."""
    from . import evolucao
    modelo=evolucao.modelo_da_resposta(dados) or {}
    versioning.record_class_fates(service,repo,dict(extra or {},**evolucao.destinos_de_classe(modelo)),
                                  evolucao.geometrias_trocadas(modelo))


def layer_dataset(layer):
    """O dataset da camada do provedor (pelo endereço), ou ''."""
    try: return str(versioning.parse_uri(layer.source())['dataset'] or '')
    except (ValueError,KeyError,RuntimeError): return ''


def apply_write_loss(layers,lost,package_layers=None,regain=True):
    """4.14.0 (linha de produção editável): as camadas do clone cuja classe perdeu a
    escrita (`lost`, o `permissoes.somente_leitura` do SAP) saem do modo de edição e
    travam (`provider.lose_write`); a com edição não salva fica com ela, e o salvamento
    recusa antes de enviar, com a saída, até o operador descartar. Com `regain`, a camada
    travada antes cuja classe voltou à subfase (camada do pacote relido, `package_layers`,
    fora de `lost`) volta a aceitar edição. Devolve {'travadas', 'pendentes', 'liberadas'},
    com os nomes das camadas."""
    from . import evolucao
    report={'travadas':[],'pendentes':[],'liberadas':[]}
    for layer in layers or []:
        try:
            if layer.providerType()!=versioning.PROVIDER_KEY or getattr(layer.dataProvider(),'read_only',False): continue
            dataset=layer_dataset(layer); name=layer.name()
        except RuntimeError:
            continue
        if not dataset: continue
        if evolucao.classe_da_lista(dataset,lost):
            # Já travada antes (o estado se repete a cada Atualizar): nada a relatar.
            if versioning.has_lost_write(layer) and layer.readOnly() and not layer.isEditable(): continue
            outcome=versioning.lose_write(layer,evolucao.texto_sem_escrita_pendente(name))
            if outcome=='travada': report['travadas'].append(name)
            elif outcome=='pendente': report['pendentes'].append(name)
        elif regain and versioning.has_lost_write(layer) and package_layers is not None and \
                (evolucao._no_pacote(dataset,package_layers) or evolucao._no_pacote(dataset.split('.')[-1],package_layers)):
            if versioning.regain_write(layer): report['liberadas'].append(name)
    return report


def reload_layers(layers):
    """Relê as camadas do clone. Quando o clone subiu de revisão do modelo, cada camada
    refaz os campos (o campo novo aparece, com o valor inicial projetado nas feições
    antigas) sem perder o buffer (`provider.settle_layer_fields`). Devolve
    {nome da camada: relato da recarga dos campos} das camadas que a fizeram."""
    refreshed={}
    for layer in layers:
        if not layer.isValid(): continue
        source=layer.dataProvider()
        count=getattr(source,'model_refreshes',0)
        if review_marks_pending(layer):
            # Só o provedor relê (geração nova, cache vazio): o buffer da camada,
            # com as marcas, não é tocado e vai ao serviço quando a barra salvar.
            if hasattr(source,'reload_from_service'): source.reload_from_service()
            versioning.settle_layer_fields(layer)
            layer.triggerRepaint()
        else:
            layer.reload()
            versioning.settle_layer_fields(layer)
            layer.updateExtents(); layer.triggerRepaint()
        if getattr(source,'model_refreshes',0)!=count and getattr(source,'model_refresh',None):
            report=dict(source.model_refresh); name=layer.name()
            classe=report.get('classe') if isinstance(report.get('classe'),dict) else None
            modified=layer.isEditable() and layer.isModified()
            if report.get('remover'):
                # Fase 4: a classe saiu do modelo e a camada não tinha edição: sai do projeto.
                from qgis.core import QgsProject
                QgsProject.instance().removeMapLayer(layer.id())
            elif classe and classe.get('acao')=='renomeada' and classe.get('para'):
                # O renome: a camada passa ao nome novo (o nome dela segue a classe quando
                # era o da classe), e, sem edição, ao endereço novo, com o mesmo estilo.
                novo=str(classe['para'][0]); antigo=str(classe.get('de') or '')
                curto=lambda texto:texto.split('.')[-1]
                if name in (antigo,curto(antigo)): layer.setName(novo if name==antigo else curto(novo))
                if not modified: versioning.retarget_layer(layer)
            elif report.get('geometria') and not modified:
                report['recriada']=versioning.retarget_layer(layer)
            refreshed[name]=report
        elif layer.isValid() and not (layer.isEditable() and layer.isModified()) and _behind_model(layer):
            # O renome ou o tipo geométrico que chegou com edição pendente: salva ou
            # descartada a edição, a camada passa ao endereço novo ou se recria no tipo
            # novo na releitura seguinte.
            versioning.retarget_layer(layer)
    return refreshed


def _behind_model(layer):
    """A camada aberta pelo nome velho de uma classe que o provedor já segue pelo novo,
    ou com o tipo geométrico de antes da subida (fase 4)."""
    try:
        source=layer.dataProvider()
        parts=getattr(source,'_parts',None)
        if not parts: return False
        return (versioning.parse_uri(layer.source())['dataset']!=parts['dataset'] or
                (layer.wkbType()!=source.wkbType() and layer.featureCount()>=0))
    except (ValueError,RuntimeError,KeyError):
        return False


# Conflitos de uma sessão de merge ----------------------------------------------

class ConflictPayload:
    """O 409 do `finaliza`: `{sessao_id, conflitos}` no corpo ou em `dados` (envelope do SAP)."""
    def __init__(self,answer):
        answer=answer if isinstance(answer,dict) else {}
        inner=answer.get('dados') if isinstance(answer.get('dados'),dict) else {}
        def pick(*keys):
            for key in keys:
                for source in (inner,answer):
                    if source.get(key) not in (None,''): return source.get(key)
            return None
        self.session=pick('sessao_id','session_id')
        self.conflicts=pick('conflitos','conflicts') or []
        # O SAP diz em `repo_id` onde a sessão mora (controle_acervo,
        # server/src/versionamento/ciclo_atividade.js): o clone no pull, o pai
        # no merge. Sem ele, é o pai do repositório do pacote.
        self.repo=pick('repo_id_sessao','repositorio_sessao','repo_id')
        self.message=answer.get('message') or answer.get('error') or ''

    @property
    def valid(self): return bool(self.session)


def session_repository(client,packageRepo,payload=None):
    """Repositório onde vive a sessão do conflito: o `repo_id` do 409, que pode
    ser o próprio repositório do pacote (a sessão do pull mora no clone), ou,
    sem ele, o pai (`parent_id` do status do serviço), onde mora a do merge."""
    if payload is not None and payload.repo:
        return payload.repo
    status=client.request('/repos/'+packageRepo+'/status')
    parent=status.get('parent_id')
    if not parent:
        raise ValueError('O repositório '+packageRepo+' não tem pai: não há onde a sessão de merge viver.')
    return parent


def pending_session(client,packageRepo,candidates=()):
    """(ConflictPayload, repositório, modo) da sessão com conflito pendente da atividade, ou None.

    Confere primeiro as candidatas (a que o SAP guarda no repositório da
    atividade, e a do último 409 desta sessão do QGIS) e depois as sessões de
    pull preparadas no próprio clone, onde mora a do "Atualizar com o lote"
    (o operador lista as sessões do clone dele pelo repasse). Pendente é a
    sessão preparada com conflito por decidir."""
    seen=set()
    def check(session,repo):
        if not session or not repo or (repo,session) in seen: return None
        seen.add((repo,session))
        try:
            described=client.request('/repos/'+repo+'/sessions/'+session)
        except ServiceError as error:
            if getattr(error,'status',0) in (403,404): return None
            raise
        if described.get('state')!='prepared' or int((described.get('counts') or {}).get('conflict',0))<=0: return None
        return ConflictPayload({'sessao_id':session,'repo_id':repo}),repo,described.get('mode')
    for candidate in candidates or ():
        payload=ConflictPayload(candidate)
        if not payload.valid: continue
        found=check(payload.session,session_repository(client,packageRepo,payload))
        if found: return found
    listing=client.request('/repos/'+packageRepo+'/sessions'+query(limit=500))
    for row in newest_prepared_pulls(listing.get('sessions') or []):
        found=check(row.get('id'),packageRepo)
        if found: return found
    return None


def newest_prepared_pulls(rows):
    """Os pulls preparados da listagem, do mais novo para o mais velho. O serviço
    lista por identificador, um UUID aleatório que não dá a ordem de criação; o
    `prepared_at` dá (capacidade `session_order`, controle_acervo, obra do
    desfazer, decisão do chefe de 2026-12-05). Sem o campo (serviço anterior),
    vale a ordem da listagem de trás para frente, como antes; a linha sem ele
    vem depois das que o trazem."""
    prepared=[row for row in rows if row.get('mode')=='pull' and row.get('state')=='prepared']
    dated=[row for row in prepared if isinstance(row.get('prepared_at'),str) and row.get('prepared_at')]
    undated=[row for row in prepared if row not in dated]
    return sorted(dated,key=lambda row:row['prepared_at'],reverse=True)+list(reversed(undated))


class SessionResolver:
    """Lê os itens de uma sessão e grava as decisões (rotas de sessão do repasse).

    `home` é o repositório da atividade (o clone, ou o lote na integração): é
    dele que se leem as classes e o modelo, porque o repasse só deixa o
    operador ler, no pai, a sessão do próprio finaliza.

    `sap` (opcional) leva as rotas da sessão pelo SAP, com o nome do usuário no
    lugar do uuid (`review(classe, dsg_id, revisado, nota)`, `cursor(classe,
    dsg_id)`, `decisions()`); sem ele, ou com a rota ausente no SAP, a revisão,
    a posição na fila e o histórico vão pelas rotas do serviço no repasse
    (`PUT .../items/{classe}/{dsg_id}/review`, `PUT .../cursor`, `GET .../decisions`).
    Rota ausente nos dois deixa o recurso desligado, com o motivo."""
    def __init__(self,client,repo,session,home=None,sap=None):
        self.client=client; self.repo=repo; self.session=session; self.home=home or repo; self.sap=sap
        self.attempts={}; self.rules_cache={}; self.model=None; self._sides=None; self._described=None; self._specs=None
        self.unsupported=set()
        # As composições automáticas da última leitura (`all_items`).
        self.merged=[]

    def mode(self):
        """`mode` da sessão ('pull' ou 'push'), lido uma vez."""
        if self._described is None:
            self._described=self.describe() or {}
        return self._described.get('mode')

    def sides(self):
        """(meu, deles) desta sessão, pelo `mode` que o serviço diz (lido uma vez)."""
        if self._sides is None:
            self._sides=sides(self.mode())
        return self._sides

    def spec(self,dataset):
        """Especificação da classe (campos, SRID, tipo geométrico), lida do repositório da atividade, ou None."""
        if self._specs is None:
            self._specs={}
            for repo in dict.fromkeys((self.home,self.repo)):
                try:
                    self._specs={s.get('name'):s for s in self.client.request('/repos/'+repo+'/datasets').get('datasets') or []}
                    break
                except (ServiceError,ValueError,KeyError,TypeError) as error:
                    QgsMessageLog.logMessage('Classes do repositório '+str(repo)+' não lidas: '+str(error),LOG_TAG,Qgis.MessageLevel.Warning)
        return self._specs.get(dataset)

    def field_spec(self,dataset,name):
        spec=self.spec(dataset) or {}
        return next((f for f in spec.get('fields') or [] if f.get('name')==name),None)

    def path(self,suffix=''):
        return '/repos/'+self.repo+'/sessions/'+self.session+suffix

    ITEM_SIDES=('base','ours','theirs','result')

    def hydrate(self,item):
        """As geometrias que a página de itens adiou (`geometry_deferred`: item com mais de
        512 KiB de WKB, teto de vértices de 2026-12-05), lidas em WKB pela rota da geometria
        do item, um lado por pedido, e postas no item em GeoJSON. Antes, a página com uma
        feição dessas era recusada e a tela não abria. Idempotente; devolve o item."""
        if not isinstance(item,dict) or not item.get('geometry_deferred') or item.get('_geometry_read'): return item
        vertices=item.get('geometry_vertices') or {}
        for side in self.ITEM_SIDES:
            state=item.get(side)
            if not isinstance(state,dict) or not vertices.get(side): continue
            answer=values.loads(self.client.request_text(self.item_path(item,'/geometry')+query(side=side)))
            text=answer.get(side) if isinstance(answer,dict) else None
            state['geometry']=values.wkb_to_geojson(base64.b64decode(str(text),validate=True))[0] if text else None
        item['_geometry_read']=True
        return item

    def describe(self):
        return self.client.request(self.path())

    def items(self,conflicts_only=True,cursor=None,limit=100):
        """Uma página de itens. Com as rotas do SAP (`GET atividade/:id/sessao/itens`), os
        `ours_meta`/`theirs_meta` vêm com o `nome` do operador; rota ausente, ou 409 sem
        sessão pendente, lê pelo serviço (só `actor` e `at`)."""
        parameters={'limit':limit,'conflicts':'true' if conflicts_only else 'false'}
        if cursor: parameters.update(after_dataset=cursor['dataset'],after_id=cursor['id'])
        if self.sap is not None and callable(getattr(self.sap,'items',None)) and 'items' not in self.unsupported:
            try:
                answer=self.sap.items(parameters)
                if isinstance(answer,dict) and 'dados' in answer: answer=answer['dados']
                if isinstance(answer,dict) and isinstance(answer.get('items'),list) and                         str(answer.get('session_id') or answer.get('sessao_id') or self.session)==str(self.session):
                    return answer
            except Exception as error:
                if not (missing_route(error) or getattr(error,'status',0)==409): raise
                self.unsupported.add('items')
        return self.client.request(self.path('/items')+query(**parameters))

    MAX_ITEMS=20000

    def all_items(self,limit=500):
        """(itens com conflito, pendentes ou já decididos, contadores da sessão, truncado):
        todas as páginas. As composições automáticas (status `merged`) não entram na lista
        de decisão: ficam em `self.merged`, para a janela "Composto automaticamente" depois
        do Atualizar e do Finalizar (obra de acompanhamento de 2026-12-11; antes eram
        descartadas). A sessão é a de uma unidade de trabalho (ou de um lote); acima de
        `MAX_ITEMS` a leitura para e avisa."""
        items=[]; merged=[]; cursor=None; counts={}; truncated=False; read=0
        while True:
            page=self.items(False,cursor,limit)
            counts=page.get('counts') or counts
            rows=page.get('items') or []; read+=len(rows)
            items.extend(item for item in rows if item.get('status') in ('conflict','resolved'))
            merged.extend(item for item in rows if item.get('status')=='merged')
            self.merged=merged
            cursor=page.get('next')
            if not cursor or not rows: break
            if read>=self.MAX_ITEMS: truncated=True; break
        return items,counts,truncated

    def server_cursor(self):
        """A posição na fila que o serviço guardou ({'dataset', 'id'}), ou None."""
        try: described=self.describe() or {}
        except (ServiceError,ValueError) as error:
            QgsMessageLog.logMessage('Posição da sessão não lida: '+str(error),LOG_TAG,Qgis.MessageLevel.Warning)
            return None
        cursor=described.get('cursor')
        if not isinstance(cursor,dict): return None
        dataset=cursor.get('class') or cursor.get('classe') or cursor.get('dataset')
        identity=cursor.get('dsg_id') or cursor.get('id')
        return {'dataset':dataset,'id':identity} if dataset and identity else None

    SERVICE_CAPABILITY={'review':'session_review','cursor':'session_cursor','decisions':'decision_history'}

    def _sap_or_service(self,name,via_sap,via_service):
        """Pelo SAP quando ele tem a rota; senão pelo serviço; rota ausente nos dois desliga o recurso.
        O 409 do SAP (sem clone vivo ou sem sessão pendente da atividade) também cai no serviço,
        que responde pela sessão aberta nesta tela."""
        if name in self.unsupported: raise ValueError(UNSUPPORTED[name])
        if self.sap is not None and callable(getattr(self.sap,name,None)):
            try: return via_sap()
            except Exception as error:
                if not (missing_route(error) or getattr(error,'status',0)==409): raise
        if not self.offers(self.SERVICE_CAPABILITY.get(name,name)):
            self.unsupported.add(name)
            raise ValueError(UNSUPPORTED[name])
        try: return via_service()
        except ServiceError as error:
            if missing_route(error):
                self.unsupported.add(name)
                QgsMessageLog.logMessage(UNSUPPORTED[name]+' ('+str(error)+')',LOG_TAG,Qgis.MessageLevel.Info)
                raise ValueError(UNSUPPORTED[name]) from None
            raise

    def item_path(self,item,suffix=''):
        from urllib.parse import quote
        return self.path('/items/'+quote(str(item['dataset']),safe='')+'/'+quote(str(item['feature_id']),safe='')+suffix)

    def set_cursor(self,item):
        """Guarda no servidor o item aberto (a tela reabre nele)."""
        body={'class':item['dataset'],'dsg_id':item['feature_id']}
        return self._sap_or_service('cursor',lambda:self.sap.cursor(item['dataset'],item['feature_id']),
                                    lambda:self.client.request(self.path('/cursor'),body,'PUT'))

    def review(self,item,reviewed,note=None):
        """Marca o item como revisado (ou desmarca), com a nota; devolve o `review` gravado."""
        text=str(note or '').strip() or None
        body={'reviewed':bool(reviewed),'note':text}
        answer=self._sap_or_service('review',lambda:self.sap.review(item['dataset'],item['feature_id'],bool(reviewed),text),
                                    lambda:self.client.request(self.item_path(item,'/review'),body,'PUT'))
        if isinstance(answer,dict) and isinstance(answer.get('dados'),dict): answer=answer['dados']
        review=answer.get('review') if isinstance(answer,dict) and isinstance(answer.get('review'),dict) else None
        return review or dict(body)

    def decisions(self,item=None):
        """Decisões já gravadas na sessão (append-only), as do `item` quando dado, da mais nova à mais velha."""
        answer=self._sap_or_service('decisions',lambda:self.sap.decisions(),
                                    lambda:self.client.request(self.path('/decisions')))
        if isinstance(answer,dict) and 'dados' in answer: answer=answer['dados']
        rows=answer.get('decisions') if isinstance(answer,dict) else answer
        rows=[row for row in rows or [] if isinstance(row,dict)]
        if item is not None:
            rows=[row for row in rows if str(row.get('class') or row.get('dataset'))==str(item['dataset']) and
                  str(row.get('dsg_id') or row.get('id') or row.get('feature_id'))==str(item['feature_id'])]
        return sorted(rows,key=lambda row:str(row.get('at') or ''),reverse=True)

    def lineage(self,item):
        """Linhagem da identidade do item, lida no repositório da atividade, ou None."""
        try: return self.client.request('/repos/'+self.home+'/lineage'+query(dataset=item['dataset'],id=item['feature_id']))
        except ServiceError as error:
            QgsMessageLog.logMessage('Linhagem do item não lida: '+str(error),LOG_TAG,Qgis.MessageLevel.Warning)
            return None

    def features(self,dataset,ids):
        """Estados atuais das identidades `ids` no repositório da atividade ({id: estado})."""
        if not ids: return {}
        try:
            page=values.loads(self.client.request_text('/repos/'+self.home+'/features'+query(dataset=dataset,ids=json.dumps(list(ids)),limit=len(ids))))
        except (ServiceError,ValueError) as error:
            QgsMessageLog.logMessage('Feições sucessoras não lidas: '+str(error),LOG_TAG,Qgis.MessageLevel.Warning)
            return {}
        out={}
        for row in page.get('items') or []:
            feature=row.get('feature') if isinstance(row,dict) and 'feature' in row else row
            if isinstance(feature,dict) and feature.get('id'): out[feature['id']]=feature
        return out

    def rules(self,dataset):
        """Regras da classe no modelo do repositório da sessão, ou None."""
        if dataset in self.rules_cache: return self.rules_cache[dataset]
        found=None
        try:
            connection=versioning.connection_for(self.client.url)
            spec=self.spec(dataset)
            if connection is not None and spec is not None: found=connection.rules(self.home,spec)
        except (ServiceError,ValueError,KeyError,TypeError) as error:
            QgsMessageLog.logMessage('Modelo do repositório da sessão não lido: '+str(error),LOG_TAG,Qgis.MessageLevel.Warning)
        self.rules_cache[dataset]=found
        return found

    def states(self,item):
        pending='a decidir' if item.get('status')=='conflict' else 'feição ausente'
        mine,theirs=self.sides()
        return model_rules.compare_lines(self.rules(item['dataset']),[
            ('base',item.get('base'),'feição ausente'),('deles',item.get(theirs),'feição ausente'),
            ('meu',item.get(mine),'feição ausente'),('resultado',item.get('result'),pending)])

    def resolve(self,item,choice,reason='',edited=None,summary=None):
        """Decide um item: `choice` 'mine', 'theirs', 'composed' (composição por campo sem
        valor digitado) ou 'edit' (com `edited`, o estado completo, ou None para excluir).
        Um item contra depreciação só aceita a feição ausente. A justificativa em branco
        segue `resolution_reason`: nada sai sem ela em "Editar" nem quando o resultado
        descarta a edição do outro lado. `choice` 'both' só na inclusão concorrente:
        o serviço fica com as duas feições, uma com identificador novo (`renumbered`)."""
        if choice=='both':
            if not self.both_allowed(item):
                raise ValueError('"Ficar com as duas" vale só para a inclusão concorrente.')
            body=dict(dataset=item['dataset'],id=item['feature_id'],choice='both',reason=resolution_reason(item,'both',reason))
            try: return self._send(body)
            except ServiceError as error:
                if getattr(error,'status',0)==400 or missing_route(error): raise ValueError(BOTH_UNSUPPORTED+' ('+str(error)+')') from None
                if getattr(error,'code',None)=='selection': raise ValueError(BOTH_SELECTION+' ('+str(error)+')') from None
                raise
        self.hydrate(item)
        if item.get('only_absent'):
            result=None; delete=True
        elif choice in ('edit','composed'):
            result=edited; delete=edited is None
        else:
            mine,theirs=self.sides()
            state=item.get(mine if choice=='mine' else theirs)
            result=state; delete=state is None
        # Fase 4: o lado gravado numa revisão anterior não vai como está (o motor recusaria).
        conflict_rules.refuse_recorded(item,result,delete)
        item_sides=self.sides()
        discarded=conflict_rules.discarded_fields(item,item_sides,result,delete)
        other=conflict_rules.side_labels(item,item_sides)['theirs']
        reason=resolution_reason(item,choice,reason,summary,discarded,other)
        body=dict(dataset=item['dataset'],id=item['feature_id'],result=self.wire_result(item,result),delete=bool(delete),reason=reason)
        return self._send(body)

    def wire_result(self,item,result):
        """O resultado como vai ao serviço: com a geometria em WKB base64 (`geometry_wkb`)
        quando o serviço anuncia `save_wkb` (16 MB no lugar de 40 MB de GeoJSON para um
        milhão de vértices), em GeoJSON senão."""
        if not isinstance(result,dict) or not result.get('geometry') or not self.offers_known('save_wkb'): return result
        spec=self.spec(item['dataset']) or {}
        wkb=values.geojson_to_wkb(result['geometry'],bool(spec.get('z')))
        out={key:value for key,value in result.items() if key!='geometry'}
        out['geometry_wkb']=base64.b64encode(wkb).decode('ascii')
        return out

    def offers_known(self,capability):
        """True só quando o serviço declarou as capabilities e esta está entre elas."""
        known=self.capabilities()
        return known is not None and capability in known

    def capabilities(self):
        """Capabilities do serviço (`/info`), ou None quando não lidas (servidor anterior: tenta-se a rota)."""
        if not hasattr(self,'_capabilities'):
            self._capabilities=None
            try:
                connection=versioning.connection_for(self.client.url)
                if connection is not None: self._capabilities=frozenset(connection.capabilities())
            except (ServiceError,ValueError,KeyError,TypeError,AttributeError) as error:
                QgsMessageLog.logMessage('Capabilities do serviço não lidas: '+str(error),LOG_TAG,Qgis.MessageLevel.Info)
        return self._capabilities

    def offers(self,capability):
        """False só quando o serviço declarou as capabilities e esta não está entre elas."""
        known=self.capabilities()
        return known is None or capability in known

    def both_allowed(self,item):
        """"Ficar com as duas": o item diz (`both_allowed`, serviço 3.56.0); sem a marca,
        a inclusão concorrente, se o serviço declara `resolve_both` (ou não declara nada)."""
        if 'both_allowed' in item: return bool(item.get('both_allowed'))
        return conflict_rules.item_kind(item)=='inclusao' and self.offers('resolve_both')

    def _send(self,body):
        """POST resolve com `request_id` estável para o mesmo conteúdo (repetição sem gravar em dobro)."""
        content=values.dumps([self.repo,self.session,body])
        request_id=self.attempts.setdefault(content,str(uuid4()))
        # Estados lidos guardam cada número como o texto que o serviço mandou: volta literal.
        try:
            answer=values.loads(self.client.request_text(self.path('/resolve'),values.dumps(dict(body,request_id=request_id)),'POST'))
        except ServiceError as error:
            # Resposta do serviço encerra o identificador (inclusive o 409
            # `request_reused`); só a falta de resposta o guarda para a repetição.
            if getattr(error,'status',0): self.attempts.pop(content,None)
            raise
        self.attempts.pop(content,None)
        return answer


class ViolationsDialog(QDialog):
    """O que o modelo do repositório (ou a permissão da etapa) recusou num salvamento, por feição e campo."""
    def __init__(self,parent,title,violations):
        super().__init__(parent)
        self.setWindowTitle(title+' · recusas do salvamento'); self.setObjectName('dsgViolationsDialog'); self.resize(860,360)
        layout=QVBoxLayout(self)
        note=QLabel('Nada foi gravado. Corrija os campos abaixo e salve de novo; as edições continuam pendentes.')
        note.setWordWrap(True); layout.addWidget(note)
        table=QTableWidget(len(violations),5); table.setObjectName('dsgViolations')
        table.setHorizontalHeaderLabels(['Classe','Feição','Campo','Código','Motivo'])
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        for row,item in enumerate(violations):
            columns=[item.get('dataset'),item.get('id'),item.get('field') or '(identidade)',item.get('code'),item.get('detail')]
            for column,text in enumerate(columns): table.setItem(row,column,QTableWidgetItem(str(text)))
        table.resizeColumnsToContents(); table.horizontalHeader().setStretchLastSection(True); layout.addWidget(table)
        self.table=table
        buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject); buttons.accepted.connect(self.accept); layout.addWidget(buttons)


class Form(QDialog):
    """Formulário simples. `validate(valores)` devolve o motivo da recusa (o OK não fecha
    e o motivo aparece no formulário, sem perder o digitado) ou None."""
    def __init__(self,parent,title,fields,validate=None):
        super().__init__(parent)
        self.setWindowTitle(title); self.setObjectName('dsgForm'); self.resize(540,350)
        layout=QVBoxLayout(self); form=QFormLayout(); layout.addLayout(form)
        self.controls={}; self.validate=validate
        for name,label,kind,value in fields:
            if kind in ('json','multiline'):
                widget=QPlainTextEdit(); widget.setPlainText(json_text(value) if kind=='json' else value); widget.setMinimumHeight(100)
            elif kind=='check':
                widget=QCheckBox(); widget.setChecked(bool(value))
            elif kind=='choice':
                widget=QComboBox()
                for key,text in value: widget.addItem(text,key)
            else:
                widget=QLineEdit(str(value))
            widget.setObjectName(name); widget.setAccessibleName(label)
            self.controls[name]=(widget,kind); form.addRow(label,widget)
        buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Ok|QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept); buttons.rejected.connect(self.reject); buttons.setObjectName('dialogButtons')
        self.problem=QLabel(); self.problem.setObjectName('formProblem'); self.problem.setWordWrap(True)
        self.problem.setStyleSheet('color: #a23434;'); self.problem.hide(); layout.addWidget(self.problem)
        layout.addWidget(buttons)

    def accept(self):
        problem=None
        if self.validate is not None:
            try: problem=self.validate(self.values())
            except ValueError as error: problem=str(error)
        if problem:
            self.problem.setText(problem); self.problem.show()
            return
        super().accept()

    def values(self):
        result={}
        for key,(widget,kind) in self.controls.items():
            if kind=='json': result[key]=json.loads(widget.toPlainText())
            elif kind=='multiline': result[key]=widget.toPlainText()
            elif kind=='check': result[key]=widget.isChecked()
            elif kind=='choice': result[key]=widget.currentData()
            else: result[key]=widget.text()
        return result


def _busy(callback):
    QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
    try: return callback()
    finally: QApplication.restoreOverrideCursor()


# Composição campo a campo ----------------------------------------------------------

GEOMETRY=versioning.GEOMETRY_KEY
# Rótulos que não invertem (princípio 2 do plano de conflitos): "Minha edição", a
# edição do outro com nome e data (`conflitos.nucleo.side_labels`) e "Original".
# A grade do painel de conflito (decisão do chefe da DGEO de 2026-12-11): o Resultado logo
# depois do Campo, sempre editável e começando pela minha edição; os lados vêm depois.
FIELD_COLUMNS=['Campo','Resultado','Minha edição','Outra edição','Original']
# De onde vem o valor de cada campo do resultado: um dos lados ou o original; 'edit' é o
# valor digitado (na geometria, a redesenhada no mapa ou invertida).
SOURCES=(('mine','Usar a minha'),('theirs','Usar a outra'),('base','Começar da original'))
CHOICE_NAMES={'mine':'minha','theirs':'outra','base':'original','edit':'editado'}
TRUE_TEXTS=('true','sim','verdadeiro','1'); FALSE_TEXTS=('false','não','nao','falso','0')
# Prévia no mapa: cor, espessura, traço e o texto da legenda de cada banda.
PREVIEW_STYLES={'mine':((31,94,204),2,Qt.PenStyle.DashLine,'minha edição: azul tracejado'),
                'theirs':((214,110,20),2,Qt.PenStyle.DotLine,'outra edição: laranja pontilhado'),
                'result':((26,140,60),3,Qt.PenStyle.SolidLine,'resultado: verde contínuo')}
DIFFERENT=(255,244,214)


def field_label(name):
    return 'geometria' if name==GEOMETRY else name


def field_names(item,item_sides):
    """Campos dos estados de um item, na ordem em que vêm (meu, deles, base, resultado)."""
    names=[]
    for key in tuple(item_sides)+('base','result'):
        for name in ((item.get(key) or {}).get('properties') or {}):
            if name not in names: names.append(name)
    return names


def same_state(left,right):
    """Dois estados `{id, properties, geometry}` iguais campo a campo (a ordem das chaves não conta)."""
    if left is None or right is None: return left is None and right is None
    if str(left.get('id'))!=str(right.get('id')): return False
    a=left.get('properties') or {}; b=right.get('properties') or {}
    if set(a)!=set(b): return False
    return all(versioning.same_value(a[name],b[name]) for name in a) and versioning.same_value(left.get('geometry'),right.get('geometry'))


def default_choice(item,item_sides,name):
    """Escolha inicial de um campo: o lado presente quando o outro excluiu a feição; o
    que o resultado da sessão já tem; o lado que mudou em relação à base; o meu."""
    mine,theirs=item_sides; ours=item.get(mine); others=item.get(theirs)
    if ours is None: return 'theirs'
    if others is None: return 'mine'
    a=versioning.state_value(ours,name); b=versioning.state_value(others,name)
    if versioning.same_value(a,b): return 'mine'
    result=item.get('result')
    if result is not None:
        current=versioning.state_value(result,name)
        if versioning.same_value(current,a): return 'mine'
        if versioning.same_value(current,b): return 'theirs'
        return 'mine' if name==GEOMETRY else 'edit'
    base=item.get('base')
    if base is not None and versioning.same_value(a,versioning.state_value(base,name)): return 'theirs'
    return 'mine'


def edit_text(value):
    """Texto de um valor guardado para a célula editável (o código, nunca o rótulo)."""
    if value is None: return ''
    if isinstance(value,bool): return 'true' if value else 'false'
    if isinstance(value,(dict,list)): return values.dumps(value)
    return str(value)


def typed_value(spec,name,text):
    """Valor da API de um campo digitado em "Editar", pelo tipo da classe; texto vazio é sem valor."""
    text=str(text or '').strip()
    if spec is None:
        if not text: return None
        try: return values.loads(text)
        except ValueError: return text
    if not text: return values.to_api(spec,None)
    if spec.get('kind')=='boolean':
        lowered=text.lower()
        if lowered in TRUE_TEXTS: return True
        if lowered in FALSE_TEXTS: return False
        raise ValueError(name+': valor incompatível com boolean (use true ou false).')
    return values.to_api(spec,text)


def geometry_text(geometry):
    if not geometry: return '(sem geometria)'
    count=[0]
    def walk(coordinates):
        if coordinates and not isinstance(coordinates[0],list): count[0]+=1
        else:
            for part in coordinates or []: walk(part)
    try: walk(geometry.get('coordinates'))
    except (AttributeError,TypeError): return str(geometry.get('type'))
    return str(geometry.get('type'))+', '+str(count[0])+' vértice(s)'


def compose(item,item_sides,choices,typed=None,delete=False,names=None):
    """(resultado, exclui, decisão, resumo) da composição campo a campo de um item.

    `choices` {campo ou '$geometry': 'mine'|'theirs'|'base'|'edit'} (o que
    faltar vai por `default_choice`), `typed` {campo: valor da API já
    convertido} para os campos em 'edit' (a geometria em 'edit' é a editada no
    mapa ou invertida, em `typed['$geometry']`; sem ela, vale a minha). 'base'
    volta ao original. A decisão é 'mine' ou 'theirs' quando o resultado é um
    dos lados inteiro, 'edit' com valor digitado ou com a exclusão que nenhum
    lado fez, e 'composed' na mistura dos lados (ou do original) sem digitação."""
    mine,theirs=item_sides; ours=item.get(mine); others=item.get(theirs); typed=typed or {}
    if delete:
        kind='mine' if ours is None else 'theirs' if others is None else 'edit'
        return None,True,kind,'exclusão da feição'
    if ours is None and others is None:
        raise ValueError('Os dois lados excluíram a feição: marque "Excluir a feição no resultado".')
    names=list(names) if names is not None else field_names(item,item_sides)
    properties={}; geometry=None; picked={'mine':[],'theirs':[],'base':[],'edit':[]}; base=item.get('base')
    for name in names+[GEOMETRY]:
        choice=choices.get(name) or default_choice(item,item_sides,name)
        if name==GEOMETRY and choice=='edit' and GEOMETRY not in typed: choice='mine'
        if choice=='edit':
            if name not in typed: raise ValueError(field_label(name)+': digite o valor de "Editar".')
            value=typed[name]
        elif choice=='base':
            if base is None:
                raise ValueError(field_label(name)+': não há original, a feição não existia antes das duas edições.')
            value=versioning.state_value(base,name)
        else:
            state=ours if choice=='mine' else others
            if state is None:
                raise ValueError(field_label(name)+': o lado escolhido ('+CHOICE_NAMES[choice]+') excluiu a feição. Escolha o '
                                 'outro lado, edite o valor ou marque "Excluir a feição no resultado".')
            value=versioning.state_value(state,name)
        picked[choice].append(field_label(name))
        if name==GEOMETRY: geometry=value
        else: properties[name]=value
    result={'id':item['feature_id'],'properties':properties,'geometry':geometry}
    if picked['edit']: kind='edit'
    elif ours is not None and same_state(result,ours): kind='mine'
    elif others is not None and same_state(result,others): kind='theirs'
    else: kind='composed'
    summary='; '.join(CHOICE_NAMES[key]+': '+', '.join(fields) for key,fields in picked.items() if fields)
    return result,False,kind,summary


def geojson_geometry(geojson,z=None):
    """QgsGeometry de um GeoJSON da API, ou None."""
    if not geojson: return None
    if z is None:
        point=geojson.get('coordinates')
        while isinstance(point,list) and point and isinstance(point[0],list): point=point[0]
        z=isinstance(point,list) and len(point)>2
    geometry=QgsGeometry()
    geometry.fromWkb(values.geojson_to_wkb(geojson,bool(z)))
    return None if geometry.isNull() else geometry


def _main_canvas(iface):
    if iface is None:
        try:
            from qgis.utils import iface as current
            iface=current
        except ImportError:
            return None
    try:
        canvas=iface.mapCanvas()
        from qgis.gui import QgsMapCanvas
        return canvas if isinstance(canvas,QgsMapCanvas) else None
    except Exception:
        return None


class ConflictPreview:
    """Prévia no mapa de um item: meu, deles e o resultado em bandas, no SRC do mapa do
    QGIS (transformadas do SRID da classe), sobre as camadas que o mapa mostra."""
    def __init__(self,parent,iface=None):
        from qgis.gui import QgsMapCanvas
        self.canvas=QgsMapCanvas(parent); self.canvas.setObjectName('conflictMap'); self.canvas.setMinimumSize(200,160)
        self.canvas.setCanvasColor(QColor(255,255,255))
        main=_main_canvas(iface)
        crs=QgsCoordinateReferenceSystem()
        if main is not None:
            crs=main.mapSettings().destinationCrs()
            try: self.canvas.setLayers(list(main.layers()))
            except Exception: pass
        if not crs.isValid(): crs=QgsProject.instance().crs()
        self.crs=crs
        if crs.isValid(): self.canvas.setDestinationCrs(crs)
        self.geometries={}; self.base_geometry=None; self.extra=[]
        # Os modos de comparar (sobrepor, cortina, vértices) e as setas, no mapa
        # desta tela e espelhados no mapa principal do QGIS (que sai limpo em `remove`).
        self.view=ConflictMapView(self.canvas)
        self.bands=self.view.bands
        self.main=main; self.mirror=None
        if main is not None and main is not self.canvas:
            try: self.mirror=ConflictMapView(main)
            except Exception as error:
                QgsMessageLog.logMessage('Prévia no mapa principal não montada: '+str(error),LOG_TAG,Qgis.MessageLevel.Warning)

    def views(self):
        return [view for view in (self.view,self.mirror) if view is not None]

    def set_mode(self,mode):
        self.view.set_mode(mode)
        if self.mirror is not None: self.mirror.mode=self.view.mode; self.mirror.redraw()

    def set_opacity(self,value):
        for view in self.views(): view.set_opacity(value)

    def set_swipe(self,fraction):
        for view in self.views(): view.set_swipe(fraction)

    def set_pair(self,first,second):
        for view in self.views(): view.set_pair(first,second)

    def set_arrows(self,on):
        for view in self.views(): view.set_arrows(on)

    def set_mirror(self,on):
        """Liga ou desliga o espelho no mapa principal."""
        if self.mirror is None: return
        if on: self.mirror.show(self._all(),self.extra)
        else: self.mirror.clear()

    def remove(self):
        for view in self.views(): view.remove()
        self.mirror=None

    def _all(self):
        out=dict(self.geometries)
        if self.base_geometry is not None: out['base']=self.base_geometry
        return out

    def target(self,source):
        if self.crs.isValid(): return self.crs
        if source.isValid():
            self.crs=source; self.canvas.setDestinationCrs(source)
        return source

    def _transformed(self,geojson,srid,z):
        source=QgsCoordinateReferenceSystem('EPSG:'+str(int(srid))) if srid else QgsCoordinateReferenceSystem()
        target=self.target(source)
        try: geometry=geojson_geometry(geojson,z)
        except (ValueError,KeyError,TypeError): return None
        if geometry is None: return None
        if source.isValid() and target.isValid() and source!=target:
            try: geometry.transform(QgsCoordinateTransform(source,target,QgsProject.instance()))
            except QgsCsException: return None
        return geometry

    def show(self,states,srid=None,z=None,zoom=True,extra=None):
        """Desenha {'mine','theirs','result': GeoJSON ou None} (e 'base', o original, que
        entra só na diferença de vértices) e, com `zoom`, aproxima. `extra`: geometrias
        GeoJSON de contexto (as sucessoras da linhagem). Devolve as bandas desenhadas."""
        self.geometries={}
        for key in self.bands:
            geometry=self._transformed(states.get(key),srid,z)
            if geometry is not None: self.geometries[key]=geometry
        self.base_geometry=self._transformed(states.get('base'),srid,z)
        if extra is not None:
            self.extra=[g for g in (self._transformed(item,srid,z) for item in extra) if g is not None]
        for view in self.views(): view.show(self._all(),self.extra)
        if zoom: self.zoom()
        else: self.canvas.refresh()
        return sorted(self.geometries)

    def zoom_main(self):
        """Aproxima o mapa principal do item."""
        if self.main is None: return False
        box=self._box()
        if box is None: return False
        self.main.setExtent(box); self.main.refresh()
        return True

    def _box(self):
        box=None
        for geometry in list(self.geometries.values())+list(self.extra):
            bounds=geometry.boundingBox()
            if box is None: box=QgsRectangle(bounds)
            else: box.combineExtentWith(bounds)
        if box is None: return None
        pad=max(box.width(),box.height())*0.3
        if pad<=0: pad=0.0005 if self.canvas.mapSettings().destinationCrs().isGeographic() else 50.0
        box.grow(pad)
        return box

    def zoom(self):
        box=self._box()
        if box is None: return False
        self.canvas.setExtent(box); self.canvas.refresh()
        return True

    def clear(self):
        self.geometries={}; self.base_geometry=None; self.extra=[]
        for view in self.views(): view.clear()


def _fit(dialog,width,height):
    """Tamanho que cabe na tela disponível (1366x768 inclusive)."""
    screen=QApplication.primaryScreen()
    if screen is not None:
        available=screen.availableGeometry()
        width=min(width,max(640,available.width()-40)); height=min(height,max(480,available.height()-60))
    dialog.resize(width,height)


# A tela de resolução (`ConflictDialog`) mora em `conflitos/dialogo.py` (obra F1 a F4,
# dezembro de 2026) e se lê daqui por `__getattr__`, no fim deste arquivo.


# Sobreposição de edição sobre geração vencida ---------------------------------------

class OverlapDialog(QDialog):
    """Campos que o operador mudou e que o serviço também mudou depois da leitura em que
    ele editou (provider._settle_overlaps). `decision`: OVERLAP_KEEP_MINE,
    OVERLAP_TAKE_SERVER ou None (cancelar o salvamento)."""
    def __init__(self,parent,title,overlaps):
        super().__init__(parent)
        self.overlaps=list(overlaps); self.decision=None
        self.setWindowTitle(title+' · o serviço também mudou estes campos'); self.setObjectName('dsgOverlapDialog'); _fit(self,860,420)
        layout=QVBoxLayout(self)
        note=QLabel('Depois da leitura em que você editou, a atividade mudou no serviço, e nestes campos as duas mudanças '
                    'se sobrepõem. Escolha o que fica: o seu valor, ou o do serviço (o seu se perde). Cancelar não grava nada '
                    'e mantém as edições no buffer.')
        note.setWordWrap(True); layout.addWidget(note)
        self.table=QTableWidget(len(self.overlaps),5); self.table.setObjectName('overlapItems')
        self.table.setHorizontalHeaderLabels(['Feição','Campo','Quando você editou','No serviço agora','Seu valor'])
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        for row,item in enumerate(self.overlaps):
            def text(value,item=item):
                return geometry_text(value) if item['field']==GEOMETRY else model_rules.plain_text(value)
            for column,value in enumerate((item['id'],field_label(item['field']),text(item['base']),text(item['server']),text(item['mine']))):
                cell=QTableWidgetItem(str(value)); cell.setToolTip(str(value)); self.table.setItem(row,column,cell)
        self.table.resizeColumnsToContents(); self.table.horizontalHeader().setStretchLastSection(True); layout.addWidget(self.table,1)
        row=QHBoxLayout(); layout.addLayout(row); row.addStretch(1)
        for name,text,decision in (('overlapMine','Manter o meu',versioning.OVERLAP_KEEP_MINE),
                                   ('overlapServer','Ficar com o do serviço',versioning.OVERLAP_TAKE_SERVER),
                                   ('overlapCancel','Cancelar o salvamento',None)):
            button=QPushButton(text); button.setObjectName(name)
            button.clicked.connect(lambda _=False,decision=decision:self.choose(decision)); row.addWidget(button)

    def choose(self,decision):
        self.decision=decision
        if decision is None: self.reject()
        else: self.accept()


# Ações do clone: desfazer, dividir, fundir, histórico ------------------------------

def undo_last_save(client,serviceBase,repo):
    """Desfaz o último salvamento do clone vivo e relê as camadas abertas dele.

    O pedido nomeia o salvamento (`versioning.undo_save`): repetido depois de uma
    resposta perdida, ele recebe o recibo do primeiro (`replayed`) e não desfaz o
    salvamento anterior."""
    layers=repo_layers(serviceBase,repo)
    if unsaved_layers(layers):
        raise ValueError('Salve ou descarte as edições pendentes das camadas antes de desfazer.')
    status=client.request('/repos/'+repo+'/status')
    # O salvamento que dividiu feições ao salvar (uma parte por feição) não se desfaz
    # pela metade: o desfazer recusa enquanto o alvo dele for pedaço desse salvamento.
    result=versioning.undo_save(client,serviceBase,repo,{'expected_generation':status['generation']},
                                providers=[layer.dataProvider() for layer in layers])
    reload_layers(layers)
    # As marcas de revisão pendentes não foram salvas nem desfeitas: continuam no buffer.
    result['marcas_pendentes']=sorted(layer.name() for layer in layers if review_marks_pending(layer))
    return result


UNDO_REPLAYED_TEXT=('O desfazer anterior já tinha chegado ao servidor (a resposta dele se perdeu): '
                    'aquele salvamento já estava desfeito, e nada foi desfeito de novo.')


def lineage_target(layer):
    """(partes do endereço, provedor, [(dsg_id, estado, geometria)]) das selecionadas na camada."""
    if layer is None or not isinstance(layer,QgsVectorLayer) or layer.providerType()!=versioning.PROVIDER_KEY or not layer.isValid():
        raise ValueError('Ative uma camada da atividade versionada e selecione nela as feições.')
    if versioning.has_lost_write(layer):
        # 4.14.0: a classe perdeu a escrita no clone; o motor recusaria a operação.
        raise ValueError('A camada '+layer.name()+' está somente leitura: o gerente tirou a classe dela desta subfase, '
                         'e nada mais se grava nela. Nada foi enviado.')
    if layer.isEditable() and layer.isModified():
        raise ValueError('Salve ou descarte as edições pendentes da camada antes da operação: divisão e fusão são salvamentos próprios.')
    parts=versioning.parse_uri(layer.source()); source=layer.dataProvider()
    selected=[source.api_feature(feature.id())+(QgsGeometry(feature.geometry()),) for feature in layer.selectedFeatures()]
    return parts,source,sorted(selected,key=lambda item:item[0])


# J6 (4.5.0): a divisão ou a fusão que caiu sem resposta e já estava gravada.
# A repetição lê a geração nova e leva outro request_id, e o serviço recusa com
# 409 "não existe viva" (provado no serviço real, controle_acervo,
# service/tests/process_crash.rs, nos pontos depois_do_commit e
# antes_de_responder). O serviço da obra do desfazer responde esse 409 com
# `code: "not_alive"` (sync/src/lineage.rs, Error::NotAlive); o anterior, com o
# genérico `conflict`. Guarda no perfil a tentativa sem resposta, chaveada por
# (repo, operação, classe, originais) e sem a geração. No 409 dessa mesma
# operação, o código decide primeiro: `not_alive` (ou `conflict`, do serviço
# anterior) leva à leitura da linhagem das originais, como confirmação;
# depreciadas por um evento da mesma operação com o mesmo motivo, a operação já
# estava gravada. Outro código é erro, sem ler a linhagem.
LINEAGE_NOT_ALIVE_CODES=('not_alive','conflict')
LINEAGE_ALREADY_SAVED='A operação já tinha sido gravada no servidor; a camada foi relida.'
LINEAGE_PENDING_SETTING='productiontools:versionamento:linhagem_sem_resposta'
LINEAGE_PENDING_LIMIT=50


def lineage_originals(operation,body):
    """As identidades que a operação tira de circulação: a `id` da divisão, da
    depreciação e da reclassificação, as `ids` da fusão."""
    return [body['id']] if 'id' in body else list(body.get('ids') or [])


def lineage_pending_key(repo,operation,dataset,body):
    originals=sorted(lineage_originals(operation,body)) if operation=='fuse' else lineage_originals(operation,body)
    return json.dumps([repo,operation,dataset,originals],ensure_ascii=False)


def lineage_pending(change=None):
    """As tentativas de linhagem sem resposta guardadas no perfil ({chave: motivo});
    `change(pendentes)` altera e grava."""
    settings=QSettings()
    try: pending=json.loads(settings.value(LINEAGE_PENDING_SETTING,'') or '{}')
    except (TypeError,ValueError): pending={}
    if not isinstance(pending,dict): pending={}
    if change is not None:
        change(pending)
        while len(pending)>LINEAGE_PENDING_LIMIT: pending.pop(next(iter(pending)))
        if pending: settings.setValue(LINEAGE_PENDING_SETTING,json.dumps(pending,ensure_ascii=False))
        else: settings.remove(LINEAGE_PENDING_SETTING)
    return pending


def lineage_already_saved(client,repo,operation,dataset,body,reason):
    """A resposta da operação que já estava gravada (como a do serviço, com
    `already_saved`), lida da linhagem das originais, ou None: alguma original
    ainda viva, sem evento desta operação com este motivo, ou a leitura falhou."""
    originals=lineage_originals(operation,body)
    found=None
    def same(event):
        # A reclassificação o motor grava como `other`, com o motivo prefixado por
        # `reclassify: `, e a leitura a devolve com `kind` 'reclassify' (contrato da obra, M3).
        kind=event.get('kind') or event.get('operation')
        told=event.get('reason')
        return kind==operation and (told==reason or told==RECLASSIFY_PREFIX+str(reason))
    for dsg_id in originals:
        try: lineage=client.request('/repos/'+repo+'/lineage'+query(dataset=dataset,id=dsg_id))
        except ServiceError: return None
        if not isinstance(lineage,dict) or lineage.get('alive') is not False: return None
        event=next((e for e in lineage.get('successors') or [] if same(e)),None)
        if event is None: return None
        successors=[m.get('id') for m in event.get('successors') or []]
        if found is not None and successors!=found: return None
        found=successors
    if found is None: return None
    if operation=='deprecate': return {'already_saved':True}
    if not found: return None
    if operation=='reclassify':
        return {'successor':{'dataset':body.get('target_dataset'),'id':found[0]},
                'deprecated':{'dataset':dataset,'id':originals[0]},'already_saved':True}
    return {'parts':found,'already_saved':True} if operation=='split' else {'result':found[0],'already_saved':True}


def reload_layer(layer):
    if layer.isValid(): layer.removeSelection(); layer.reload(); layer.updateExtents(); layer.triggerRepaint()


def lineage_request(client,layer,parts,operation,body,attempts):
    """Um salvamento de linhagem: geração atual, request_id estável para o mesmo conteúdo, releitura da camada.
    A repetição da operação que caiu depois de gravada volta com `already_saved` (J6)."""
    answer=lineage_post(client,parts,operation,body,attempts)
    reload_layer(layer)
    return answer


def lineage_post(client,parts,operation,body,attempts):
    """O pedido de linhagem sem reler camada nenhuma (o redesenho no salvamento o faz no meio
    do commit, com o buffer aberto): a geração lida agora vai em `expected_generation`, e a
    resposta traz `expected_generation` e `generation` para o provedor seguir a geração."""
    repo=parts['repo']
    status=client.request('/repos/'+repo+'/status')
    payload=dict(body,expected_generation=status['generation'],dataset=parts['dataset'])
    content=json.dumps([repo,operation,payload],sort_keys=True,ensure_ascii=False)
    request_id=attempts.setdefault(content,str(uuid4()))
    pending=lineage_pending_key(repo,operation,parts['dataset'],body)
    try:
        answer=json.loads(client.request_text('/repos/'+repo+'/lineage/'+operation,values.dumps(dict(payload,request_id=request_id)),'POST'))
    except ServiceError as error:
        code=getattr(error,'status',0)
        # Resposta do serviço encerra o identificador; só a falta dela o guarda.
        if code: attempts.pop(content,None)
        if not code:
            lineage_pending(lambda p:p.__setitem__(pending,body.get('reason')))
            raise
        stored=lineage_pending()
        if code==409 and getattr(error,'code',None) in LINEAGE_NOT_ALIVE_CODES and pending in stored:
            answer=lineage_already_saved(client,repo,operation,parts['dataset'],body,stored[pending])
            # A original não está viva: a linhagem respondeu se foi esta operação.
            lineage_pending(lambda p:p.pop(pending,None))
            if answer is not None:
                # A tentativa que caiu gravou: é um salvamento novo, e o próximo
                # desfazer é o dele, não o alvo de um desfazer sem resposta. A geração
                # de antes não se sabe (a tentativa que caiu leu outra): sem
                # `expected_generation`, o redesenho relê o status.
                versioning.drop_pending_undo(parts['service'],repo)
                return answer
        # Outra recusa (geração vencida, corpo inválido) ou o 5xx não dizem se a
        # tentativa que caiu gravou: ela continua guardada.
        raise
    attempts.pop(content,None)
    if pending in lineage_pending(): lineage_pending(lambda p:p.pop(pending,None))
    # Um salvamento novo: o próximo desfazer é o dele (provider.undo_save).
    versioning.drop_pending_undo(parts['service'],repo)
    if isinstance(answer,dict): answer=dict(answer,expected_generation=status['generation'])
    return answer


def cut_line(layer):
    """WKT, no SRC de `layer`, da única linha selecionada em outra camada de linhas do projeto, ou ''."""
    project=QgsProject.instance()
    for other in project.mapLayers().values():
        if other is layer or not isinstance(other,QgsVectorLayer) or other.providerType()==versioning.PROVIDER_KEY: continue
        if other.geometryType()!=Qgis.GeometryType.Line or other.selectedFeatureCount()!=1: continue
        geometry=QgsGeometry(other.selectedFeatures()[0].geometry())
        if geometry.isNull(): continue
        geometry.transform(QgsCoordinateTransform(other.crs(),layer.crs(),project))
        if geometry.isMultipart(): geometry.convertToSingleType()
        return geometry.asWkt()
    return ''


def split(client,layer,cutWkt,reason,attempts):
    reason=lineage_reason('split',reason)
    parts,source,selected=lineage_target(layer)
    if len(selected)!=1: raise ValueError('Selecione exatamente uma feição da camada ativa para dividir.')
    dsg_id,feature,geometry=selected[0]
    if layer.geometryType() not in (Qgis.GeometryType.Line,Qgis.GeometryType.Polygon):
        raise ValueError('A divisão por linha de corte vale para linhas e polígonos.')
    cut=QgsGeometry.fromWkt((cutWkt or '').strip())
    if cut.isNull() or QgsWkbTypes.geometryType(cut.wkbType())!=Qgis.GeometryType.Line:
        raise ValueError('Linha de corte inválida: informe uma LINESTRING em WKT.')
    if cut.isMultipart() and not cut.convertToSingleType():
        raise ValueError('Linha de corte inválida: informe uma única linha.')
    result,pieces,_=geometry.splitGeometry(cut.asPolyline(),False)
    if result!=Qgis.GeometryOperationResult.Success or not pieces:
        raise ValueError('A linha de corte não divide a feição selecionada.')
    label=source._label(dsg_id)
    members=[{'properties':feature['properties'],'geometry':source.geometry_to_api(piece,label)} for piece in [geometry]+list(pieces)]
    answer=lineage_request(client,layer,parts,'split',{'id':dsg_id,'parts':members,'reason':reason},attempts)
    text='Feição '+dsg_id+' dividida em '+str(len(answer['parts']))+' partes ('+', '.join(answer['parts'])+'); a original foi depreciada.'
    return (LINEAGE_ALREADY_SAVED+' '+text if answer.get('already_saved') else text),answer


def fuse(client,layer,prevail,reason,attempts):
    reason=lineage_reason('fuse',reason)
    parts,source,selected=lineage_target(layer)
    if len(selected)<2: raise ValueError('Selecione duas ou mais feições da camada ativa para fundir.')
    ids=[item[0] for item in selected]
    if prevail not in ids: raise ValueError('A feição cujos atributos prevalecem precisa estar entre as selecionadas.')
    union=QgsGeometry.unaryUnion([item[2] for item in selected])
    if layer.geometryType()==Qgis.GeometryType.Line: union=union.mergeLines()
    if union.isNull() or union.isEmpty(): raise ValueError('A união das geometrias selecionadas é vazia.')
    try:
        geometry=source.geometry_to_api(union,'Resultado da fusão')
    except ValueError as error:
        raise ValueError(str(error)+' As feições selecionadas precisam formar uma única geometria da classe.') from None
    properties=next(item[1]['properties'] for item in selected if item[0]==prevail)
    answer=lineage_request(client,layer,parts,'fuse',{'ids':ids,'result':{'properties':properties,'geometry':geometry},'reason':reason},attempts)
    text=str(len(ids))+' feições fundidas em '+str(answer['result'])+'; as originais foram depreciadas.'
    return (LINEAGE_ALREADY_SAVED+' '+text if answer.get('already_saved') else text),answer


# A consulta por feição (obra do metadado de qualidade, 2026-12-12) substitui o
# "Histórico da feição" (HistoryDialog), que lia só o histórico do clone, parava
# em 100 eventos e não mostrava a atividade: a consulta lê do SAP 3.0 o estado de
# qualidade, os eventos com o contexto de produção, as fontes, as versões, a
# linhagem navegável e as decisões (`consulta.py`).


class VersioningPanel(QDialog):
    """Ações do clone da atividade (ou do lote, na integração).

    `conflicts` e `pull` são funções do controlador (o SAP é chamado por ele,
    não por este arquivo): `conflicts()` reabre a sessão com conflito pendente
    e `pull()` pede ao SAP o "Atualizar com o lote" (na integração do lote,
    pacote com `papel` 'integracao', o pull vem da base e o botão diz
    "Atualizar com a base"); cada uma devolve
    {'atualizado': bool, 'mensagem': str, 'erro': bool, 'aviso': bool opcional}.

    `divergence()` (opcional) lê do SAP quantas feições o lote mudou na área da
    atividade desde a última atualização do clone: o aviso aparece ao abrir o
    painel, com a contagem por classe e "Atualizar" ao lado. `changed()`
    (opcional) desenha "Mudou no lote ao redor" no mapa principal, sem conflito
    nenhum, e devolve a frase do resumo: o botão "Ver no mapa" do aviso.
    `presence()` (opcional) lê as UTs do lote com edição não integrada (GeoJSON
    4326), mostradas na camada "Presença no lote", só leitura, com o nome do
    operador.

    `atividade_id` (obra do metadado de qualidade, 2026-12-12) é a atividade em
    execução: os gestos de exceção ("Marcar em dúvida", "Resolver dúvida" e
    "Vista e confirmada") a levam ao SAP. Sem ela (só para ver), os gestos não
    aparecem; a consulta da feição aparece sempre."""
    def __init__(self,parent,iface,serviceBase,versionamento,conflicts=None,somenteLeitura=False,pull=None,
                 divergence=None,presence=None,changed=None,atividade_id=None):
        super().__init__(parent)
        self.iface=iface; self.serviceBase=serviceBase; self.versionamento=dict(versionamento or {})
        self.atividade_id=atividade_id
        self.repo=self.versionamento.get('repo_id'); self.conflicts=conflicts; self.pullAction=pull; self.attempts={}
        self.divergenceAction=divergence; self.presenceAction=presence; self.presenceLayer=None; self.changedAction=changed
        # De onde vem o pull: 'a base' na integração do lote, 'o lote' nas demais.
        self.pullParent=andamento.pull_parent(self.versionamento)
        # Só para ver ("Abrir Atividade do Operador"): fica só o histórico, que lê.
        self.somenteLeitura=bool(somenteLeitura)
        self.setWindowTitle('Versionamento da atividade'); self.setObjectName('dsgVersioningPanel'); self.resize(480,240)
        layout=QVBoxLayout(self)
        info=QLabel('Repositório '+str(self.repo)+' · papel '+str(self.versionamento.get('papel'))+
                    ('. Aberto só para ver: a consulta da feição lê o SAP, e desfazer, dividir, fundir, depreciar e mudar '
                     'de classe ficam com o operador.'
                     if self.somenteLeitura else
                     '. Desfazer, dividir, fundir, depreciar e mudar de classe são salvamentos no clone e valem enquanto '
                     'ele vive. O dividir e o fundir do QGIS ficam desligados nas camadas versionadas.'))
        info.setWordWrap(True); info.setObjectName('versioningInfo'); layout.addWidget(info)
        # A revisão do modelo do clone, do lote e da base (obra "o motor de versionamento
        # versiona o modelo", fase 1, 2026-12-12: "tem que estar claro na UI a versão do
        # modelo de cada clone e da base"), sempre visível, também só para ver; o atrasado
        # leva o selo e a frase do que fazer (`evolucao.linhas_painel`).
        self.modelInfo=None
        self.modelNotice=QLabel(); self.modelNotice.setWordWrap(True); self.modelNotice.setObjectName('versioningModel')
        self.modelNotice.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(self.modelNotice)
        self.refresh_model()
        row=QHBoxLayout(); layout.addLayout(row)
        self.undoButton=self.button(row,'versioningUndo','Desfazer último salvamento',self.undo)
        self.queryButton=self.button(row,'versioningQuery','Consulta da feição',self.query)
        row=QHBoxLayout(); layout.addLayout(row)
        self.splitButton=self.button(row,'versioningSplit','Dividir feição',self.split)
        self.fuseButton=self.button(row,'versioningFuse','Fundir feições',self.fuse)
        row=QHBoxLayout(); layout.addLayout(row)
        self.deprecateButton=self.button(row,'versioningDeprecate','Depreciar feição',self.deprecate)
        self.reclassifyButton=self.button(row,'versioningReclassify','Mudar de classe',self.reclassify)
        # Gestos de exceção do operador (a conclusão da atividade atesta a UT inteira,
        # menos o que estiver em dúvida): sobre a feição selecionada, sem percorrer.
        row=QHBoxLayout(); layout.addLayout(row)
        self.gestureButtons={}
        for tipo,name in (('duvida','versioningDoubt'),('duvida_resolvida','versioningDoubtResolved'),('confirmada','versioningConfirmed')):
            self.gestureButtons[tipo]=self.button(row,name,quality.GESTOS[tipo],lambda tipo=tipo:self.gesture(tipo))
            self.gestureButtons[tipo].setVisible(not self.somenteLeitura and self.atividade_id is not None)
        row=QHBoxLayout(); layout.addLayout(row)
        self.pull=self.button(row,'versioningPull',andamento.pull_button_text(self.versionamento),self.update_from_parent)
        self.pull.setVisible(callable(pull) and not self.somenteLeitura)
        self.conflictsButton=self.button(row,'versioningConflicts','Conflitos pendentes',self.open_conflicts)
        self.conflictsButton.setVisible(callable(conflicts) and not self.somenteLeitura)
        for button in (self.undoButton,self.splitButton,self.fuseButton,self.deprecateButton,self.reclassifyButton):
            button.setVisible(not self.somenteLeitura)
        row=QHBoxLayout(); layout.addLayout(row)
        self.presenceButton=self.button(row,'versioningPresence','Presença no lote',self.show_presence)
        self.presenceButton.setVisible(callable(presence))
        row.addStretch(1)
        # Aviso de divergência com o lote (prevenir o conflito antes que ele exista).
        row=QHBoxLayout(); layout.addLayout(row)
        self.divergenceNotice=QLabel(); self.divergenceNotice.setWordWrap(True); self.divergenceNotice.setObjectName('versioningDivergence')
        self.divergenceNotice.setStyleSheet('color: #8a5a00;'); row.addWidget(self.divergenceNotice,1)
        self.divergenceMap=self.button(row,'versioningDivergenceMap','Ver no mapa',self.show_changed)
        self.divergenceMap.setToolTip('Desenha "Mudou no lote ao redor" no mapa principal, sem abrir conflito.')
        self.divergenceUpdate=self.button(row,'versioningDivergenceUpdate','Atualizar',self.update_from_parent)
        self.divergenceNotice.setVisible(False); self.divergenceUpdate.setVisible(False); self.divergenceMap.setVisible(False)
        self.notice=QLabel(); self.notice.setWordWrap(True); self.notice.setObjectName('versioningNotice'); layout.addWidget(self.notice)
        if callable(divergence) and not self.somenteLeitura: self.guard(self.refresh_divergence)

    def refresh_model(self):
        """Relê a revisão do modelo do clone, do lote e da base e a mostra (falha de leitura
        vira aviso na própria linha, nunca exceção). Devolve o que leu."""
        from . import evolucao
        try:
            info=evolucao.ler_revisoes(self.client,self.repo,self.versionamento)
        except Exception as error:
            info={'papel':self.versionamento.get('papel'),'clone':{},'lote':{},'base':{},
                  'avisos':['Revisão do modelo não lida: '+str(error)]}
        self.modelInfo=info
        self.modelNotice.setText(evolucao.texto_painel(info))
        # A cor de alerta é do clone desta tela (P7): o lote atrás da base não a acende
        # na atividade em dia com ele, que leva só a nota.
        late=evolucao.clone_atrasado(info)
        self.modelNotice.setProperty('atrasado',late)
        self.modelNotice.setStyleSheet('color: #a23434; font-weight: bold;' if late else 'color: #2b4a6f;')
        return info

    def refresh_divergence(self):
        """Pede a divergência ao SAP e mostra o aviso (rota ausente: o aviso fica calado)."""
        if not callable(self.divergenceAction): return None
        try:
            answer=self.divergenceAction()
        except Exception as error:
            # Rota ausente (servidor anterior) ou 409 (sem clone vivo): o aviso fica calado.
            if not (missing_route(error) or getattr(error,'status',0)==409): raise
            QgsMessageLog.logMessage('Divergência com o lote não lida: '+str(error),LOG_TAG,Qgis.MessageLevel.Info)
            self.show_divergence({})
            return None
        self.show_divergence(answer)
        return answer

    def show_divergence(self,answer):
        """Mostra (ou esconde, sem mudança) "o lote mudou N feições na sua área...", com a
        contagem por classe (`by_class`) e "Ver no mapa"."""
        from .conflitos.atividade import divergence_text
        text=divergence_text(answer)
        self.divergenceNotice.setText(text); self.divergenceNotice.setVisible(bool(text))
        self.divergenceUpdate.setVisible(bool(text) and callable(self.pullAction) and not self.somenteLeitura)
        self.divergenceMap.setVisible(bool(text) and callable(self.changedAction))

    def show_changed(self):
        """"Ver no mapa": "Mudou no lote ao redor" no mapa principal, pela função do controlador."""
        if not callable(self.changedAction): return None
        text=self.changedAction()
        if text: self.message(text)
        return text

    def show_presence(self):
        """"Presença no lote": cria ou atualiza a camada (só leitura) das UTs com edição não integrada."""
        from .conflitos import mapa
        if not callable(self.presenceAction): raise ValueError('A presença no lote é pedida pelo SAP: abra o painel pela atividade.')
        answer=self.presenceAction()
        layer=self.presenceLayer if self.presenceLayer is not None and self.presenceLayer.isValid() else mapa.find_presence_layer()
        created=layer is None
        layer=mapa.presence_layer(answer,layer)
        if created: QgsProject.instance().addMapLayer(layer)
        self.presenceLayer=layer
        self.presenceButton.setText('Atualizar a presença no lote')
        count=layer.featureCount()
        self.message(('Nenhuma unidade de trabalho do lote com edição não integrada.' if count==0 else
                      str(count)+(' unidade de trabalho do lote tem' if count==1 else ' unidades de trabalho do lote têm')+
                      ' edição ainda não integrada: veja a camada "'+layer.name()+'" (só leitura).'))
        return layer

    @property
    def client(self):
        return connection_for(self.serviceBase).client

    def button(self,layout,name,text,callback):
        button=QPushButton(text); button.setObjectName(name); button.clicked.connect(lambda _=False:self.guard(callback))
        layout.addWidget(button); return button

    def guard(self,callback):
        try: return _busy(callback)
        except Exception as error:
            self.message(model_rules.refusal_text(error.violations,'\n') if getattr(error,'violations',None) else refusal_message(error),True)

    def message(self,text,error=False,warning=False):
        # Erro em vermelho; aviso (o que segue no servidor depois de parar a
        # espera do 409 `operacao_em_andamento`, ou a recusa do serviço) no âmbar
        # do aviso de divergência; o resto em verde.
        self.notice.setText(text)
        self.notice.setStyleSheet('color: #a23434;' if error else 'color: #8a5a00;' if warning else 'color: #176e69;')

    def active(self):
        return self.iface.activeLayer() if self.iface is not None else None

    def refuseReadOnly(self):
        if self.somenteLeitura: raise ValueError(versioning.READ_ONLY_REFUSAL)

    def undo(self):
        self.refuseReadOnly()
        result=undo_last_save(self.client,self.serviceBase,self.repo)
        cancelled=result.get('lineage_cancelled') or []
        marks=result.get('marcas_pendentes') or []
        self.message((UNDO_REPLAYED_TEXT if result.get('replayed') else
                      'Operação de linhagem cancelada: as originais voltaram e as partes foram removidas.' if cancelled else
                      'Salvamento desfeito: '+str(result.get('features',0))+' feição(ões) voltaram ao estado anterior.')+
                     (' As marcas de revisão ainda não salvas ('+', '.join(marks)+') não foram desfeitas nem salvas: '
                      'continuam no buffer e vão ao serviço quando a barra de revisão salvar.' if marks else ''))

    def split(self,cutWkt=None,reason=None):
        self.refuseReadOnly()
        layer=self.active()
        if cutWkt is None:
            # Sem motivo o OK não fecha: a recusa aparece no formulário, antes de enviar.
            dialog=Form(self,'Dividir feição',[('line','Linha de corte (WKT no SRC da camada)','multiline',cut_line(layer) if layer else ''),
                                               ('reason','Motivo da divisão (obrigatório, fica no histórico)','multiline',reason or '')],
                        validate=lambda answer:lineage_reason('split',answer['reason']) and None)
            if dialog.exec()!=QDialog.DialogCode.Accepted: return
            answer=dialog.values(); cutWkt,reason=answer['line'],answer['reason']
        text,_=split(self.client,layer,cutWkt,reason,self.attempts)
        self.message(text+' Pode ser desfeita enquanto o clone vive.')

    def fuse(self,prevail=None,reason=None):
        self.refuseReadOnly()
        layer=self.active()
        if prevail is None:
            _,_,selected=lineage_target(layer)
            ids=[item[0] for item in selected]
            dialog=Form(self,'Fundir feições',[('prevail','Atributos que prevalecem: os da feição','choice',[(key,key) for key in ids]),
                                               ('reason','Motivo da fusão (obrigatório, fica no histórico)','multiline',reason or '')],
                        validate=lambda answer:lineage_reason('fuse',answer['reason']) and None)
            if dialog.exec()!=QDialog.DialogCode.Accepted: return
            answer=dialog.values(); prevail,reason=answer['prevail'],answer['reason']
        text,_=fuse(self.client,layer,prevail,reason,self.attempts)
        self.message(text+' Pode ser desfeita enquanto o clone vive.')

    def query(self,show=True):
        """"Consulta da feição": a feição selecionada na camada ativa (do clone, ou do
        GeoPackage de campo), lida do SAP 3.0 (`consulta.py`), com os gestos quando há
        atividade em execução."""
        from . import consulta
        classe,geocodigo,repo=consulta.selected_target(self.active())
        dialog=consulta.FeatureQueryDialog(self,self.client,classe,geocodigo,repo or self.repo,
                                           atividade_id=None if self.somenteLeitura else self.atividade_id)
        if show: dialog.show()
        return dialog

    def deprecate(self,reason=None):
        """"Depreciar feição": a feição selecionada deixa de existir sem sucessora (a rota
        `lineage/deprecate` do serviço, que não tinha botão)."""
        self.refuseReadOnly()
        from . import linhagem
        layer=self.active()
        if reason is None:
            dialog=Form(self,'Depreciar feição',[('reason','Motivo da depreciação (obrigatório, fica na linhagem)','multiline','')],
                        validate=lambda answer:lineage_reason('deprecate',answer['reason']) and None)
            if dialog.exec()!=QDialog.DialogCode.Accepted: return
            reason=dialog.values()['reason']
        text,_=linhagem.deprecate(self.client,layer,reason,self.attempts)
        self.message(text+' Pode ser desfeita enquanto o clone vive.')

    def reclassify(self,target=None,attributes=None,reason=None):
        """"Mudar de classe": a feição selecionada passa a outra classe do clone, com
        geocódigo novo e linhagem (`lineage/reclassify`, contrato da obra, M3)."""
        self.refuseReadOnly()
        from . import linhagem
        layer=self.active()
        geometry=None
        if target is None:
            dialog=linhagem.ReclassifyDialog(self,self.client,layer)
            if dialog.exec()!=QDialog.DialogCode.Accepted: return
            target,attributes,reason,geometry=dialog.result_values()
        text,_=linhagem.reclassify(self.client,layer,target,attributes,reason,self.attempts,geometry_hex_value=geometry)
        self.message(text+' Pode ser desfeita enquanto o clone vive.')

    def gesture(self,tipo,motivo=None):
        """Gesto de exceção sobre a feição selecionada (POST /api/qualidade/gesto)."""
        self.refuseReadOnly()
        from . import consulta
        classe,geocodigo,_=consulta.selected_target(self.active())
        if tipo=='duvida' and motivo is None:
            dialog=Form(self,quality.GESTOS[tipo],[('motivo','Motivo da dúvida (obrigatório)','multiline','')],
                        validate=lambda answer:quality.corpo_gesto(classe,geocodigo,tipo,self.atividade_id,answer['motivo']) and None)
            if dialog.exec()!=QDialog.DialogCode.Accepted: return
            motivo=dialog.values()['motivo']
        estado=quality.gestuar(self.client,quality.corpo_gesto(classe,geocodigo,tipo,self.atividade_id,motivo))
        self.message(consulta.gesture_text(tipo,classe,geocodigo,estado))
        return estado

    def update_from_parent(self):
        """"Atualizar com o lote" ("com a base" na integração do lote): recusa com edição
        pendente (nada sai ao SAP), pede o pull pela função do controlador e relê as camadas
        do clone quando ele atualizou. O 409 com sessão abre a tela de conflitos do lado do
        controlador."""
        self.refuseReadOnly()
        if not callable(self.pullAction): raise ValueError(PULL_UNAVAILABLE_TEMPLATE.format(self.pullParent))
        layers=repo_layers(self.serviceBase,self.repo)
        pending=sorted(layer.name() for layer in unsaved_layers(layers))
        if pending: raise ValueError(PULL_UNSAVED_TEMPLATE.format(self.pullParent)+', '.join(pending)+'.')
        return self.settle(self.pullAction(),layers)

    def open_conflicts(self):
        """Reabre a sessão com conflito pendente da atividade (a que o SAP guardou)."""
        self.refuseReadOnly()
        if not callable(self.conflicts): return None
        return self.settle(self.conflicts(),None)

    def settle(self,answer,layers):
        answer=answer if isinstance(answer,dict) else {}
        text=answer.get('mensagem')
        if answer.get('atualizado'):
            from . import evolucao
            # Fase 4: o destino das classes que a subida mexeu, para a camada aberta seguir
            # a classe renomeada ou sair do projeto quando a classe saiu (`provider`).
            record_answer_fates(self.serviceBase,self.repo,answer.get('dados'))
            relidas=reload_layers(layers if layers is not None else repo_layers(self.serviceBase,self.repo))
            # A revisão do modelo também se relê: o Atualizar sobe o modelo do clone
            # sozinho (resposta P1), e o operador lê de qual revisão para qual.
            # Quem pediu e já pôs a frase na mensagem (`modeloFrase`) não a repete; sem
            # a subida na resposta do SAP, a frase sai das revisões lidas antes e depois.
            # As camadas que ganharam campo (fase 2) também são ditas, depois da subida.
            before=(self.modelInfo or {}).get('clone') or {}
            after=(self.refresh_model() or {}).get('clone') or {}
            if not answer.get('modeloFrase'):
                rise=evolucao.frase_da_resposta(answer.get('dados'),before,after,
                                               'lote' if self.versionamento.get('papel')=='integracao' else 'clone da atividade')
                if rise: text=(text+' ' if text else '')+rise
            campos=evolucao.texto_campos_relidos(relidas)
            if campos: text=(text+' ' if text else '')+campos
        if text: self.message(text,bool(answer.get('erro')),bool(answer.get('aviso')))
        return answer


# A perda na subida do modelo -----------------------------------------------------

# Quem decide o aceite sem abrir o diálogo (as provas): `decider(dados, acao)`
# devolve o motivo do aceite ou None (recusado).
_loss_decider=None


def set_loss_decider(decider):
    global _loss_decider
    _loss_decider=decider


class LossDialog(QDialog):
    """A perda na subida do modelo (409 `modelo_com_perda`, resposta P2 do chefe; no Gerente,
    a simulação do "Atualizar modelo do lote"): a MEDIDA antes de mudar qualquer coisa, por
    classe (a forma do SAP) ou valor a valor (as linhas do motor), e o motivo do aceite, que
    fica na trilha, visível ao gerente. "Não aceitar" não muda nada (`gerente`: o aceite é
    do gerente, no lote; `mudou`: o SAP mediu de novo depois do aceite anterior)."""
    def __init__(self,parent,dados,acao='Atualizar',gerente=False,mudou=False,detalhe=None):
        super().__init__(parent)
        from . import evolucao
        self.setWindowTitle('Perda na atualização do modelo'); self.setObjectName('dsgModelLoss'); self.resize(720,420)
        self.losses,_,self.updateId=evolucao.perdas_da_recusa(dados)
        if self.updateId is None and isinstance(dados,dict): self.updateId=dados.get('atualizacao_id')
        # Rodada 2 da fase 3: o aceite cobre só a perda NÃO integrada do próprio clone, e a
        # que veio da base (já aceita na publicação) aparece à parte, sem somar.
        self.measure=evolucao.medida_do_aceite(dados)
        self.total=self.measure['total']
        linhas=self.measure['linhas']
        porClasse=not linhas
        own=self.measure['por_classe']
        layout=QVBoxLayout(self)
        # Fase 4 (regra 15): as feições que mudam de classe e as que ficam sem destino.
        self.identity=evolucao.medida_identidade(dados)
        head=QLabel(evolucao.texto_perdas(self.total,len(self.losses),acao,porClasse,gerente,mudou,self.identity))
        head.setWordWrap(True)
        head.setObjectName('modelLossHeader'); layout.addWidget(head)
        # O relatório da simulação (no Gerente): o que muda e os passos do roteiro.
        self.detail=QLabel(detalhe or ''); self.detail.setObjectName('modelLossDetail'); self.detail.setWordWrap(True)
        self.detail.setVisible(bool(detalhe)); layout.addWidget(self.detail)
        if porClasse:
            # A medida do aceite por classe, duas colunas; sem a classe (o SAP mandou a
            # contagem da revisão inteira), uma linha só com o total do aceite.
            self.table=QTableWidget(0,2)
            self.table.setHorizontalHeaderLabels(['Classe','Valores que se perdem'])
            rows=([(c,str(n)) for c,n in own] if own is not None else
                  [('(classe não informada pelo SAP)',str(self.total))] if self.total else [])
            self.table.setRowCount(len(rows))
        else:
            self.table=QTableWidget(len(self.losses),6)
            self.table.setHorizontalHeaderLabels(['Classe','Feição','Campo','Antes','Depois','Edição'])
            rows=[evolucao.linha_perda(loss) for loss in self.losses]
        self.table.setObjectName('modelLossTable')
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        for row,texts in enumerate(rows):
            for column,text in enumerate(texts):
                self.table.setItem(row,column,QTableWidgetItem(text))
        self.table.resizeColumnsToContents(); layout.addWidget(self.table,1)
        # A amostra (SAP 3.65.0, `dados.amostra`; no Gerente, `losses.sample`): só as linhas do aceite.
        amostra=self.measure['amostra'] if porClasse else []
        self.sample=QTableWidget(len(amostra),6); self.sample.setObjectName('modelLossSample')
        self.sample.setHorizontalHeaderLabels(['Classe','Feição','Campo','Antes','Depois','Edição'])
        self.sample.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        for row,loss in enumerate(amostra):
            for column,text in enumerate(evolucao.linha_perda(loss)):
                self.sample.setItem(row,column,QTableWidgetItem(text))
        self.sample.resizeColumnsToContents()
        self.sampleLabel=QLabel(evolucao.texto_amostra(len(amostra),self.total)); self.sampleLabel.setObjectName('modelLossSampleLabel')
        self.sampleLabel.setVisible(bool(amostra)); self.sample.setVisible(bool(amostra))
        layout.addWidget(self.sampleLabel); layout.addWidget(self.sample,1)
        # As feições (fase 4), à parte dos valores e rotuladas (regra 13).
        self.identityInfo=QLabel(evolucao.texto_identidade(self.identity)); self.identityInfo.setObjectName('modelLossIdentity')
        self.identityInfo.setWordWrap(True); self.identityInfo.setVisible(bool(self.identityInfo.text()))
        layout.addWidget(self.identityInfo)
        # A perda já aceita na base: informação, fora do aceite e da contagem.
        self.baseInfo=QLabel(evolucao.texto_perda_da_base(self.measure['base'],gerente)); self.baseInfo.setObjectName('modelLossBase')
        self.baseInfo.setWordWrap(True); self.baseInfo.setVisible(bool(self.baseInfo.text())); layout.addWidget(self.baseInfo)
        layout.addWidget(QLabel('Motivo do aceite (pelo menos '+str(evolucao.MOTIVO_MINIMO)+' caracteres):'))
        self.reason=QPlainTextEdit(); self.reason.setObjectName('modelLossReason'); self.reason.setMaximumHeight(90)
        layout.addWidget(self.reason)
        self.problem=QLabel(); self.problem.setObjectName('modelLossProblem'); self.problem.setWordWrap(True)
        self.problem.setStyleSheet('color: #a23434;'); self.problem.hide(); layout.addWidget(self.problem)
        buttons=QDialogButtonBox(); buttons.setObjectName('dialogButtons')
        self.acceptButton=buttons.addButton('Aceitar a perda e seguir',QDialogButtonBox.ButtonRole.AcceptRole)
        self.acceptButton.setObjectName('modelLossAccept')
        buttons.addButton('Não aceitar (nada muda)',QDialogButtonBox.ButtonRole.RejectRole).setObjectName('modelLossReject')
        buttons.accepted.connect(self.accept); buttons.rejected.connect(self.reject); layout.addWidget(buttons)

    def accept(self):
        from . import evolucao
        try: evolucao.corpo_aceite(self.reason.toPlainText())
        except ValueError as error:
            self.problem.setText(str(error)); self.problem.show()
            return
        super().accept()

    def motivo(self):
        return self.reason.toPlainText().strip()


def ask_loss_acceptance(parent,dados,acao='Atualizar',gerente=False,mudou=False,detalhe=None):
    """O motivo do aceite da perda (aceitou) ou None (não aceitou: nada muda)."""
    if callable(_loss_decider): return _loss_decider(dados,acao)
    dialog=LossDialog(parent,dados,acao,gerente,mudou,detalhe)
    if dialog.exec()!=QDialog.DialogCode.Accepted: return None
    return dialog.motivo()


# Avisos de salvamento do provedor ------------------------------------------------

class SaveReports:
    """Liga `provider.events.saveReport` à barra de mensagens do QGIS: recusa por
    campo abre a tabela de recusas; geração vencida oferece "Recarregar camada".
    Também registra a tela de sobreposição (edição sobre geração vencida) como
    quem decide no provedor, e mostra o aviso do salvamento que ficou sem
    resposta (`events.pendingSave`)."""
    def __init__(self,iface):
        self.iface=iface; self.last=None; self.last_pending=None; self.last_overlap=None
        self.last_read=None; self.read_shown={}
        versioning.events.saveReport.connect(self.report)
        versioning.events.pendingSave.connect(self.pending)
        versioning.events.readFailure.connect(self.read_failed)
        versioning.set_overlap_decider(self.decide_overlap)

    def disconnect(self):
        for signal,slot in ((versioning.events.saveReport,self.report),(versioning.events.pendingSave,self.pending),
                            (versioning.events.readFailure,self.read_failed)):
            try: signal.disconnect(slot)
            except TypeError: pass
        versioning.set_overlap_decider(None)

    def window(self):
        try: window=self.iface.mainWindow() if self.iface is not None else None
        except Exception: window=None
        return window if isinstance(window,QWidget) else None

    def pending(self,repo,kind,message):
        """Aviso, ao reabrir a atividade, do salvamento que ficou sem resposta."""
        self.last_pending=(repo,kind,message)
        show=QMessageBox.information if kind in ('chegou','concluido') else QMessageBox.warning
        show(self.window(),'Salvamento sem resposta',message)

    def decide_overlap(self,title,overlaps):
        """Pergunta ao operador o que fica nos campos que o serviço também mudou."""
        dialog=OverlapDialog(self.window(),'Versionamento · '+str(title),overlaps)
        dialog.exec()
        self.last_overlap=(title,[(item['id'],item['field']) for item in overlaps],dialog.decision)
        return dialog.decision

    def layers(self,source):
        return [layer for layer in QgsProject.instance().mapLayers().values()
                if isinstance(layer,QgsVectorLayer) and layer.providerType()==versioning.PROVIDER_KEY and layer.source()==source]

    READ_REPEAT_SECONDS=30

    def read_failed(self,source,message):
        """Leitura da camada que falhou (decisão de 2026-12-05: nunca só no log; antes a
        camada ficava vazia sem aviso): aviso na barra com "Recarregar camada". Cada
        repintura tenta ler de novo: a mesma falha da mesma camada aparece uma vez a cada
        `READ_REPEAT_SECONDS`."""
        now=time.monotonic(); key=(source,message)
        if now-self.read_shown.get(key,-self.READ_REPEAT_SECONDS-1)<=self.READ_REPEAT_SECONDS: return
        self.read_shown[key]=now
        layers=self.layers(source)
        title='Versionamento · '+(layers[0].name() if layers else 'camada')
        text=(message.rstrip().rstrip('.')+'. A camada pode estar vazia ou incompleta no mapa: o que não aparece não foi '
              'apagado, só não foi lido. Recarregue a camada; se a falha continuar, avise o gerente.')
        self.last_read=(source,text)
        if self.iface is None: return
        try:
            bar=self.iface.messageBar(); widget=bar.createMessage(title,text)
        except Exception:
            return
        widget.setObjectName('dsgReadFailure')
        if layers:
            button=QPushButton('Recarregar camada'); button.setObjectName('dsgReloadLayer')
            button.clicked.connect(lambda _=False,source=source:reload_layers(self.layers(source)))
            widget.layout().addWidget(button)
        bar.pushWidget(widget,Qgis.MessageLevel.Critical,0)

    def violations(self,source):
        return next((items for items in (getattr(layer.dataProvider(),'last_violations',None) for layer in self.layers(source)) if items),[])

    def report(self,source,kind,message):
        # 'saved' só alimenta o aviso de divergência com o lote (controlador do plugin).
        if kind=='saved': return
        layers=self.layers(source)
        title='Versionamento · '+(layers[0].name() if layers else 'camada')
        found=self.violations(source) if kind in ('refused','local') else []
        self.last=(source,kind,message,found)
        QgsMessageLog.logMessage(title+': '+message,LOG_TAG,Qgis.MessageLevel.Warning if kind!='saved' else Qgis.MessageLevel.Info)
        if self.iface is None: return
        try:
            bar=self.iface.messageBar(); widget=bar.createMessage(title,message)
        except Exception:
            return
        widget.setObjectName('dsgSaveReport')
        if kind=='stale' and layers:
            button=QPushButton('Recarregar camada'); button.setObjectName('dsgReloadLayer')
            button.clicked.connect(lambda _=False,source=source:reload_layers(self.layers(source)))
            widget.layout().addWidget(button)
        if found:
            button=QPushButton('Ver recusas por campo'); button.setObjectName('dsgShowViolations')
            button.clicked.connect(lambda _=False,found=found,title=title:ViolationsDialog(self.iface.mainWindow(),title,found).exec())
            widget.layout().addWidget(button)
        level=Qgis.MessageLevel.Success if kind=='saved' else Qgis.MessageLevel.Warning if kind=='stale' else Qgis.MessageLevel.Critical
        bar.pushWidget(widget,level,0)


def __getattr__(name):
    """`ConflictDialog` vem de `conflitos/dialogo.py`, lido na primeira vez que se pede
    (o diálogo importa este módulo, então o import não pode ser no topo)."""
    if name in ('ConflictDialog','ConflictTree','DecisionsDialog','batch_resolution','final_action'):
        from .conflitos import dialogo
        return getattr(dialogo,name)
    raise AttributeError("module '"+__name__+"' has no attribute '"+name+"'")
