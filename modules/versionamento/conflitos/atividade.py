"""Prevenir o conflito na atividade: a prévia antes de finalizar e o aviso de divergência.

As duas leituras são do SAP (`GET /api/versionamento/atividade/:id/previa_conflitos`
e `.../divergencia`, que repassam o `merge_preview` e o `divergence` do serviço);
quem chama é o controlador do plugin, que entrega aqui só o resultado ou a
função que lê. Rota ausente (servidor anterior) não trava nada: a prévia segue
para o finalizar e o aviso de divergência se cala, com o motivo no log.

O aviso de divergência é pedido ao abrir o painel e depois de cada salvamento,
nunca por relógio: os salvamentos de um mesmo instante (um por camada) viram um
pedido só (`DivergenceWatch`, espera de `debounce_ms`), e dois pedidos ficam a
pelo menos `min_interval` segundos um do outro.

O acompanhamento depois do conflito (obra de 2026-12-11, lacunas 1 e 7): a janela
"Composto automaticamente" (`ComposedDialog`) com o que o serviço compôs sem
conflito no Atualizar e no Finalizar; a contagem por classe no aviso de
divergência e "Mudou no lote ao redor" no mapa principal fora do conflito
(`show_changed_around`); e a presença no lote ao iniciar a atividade quando outra
UT viva toca a minha (`presence_neighbours`, `show_presence_quietly`).
"""
import time

from qgis.PyQt.QtCore import QTimer,Qt
from qgis.PyQt.QtWidgets import (QAbstractItemView,QDialog,QHBoxLayout,QLabel,QPushButton,QTableWidget,QTableWidgetItem,
    QVBoxLayout)
from qgis.core import Qgis,QgsMessageLog

from . import nucleo

LOG_TAG='SAP Versionamento'
MISSING_ROUTE=(404,405,501)


def answer_data(answer):
    """O `dados` do envelope do SAP, ou a própria resposta."""
    if isinstance(answer,dict) and isinstance(answer.get('dados'),dict): return answer['dados']
    return answer if isinstance(answer,dict) else {}


def missing_route(error):
    return getattr(error,'status',0) in MISSING_ROUTE


def plural(count,one,many):
    return str(count)+' '+(one if count==1 else many)


def divergence_count(answer):
    data=answer_data(answer)
    try: return int(data.get('changed') if data.get('changed') is not None else data.get('alteradas') or 0)
    except (TypeError,ValueError): return 0


def _count(value,keys=('changed','count','features','conflicts')):
    """Um número de `by_class`: o inteiro, ou a primeira chave de `keys` num dict."""
    if isinstance(value,dict): value=next((value[key] for key in keys if value.get(key) is not None),0)
    try: return int(value or 0)
    except (TypeError,ValueError): return 0


def divergence_classes(answer):
    """[(classe legível, quantas)] do `by_class` da divergência ({classe: n} no serviço), da
    maior para a menor; classes de nome igual somam."""
    data=answer_data(answer); merged={}
    by_class=data.get('by_class') if isinstance(data.get('by_class'),dict) else {}
    for key,value in by_class.items():
        count=_count(value)
        if count>0:
            label=nucleo.class_label(key); merged[label]=merged.get(label,0)+count
    return sorted(merged.items(),key=lambda row:(-row[1],row[0]))


CLASSES_SHOWN=4


def divergence_text(answer,by_class=True):
    """"o lote mudou N feições na sua área desde a sua última atualização", ou '' sem mudança.
    Com `by_class` na resposta (lacuna 7 da obra de acompanhamento, 2026-12-11), a contagem por
    classe ao fim ("...: 2 em Massa d'água (área), 1 em Trecho de drenagem (linha)."), até
    `CLASSES_SHOWN` classes e "mais N classes" depois."""
    count=divergence_count(answer)
    if count<=0: return ''
    text='O lote mudou '+plural(count,'feição','feições')+' na sua área desde a sua última atualização'
    classes=divergence_classes(answer) if by_class else []
    if not classes: return text+'.'
    parts=[str(n)+' em '+label for label,n in classes[:CLASSES_SHOWN]]
    rest=len(classes)-CLASSES_SHOWN
    if rest>0: parts.append('mais '+plural(rest,'classe','classes'))
    return text+': '+', '.join(parts)+'.'


def kind_label(key):
    """Rótulo de uma chave de `by_kind` (o motivo do serviço ou o tipo da tela)."""
    if key in nucleo.KINDS: return nucleo.KINDS[key]
    return nucleo.KINDS[nucleo.reason_kind(None,key)] if key else 'Outro conflito'


def preview_rows(mapping,label=str):
    rows=[]
    for key,value in (mapping or {}).items():
        try: count=int(value if not isinstance(value,dict) else value.get('conflicts',value.get('count',0)))
        except (TypeError,ValueError): count=0
        rows.append((label(key),count))
    merged={}
    for name,count in rows: merged[name]=merged.get(name,0)+count
    return sorted(merged.items(),key=lambda row:(-row[1],row[0]))


