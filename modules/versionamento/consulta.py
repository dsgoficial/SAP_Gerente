"""Consulta por feição (obra do metadado de qualidade, decisão do chefe da DGEO de
2026-12-12): a partir da feição selecionada no mapa, uma tela única com o estado
de qualidade, os eventos (com atividade, subfase, etapa, operador e insumo), as
fontes, as versões, a linhagem (antecessoras e sucessoras, navegáveis) e as
decisões, lidos de `GET /api/qualidade/feicao/:classe/:geocodigo` do SAP 3.0
(`qualidade.py`). Substitui o "Histórico da feição" (HistoryDialog), que lia só
o histórico do clone, parava em 100 eventos e não mostrava a atividade.

Com a atividade em execução (`atividade_id`), a tela traz os gestos de exceção
do operador ("Marcar em dúvida", "Resolver dúvida", "Vista e confirmada"),
habilitados pelo estado. O SAP Gerente abre a mesma tela sem gestos.

Sem import do pacote do plugin (só relativo): este diretório é copiado igual
para o SAP Gerente.
"""
from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtWidgets import (QAbstractItemView,QDialog,QDialogButtonBox,QFormLayout,QHBoxLayout,QLabel,QPushButton,QTabWidget,QTableWidget,QTableWidgetItem,QVBoxLayout,QWidget)
from qgis.core import QgsVectorLayer

from . import provider as versioning
from . import qualidade as quality
from .camadas import dadosDeCampo
from .client import ServiceError

ID_FIELD='dsg_id'
SELECT_ONE='Selecione UMA feição na camada ativa (do clone da atividade ou do GeoPackage de campo) para consultar.'


def selected_target(layer):
    """(classe, geocódigo, repositório ou None) da única feição selecionada na camada ativa,
    do provedor `dsgversioning` ou do GeoPackage de campo."""
    if layer is None or not isinstance(layer,QgsVectorLayer) or not layer.isValid():
        raise ValueError(SELECT_ONE)
    if layer.providerType()==versioning.PROVIDER_KEY:
        parts=versioning.parse_uri(layer.source())
        classe,repo=parts['dataset'],parts['repo']
    else:
        dados=dadosDeCampo(layer)
        if dados is None: raise ValueError(SELECT_ONE)
        classe,repo=dados.get('dataset'),dados.get('repo_id')
    selected=layer.selectedFeatures()
    if len(selected)!=1: raise ValueError(SELECT_ONE)
    index=layer.fields().indexOf(ID_FIELD)
    geocodigo=selected[0].attribute(index) if index>=0 else None
    if geocodigo is None or not str(geocodigo).strip() or (selected[0].id()<0):
        raise ValueError('A feição selecionada ainda não foi salva: salve a camada antes de consultar ou marcar a feição.')
    return str(classe),str(geocodigo).strip().lower(),repo


def gesture_text(tipo,classe,geocodigo,estado):
    """A frase depois do gesto aceito."""
    feita={'duvida':'marcada em dúvida: a conclusão da atividade não a atesta até a dúvida ser resolvida',
           'duvida_resolvida':'com a dúvida resolvida: a conclusão da atividade volta a atestá-la',
           'confirmada':'vista e confirmada'}[tipo]
    state=quality.estado_respondido(estado,classe,geocodigo) or {}
    return 'Feição '+str(geocodigo)+' ('+str(classe)+') '+feita+'.'+(' Ela segue EM DÚVIDA.' if state.get('em_duvida') and tipo!='duvida' else '')


def _table(columns,rows,name):
    table=QTableWidget(len(rows),len(columns)); table.setObjectName(name)
    table.setHorizontalHeaderLabels(columns)
    table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    for row,values in enumerate(rows):
        for column,text in enumerate(values):
            cell=QTableWidgetItem(str(text)); cell.setToolTip(str(text)); table.setItem(row,column,cell)
    table.resizeColumnsToContents(); table.horizontalHeader().setStretchLastSection(True)
    return table


