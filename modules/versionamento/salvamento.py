"""O que o salvamento confere antes de enviar, com o QGIS (obra do metadado de
qualidade, decisão do chefe da DGEO de 2026-12-12). As regras e os limiares
estão em `redesenho.py`, sem QGIS; aqui ficam as contas de geometria, a tela e o
efeito no provedor.

O provedor chama `guard(provedor, camada)` no `beforeCommitChanges` de cada
camada versionada (`provider.set_save_guard`), antes de planejar o salvamento:

1. Recusa a divisão e a fusão na camada, nativas ou à mão (a feição nova que
   copia a identidade de outra, a feição que encolheu ou foi apagada e as N
   novas que refazem a forma dela, a que cresceu ou nasceu sobre N excluídas):
   corte e fusão só pelas ferramentas de linhagem.
2. Cruza as apagadas e as inseridas dos buffers de TODAS as camadas do mesmo
   repositório (no `beforeCommitChanges` da primeira camada as outras ainda têm
   o buffer intacto), acha os pares de redesenho e pergunta numa tela só, com a
   escolha por par. Cancelar não grava nada. Recusa, sem perguntar, as apagadas
   que disputam a mesma desenhada (fusão à mão) e, sem tela para perguntar
   (sem interface), qualquer par: nada sai sem linhagem em silêncio.
3. Aplica as escolhas: "mesma feição" vira, no salvamento da camada, a alteração
   de geometria da apagada (a identidade fica, com os atributos dela); "mesma
   coisa em outra classe" chama `lineage/reclassify` NA HORA (a sucessora nasce
   com geocódigo novo e linhagem), e os salvamentos das duas camadas deixam de
   mandar a exclusão da apagada e a inclusão da desenhada; "outra coisa" segue
   como está. As escolhas valem até o salvamento de cada camada: a camada salva
   depois não pergunta de novo o mesmo par.

`NativeToolsGuard` desliga o "Dividir feições" e o "Mesclar feições
selecionadas" do QGIS quando a camada ativa é versionada (no modo campo não:
lá não há painel nem ferramenta de linhagem, ver o log da obra).

Sem import do pacote do plugin (só relativo): este diretório é copiado igual
para o SAP Gerente.
"""
from qgis.PyQt.QtCore import QObject
from qgis.PyQt.QtWidgets import (QAbstractItemView,QAction,QComboBox,QDialog,QHBoxLayout,QLabel,QLineEdit,
    QPushButton,QTableWidget,QTableWidgetItem,QVBoxLayout)
from qgis.core import (Qgis,QgsCoordinateTransform,QgsGeometry,QgsMessageLog,QgsProject,QgsVectorLayer)

from . import provider as versioning
from . import qualidade as quality
from . import redesenho
from . import values

LOG_TAG=versioning.LOG_TAG
CANCELLED=('Salvamento não enviado: a tela do redesenho foi cancelada. Nada foi gravado; as edições continuam no buffer.')


class Decisions:
    """As escolhas do redesenho num repositório, por chave (id da camada, fid no buffer),
    até o salvamento de cada camada: `decided` (já perguntado), `skip` (exclusão que
    não vai), `merge` (inserida que vira a alteração da apagada: a identidade) e
    `redirect` (inserida que já virou a sucessora da reclassificação: (identidade, estado))."""
    def __init__(self):
        self.decided=set(); self.skip=set(); self.merge={}; self.redirect={}; self.attempts={}

    def prune(self,alive):
        for name in ('decided','skip'):
            setattr(self,name,{key for key in getattr(self,name) if key in alive})
        self.merge={key:value for key,value in self.merge.items() if key in alive}
        self.redirect={key:value for key,value in self.redirect.items() if key in alive}


class Adjustment:
    """O que o provedor da camada `layer_id` faz no salvamento por causa do redesenho."""
    def __init__(self,decisions,layer_id):
        self.decisions=decisions; self.layer_id=layer_id

    def skip_deleted(self,fid): return (self.layer_id,int(fid)) in self.decisions.skip
    def merged(self,fid): return self.decisions.merge.get((self.layer_id,int(fid)))
    def redirected(self,fid): return self.decisions.redirect.get((self.layer_id,int(fid)))