class PreviewDialog(QDialog):
    """"Prévia de conflitos" antes de finalizar: o ensaio do merge no servidor, sem sessão.

    `choice` sai 'update' ("Atualizar com o lote antes"), 'finish' ("Finalizar
    assim mesmo") ou None (cancelar)."""
    def __init__(self,parent,answer):
        super().__init__(parent)
        data=answer_data(answer); self.data=data; self.choice=None
        conflicts=int(data.get('conflicts') or 0); features=int(data.get('features') or 0)
        self.setWindowTitle('Prévia de conflitos'); self.setObjectName('dsgConflictPreview'); self.resize(560,420)
        layout=QVBoxLayout(self)
        intro=QLabel('Se você finalizar agora, virão '+plural(conflicts,'conflito','conflitos')+' em '+
                     plural(features,'feição','feições')+' com o que já foi integrado no lote. Atualizar com o lote antes '
                     'traz essas mudanças para a sua atividade, onde você decide cada uma com o mapa da atividade; '
                     'finalizar assim mesmo abre os conflitos na integração.')
        intro.setWordWrap(True); intro.setObjectName('previewSummary'); layout.addWidget(intro)
        self.kinds=self._table('previewKinds',['Tipo de conflito','Quantidade'],preview_rows(data.get('by_kind'),kind_label))
        self.classes=self._table('previewClasses',['Classe','Quantidade'],preview_rows(data.get('by_class')))
        layout.addWidget(QLabel('Por tipo')); layout.addWidget(self.kinds)
        layout.addWidget(QLabel('Por classe')); layout.addWidget(self.classes)
        row=QHBoxLayout(); layout.addLayout(row); row.addStretch(1)
        for name,text,choice in (('previewUpdate','Atualizar com o lote antes','update'),
                                 ('previewFinish','Finalizar assim mesmo','finish'),('previewCancel','Cancelar',None)):
            button=QPushButton(text); button.setObjectName(name); button.setAutoDefault(False)
            button.clicked.connect(lambda _=False,choice=choice:self.choose(choice)); row.addWidget(button)

    def _table(self,name,headers,rows):
        table=QTableWidget(len(rows),2); table.setObjectName(name); table.setHorizontalHeaderLabels(headers)
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers); table.verticalHeader().setVisible(False)
        for index,(label,count) in enumerate(rows):
            table.setItem(index,0,QTableWidgetItem(str(label))); item=QTableWidgetItem(str(count))
            item.setTextAlignment(Qt.AlignmentFlag.AlignRight|Qt.AlignmentFlag.AlignVCenter); table.setItem(index,1,item)
        table.horizontalHeader().setStretchLastSection(True); table.resizeColumnsToContents()
        return table

    def choose(self,choice):
        self.choice=choice
        if choice is None: self.reject()
        else: self.accept()


def conflict_preview_decision(fetch,parent=None,dialog_class=PreviewDialog):
    """'finish' (seguir para o finalizar), 'update' (atualizar antes) ou None (cancelar).

    Sem conflito previsto, ou sem a rota no servidor, segue ('finish') sem tela."""
    try:
        answer=fetch()
    except Exception as error:
        QgsMessageLog.logMessage('Prévia de conflitos não lida ('+str(error)+'); o finalizar segue sem ela.',LOG_TAG,
                                 Qgis.MessageLevel.Warning)
        return 'finish'
    if int(answer_data(answer).get('conflicts') or 0)<=0: return 'finish'
    dialog=dialog_class(parent,answer)
    dialog.exec()
    return dialog.choice


class DivergenceWatch:
    """Pede a divergência do clone com o lote ao abrir e depois de salvar, sem relógio fixo.

    `fetch()` lê a rota; `notify(resposta)` mostra. `request()` agenda um pedido
    depois de `debounce_ms` (pedidos no intervalo viram um), respeitando
    `min_interval` segundos desde o último; `poll()` pede já."""
    def __init__(self,fetch,notify,min_interval=60.0,debounce_ms=2000):
        self.fetch=fetch; self.notify=notify; self.min_interval=float(min_interval); self.debounce_ms=int(debounce_ms)
        self.last=None; self.unsupported=False; self.answer=None; self.polls=0
        self.timer=QTimer(); self.timer.setSingleShot(True); self.timer.timeout.connect(self.poll)

    def request(self):
        if self.unsupported: return
        wait=self.debounce_ms
        if self.last is not None:
            wait=max(wait,int((self.min_interval-(time.monotonic()-self.last))*1000))
        if not self.timer.isActive(): self.timer.start(max(0,wait))

    def poll(self):
        if self.unsupported: return None
        self.timer.stop(); self.last=time.monotonic(); self.polls+=1
        try:
            answer=self.fetch()
        except Exception as error:
            if missing_route(error):
                self.unsupported=True
                QgsMessageLog.logMessage('O SAP não oferece a divergência com o lote ('+str(error)+'): o aviso fica desligado.',
                                         LOG_TAG,Qgis.MessageLevel.Info)
            else:
                QgsMessageLog.logMessage('Divergência com o lote não lida: '+str(error),LOG_TAG,Qgis.MessageLevel.Warning)
            return None
        self.answer=answer
        try: self.notify(answer)
        except Exception as error:
            QgsMessageLog.logMessage('Aviso de divergência não mostrado: '+str(error),LOG_TAG,Qgis.MessageLevel.Warning)
        return answer

    def stop(self):
        self.timer.stop()


