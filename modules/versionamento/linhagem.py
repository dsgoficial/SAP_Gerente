"""Depreciar e mudar de classe pelo painel do versionamento (obra do metadado de
qualidade, decisão do chefe da DGEO de 2026-12-12).

- "Depreciar feição": a feição deixa de existir sem sucessora, com motivo na
  linhagem (`lineage/deprecate`, rota do serviço que não tinha botão). Não é a
  exclusão de um erro de digitação, que segue pelo QGIS.
- "Mudar de classe": a feição passa a outra classe do clone (o mesmo objeto do
  terreno, reclassificado): a origem se deprecia e a sucessora nasce na classe
  de destino com geocódigo novo e linhagem (`lineage/reclassify`, contrato da
  obra, M3). O operador escolhe a classe entre as do clone, preenche os
  atributos da classe nova (os de mesmo nome vêm preenchidos) e dá o motivo.
  A geometria muda de tipo só nos casos sem perda de sentido: polígono para
  ponto (ponto na superfície), linha para ponto (ponto no meio), e simples para
  múltipla ou de volta. Nos demais casos (ponto para polígono, linha para
  polígono) a mudança é um redesenho: apague e desenhe na outra classe, e o
  salvamento pergunta se é a mesma coisa (`salvamento.py`).

Os pedidos saem por `painel.lineage_request` (geração lida na hora, request_id
estável, J6 da tentativa sem resposta) e relêem a camada de origem e, se está
no projeto, a de destino.

Sem import do pacote do plugin (só relativo): este diretório é copiado igual
para o SAP Gerente.
"""
from qgis.PyQt.QtWidgets import (QComboBox,QDialog,QDialogButtonBox,QFormLayout,QLabel,QLineEdit,QPlainTextEdit,QScrollArea,
    QVBoxLayout,QWidget)
from qgis.core import QgsGeometry,QgsProject,QgsVectorLayer

from . import provider as versioning
from . import qualidade as quality
from . import values
from .painel import (LINEAGE_ALREADY_SAVED,lineage_reason,lineage_request,lineage_target,reload_layer)

NULL_CHOICE='(sem valor)'
DIMENSION={'Point':0,'MultiPoint':0,'LineString':1,'MultiLineString':1,'Polygon':2,'MultiPolygon':2}


def _one(layer,verb):
    parts,source,selected=lineage_target(layer)
    if len(selected)!=1: raise ValueError('Selecione exatamente uma feição da camada ativa para '+verb+'.')
    return parts,source,selected[0]


def deprecate(client,layer,reason,attempts):
    """Deprecia a feição selecionada; (texto, resposta)."""
    reason=lineage_reason('deprecate',reason)
    parts,_,(dsg_id,_,_)=_one(layer,'depreciar')
    body=quality.corpo_depreciacao(parts['dataset'],dsg_id,reason)
    body.pop('dataset',None)  # `lineage_request` põe a classe da camada.
    answer=lineage_request(client,layer,parts,'deprecate',body,attempts)
    text='Feição '+dsg_id+' depreciada: ela deixa de existir, e o motivo fica na linhagem.'
    return (LINEAGE_ALREADY_SAVED+' '+text if isinstance(answer,dict) and answer.get('already_saved') else text),answer


def convert_geometry(geometry,source_type,target_type):
    """A geometria da feição no tipo da classe de destino, ou ValueError com o caminho certo.
    Vai sempre, mesmo no tipo igual: o motor só herda a geometria da original quando tipo,
    SRID e dimensão coincidem, e recusa com 409 o resto (Desvios do contrato, frente MOTOR)."""
    if geometry is None or geometry.isNull(): return None
    if source_type not in DIMENSION or target_type not in DIMENSION:
        raise ValueError('A classe de destino não tem geometria compatível com a da feição.')
    shape=QgsGeometry(geometry)
    want=DIMENSION[target_type]; have=DIMENSION[source_type]
    if want==have:
        pass
    elif want==0 and have==2:
        shape=shape.pointOnSurface()
    elif want==0 and have==1:
        shape=shape.interpolate(shape.length()/2.0)
    else:
        raise ValueError('Mudar de '+source_type+' para '+target_type+' é redesenho, não reclassificação: apague a feição, '
                         'desenhe-a na classe '+target_type.lower()+' e salve as duas camadas; o salvamento pergunta se a '
                         'desenhada é a mesma coisa do terreno em outra classe.')
    if target_type.startswith('Multi'):
        shape.convertToMultiType()
    elif shape.isMultipart() and not shape.convertToSingleType():
        raise ValueError('A feição tem várias partes e a classe de destino ('+target_type+') aceita uma só: divida-a antes.')
    if shape.isNull() or shape.isEmpty():
        raise ValueError('A conversão da geometria para '+target_type+' ficou vazia.')
    return shape