_decisions={}
_decider=None


def set_decider(callback):
    """Quem pergunta o redesenho: `callback(pares)` devolve (escolhas, motivo) ou None (cancelar)."""
    global _decider
    _decider=callback if callable(callback) else None


def decisions_for(service,repo):
    return _decisions.setdefault((service,repo),Decisions())


# Contas de geometria ---------------------------------------------------------------

def tolerance(crs,meters):
    return redesenho.tolerancia(crs.isGeographic(),meters)


class Footprints:
    """As pegadas (a geometria alargada pela tolerância) num SRC comum, guardadas por chave."""
    def __init__(self,crs,meters):
        self.crs=crs; self.tolerance=tolerance(crs,meters); self.cache={}

    def of(self,key,geometry,source_crs):
        found=self.cache.get(key)
        if found is not None: return found
        shape=QgsGeometry(geometry)
        if source_crs!=self.crs:
            shape.transform(QgsCoordinateTransform(source_crs,self.crs,QgsProject.instance()))
        footprint=shape.buffer(self.tolerance,8) if self.tolerance>0 else shape
        self.cache[key]=footprint
        return footprint

    @staticmethod
    def box(footprint):
        box=footprint.boundingBox()
        return (box.xMinimum(),box.yMinimum(),box.xMaximum(),box.yMaximum())

    @staticmethod
    def areas(a,b):
        common=a.intersection(b)
        return a.area(),b.area(),(0.0 if common is None or common.isEmpty() else common.area())


def api_geometry(provider,geojson):
    """QgsGeometry de uma geometria da API (GeoJSON lido do cache do provedor)."""
    geometry=QgsGeometry()
    geometry.fromWkb(values.geojson_to_wkb(geojson,bool(getattr(provider,'_z',False))))
    return geometry


def old_state(provider,fid):
    """(identidade, estado da API) da feição `fid` como o provedor a leu, ou (None, None)."""
    try: return provider.api_feature(fid)
    except (ValueError,versioning.ServiceError):
        return None,None


def label(dataset,dsg_id,properties=None):
    nome=(properties or {}).get('nome') if isinstance(properties,dict) else None
    short=str(dsg_id or '')[:8] or 'nova'
    return str(dataset)+' · '+(str(nome)+' · ' if nome not in (None,'') else '')+short


# Divisão e fusão nativas -------------------------------------------------------------