# O contexto da atividade no painel de conflito (2026-12-11) ------------------------------

CHANGED_LIMIT=500
# O aviso discreto quando "Mudou no lote ao redor" não vem (contrato da obra: 404 atividade
# sem clone vivo ou SAP sem a rota, 409 clone sem pai, 503 serviço fora): nunca trava a decisão.
CHANGED_UNAVAILABLE={404:'O SAP não mostrou o que mudou no lote ao redor (rota ausente ou atividade sem clone vivo).',
                     409:'O clone desta atividade não tem pai: não há o que mudou no lote ao redor.',
                     503:'O serviço de versionamento está fora: o que mudou no lote ao redor não foi lido.'}
CHANGED_OTHER='O que mudou no lote ao redor não foi lido: '


def changed_unavailable_text(error):
    status=getattr(error,'status',0)
    if status in (405,501): status=404
    if status==0: status=503
    return CHANGED_UNAVAILABLE.get(status) or CHANGED_OTHER+str(error)


def changed_summary(answer,rows,panel=True):
    """"Mudou no lote ao redor: N feições, de A e B." para a linha discreta do painel de
    conflito (`panel`) ou para o aviso do mapa principal, fora de qualquer conflito."""
    data=answer_data(answer)
    count=len({(r[1]['classe'],r[1]['feicao'],r[1]['operacao']) for r in rows})
    if not count: return 'Nada mudou no lote ao redor desde a sua última atualização.'
    authors=sorted({r[1]['autor'] for r in rows if r[1].get('autor')})
    text=('Mudou no lote ao redor: '+plural(count,'feição','feições')+(', de '+', '.join(authors) if authors else '')+
          (' (camadas "Mudou no lote ao redor", fora da lista de decisão).' if panel else
           ' (camadas "Mudou no lote ao redor" no mapa principal, só leitura).'))
    if data.get('truncado'): text+=' A resposta parou no teto: há mais mudanças do que as desenhadas.'
    return text


def _frame_from_text(text):
    """(QgsGeometry, SRC) de um EWKT ("SRID=4674;POLYGON(...)"), WKT (4326) ou GeoJSON."""
    from qgis.core import QgsCoordinateReferenceSystem,QgsGeometry
    if isinstance(text,dict):
        geometry=nucleo.geometry_of(text.get('geometry') if 'geometry' in text else text)
        return geometry,QgsCoordinateReferenceSystem('EPSG:4326')
    raw=str(text or '').strip()
    if not raw: return None,None
    srid='4326'
    if raw.upper().startswith('SRID=') and ';' in raw:
        head,raw=raw.split(';',1); srid=head.split('=',1)[1].strip()
    geometry=QgsGeometry.fromWkt(raw)
    if geometry is None or geometry.isNull(): return None,None
    return geometry,QgsCoordinateReferenceSystem('EPSG:'+srid)


def frame_layer_geometry(name='moldura'):
    """(QgsGeometry, SRC) da camada da moldura que a atividade abre no projeto ('moldura'), ou (None, None)."""
    from qgis.core import QgsGeometry,QgsProject
    for layer in QgsProject.instance().mapLayersByName(name):
        try:
            parts=[QgsGeometry(f.geometry()) for f in layer.getFeatures() if f.hasGeometry()]
        except Exception:
            continue
        if parts:
            return (parts[0] if len(parts)==1 else QgsGeometry.unaryUnion(parts)),layer.crs()
    return None,None