class FeatureQueryDialog(QDialog):
    """A consulta de uma feição. `client` é o `client.Client` do repasse (as rotas do SAP saem
    por `sap_get` e `sap_post`). Duplo clique numa antecessora ou sucessora consulta a
    outra feição; "Voltar" retorna à anterior."""
    def __init__(self,parent,client,classe,geocodigo,repo=None,atividade_id=None):
        super().__init__(parent)
        self.client=client; self.repo=repo; self.atividade_id=atividade_id
        self.trail=[]; self.current=None; self.data=None
        self.setObjectName('dsgFeatureQuery'); self.resize(980,600)
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint,False)
        layout=QVBoxLayout(self)
        # Os avisos do SAP (o que ele não conseguiu ler), no topo: sem eles, a aba vazia
        # pareceria "sem versões" quando é "versões indisponíveis".
        self.warnings=QLabel(); self.warnings.setWordWrap(True); self.warnings.setObjectName('queryWarnings')
        self.warnings.setStyleSheet('color: #8a5a00;'); self.warnings.setVisible(False); layout.addWidget(self.warnings)
        self.summary=QLabel(); self.summary.setWordWrap(True); self.summary.setObjectName('queryFeatureSummary')
        layout.addWidget(self.summary)
        self.tabs=QTabWidget(); self.tabs.setObjectName('queryFeatureTabs'); layout.addWidget(self.tabs,1)
        row=QHBoxLayout(); layout.addLayout(row)
        self.back=QPushButton('Voltar'); self.back.setObjectName('queryBack'); self.back.clicked.connect(self.go_back)
        row.addWidget(self.back)
        self.gestureButtons={}
        for tipo in ('duvida','duvida_resolvida','confirmada'):
            button=QPushButton(quality.GESTOS[tipo]); button.setObjectName('queryGesture_'+tipo)
            button.clicked.connect(lambda _=False,tipo=tipo:self.guard(lambda:self.gesture(tipo)))
            button.setVisible(atividade_id is not None); row.addWidget(button); self.gestureButtons[tipo]=button
        row.addStretch(1)
        self.notice=QLabel(); self.notice.setWordWrap(True); self.notice.setObjectName('queryNotice'); layout.addWidget(self.notice)
        buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Close); buttons.rejected.connect(self.reject); layout.addWidget(buttons)
        self.load(classe,geocodigo,remember=False)

    def guard(self,callback):
        try: return callback()
        except (ServiceError,ValueError) as error:
            self.message(str(error),True)

    def message(self,text,error=False):
        self.notice.setText(text); self.notice.setStyleSheet('color: #a23434;' if error else 'color: #176e69;')

    def load(self,classe,geocodigo,remember=True):
        """Lê e mostra a feição. 404 (feição desconhecida no SAP) vira aviso, sem fechar a tela."""
        try:
            data=quality.consultar(self.client,classe,geocodigo,self.repo)
        except ServiceError as error:
            if getattr(error,'status',0)==404:
                self.message('O SAP não conhece a feição '+str(geocodigo)+' da classe '+str(classe)+' (nenhuma versão nem evento).',True)
                if self.current is None: self.show_data({'classe':classe,'geocodigo':geocodigo,**quality.normalizar({})})
                return None
            raise
        if remember and self.current is not None: self.trail.append(self.current)
        self.current=(classe,geocodigo)
        self.show_data(data)
        return data

    def go_back(self):
        if not self.trail: return
        classe,geocodigo=self.trail.pop()
        self.guard(lambda:self.load(classe,geocodigo,remember=False))

    def show_data(self,data):
        self.data=data
        self.setWindowTitle('Consulta da feição · '+str(data.get('classe') or '')+' · '+str(data.get('geocodigo') or ''))
        self.summary.setText(quality.resumo(data))
        avisos=data.get('avisos') or []
        self.warnings.setText('\n'.join('Aviso do SAP: '+str(aviso) for aviso in avisos))
        self.warnings.setVisible(bool(avisos))
        index=self.tabs.currentIndex()
        while self.tabs.count(): self.tabs.removeTab(0)
        state=QWidget(); form=QFormLayout(state)
        for label,value in quality.linhas_estado(data.get('estado')):
            text=QLabel(str(value)); text.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse); form.addRow(label,text)
        self.tabs.addTab(state,'Estado')
        self.events=_table(quality.COLUNAS_EVENTOS,[quality.linha_evento(e) for e in data['eventos']],'queryEvents')
        self.tabs.addTab(self.events,'Eventos ('+str(len(data['eventos']))+')')
        self.sources=_table(quality.COLUNAS_FONTES,[quality.linha_fonte(f) for f in data['fontes']],'querySources')
        self.tabs.addTab(self.sources,'Fontes ('+str(len(data['fontes']))+')')
        self.versions=_table(quality.COLUNAS_VERSOES,[quality.linha_versao(v,data.get('modelo_rev')) for v in data['versoes']],'queryVersions')
        self.tabs.addTab(self.versions,'Versões ('+str(len(data['versoes']))+')')
        self.lineageItems=quality.itens_linhagem(data['linhagem'])
        self.lineage=_table(quality.COLUNAS_LINHAGEM,[item['linha'] for item in self.lineageItems],'queryLineage')
        self.lineage.setToolTip('Duplo clique abre a consulta da outra feição.')
        self.lineage.cellDoubleClicked.connect(self.follow)
        self.tabs.addTab(self.lineage,'Linhagem ('+str(len(self.lineageItems))+')')
        self.decisions=_table(quality.COLUNAS_DECISOES,[quality.linha_decisao(d) for d in data['decisoes']],'queryDecisions')
        self.tabs.addTab(self.decisions,'Decisões ('+str(len(data['decisoes']))+')')
        if 0<=index<self.tabs.count(): self.tabs.setCurrentIndex(index)
        self.back.setEnabled(bool(self.trail))
        allowed=quality.gestos_permitidos(data.get('estado'))
        for tipo,button in self.gestureButtons.items():
            button.setEnabled(tipo in allowed and self.current is not None)

    def follow(self,row,_column=None):
        if not 0<=row<len(self.lineageItems): return None
        item=self.lineageItems[row]
        if not item.get('classe') or not item.get('geocodigo'): return None
        return self.guard(lambda:self.load(item['classe'],item['geocodigo']))

    def gesture(self,tipo,motivo=None):
        if self.current is None: raise ValueError('Nenhuma feição consultada.')
        classe,geocodigo=self.current
        if tipo=='duvida' and motivo is None:
            from .painel import Form
            dialog=Form(self,quality.GESTOS[tipo],[('motivo','Motivo da dúvida (obrigatório)','multiline','')],
                        validate=lambda answer:quality.corpo_gesto(classe,geocodigo,tipo,self.atividade_id,answer['motivo']) and None)
            if dialog.exec()!=QDialog.DialogCode.Accepted: return None
            motivo=dialog.values()['motivo']
        estado=quality.gestuar(self.client,quality.corpo_gesto(classe,geocodigo,tipo,self.atividade_id,motivo))
        self.load(classe,geocodigo,remember=False)
        self.message(gesture_text(tipo,classe,geocodigo,estado))
        return estado