def check_native(provider,layer,buffer):
    """LocalRefusal com o motivo quando o buffer da camada copia identidade, divide ou funde
    (`redesenho`, regra 3), somando TODAS as partes: a feição que encolheu ou foi apagada
    mais N inseridas (divisão em N) e a que cresceu ou nasceu mais N excluídas (fusão de N),
    venham das ferramentas nativas ou de apagar e desenhar à mão."""
    index=layer.fields().indexOf(versioning.ID_FIELD)
    added=buffer.addedFeatures()
    existing=set()
    pairs=[]
    for fid,feature in added.items():
        value=feature.attribute(index) if index>=0 else None
        text='' if values.is_null(value) else str(value)
        pairs.append((fid,text))
        if text and provider._cache is not None and provider._cache.by_id(text) is not None: existing.add(text)
    copied=redesenho.identidades_copiadas(sorted(pairs,key=lambda item:-item[0]),existing)
    if copied:
        raise versioning.LocalRefusal(redesenho.TEXTO_IDENTIDADE_COPIADA.format(copied[0][1]))
    dimension=redesenho.dimensao(getattr(provider,'_geometry_type',None))
    if dimension is None or dimension<1: return
    deleted={fid for fid in buffer.deletedFeatureIds() if fid>=0}
    changed={fid:geometry for fid,geometry in buffer.changedGeometries().items() if fid>=0 and fid not in deleted}
    if not changed and not deleted: return
    # O polígono se mede exato (a faixa da tolerância ao longo do corte pesaria na feição
    # pequena); a linha precisa da pegada para ter área.
    prints=Footprints(layer.crs(),0.0 if dimension==2 else redesenho.TOLERANCIA_NATIVA_METROS)
    crs=layer.crs()
    news={}
    for new_fid,feature in added.items():
        if feature.hasGeometry() and not feature.geometry().isEmpty():
            news[new_fid]=prints.of(('nova',new_fid),feature.geometry(),crs)
    gones={}
    for gone in sorted(deleted):
        gone_id,gone_state=old_state(provider,gone)
        if not gone_state or not gone_state.get('geometry'): continue
        gones[gone]=(gone_id,prints.of(('apagada',gone),api_geometry(provider,gone_state['geometry']),crs))
    for fid,geometry in changed.items():
        dsg_id,state=old_state(provider,fid)
        if not state or not state.get('geometry') or geometry is None or geometry.isEmpty(): continue
        before=prints.of(('antes',fid),api_geometry(provider,state['geometry']),crs)
        after=prints.of(('depois',fid),geometry,crs)
        antiga=before.area(); nova=after.area()
        parts=[]
        for part in news.values():
            if not redesenho.caixas_tocam(prints.box(before),prints.box(part)): continue
            _,inserida,dentro=prints.areas(before,part)
            _,_,fora=prints.areas(after,part)
            parts.append((inserida,dentro,fora))
        if redesenho.e_divisao(dimension,antiga,nova,parts):
            raise versioning.LocalRefusal(redesenho.texto_divisao(dsg_id,1+len(redesenho.partes_da_divisao(parts))))
        pieces=[]; ids=[]
        for gone_id,piece in gones.values():
            if not redesenho.caixas_tocam(prints.box(after),prints.box(piece)): continue
            _,apagada,na_nova=prints.areas(after,piece)
            _,_,na_antiga=prints.areas(before,piece)
            pieces.append((apagada,na_nova,na_antiga)); ids.append(gone_id)
        if redesenho.e_fusao(dimension,antiga,nova,pieces):
            counted=redesenho.excluidas_da_fusao(pieces)
            raise versioning.LocalRefusal(redesenho.texto_fusao(dsg_id,[i for i,p in zip(ids,pieces) if p in counted]))
    # Apagar uma e desenhar N no lugar dela (divisão à mão, ou o dividir que apaga a original).
    for gone_id,piece in gones.values():
        parts=[]
        for part in news.values():
            if not redesenho.caixas_tocam(prints.box(piece),prints.box(part)): continue
            antiga,inserida,dentro=prints.areas(piece,part)
            parts.append((inserida,dentro,0.0))
        if redesenho.e_divisao(dimension,piece.area(),0.0,parts):
            raise versioning.LocalRefusal(redesenho.texto_divisao(gone_id,len(redesenho.partes_da_divisao(parts)),apagada=True))
    # Apagar N e desenhar a união (fusão à mão, ou o mesclar sem alvo do QGIS).
    for part in news.values():
        pieces=[]; ids=[]
        for gone_id,piece in gones.values():
            if not redesenho.caixas_tocam(prints.box(part),prints.box(piece)): continue
            nova,apagada,na_nova=prints.areas(part,piece)
            pieces.append((apagada,na_nova,0.0)); ids.append(gone_id)
        if redesenho.e_fusao(dimension,0.0,part.area(),pieces):
            counted=redesenho.excluidas_da_fusao(pieces)
            raise versioning.LocalRefusal(redesenho.texto_fusao(None,[i for i,p in zip(ids,pieces) if p in counted],nova=True))


# Redesenho ----------------------------------------------------------------------------

def _repo_layers(service,repo):
    out=[]
    for layer in QgsProject.instance().mapLayers().values():
        if not isinstance(layer,QgsVectorLayer) or layer.providerType()!=versioning.PROVIDER_KEY: continue
        try: parts=versioning.parse_uri(layer.source())
        except ValueError: continue
        if parts['service']==service and parts['repo']==repo: out.append(layer)
    return out