class ActivityContext:
    """O que o painel de conflito sabe da atividade para o mapa principal: o id (para "Mudou
    no lote ao redor"), o lote (para a "Presença no lote"), a UT (a moldura) e se é a
    integração do lote (o botão diz "com a base").

    `from_package` lê do pacote da atividade do SAP. Sem contexto, a tela usa a camada
    'moldura' do projeto e o `activityId` das rotas da sessão, se o controlador o der."""
    def __init__(self,activity_id=None,lot_id=None,frame=None,integration=False):
        self.activity_id=activity_id; self.lot_id=lot_id; self.frame=frame; self.integration=bool(integration)

    @classmethod
    def from_package(cls,package):
        from .. import andamento
        dados=package.get('dados') if isinstance(package,dict) and isinstance(package.get('dados'),dict) else (package or {})
        atividade=dados.get('atividade') or {}
        versionamento=dados.get('versionamento') or {}
        lot=atividade.get('lote_id') if atividade.get('lote_id') not in (None,'') else versionamento.get('lote_id')
        return cls(atividade.get('id'),lot,atividade.get('geom'),andamento.is_integration_package(versionamento))

    @classmethod
    def discover(cls,resolver=None):
        """O contexto que dá para achar sem o pacote: o `activityId` das rotas da sessão, e a moldura do projeto."""
        routes=getattr(resolver,'sap',None)
        activity=getattr(routes,'activityId',None) or getattr(routes,'activity_id',None)
        from .. import andamento
        return cls(activity,getattr(routes,'lotId',None),None,andamento.is_integration())

    def frame_geometry(self):
        """(QgsGeometry, SRC) da UT: a do pacote, ou a da camada 'moldura' do projeto."""
        geometry,crs=(None,None)
        if self.frame:
            try: geometry,crs=_frame_from_text(self.frame)
            except Exception as error:
                QgsMessageLog.logMessage('Moldura da UT ilegível no pacote: '+str(error),LOG_TAG,Qgis.MessageLevel.Warning)
        if geometry is None: geometry,crs=frame_layer_geometry()
        return geometry,crs

    def frame_geometry_4326(self):
        """A UT em EPSG:4326 (QgsGeometry), ou None."""
        from qgis.core import QgsCoordinateReferenceSystem,QgsCoordinateTransform,QgsGeometry,QgsProject
        geometry,crs=self.frame_geometry()
        if geometry is None: return None
        geometry=QgsGeometry(geometry); target=QgsCoordinateReferenceSystem('EPSG:4326')
        if crs is not None and crs.isValid() and crs!=target:
            try: geometry.transform(QgsCoordinateTransform(crs,target,QgsProject.instance()))
            except Exception: return None
        return geometry

    def frame_bbox_4326(self):
        """(minx, miny, maxx, maxy) da UT em EPSG:4326, ou None."""
        geometry=self.frame_geometry_4326()
        if geometry is None: return None
        box=geometry.boundingBox()
        return (box.xMinimum(),box.yMinimum(),box.xMaximum(),box.yMaximum())


# Composições automáticas (lacuna 1 da obra de acompanhamento, 2026-12-11) -------------------
#
# O `atualizar` e o `finaliza` do SAP trazem em `dados.compostas` o que o serviço compôs sem
# conflito (status `merged` na sessão): [{dataset, feature_id, rotulo, operacao, campos_meus,
# campos_do_lote, geometry_method}]; no finaliza também em `dados.versionamento`. A sessão de
# conflito que o painel leu traz os mesmos itens `merged` (`SessionResolver.merged`), com os
# estados: eles entram na lista quando vierem, com a geometria para aproximar. SAP anterior,
# sem `compostas` e sem itens `merged`: a mensagem de sempre, sem janela.

COMPOSED_TITLE='Composto automaticamente'
# A geometria composta pelos trechos dos dois lados aparece nas duas colunas, com a parte de cada um.
COMPOSED_MINE='geometria (trecho seu)'
COMPOSED_THEIRS='geometria (trecho {0})'
# Lado sem campo mudado: um traço curto (hífen; o travessão não se usa nos textos da DGEO) e a dica.
EMPTY_SIDE='-'
NOTHING_MINE='Você não mudou campo desta feição.'
NOTHING_THEIRS='{0} não mudou campo desta feição.'
# O merge complementar (trechos dos dois lados), sempre ligado no SAP desde 2026-12-11.
COMPLEMENTARY_METHODS=('ancestral_segments_v1',)
OPERATION_LABELS={'insert':'Inclusão','update':'Alteração','delete':'Exclusão','deprecate':'Depreciação',
                  # O SAP (`trilha.composicao` do controle_acervo) manda sem acento.
                  'inclusao':'Inclusão','alteracao':'Alteração','exclusao':'Exclusão',
                  'inserida':'Inclusão','alterada':'Alteração','excluida':'Exclusão','excluída':'Exclusão'}
GEOMETRY_NAMES=(nucleo.GEOMETRY,'geometry','geom','geometria')
COUNT_LABELS=(('inseridas','inserida','inseridas'),('alteradas','alterada','alteradas'),('excluidas','excluída','excluídas'),
              ('compostas','composta','compostas'),('conflitos','conflito','conflitos'))
FROM_PARENT={'o lote':'do lote','a base':'da base'}
ZOOM_LIMIT=200


def _stem(dataset):
    return str(dataset or '').rsplit('.',1)[-1]


def composed_key(dataset,identity):
    return (_stem(dataset),str(identity))


def field_label(name):
    return 'geometria' if str(name) in GEOMETRY_NAMES else str(name)


def fields_text(names):
    shown=[]
    for name in names or []:
        label=field_label(name)
        if label not in shown: shown.append(label)
    return ', '.join(shown)


def side_cell(fields,complementary,composed,nothing):
    """(texto, dica) da célula de um lado: os campos, com a parte da geometria composta pelos
    trechos (`composed`) quando o método a compôs; sem nada, um traço curto e a dica `nothing`."""
    parts=[text for text in (fields,composed if complementary else '') if text]
    text=', '.join(parts)
    return (text,text) if text else (EMPTY_SIDE,nothing)