def geometry_hex(shape,target_spec,source_spec=None):
    """WKB em hexadecimal, no tipo e na dimensão Z da classe de destino. O WKB não leva SRID:
    classes de SRID diferente no mesmo clone são recusadas, para a coordenada não mudar de sentido."""
    if shape is None: return None
    if source_spec is not None and source_spec.get('srid') is not None and target_spec.get('srid') is not None and \
            int(source_spec['srid'])!=int(target_spec['srid']):
        raise ValueError('A classe de destino está no SRID '+str(target_spec['srid'])+', e a da feição no '+
                         str(source_spec['srid'])+': a mudança de classe entre SRIDs não é feita aqui.')
    value,z=values.wkb_to_geojson(bytes(shape.asWkb()))
    if value['type']!=target_spec.get('geometry_type'):
        raise ValueError('A geometria convertida ('+value['type']+') não é do tipo da classe de destino ('+str(target_spec.get('geometry_type'))+').')
    want_z=bool(target_spec.get('z'))
    if z!=want_z and want_z:
        raise ValueError('A classe de destino exige coordenada Z, e a feição não tem.')
    return values.geojson_to_wkb(value,want_z).hex()


def reclassify(client,layer,target,attributes,reason,attempts,geometry_hex_value=None,datasets=None):
    """Muda a feição selecionada para a classe `target`, com os `attributes` (já no formato da
    API); (texto, resposta)."""
    reason=lineage_reason('reclassify',reason)
    parts,source,(dsg_id,_,geometry)=_one(layer,'mudar de classe')
    if geometry_hex_value is None:
        specs=datasets if datasets is not None else read_datasets(client,parts['repo'])
        spec=next((d for d in specs if d.get('name')==target),None)
        if spec is None: raise ValueError('A classe '+str(target)+' não está no clone.')
        geometry_hex_value=geometry_hex(convert_geometry(geometry,getattr(source,'_geometry_type',None),spec.get('geometry_type')),spec,
                                        getattr(source,'_dataset',None))
    body=quality.corpo_reclassificacao(parts['dataset'],dsg_id,target,attributes,reason,geometry_hex_value)
    body.pop('dataset',None)
    answer=lineage_request(client,layer,parts,'reclassify',body,attempts)
    _,successor=quality.sucessora(answer)
    for other in QgsProject.instance().mapLayers().values():
        if not isinstance(other,QgsVectorLayer) or other.providerType()!=versioning.PROVIDER_KEY or other is layer: continue
        try: there=versioning.parse_uri(other.source())
        except ValueError: continue
        if (there['service'],there['repo'],there['dataset'])==(parts['service'],parts['repo'],target):
            if not other.isModified(): reload_layer(other)
    text='Feição '+dsg_id+' ('+parts['dataset']+') passou à classe '+str(target)+' como '+successor+'; a original foi depreciada.'
    return (LINEAGE_ALREADY_SAVED+' '+text if answer.get('already_saved') else text),answer


def read_datasets(client,repo):
    return values.loads(client.request_text('/repos/'+repo+'/datasets'))['datasets']