def gather(layers,crs,decisions):
    """(apagadas, inseridas, chaves vivas) dos buffers, como `redesenho.Item`, com as pegadas no SRC comum."""
    prints=Footprints(crs,redesenho.TOLERANCIA_METROS)
    deleted=[]; added=[]; alive=set()
    for layer in layers:
        buffer=layer.editBuffer() if layer.isEditable() else None
        source=layer.dataProvider()
        if buffer is None or getattr(source,'_read_only',False): continue
        dataset=source._parts['dataset']; kind=getattr(source,'_geometry_type',None)
        for fid in sorted(f for f in buffer.deletedFeatureIds() if f>=0):
            key=(layer.id(),int(fid)); alive.add(key)
            if key in decisions.decided or kind is None: continue
            dsg_id,state=old_state(source,fid)
            if not state or not state.get('geometry'): continue
            footprint=prints.of(key,api_geometry(source,state['geometry']),layer.crs())
            deleted.append(redesenho.Item(key,dataset,kind,prints.box(footprint),label(dataset,dsg_id,state.get('properties')),
                                          {'layer':layer,'provider':source,'fid':fid,'footprint':footprint},dsg_id))
        for fid,feature in sorted(buffer.addedFeatures().items()):
            key=(layer.id(),int(fid)); alive.add(key)
            if key in decisions.decided or kind is None or not feature.hasGeometry(): continue
            footprint=prints.of(key,feature.geometry(),layer.crs())
            added.append(redesenho.Item(key,dataset,kind,prints.box(footprint),label(dataset,None),
                                        {'layer':layer,'provider':source,'fid':fid,'feature':feature,'footprint':footprint}))
    return deleted,added,alive


def measure(a,b):
    return Footprints.areas(a.dados['footprint'],b.dados['footprint'])


def guard(provider,layer):
    """O gancho do provedor (`provider.set_save_guard`): recusa a ferramenta nativa, pergunta o
    redesenho e devolve o `Adjustment` desta camada (ou levanta LocalRefusal)."""
    buffer=layer.editBuffer()
    if buffer is None: return None
    check_native(provider,layer,buffer)
    parts=provider._parts
    decisions=decisions_for(parts['service'],parts['repo'])
    layers=_repo_layers(parts['service'],parts['repo'])
    if layer not in layers: layers.append(layer)
    deleted,added,alive=gather(layers,layer.crs(),decisions)
    decisions.prune(alive)
    found,disputes=redesenho.pares_e_disputas(deleted,added,measure)
    if disputes:
        # N apagadas no lugar de uma desenhada: fusão à mão; a sem par sairia sem linhagem.
        raise versioning.LocalRefusal(redesenho.texto_disputa(disputes))
    if found:
        if _decider is None:
            # Sem tela não se decide se é a mesma feição: recusa (regra do chefe para o caso
            # ambíguo, 2026-12-12), nunca salva sem linhagem em silêncio.
            raise versioning.LocalRefusal(redesenho.texto_sem_tela(len(found)))
        else:
            answer=_decider(found)
            if answer is None: raise versioning.LocalRefusal(CANCELLED)
            choices,reason=answer
            apply(redesenho.plano(found,choices),reason,decisions)
    return Adjustment(decisions,layer.id())


def apply(plan,reason,decisions):
    """Executa o plano das escolhas (`redesenho.Plano`)."""
    for pair in plan.mesma:
        decisions.skip.add(pair.apagada.chave)
        decisions.merge[pair.inserida.chave]=pair.apagada.identidade
    for pair in plan.reclassificar:
        reclassify_pair(pair,reason,decisions)
    for pair in plan.mesma+plan.reclassificar+plan.outra:
        decisions.decided.update((pair.apagada.chave,pair.inserida.chave))