def operation_label(operation):
    text=str(operation or '').strip()
    return OPERATION_LABELS.get(text.lower(),text[:1].upper()+text[1:])


def answer_compositions(answer):
    """(compostas, contagens) de uma resposta do SAP: do topo de `dados` e, faltando, de
    `dados.versionamento` (o finaliza responde `{versionamento: integracao}`). `compostas`
    None quando o SAP não as manda (servidor anterior)."""
    data=answer_data(answer)
    nested=data.get('versionamento') if isinstance(data.get('versionamento'),dict) else {}
    compositions=data.get('compostas') if isinstance(data.get('compostas'),list) else nested.get('compostas')
    counts=data.get('contagens') if isinstance(data.get('contagens'),dict) else nested.get('contagens')
    return (compositions if isinstance(compositions,list) else None),(counts if isinstance(counts,dict) else None)


def short_id(identity):
    return str(identity or '')[:8]


def composed_label(dataset,identity,name=None):
    """O rótulo da linha, como o painel de conflito: o nome da feição; sem nome, a classe
    legível e o começo do id ("Edificação (ponto) 8a10fd7f")."""
    name=str(name or '').strip()
    return name or (nucleo.class_label(dataset)+' '+short_id(identity)).strip()


def server_name(raw,dataset,identity):
    """O nome no `rotulo` do SAP, ou None quando ele é o padrão "<tabela> <id curto>" do SAP
    (`trilha.rotulo` do controle_acervo), que a janela troca pela classe legível."""
    label=str(raw.get('rotulo') or '').strip()
    default=(_stem(dataset)+' '+short_id(identity)).strip()
    return None if not label or label==default else label


def _row(dataset,identity,name,operation,mine,theirs,complementary=False):
    return finish_row({'dataset':dataset,'feature_id':identity,'nome':name or None,'classe':nucleo.class_label(dataset),
                       'operacao':operation_label(operation),'campos_meus':list(mine or []),'campos_do_lote':list(theirs or []),
                       'geometria_composta':bool(complementary),'geometry':None,'srid':None,'bbox':None})


def finish_row(row):
    """Os textos da linha a partir dos campos: o rótulo e o que veio de cada lado. A geometria
    composta pelos trechos dos dois lados não é de um lado só: sai das listas e vira a parte
    "geometria (trecho ...)" das duas colunas."""
    mine=row['campos_meus']; theirs=row['campos_do_lote']
    if row.get('geometria_composta'):
        mine=[n for n in mine if str(n) not in GEOMETRY_NAMES]; theirs=[n for n in theirs if str(n) not in GEOMETRY_NAMES]
    row.update(rotulo=composed_label(row['dataset'],row['feature_id'],row.get('nome')),meus=fields_text(mine),do_lote=fields_text(theirs))
    return row


def geometry_method(raw):
    """O método que compôs a geometria: `metodo_geometria` do SAP e, faltando, `geometry_method` do serviço."""
    return raw.get('metodo_geometria') or raw.get('geometry_method')


def server_row(raw):
    """Uma linha da janela a partir de um item de `dados.compostas` (`trilha.composicao` do
    controle_acervo: dataset, feature_id, rotulo, operacao, campos_meus, campos_do_lote,
    metodo_geometria, bbox na coordenada da classe)."""
    raw=raw if isinstance(raw,dict) else {}
    dataset=raw.get('dataset') or raw.get('classe'); identity=raw.get('feature_id') or raw.get('id')
    row=_row(dataset,identity,server_name(raw,dataset,identity),raw.get('operacao') or raw.get('operation'),
             raw.get('campos_meus'),raw.get('campos_do_lote'),geometry_method(raw) in COMPLEMENTARY_METHODS)
    if isinstance(raw.get('geometry'),dict): row['geometry']=raw['geometry']; row['srid']=4326
    if isinstance(raw.get('bbox'),(list,tuple)) and len(raw['bbox'])==4:
        try: row['bbox']=[float(v) for v in raw['bbox']]
        except (TypeError,ValueError): row['bbox']=None
    return row


def _side_fields(state,base):
    if state is None and base is None: return []
    if base is None: return ['feição nova']
    if state is None: return ['exclusão']
    names=list(dict.fromkeys(list((base.get('properties') or {}))+list((state.get('properties') or {}))))+[nucleo.GEOMETRY]
    return [name for name in names
            if not nucleo.versioning.same_value(nucleo.versioning.state_value(state,name),nucleo.versioning.state_value(base,name))]


def merged_row(item,item_sides=None,spec=None):
    """Uma linha da janela a partir de um item `merged` da sessão (com os estados)."""
    mine,theirs=tuple(item_sides) if item_sides else ('theirs','ours')
    base=item.get('base'); mine_state=item.get(mine); theirs_state=item.get(theirs)
    operation=('insert' if base is None else
               'delete' if (item.get('status')=='merged' and item.get('result') is None and (mine_state is None or theirs_state is None))
               else 'update')
    row=_row(item.get('dataset'),item.get('feature_id'),nucleo.stable_name(item,(mine,theirs)),operation,
             _side_fields(mine_state,base),_side_fields(theirs_state,base),geometry_method(item) in COMPLEMENTARY_METHODS)
    state=next((s for s in (item.get('result'),mine_state,theirs_state,base) if isinstance(s,dict) and s.get('geometry')),None)
    if state is not None:
        row['geometry']=state['geometry']
        srid=(spec(item.get('dataset')) or {}).get('srid') if callable(spec) else None
        row['srid']=int(srid) if srid else None
    return row