class ReclassifyDialog(QDialog):
    """Escolhe a classe de destino, preenche os atributos dela e pede o motivo."""
    def __init__(self,parent,client,layer):
        super().__init__(parent)
        self.client=client; self.layer=layer
        self.parts,self.source,(self.dsg_id,self.feature,self.geometry)=_one(layer,'mudar de classe')
        self.datasets=[d for d in read_datasets(client,self.parts['repo']) if d.get('name')!=self.parts['dataset']]
        if not self.datasets: raise ValueError('O clone não tem outra classe para onde mudar a feição.')
        connection=versioning.connection_for(self.parts['service'])
        self.connection=connection
        self.setWindowTitle('Mudar de classe · '+self.parts['dataset']+' · '+self.dsg_id[:8]); self.setObjectName('dsgReclassify')
        self.resize(620,560)
        layout=QVBoxLayout(self)
        note=QLabel('A feição passa à classe escolhida com geocódigo novo; a original se deprecia, e a linhagem liga as duas. '
                    'Os atributos de mesmo nome vêm preenchidos.')
        note.setWordWrap(True); layout.addWidget(note)
        top=QFormLayout(); layout.addLayout(top)
        self.target=QComboBox(); self.target.setObjectName('reclassifyTarget')
        for spec in sorted(self.datasets,key=lambda d:d['name']):
            self.target.addItem(spec['name']+' ('+str(spec.get('geometry_type') or 'sem geometria')+')',spec['name'])
        top.addRow('Classe de destino',self.target)
        self.scroll=QScrollArea(); self.scroll.setWidgetResizable(True); layout.addWidget(self.scroll,1)
        self.reason=QPlainTextEdit(); self.reason.setObjectName('reclassifyReason'); self.reason.setMaximumHeight(80)
        layout.addWidget(QLabel('Motivo da mudança de classe (obrigatório, fica na linhagem)')); layout.addWidget(self.reason)
        self.problem=QLabel(); self.problem.setWordWrap(True); self.problem.setStyleSheet('color: #a23434;'); self.problem.hide()
        layout.addWidget(self.problem)
        buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Ok|QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept); buttons.rejected.connect(self.reject); layout.addWidget(buttons)
        self.controls={}; self.values=None
        self.target.currentIndexChanged.connect(self.build)
        self.build()

    def spec(self):
        name=self.target.currentData()
        return next(d for d in self.datasets if d['name']==name)

    def build(self,*_args):
        spec=self.spec()
        rules=None
        if self.connection is not None:
            try: rules=self.connection.rules(self.parts['repo'],spec)
            except Exception: rules=None
        self.rules=rules
        holder=QWidget(); form=QFormLayout(holder); self.controls={}
        old=self.feature.get('properties') or {}
        for field in spec.get('fields') or []:
            name=field['name']
            current=old.get(name)
            if current is None and rules is not None:
                found,value=rules.default(name)
                if found: current=value
            codes=rules.codes(name) if rules is not None else None
            if codes is not None and not (rules.rule(name).get('list')):
                widget=QComboBox()
                if field.get('nullable') is not False: widget.addItem(NULL_CHOICE,None)
                for code,label in codes: widget.addItem(str(label)+' ('+str(code)+')',code)
                index=widget.findData(current)
                widget.setCurrentIndex(index if index>=0 else 0)
                kind='choice'
            elif field.get('kind')=='boolean':
                widget=QComboBox()
                if field.get('nullable') is not False: widget.addItem(NULL_CHOICE,None)
                widget.addItem('sim',True); widget.addItem('não',False)
                index=widget.findData(current) if isinstance(current,bool) else -1
                widget.setCurrentIndex(index if index>=0 else 0)
                kind='choice'
            else:
                widget=QLineEdit('' if current is None else (values.dumps(current) if isinstance(current,(dict,list)) else str(current)))
                kind='text'
            widget.setObjectName('reclassifyField_'+name)
            required=' *' if field.get('nullable') is False else ''
            form.addRow(name+required,widget); self.controls[name]=(widget,kind,field)
        self.scroll.setWidget(holder)
        try:
            convert_geometry(self.geometry,getattr(self.source,'_geometry_type',None),spec.get('geometry_type'))
            self.problem.hide()
        except ValueError as error:
            self.problem.setText(str(error)); self.problem.show()

    def collect(self):
        attributes={}
        for name,(widget,kind,field) in self.controls.items():
            raw=widget.currentData() if kind=='choice' else widget.text().strip()
            if kind=='text' and raw=='': raw=None
            # Como o provedor lê os campos (`DsgVersioningProvider._open`).
            field=dict(field,precision=None if field.get('precision') is None else int(field['precision']),
                       scale=None if field.get('scale') is None else int(field['scale']))
            attributes[name]=values.to_api(field,raw)
        return attributes

    def accept(self):
        try:
            reason=lineage_reason('reclassify',self.reason.toPlainText())
            spec=self.spec()
            attributes=self.collect()
            hexa=geometry_hex(convert_geometry(self.geometry,getattr(self.source,'_geometry_type',None),spec.get('geometry_type')),spec,
                              getattr(self.source,'_dataset',None))
        except ValueError as error:
            self.problem.setText(str(error)); self.problem.show(); return
        self.values=(spec['name'],attributes,reason,hexa)
        super().accept()

    def result_values(self):
        return self.values