def reclassify_pair(pair,reason,decisions):
    """`lineage/reclassify` da apagada para a classe da desenhada, com os atributos e a geometria
    desenhados; a sucessora entra no cache da camada de destino, e a apagada sai do cache da origem."""
    from .painel import lineage_post
    source=pair.apagada.dados['provider']; target=pair.inserida.dados['provider']
    operation=target._plan_add(pair.inserida.dados['feature'])
    state=operation.feature
    geometry=state.get('geometry')
    hexa=values.geojson_to_wkb(geometry,bool(target._z)).hex() if geometry else None
    body=quality.corpo_reclassificacao(source._parts['dataset'],pair.apagada.identidade,target._parts['dataset'],
                                       state.get('properties') or {},redesenho.motivo_reclassificacao(reason,pair),hexa)
    connection=source._connection()
    answer=lineage_post(connection.client,source._parts,'reclassify',body,decisions.attempts)
    _,successor=quality.sucessora(answer)
    after=answer.get('generation') if isinstance(answer,dict) else None
    before=answer.get('expected_generation') if isinstance(answer,dict) else None
    if before is not None and after is not None:
        # A reclassificação é escrita desta sessão: as camadas do repositório seguem a geração
        # por ela (o passo sem classe não barra camada nenhuma; `RepositoryState.follow`).
        versioning.repository_state(source._parts['service'],source._parts['repo']).record(int(before),int(after),None,'')
    successor_state={'id':successor,'properties':state.get('properties') or {},'geometry':geometry}
    decisions.skip.add(pair.apagada.chave)
    decisions.redirect[pair.inserida.chave]=(successor,successor_state)
    try:
        target._refresh_many(connection,[successor_state]); target._count+=1
    except Exception as error:
        QgsMessageLog.logMessage('Sucessora '+successor+' não relida no cache: '+str(error),LOG_TAG,Qgis.MessageLevel.Warning)
    if source._cache is not None and pair.apagada.identidade:
        source._cache.remove(pair.apagada.identidade); source._count=max(0,source._count-1)
    QgsMessageLog.logMessage('Redesenho reclassificado: '+pair.apagada.classe+' '+str(pair.apagada.identidade)+' -> '+
                             pair.inserida.classe+' '+successor,LOG_TAG,Qgis.MessageLevel.Info)


class RedrawDialog(QDialog):
    """Os pares de redesenho de uma vez, com a escolha por par. `choices` {índice: saída} e
    `reason` depois do OK; cancelar não grava nada."""
    def __init__(self,parent,pairs):
        super().__init__(parent)
        self.pairs=list(pairs); self.choices=None; self.reason=''
        self.setWindowTitle('Redesenho no salvamento'); self.setObjectName('dsgRedrawDialog'); self.resize(920,420)
        layout=QVBoxLayout(self)
        note=QLabel('Você apagou feições e desenhou outras no mesmo lugar. Diga, para cada par, se a desenhada é a MESMA '
                    'feição (a identidade e o histórico ficam), a mesma coisa do terreno em OUTRA classe (reclassificação, '
                    'com linhagem) ou OUTRA coisa (a apagada é excluída). Cancelar não grava nada.')
        note.setWordWrap(True); layout.addWidget(note)
        self.table=QTableWidget(len(self.pairs),4); self.table.setObjectName('redrawPairs')
        self.table.setHorizontalHeaderLabels(['Apagada','Desenhada','Sobreposição','Escolha'])
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.combos=[]
        for row,pair in enumerate(self.pairs):
            for column,text in enumerate((pair.apagada.rotulo,pair.inserida.rotulo,str(round(100*pair.pontuacao))+'%')):
                self.table.setItem(row,column,QTableWidgetItem(text))
            combo=QComboBox(); combo.setObjectName('redrawChoice_'+str(row))
            for option in redesenho.opcoes(pair): combo.addItem(redesenho.ROTULO_OPCAO[option],option)
            combo.setCurrentIndex(combo.findData(redesenho.sugestao(pair)))
            self.table.setCellWidget(row,3,combo); self.combos.append(combo)
        self.table.resizeColumnsToContents(); self.table.horizontalHeader().setStretchLastSection(True)
        layout.addWidget(self.table,1)
        row=QHBoxLayout(); layout.addLayout(row)
        row.addWidget(QLabel('Motivo da reclassificação (opcional):'))
        self.reasonEdit=QLineEdit(); self.reasonEdit.setObjectName('redrawReason'); row.addWidget(self.reasonEdit,1)
        row=QHBoxLayout(); layout.addLayout(row); row.addStretch(1)
        ok=QPushButton('Salvar com estas escolhas'); ok.setObjectName('redrawOk'); ok.clicked.connect(self.confirm); row.addWidget(ok)
        cancel=QPushButton('Cancelar o salvamento'); cancel.setObjectName('redrawCancel'); cancel.clicked.connect(self.reject)
        row.addWidget(cancel)

    def confirm(self):
        self.choices={row:combo.currentData() for row,combo in enumerate(self.combos)}
        self.reason=self.reasonEdit.text()
        self.accept()