MERGED_FIELDS=('nome','campos_meus','campos_do_lote','geometry','srid','bbox')


def merge_rows(found,other):
    """Funde, campo a campo, a linha do SAP (`found`) com a da sessão da mesma feição: o que
    faltar numa vem da outra, e a geometria composta pelo método vale se uma das duas a diz."""
    for key in MERGED_FIELDS:
        if found.get(key) in (None,'',[]) and other.get(key) not in (None,'',[]):
            found[key]=other[key]
            if key=='geometry': found['srid']=other.get('srid')
    found['geometria_composta']=bool(found.get('geometria_composta') or other.get('geometria_composta'))
    return finish_row(found)


def composed_rows(compositions=None,merged=()):
    """As linhas da janela: as do SAP (`compostas`) e, depois, as da sessão que ele não trouxe;
    a da sessão de mesma feição se funde à do SAP campo a campo. Numeradas na ordem."""
    rows=[]; index={}
    for raw in compositions or []:
        row=server_row(raw); key=composed_key(row['dataset'],row['feature_id'])
        if key in index: continue
        index[key]=row; rows.append(row)
    for row in merged or []:
        key=composed_key(row['dataset'],row['feature_id'])
        if key in index:
            merge_rows(index[key],row); continue
        index[key]=row; rows.append(row)
    for number,row in enumerate(rows,1): row['numero']=number
    return rows


def counts_text(counts):
    """"No total: 3 inseridas, 1 alterada, ..." das `contagens`, ou '' sem elas."""
    parts=[]
    for key,one,many in COUNT_LABELS:
        value=(counts or {}).get(key)
        if value is None: continue
        try: parts.append(plural(int(value),one,many))
        except (TypeError,ValueError): continue
    return ('No total: '+', '.join(parts)+'.') if parts else ''


def composed_intro(message,count,counts=None,parent='o lote'):
    text=(str(message).strip()+' ') if message else ''
    text+=(plural(count,'feição','feições')+(' foi composta' if count==1 else ' foram compostas')+
           ' automaticamente, sem conflito: abaixo, o que veio de mim e o que veio '+FROM_PARENT.get(parent,'do lote')+'.')
    extra=counts_text(counts)
    return text+(' '+extra if extra else '')+' Clique numa linha para aproximar o mapa.'


def _layer_geometry(row):
    """(QgsGeometry, SRC) da feição da linha numa camada do versionamento aberta no projeto, ou (None, None)."""
    from qgis.core import QgsFeatureRequest,QgsGeometry,QgsProject,QgsVectorLayer
    versioning=nucleo.versioning
    for layer in QgsProject.instance().mapLayers().values():
        try:
            if not isinstance(layer,QgsVectorLayer) or layer.providerType()!=versioning.PROVIDER_KEY: continue
            if _stem(versioning.parse_uri(layer.source())['dataset'])!=_stem(row.get('dataset')): continue
            identity=str(row.get('feature_id')).replace("'","''")
            request=QgsFeatureRequest().setFilterExpression('"'+versioning.ID_FIELD+'" = \''+identity+'\'')
            for feature in layer.getFeatures(request):
                if feature.hasGeometry(): return QgsGeometry(feature.geometry()),layer.crs()
        except Exception:
            continue
    return None,None


def attach_geometries(rows,limit=ZOOM_LIMIT):
    """Guarda nas linhas sem geometria a da feição aberta no projeto: no Finalizar, antes de o
    projeto se limpar, para "aproximar" valer depois. Até `limit` linhas."""
    for row in [r for r in rows if r.get('geometry') is None and r.get('bbox') is None][:limit]:
        geometry,crs=_layer_geometry(row)
        if geometry is not None: row['_geometry']=geometry; row['_crs']=crs
    return rows


def row_geometry(row):
    """(QgsGeometry, SRC) para aproximar a linha: a do SAP ou da sessão, a guardada no Finalizar,
    ou a da camada aberta no projeto; (None, None) sem nenhuma."""
    from qgis.core import QgsCoordinateReferenceSystem,QgsGeometry,QgsPointXY,QgsRectangle
    if row.get('geometry') is not None:
        try:
            geometry=nucleo.geometry_of(row['geometry'])
            return geometry,QgsCoordinateReferenceSystem('EPSG:'+str(int(row.get('srid') or 4326)))
        except (ValueError,KeyError,TypeError):
            pass
    if row.get('bbox') is not None:
        # A caixa do SAP vem na coordenada da classe no serviço (EPSG:4674 nas classes EDGV);
        # a de um ponto tem largura zero e vira o ponto.
        xmin,ymin,xmax,ymax=row['bbox']; crs=QgsCoordinateReferenceSystem('EPSG:4674')
        if xmin==xmax and ymin==ymax: return QgsGeometry.fromPointXY(QgsPointXY(xmin,ymin)),crs
        return QgsGeometry.fromRect(QgsRectangle(xmin,ymin,xmax,ymax)),crs
    if row.get('_geometry') is not None: return row['_geometry'],row['_crs']
    return _layer_geometry(row)


def zoom_main(geometry,crs,iface=None,flash=True):
    """Aproxima o mapa principal da geometria (no SRC dela) e, com `flash`, a faz piscar. True quando aproximou."""
    from qgis.core import QgsCoordinateTransform,QgsGeometry,QgsProject
    from .. import painel as base
    canvas=base._main_canvas(iface)
    if canvas is None or geometry is None or geometry.isEmpty(): return False
    shown=QgsGeometry(geometry); target=canvas.mapSettings().destinationCrs()
    if crs is not None and crs.isValid() and target.isValid() and crs!=target:
        try: shown.transform(QgsCoordinateTransform(crs,target,QgsProject.instance()))
        except Exception: return False
    box=shown.boundingBox()
    degrees=target.mapUnits()==Qgis.DistanceUnit.Degrees if hasattr(Qgis,'DistanceUnit') else False
    least=0.002 if degrees else 200.0
    if box.width()<least and box.height()<least:
        center=box.center(); box.setXMinimum(center.x()-least/2); box.setXMaximum(center.x()+least/2)
        box.setYMinimum(center.y()-least/2); box.setYMaximum(center.y()+least/2)
    else:
        box.grow(max(box.width(),box.height())*0.25)
    canvas.setExtent(box); canvas.refresh()
    if flash:
        try: canvas.flashGeometries([shown],target)
        except Exception: pass
    return True


class ComposedDialog(QDialog):
    """"Composto automaticamente": o que o serviço compôs sozinho no Atualizar ou no Finalizar,
    uma linha por feição (o número e o rótulo como no painel de conflito, a classe legível, a
    operação, o que veio de mim e o que veio do lote). Não é modal; clicar numa linha aproxima
    o mapa principal da feição."""
    COLUMNS=('Feição','Classe','Operação','Veio de mim','Veio do lote')
    WRAP_WIDTH=230

    def __init__(self,parent,rows,message='',counts=None,parent_name='o lote',iface=None):
        from qgis.PyQt.QtWidgets import QHeaderView
        super().__init__(parent)
        self.rows=list(rows); self.iface=iface; self.zoomed=None
        self.setWindowTitle(COMPOSED_TITLE); self.setObjectName('dsgComposedDialog'); self.setModal(False)
        layout=QVBoxLayout(self)
        self.intro=QLabel(composed_intro(message,len(self.rows),counts,parent_name)); self.intro.setWordWrap(True)
        self.intro.setObjectName('composedSummary'); layout.addWidget(self.intro)
        headers=list(self.COLUMNS); headers[4]='Veio '+FROM_PARENT.get(parent_name,'do lote')
        self.table=QTableWidget(len(self.rows),len(headers)); self.table.setObjectName('composedTable')
        self.table.setHorizontalHeaderLabels(headers); self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setWordWrap(True)
        origin=FROM_PARENT.get(parent_name,'do lote')
        for index,row in enumerate(self.rows):
            mine,mine_tip=side_cell(row['meus'],row.get('geometria_composta'),COMPOSED_MINE,NOTHING_MINE)
            theirs,theirs_tip=side_cell(row['do_lote'],row.get('geometria_composta'),COMPOSED_THEIRS.format(origin),
                                        NOTHING_THEIRS.format(parent_name[:1].upper()+parent_name[1:]))
            cells=((str(row['numero'])+'. '+str(row['rotulo']),str(row.get('feature_id'))),(row['classe'],row['classe']),
                   (row['operacao'],row['operacao']),(mine,mine_tip),(theirs,theirs_tip))
            for column,(text,tip) in enumerate(cells):
                item=QTableWidgetItem(text); item.setToolTip(tip if column!=0 else text+'\n'+tip)
                self.table.setItem(index,column,item)
        self.table.resizeColumnsToContents()
        header=self.table.horizontalHeader()
        for column in range(len(headers)):
            if self.table.columnWidth(column)>self.WRAP_WIDTH: self.table.setColumnWidth(column,self.WRAP_WIDTH)
        header.setStretchLastSection(True); header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        self.table.resizeRowsToContents()
        self.table.cellClicked.connect(lambda row,_column:self.zoom_row(row))
        layout.addWidget(self.table,1)
        self.notice=QLabel(); self.notice.setWordWrap(True); self.notice.setObjectName('composedNotice'); layout.addWidget(self.notice)
        buttons=QHBoxLayout(); layout.addLayout(buttons); buttons.addStretch(1)
        close=QPushButton('Fechar'); close.setObjectName('composedClose'); close.setAutoDefault(False)
        close.clicked.connect(self.close); buttons.addWidget(close)
        width=sum(self.table.columnWidth(c) for c in range(len(headers)))+60
        height=min(560,180+sum(self.table.rowHeight(r) for r in range(len(self.rows))))
        self.resize(max(640,min(1100,width)),max(300,height))

    def zoom_row(self,index):
        """Aproxima o mapa principal da feição da linha; sem geometria, diz por quê."""
        if not 0<=index<len(self.rows): return False
        row=self.rows[index]
        geometry,crs=row_geometry(row)
        done=zoom_main(geometry,crs,self.iface) if geometry is not None else False
        self.zoomed=index if done else None
        self.notice.setStyleSheet('color: #176e69;' if done else 'color: #8a5a00;')
        self.notice.setText(('Mapa aproximado de '+str(row['numero'])+'. '+str(row['rotulo'])+'.') if done else
                            ('A feição '+str(row['numero'])+'. '+str(row['rotulo'])+' não está aberta no projeto, e o SAP não '
                             'mandou a geometria dela: não há onde aproximar.'))
        return done