def ask(parent):
    """O perguntador do redesenho com a tela (registrado por `registrar`)."""
    def decide(pairs):
        dialog=RedrawDialog(parent() if callable(parent) else parent,pairs)
        if dialog.exec()!=QDialog.DialogCode.Accepted or dialog.choices is None: return None
        return dialog.choices,dialog.reason
    return decide


# Ferramentas nativas ------------------------------------------------------------------

NATIVE_ACTIONS=('mActionSplitFeatures','mActionMergeFeatures')
NATIVE_BLOCKED=('Desligado nas camadas versionadas: corte e fusão só pelo painel do versionamento ("Dividir feição", '
                '"Fundir feições"), que registram a linhagem.')


class NativeToolsGuard(QObject):
    """Desliga o "Dividir feições" e o "Mesclar feições selecionadas" do QGIS enquanto a camada
    ativa é do provedor `dsgversioning`. O QGIS religa as ações a cada troca de camada, de
    seleção e de edição; o sinal `changed` de cada ação as desliga de novo (sem depender da
    ordem dos sinais). A recusa no salvamento (`check_native`) cobre o que escapar daqui."""
    def __init__(self,iface):
        super().__init__()
        self.iface=iface; self.actions=[]; self.tips={}; self.busy=False
        window=iface.mainWindow() if iface is not None else None
        if window is None: return
        for name in NATIVE_ACTIONS:
            action=window.findChild(QAction,name)
            if action is None: continue
            self.actions.append(action); self.tips[name]=action.toolTip()
            action.changed.connect(lambda action=action:self.enforce(action))
        iface.currentLayerChanged.connect(self.refresh)
        self.refresh()

    def versioned(self):
        layer=self.iface.activeLayer() if self.iface is not None else None
        try:
            return isinstance(layer,QgsVectorLayer) and layer.providerType()==versioning.PROVIDER_KEY
        except RuntimeError:
            return False

    def refresh(self,*_args):
        for action in self.actions: self.enforce(action)

    def enforce(self,action):
        if self.busy: return
        self.busy=True
        try:
            if self.versioned():
                if action.isEnabled(): action.setEnabled(False)
                if action.toolTip()!=NATIVE_BLOCKED: action.setToolTip(NATIVE_BLOCKED)
            elif action.toolTip()==NATIVE_BLOCKED:
                action.setToolTip(self.tips.get(action.objectName(),''))
        except RuntimeError:
            pass
        finally:
            self.busy=False

    def disconnect_all(self):
        try: self.iface.currentLayerChanged.disconnect(self.refresh)
        except (TypeError,RuntimeError,AttributeError): pass
        for action in self.actions:
            try:
                action.changed.disconnect()
                if action.toolTip()==NATIVE_BLOCKED: action.setToolTip(self.tips.get(action.objectName(),''))
            except (TypeError,RuntimeError): pass
        self.actions=[]


_native=None


def registrar(iface):
    """Liga o gancho do salvamento, o perguntador do redesenho e a trava das ações nativas. Idempotente."""
    global _native
    versioning.set_save_guard(guard)
    if iface is not None:
        set_decider(ask(lambda:iface.mainWindow()))
        if _native is None:
            try: _native=NativeToolsGuard(iface)
            except Exception as error:
                QgsMessageLog.logMessage('Trava das ferramentas nativas não ligada: '+str(error),LOG_TAG,Qgis.MessageLevel.Warning)


def desregistrar():
    global _native
    versioning.set_save_guard(None)
    set_decider(None)
    if _native is not None:
        _native.disconnect_all(); _native=None