# "Mudou no lote ao redor" no mapa principal, fora do conflito (lacuna 7, 2026-12-11) -------

def show_changed_around(client,context,map_context,iface=None):
    """Desenha no mapa principal o que o lote mudou ao redor da UT (`divergencia/feicoes`), sem
    conflito nenhum, e aproxima o mapa do que mudou. Devolve (linhas, frase); 404, 409 e 503
    dão (None, o aviso discreto)."""
    from . import mapa
    if context is None or context.activity_id in (None,''):
        raise ValueError('O pacote desta atividade não traz o id: "Mudou no lote ao redor" precisa dele.')
    try:
        answer=client.divergence_features(context.activity_id,context.frame_bbox_4326(),4326,CHANGED_LIMIT)
    except Exception as error:
        QgsMessageLog.logMessage('Mudou no lote ao redor não lido: '+str(error),LOG_TAG,Qgis.MessageLevel.Info)
        return None,changed_unavailable_text(error)
    rows=mapa.changed_rows(answer)
    layers=map_context.show_changed(rows)
    if layers:
        from qgis.core import QgsCoordinateReferenceSystem,QgsGeometry,QgsPointXY,QgsRectangle
        box=QgsRectangle(); box.setNull()
        for layer in layers: box.combineExtentWith(layer.extent())
        zoom_main(QgsGeometry.fromRect(box),QgsCoordinateReferenceSystem('EPSG:4326'),iface,flash=False)
    return rows,changed_summary(answer,rows,panel=False)


# Presença no lote ao iniciar a atividade (lacuna 7, 2026-12-11) ------------------------------

PRESENCE_TOLERANCE=1e-6


def presence_neighbours(answer,context,tolerance=PRESENCE_TOLERANCE):
    """Os operadores de OUTRA UT viva do lote que toca a minha (encosta ou sobrepõe), na ordem
    da resposta, sem repetir. A minha sai pelo `atividade_id`; sem a UT, nenhum."""
    from . import mapa
    mine=context.frame_geometry_4326() if context is not None else None
    if mine is None or mine.isEmpty(): return []
    zone=mine.buffer(tolerance,4); names=[]
    for feature in mapa.presence_features(answer):
        properties=feature.get('properties') or {}
        if context.activity_id not in (None,'') and str(properties.get('atividade_id'))==str(context.activity_id): continue
        try: geometry=nucleo.geometry_of(feature.get('geometry')) if feature.get('geometry') else None
        except (ValueError,KeyError,TypeError): geometry=None
        if geometry is None or geometry.isEmpty() or not geometry.intersects(zone): continue
        name=str(properties.get('operador') or properties.get('operador_nome') or properties.get('nome') or '').strip() or 'Outro operador'
        if name not in names: names.append(name)
    return names


def presence_text(names):
    """"Sd Souza está editando a UT vizinha." (ou "A e B estão editando UTs vizinhas."), ou ''."""
    if not names: return ''
    if len(names)==1: return names[0]+' está editando a UT vizinha.'
    return ', '.join(names[:-1])+' e '+names[-1]+' estão editando UTs vizinhas.'


def show_presence_quietly(answer,iface=None):
    """A camada "Presença no lote" (nova no alto da árvore, ou a que já existe, atualizada) sem
    roubar a camada ativa do operador. Devolve a camada."""
    from qgis.core import QgsProject
    from . import mapa
    active=None
    try: active=iface.activeLayer() if iface is not None else None
    except Exception: active=None
    layer=mapa.find_presence_layer(); created=layer is None
    layer=mapa.presence_layer(answer,layer)
    if created:
        project=QgsProject.instance(); project.addMapLayer(layer,False); project.layerTreeRoot().insertLayer(0,layer)
    if active is not None:
        try:
            if iface.activeLayer() is not active: iface.setActiveLayer(active)
        except Exception: pass
    return layer
