"""A tela de resolução de conflitos de uma sessão (finalização, integração, atualização com o lote).

Um painel encaixado à direita do mapa principal (`QgsDockWidget`, decisão do
chefe da DGEO de 2026-12-11), no lugar da janela modal: o QGIS segue usável
com o painel aberto, e "Editar no mapa" redesenha a geometria do resultado no
mapa principal sem fechar nada. As áreas, de cima para baixo:
- o contador "N pendentes de M", "Anterior (P)" e "Próxima (N)", os filtros
  por classe, tipo de conflito e campo e o avanço automático (guardado no
  perfil do QGIS, `AUTO_ADVANCE_KEY`);
- a lista classe > tipo > feição, com a classe pelo nome legível, a feição
  pelo número (o mesmo do mapa) e pelo `nome` (o identificador no tooltip), a
  contagem em cada nível e a situação, e "Aplicar aos filtrados" (cada item
  vira uma decisão própria, com uma justificativa só);
- a grade por campo na ordem Campo, Resultado, Minha edição, "Edição de
  <nome>,\\n<data>" e Original. O Resultado é sempre editável (dois cliques
  ou F2, pelo valor guardado) e começa pela minha edição no campo em
  conflito; "Usar a minha", "Usar a outra" e "Começar da original" o
  preenchem no campo em foco (1, 2 e 3, ou dois cliques na célula do lado) e
  em todos os campos. Os painéis próprios da exclusão contra edição, da
  inclusão concorrente e da linhagem trocam a grade; o sentido de linha ganha
  "Inverter o resultado"; "Revisado" com nota e o histórico de decisões;
- o mapa: no mapa principal as versões do item (sobrepor, cortina, vértices,
  setas), a moldura da UT, os conflitos numerados (camada "Conflitos da
  sessão"), a "Presença no lote" e o que mudou no lote ao redor (fora da lista
  de decisão); a lupa (o mapa pequeno do painel) fica escondida e se liga à
  parte; "Editar no mapa";
- a justificativa, pré-preenchida pela escolha ("Mantive a minha edição",
  "Usei a do lote", "Valor composto: ...") para o operador completar, e
  obrigatória (o complemento) sempre que o resultado descarta a edição do
  outro lado ou leva valor digitado; "Gravar o resultado" (Enter);
- o botão final, com o nome do que a sessão pede ("Finalizar" ou "Atualizar
  com o lote"), que só aceita com zero pendente relido no servidor, e "Fechar".
O resultado passa pela validação (`nucleo.validate_result`) antes de ir ao
serviço. A tela reabre na posição que o servidor guardou.

O fim da tela é por sinal: `finished(código)`, `accepted` (o botão final) e
`rejected` (Fechar, ou o X do painel). `open()` mostra o painel sem esperar;
`exec()` fica para quem ainda espera a resposta (o controlador do Finalizar e o
SAP Gerente): mostra o painel e espera o `finished` num laço de eventos local,
sem modal. Um painel por vez: abrir outro fecha o anterior sem aceitar.

`somenteLeitura` (o Gerente, "Abrir sessão só para ver") desliga tudo o que
grava: decisão, justificativa, o Resultado, "Editar no mapa", "Aplicar aos
filtrados", "Revisado" e a posição na fila; navegação, filtros e mapa seguem.
"""
import copy
import weakref

from qgis.PyQt.QtCore import QEventLoop,Qt,pyqtSignal
from qgis.PyQt.QtGui import QColor,QFont,QKeySequence
try:
    from qgis.PyQt.QtGui import QShortcut
except ImportError:  # PyQt5
    from qgis.PyQt.QtWidgets import QShortcut
from qgis.PyQt.QtWidgets import (QAbstractItemView,QApplication,QCheckBox,QComboBox,QDialog,QDialogButtonBox,QFrame,
    QHBoxLayout,QLabel,QLineEdit,QMainWindow,QMessageBox,QProgressDialog,QPushButton,QScrollArea,QSlider,QSplitter,
    QStyledItemDelegate,QTableWidget,QTableWidgetItem,QTreeWidget,QTreeWidgetItem,QVBoxLayout,QWidget)
from qgis.core import (Qgis,QgsCoordinateReferenceSystem,QgsCoordinateTransform,QgsMessageLog,QgsProject,QgsSettings)
from qgis.gui import QgsDockWidget

from .. import andamento
from .. import model as model_rules
from .. import painel as base
from .. import provider as versioning
from ..client import ServiceError,refusal_message
from . import atividade as activity_rules
from . import mapa,nucleo

LOG_TAG=versioning.LOG_TAG
GEOMETRY=versioning.GEOMETRY_KEY
ROLE=Qt.ItemDataRole.UserRole
# O valor guardado da célula do Resultado (o código, o número ou o texto), que a edição
# mostra; a célula mostra o rótulo (o do domínio, "rótulo (código)").
CODE=Qt.ItemDataRole.UserRole+1
AUTO_ADVANCE_KEY='dsgversioning/conflitos/avanco_automatico'
ACCEPTED=QDialog.DialogCode.Accepted
REJECTED=QDialog.DialogCode.Rejected
FIELD,RESULT,MINE,THEIRS,BASE=range(5)
SIDE_COLUMNS={'mine':MINE,'theirs':THEIRS,'base':BASE}
SOURCE_TEXTS={'mine':'a minha edição','theirs':'a outra edição','base':'o original','edit':'o valor digitado'}
# Fase 4: o lado com a geometria como foi gravada, numa revisão anterior do modelo (`geometry_as_recorded`).
RECORDED_NAMES={'mine':'minha edição','theirs':'outra edição','base':'original'}
RECORDED_CELL=' (como foi gravada; não cabe na classe)'
RECORDED_CELL_DEPRECATION=' (como foi gravada; a depreciação a descarta: refaça nas sucessoras)'
RESULT_BACKGROUND=(226,244,230); TYPED_BACKGROUND=(232,244,255); SOURCE_BACKGROUND=(205,232,213)
DOCK_WIDTH=660
READ_ONLY=('Sessão aberta só para ver: as decisões ficam com o operador. Navegue, filtre e compare no mapa; '
           'nada é gravado daqui.')
DECIDED=('Este item já foi decidido. Use "Mudar decisão" para refazer a escolha enquanto a sessão não for aplicada.')
PANEL_ONLY='Este tipo de conflito se decide pelos botões do painel acima da grade.'


def plural(count,one,many):
    return str(count)+' '+(one if count==1 else many)


def read_auto_advance():
    value=QgsSettings().value(AUTO_ADVANCE_KEY,True)
    if isinstance(value,str): return value.strip().lower() not in ('false','0','não','nao','no')
    return bool(value)


def final_action(retryLabel,integration=None):
    """O nome do botão final, o do que a sessão pede: "Finalizar" quando a tela veio do
    Finalizar, "Atualizar com o lote" ("com a base" na integração do lote) quando veio da
    atualização; None sem botão (a sessão de merge reaberta, que se aplica no Finalizar).
    Aceita o rótulo antigo que o controlador passa ("Finalizar de novo", "Atualizar de novo")."""
    text=str(retryLabel or '').strip()
    if not text: return None
    low=text.lower()
    if low.startswith('finalizar'): return 'Finalizar'
    if low.startswith('atualizar'):
        if 'base' in low: return 'Atualizar com a base'
        if 'lote' in low: return 'Atualizar com o lote'
        integration=andamento.is_integration() if integration is None else integration
        return andamento.pull_button_text({'papel':andamento.INTEGRATION_ROLE} if integration else {})
    return text


def final_hint(action):
    """O que fazer com zero pendente, com o mesmo nome do botão final."""
    if action=='Finalizar':
        return 'clique em "Finalizar" para finalizar a atividade com as decisões.'
    if action:
        return 'clique em "'+action+'" para aplicar as decisões.'
    return 'finalize a atividade para aplicar as decisões.'


def batch_resolution(item,item_sides,side):
    """(resultado, exclui, decisão, resumo) de "Aplicar aos filtrados" num item: o lado
    `side` ('mine' ou 'theirs') nos campos em conflito, e o resto como o merge compôs.
    Inclusão, exclusão e conflito da feição inteira levam o lado inteiro."""
    mine,theirs=item_sides
    chosen=item.get(mine if side=='mine' else theirs)
    if chosen is None: return None,True,side,'exclusão da feição'
    whole=(item.get('base') is None or item.get(mine) is None or item.get(theirs) is None or
           nucleo.item_kind(item) in ('inclusao','exclusao','selecao') or
           any(c.get('field') in (nucleo.FEATURE,nucleo.EXISTENCE) for c in item.get('conflicts') or []))
    if whole: return chosen,False,side,base.CHOICE_NAMES[side]+': feição inteira'
    choices={field:side for field in nucleo.conflict_fields(item)}
    return base.compose(item,item_sides,choices,{},False)


class ConflictTree(QTreeWidget):
    """Árvore classe > tipo > feição. Guarda o jeito da tabela antiga: `selectRow(n)`,
    `currentRow()` e `rowCount()` contam as feições na ordem mostrada."""
    def leaves(self):
        out=[]
        def walk(node):
            for index in range(node.childCount()):
                child=node.child(index)
                if child.data(0,ROLE) is not None: out.append(child)
                else: walk(child)
        walk(self.invisibleRootItem())
        return out

    def rowCount(self):
        return len(self.leaves())

    def currentRow(self):
        current=self.currentItem()
        if current is None or current.data(0,ROLE) is None: return -1
        wanted=current.data(0,ROLE)
        return next((row for row,leaf in enumerate(self.leaves()) if leaf.data(0,ROLE)==wanted),-1)

    def selectRow(self,row):
        leaves=self.leaves()
        if 0<=row<len(leaves): self.setCurrentItem(leaves[row])


class ResultDelegate(QStyledItemDelegate):
    """A célula do Resultado se edita pelo valor guardado (o código do domínio, o número ou
    o texto, no papel `CODE`) e mostra o rótulo; o que se digita volta ao papel `CODE`."""
    def setEditorData(self,editor,index):
        value=index.data(CODE)
        try: editor.setText('' if value is None else str(value))
        except AttributeError: super().setEditorData(editor,index)

    def setModelData(self,editor,model,index):
        try: text=editor.text()
        except AttributeError: return super().setModelData(editor,model,index)
        model.setData(index,text,CODE)


# O resultado relido de uma decisão (`result_kind` do serviço, `sync_ops.rs`) que não é um lado.
RESULT_KINDS={'both':'As duas (identidade nova)','absent':'Exclusão','state':'Resultado editado'}


def decision_choice(decision,item_sides=None,labels=None):
    """A escolha relida de uma decisão em palavras do operador. O serviço diz o lado em
    `result_kind` (`ours`, `theirs`, `both`, `absent`, `state`), na orientação da SESSÃO: no
    MERGE `ours` é o LOTE (o destino) e a atividade é `theirs`; no pull, o contrário.
    `item_sides` é (meu, deles) da sessão (`painel.sides`). O `outcome` (como a decisão foi
    tomada) só vale sem o `result_kind`."""
    decision=decision if isinstance(decision,dict) else {}
    labels=labels or {'mine':'Minha edição','theirs':'Outra edição'}
    kind=decision.get('result_kind')
    mine,theirs=tuple(item_sides) if item_sides else ('theirs','ours')
    if kind and kind==mine: return labels.get('mine','Minha edição')
    if kind and kind==theirs: return labels.get('theirs','Outra edição')
    if kind in RESULT_KINDS: return RESULT_KINDS[kind]
    return str(decision.get('outcome') or decision.get('choice') or kind or '')


class DecisionsDialog(QDialog):
    """Histórico de decisões de um item (append-only no serviço), com as datas em Brasília."""
    def __init__(self,parent,title,rows,item_sides=None,labels=None):
        super().__init__(parent)
        self.setWindowTitle('Histórico de decisões · '+title); self.setObjectName('dsgDecisionsDialog'); self.resize(820,320)
        layout=QVBoxLayout(self)
        self.table=QTableWidget(len(rows),5); self.table.setObjectName('decisionRows')
        self.table.setHorizontalHeaderLabels(['Quando (Brasília)','Quem','Escolha','Justificativa','Identificador novo'])
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        for row,decision in enumerate(rows):
            renumbered=decision.get('renumbered') or {}
            outcome=decision_choice(decision,item_sides,labels)
            cells=(nucleo.brasilia_full(decision.get('at')) or str(decision.get('at') or ''),
                   decision.get('nome') or decision.get('actor') or '',str(outcome),decision.get('reason') or '',
                   (str(renumbered.get('from'))+' → '+str(renumbered.get('to'))) if renumbered else '')
            for column,text in enumerate(cells):
                cell=QTableWidgetItem(str(text)); cell.setToolTip(str(text)); self.table.setItem(row,column,cell)
        self.table.horizontalHeader().setStretchLastSection(True); layout.addWidget(self.table)
        buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Close); buttons.rejected.connect(self.reject); layout.addWidget(buttons)


class ConflictDialog(QgsDockWidget):
    """Conflitos de uma sessão (finalização da atividade, integração ou atualização com o
    lote), num painel encaixado à direita do mapa principal.

    O botão final ("Finalizar" ou "Atualizar com o lote", `final_action`) relê a sessão e
    só aceita (`accepted`, `finished(Accepted)`) com zero pendente: quem abriu chama a rota
    outra vez. Fechar (`rejected`) mantém a atividade em execução. `somenteLeitura` abre só
    para ver. `atividade` (opcional, `atividade.ActivityContext`) dá o id, o lote e a UT
    para o mapa principal; sem ele, a moldura vem da camada 'moldura' do projeto."""
    finished=pyqtSignal(int)
    accepted=pyqtSignal()
    rejected=pyqtSignal()
    _current=None

    def __init__(self,parent,resolver,payload=None,retryLabel='Finalizar de novo',iface=None,somenteLeitura=False,atividade=None):
        super().__init__(parent if isinstance(parent,QMainWindow) else None)
        self.owner=parent
        self.resolver=resolver; self.payload=payload; self.iface=iface or self._iface(); self.somenteLeitura=bool(somenteLeitura)
        self.items=[]; self.counts={}; self.truncated=False; self.pending=None; self.total=0; self.numbers={}
        self.rows=[]; self.sources={}; self.shown=None; self.unlocked=set(); self.overrides={}; self.row_differs=[]
        self.locked=False; self.filling=False; self.reason_stub=''
        self.map_edit=None; self.cursor_key=None; self.extra=[]; self.successors=[]; self.special_buttons={}
        self.labels={'mine':'Minha edição','theirs':'Outra edição','base':'Original'}; self.last_batch=None; self.problems_found=[]
        self.code=None; self.finishing=False; self.changed_answer=None
        self.context=self._context(atividade)
        self.parent_name='base' if self.context.integration else 'lote'
        self.action=final_action(retryLabel,self.context.integration)
        pull=False
        try: pull=resolver.mode()=='pull'
        except (ServiceError,ValueError,AttributeError) as error:
            QgsMessageLog.logMessage('Modo da sessão não lido: '+str(error),LOG_TAG,Qgis.MessageLevel.Warning)
        session=str(getattr(resolver,'session','') or '')
        self.setWindowTitle(('Conflitos da atualização com o '+self.parent_name if pull else 'Conflitos da integração')+
                            ' · sessão '+nucleo.short_id(session)+(' · só para ver' if self.somenteLeitura else ''))
        self.setToolTip('Sessão '+session)
        self.setObjectName('dsgConflictDialog')
        self.setAllowedAreas(Qt.DockWidgetArea.RightDockWidgetArea|Qt.DockWidgetArea.LeftDockWidgetArea)
        self.setMinimumWidth(440)

        main=QWidget(); main.setObjectName('conflictPanel'); layout=QVBoxLayout(main); layout.setContentsMargins(6,6,6,6)
        self.setWidget(main)
        self._build_top(layout,pull)
        scroll=QScrollArea(); scroll.setObjectName('conflictScroll'); scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame); layout.addWidget(scroll,1)
        body=QWidget(); scroll.setWidget(body); box=QVBoxLayout(body); box.setContentsMargins(0,0,0,0)
        splitter=QSplitter(Qt.Orientation.Vertical); splitter.setObjectName('conflictSplitter'); splitter.setChildrenCollapsible(False)
        box.addWidget(splitter,1)
        splitter.addWidget(self._build_list())
        splitter.addWidget(self._build_item())
        splitter.addWidget(self._build_map())
        splitter.setSizes([130,340,270])
        self._build_bottom(layout)
        self.mode_changed()

        self.shortcuts={}
        for key,callback in (('N',self.next_pending),('P',self.previous_pending),('1',lambda:self.choose_focused('mine')),
                             ('2',lambda:self.choose_focused('theirs')),('3',lambda:self.choose_focused('base'))):
            shortcut=QShortcut(QKeySequence(key),self); shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
            shortcut.activated.connect(lambda callback=callback:self.guard(callback)); self.shortcuts[key]=shortcut
        if self.somenteLeitura:
            for widget in (self.reason,self.applyMine,self.applyTheirs,self.reviewed,self.reviewNote,self.editMap,self.delete):
                widget.setEnabled(False)
            for widget in (self.edit,self.deprecation,self.change,self.applyMine,self.applyTheirs)+self.use_buttons():
                widget.setVisible(False)
        self.main_context=mapa.MainMapContext(base._main_canvas(self.iface))
        self.guard(lambda:self.load(initial=True))
        self.show_context()

    # Montagem ----------------------------------------------------------------------

    def _build_top(self,layout,pull):
        intro=QLabel(READ_ONLY if self.somenteLeitura else
                     ('O que você gravou (Minha edição) conflita com o que chegou do '+self.parent_name+'. ' if pull else
                      'O que você gravou (Minha edição) conflita com o que já foi integrado. ')+
                     'Monte o Resultado campo a campo e grave (Enter): 1, 2 e 3 usam a minha, a outra e a original no '
                     'campo em foco; N e P andam entre os pendentes. '+
                     ('"'+self.action+'" liga com zero pendente; ' if self.action else '')+'Fechar mantém a atividade em execução.')
        intro.setWordWrap(True); intro.setObjectName('conflictIntro'); layout.addWidget(intro)
        if self.payload is not None and getattr(self.payload,'message',None):
            message=QLabel(self.payload.message); message.setWordWrap(True); message.setObjectName('conflictMessage'); layout.addWidget(message)
        row=QHBoxLayout(); layout.addLayout(row)
        self.counter=QLabel(); self.counter.setObjectName('conflictCounter')
        bold=QFont(); bold.setBold(True); self.counter.setFont(bold); row.addWidget(self.counter)
        row.addStretch(1)
        self.previousButton=self.button(row,'conflictPrevious','Anterior (P)',lambda:self.previous_pending())
        self.nextButton=self.button(row,'conflictNextPending','Próxima (N)',lambda:self.next_pending())
        row=QHBoxLayout(); layout.addLayout(row)
        self.filterClass=self._filter(row,'conflictFilterClass','Classe')
        self.filterKind=self._filter(row,'conflictFilterKind','Tipo')
        row=QHBoxLayout(); layout.addLayout(row)
        self.filterField=self._filter(row,'conflictFilterField','Campo')
        self.only=QCheckBox('Só pendentes'); self.only.setObjectName('conflictsOnly'); self.only.setChecked(False)
        self.only.toggled.connect(lambda _:self.guard(lambda:self.refresh_tree())); row.addWidget(self.only)
        self.autoAdvance=QCheckBox('Avançar ao gravar'); self.autoAdvance.setObjectName('conflictAutoAdvance')
        self.autoAdvance.setToolTip('Depois de gravar, abre o próximo pendente (fica guardado no seu perfil do QGIS).')
        self.autoAdvance.setChecked(read_auto_advance())
        self.autoAdvance.toggled.connect(lambda checked:QgsSettings().setValue(AUTO_ADVANCE_KEY,bool(checked)))
        row.addWidget(self.autoAdvance)

    def _build_list(self):
        left=QWidget(); box=QVBoxLayout(left); box.setContentsMargins(0,0,0,0)
        self.table=ConflictTree(); self.table.setObjectName('conflictItems'); self.table.setColumnCount(2)
        self.table.setHeaderLabels(['Conflito','Situação'])
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.currentItemChanged.connect(lambda *_:self.selected()); box.addWidget(self.table,1)
        self.summary=QLabel(); self.summary.setObjectName('conflictSummary'); self.summary.setWordWrap(True); box.addWidget(self.summary)
        row=QHBoxLayout(); box.addLayout(row)
        self.applyMine=self.button(row,'conflictApplyMine','Aplicar a minha aos filtrados',lambda:self.apply_filtered('mine'))
        self.applyTheirs=self.button(row,'conflictApplyTheirs','Aplicar a outra aos filtrados',lambda:self.apply_filtered('theirs'))
        left.setMinimumHeight(120)
        return left

    def _build_item(self):
        middle=QWidget(); box=QVBoxLayout(middle); box.setContentsMargins(0,0,0,0)
        self.reasons=QLabel(); self.reasons.setWordWrap(True); self.reasons.setObjectName('conflictReasons')
        self.reasons.setTextFormat(Qt.TextFormat.PlainText); box.addWidget(self.reasons)
        self.special=QFrame(); self.special.setObjectName('conflictSpecial'); self.special.setFrameShape(QFrame.Shape.StyledPanel)
        self.specialLayout=QVBoxLayout(self.special); self.special.setVisible(False); box.addWidget(self.special)
        self.onlyConflicting=QCheckBox('Só o que conflita'); self.onlyConflicting.setObjectName('conflictOnlyConflicting')
        self.onlyConflicting.toggled.connect(lambda _:self.apply_row_filter()); box.addWidget(self.onlyConflicting)
        self.fields=QTableWidget(0,len(base.FIELD_COLUMNS)); self.fields.setObjectName('conflictFields')
        self.fields.setHorizontalHeaderLabels(base.FIELD_COLUMNS)
        self.fields.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.fields.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.fields.setEditTriggers(QAbstractItemView.EditTrigger.DoubleClicked|QAbstractItemView.EditTrigger.EditKeyPressed|
                                    QAbstractItemView.EditTrigger.AnyKeyPressed)
        self.fields.setItemDelegateForColumn(RESULT,ResultDelegate(self.fields))
        self.fields.setWordWrap(True); self.fields.verticalHeader().setVisible(False)
        self.fields.horizontalHeader().setStretchLastSection(True)
        self.fields.horizontalHeader().setDefaultAlignment(Qt.AlignmentFlag.AlignLeft|Qt.AlignmentFlag.AlignVCenter)
        self.fields.itemChanged.connect(self.result_changed)
        self.fields.cellDoubleClicked.connect(lambda row,column:self.guard(lambda:self.cell_used(row,column)))
        # A grade é o centro da decisão: ao menos cinco linhas à vista, nunca espremida pelos botões.
        self.fields.setMinimumHeight(150); box.addWidget(self.fields,1)
        row=QHBoxLayout(); box.addLayout(row)
        row.addWidget(QLabel('Neste campo:'))
        self.useMine=self.button(row,'conflictUseMine','Usar a minha (1)',lambda:self.choose_focused('mine'))
        self.useTheirs=self.button(row,'conflictUseTheirs','Usar a outra (2)',lambda:self.choose_focused('theirs'))
        self.useBase=self.button(row,'conflictUseBase','Começar da original (3)',lambda:self.choose_focused('base'))
        row.addStretch(1)
        row=QHBoxLayout(); box.addLayout(row)
        row.addWidget(QLabel('Em todos os campos:'))
        self.allMine=self.button(row,'conflictAllMine','Usar a minha',lambda:self.use_all('mine'))
        self.allTheirs=self.button(row,'conflictAllTheirs','Usar a outra',lambda:self.use_all('theirs'))
        self.allBase=self.button(row,'conflictAllBase','Começar da original',lambda:self.use_all('base'))
        row.addStretch(1)
        self.delete=QCheckBox('Excluir a feição no resultado'); self.delete.setObjectName('conflictDelete')
        self.delete.toggled.connect(self.delete_toggled); box.addWidget(self.delete)
        row=QHBoxLayout(); box.addLayout(row)
        self.reviewed=QCheckBox('Revisado'); self.reviewed.setObjectName('conflictReviewed')
        self.reviewed.setToolTip('Separa o que você já olhou do que decidiu; a marca e a nota ficam no servidor.')
        self.reviewed.toggled.connect(lambda _:self.guard(self.save_review)); row.addWidget(self.reviewed)
        self.reviewNote=QLineEdit(); self.reviewNote.setObjectName('conflictReviewNote'); self.reviewNote.setPlaceholderText('Nota da revisão')
        self.reviewNote.editingFinished.connect(lambda:self.guard(self.note_changed)); row.addWidget(self.reviewNote,1)
        self.decisionsButton=self.button(row,'conflictDecisions','Histórico de decisões',lambda:self.show_decisions())
        # Sem altura mínima fixa: a do layout (a grade com ao menos 150 px e as linhas de
        # botões) vale, e o divisor nunca encolhe a grade por cima de "Neste campo:" (rodada
        # de ponta a ponta de 2026-12-11); o que não cabe rola.
        self.itemBox=middle
        return middle

    def _build_map(self):
        frame=QFrame(); frame.setObjectName('conflictMapBox'); frame.setFrameShape(QFrame.Shape.StyledPanel)
        box=QVBoxLayout(frame); box.setContentsMargins(6,6,6,6)
        self.legend=QLabel(); self.legend.setWordWrap(True); self.legend.setObjectName('conflictLegend'); box.addWidget(self.legend)
        # "Mudou no lote ao redor" logo abaixo da legenda, acima dos controles: nunca no fim
        # da área de rolagem, onde a captura de 2026-12-11 o mostrou cortado.
        self.contextNotice=QLabel(); self.contextNotice.setObjectName('conflictContextNotice'); self.contextNotice.setWordWrap(True)
        self.contextNotice.setStyleSheet('color: #5c6670;'); self.contextNotice.setTextFormat(Qt.TextFormat.PlainText)
        box.addWidget(self.contextNotice)
        row=QHBoxLayout(); box.addLayout(row)
        self.mode=QComboBox(); self.mode.setObjectName('conflictMode'); self.mode.setAccessibleName('Modo de comparar')
        for key,text in mapa.MODES: self.mode.addItem(text,key)
        self.mode.currentIndexChanged.connect(lambda _:self.mode_changed()); row.addWidget(self.mode)
        self.opacity=QSlider(Qt.Orientation.Horizontal); self.opacity.setObjectName('conflictOpacity')
        self.opacity.setRange(0,100); self.opacity.setValue(50); self.opacity.setToolTip('À esquerda, só a minha; à direita, só a outra.')
        self.opacity.valueChanged.connect(lambda value:self.preview.set_opacity(value)); row.addWidget(self.opacity,1)
        self.swipe=QSlider(Qt.Orientation.Horizontal); self.swipe.setObjectName('conflictSwipe'); self.swipe.setRange(0,100)
        self.swipe.setValue(50); self.swipe.setToolTip('Posição da cortina no mapa principal (também se arrasta na lupa).')
        self.swipe.valueChanged.connect(lambda value:self.preview.set_swipe(value/100.0)); row.addWidget(self.swipe,1)
        self.vertexPair=QComboBox(); self.vertexPair.setObjectName('conflictVertexPair')
        for first,second,text in mapa.VERTEX_PAIRS: self.vertexPair.addItem(text,(first,second))
        self.vertexPair.currentIndexChanged.connect(lambda _:self.preview.set_pair(*self.vertexPair.currentData()))
        row.addWidget(self.vertexPair)
        row=QHBoxLayout(); box.addLayout(row)
        self.arrows=QCheckBox('Setas de sentido'); self.arrows.setObjectName('conflictArrows')
        self.arrows.toggled.connect(lambda on:self.preview.set_arrows(on)); row.addWidget(self.arrows)
        self.mirror=QCheckBox('No mapa principal'); self.mirror.setObjectName('conflictMirror')
        self.mirror.setToolTip('As versões do item no mapa principal, que acompanha o item escolhido na lista.')
        row.addWidget(self.mirror)
        self.lupa=QCheckBox('Lupa'); self.lupa.setObjectName('conflictLupa')
        self.lupa.setToolTip('Um mapa pequeno aqui no painel, só com o item, sem tirar o mapa principal da UT.')
        row.addWidget(self.lupa); row.addStretch(1)
        self.preview=base.ConflictPreview(frame,self.iface); box.addWidget(self.preview.canvas,1)
        self.preview.canvas.setMinimumHeight(180); self.preview.canvas.setVisible(False)
        self.lupa.toggled.connect(self.lupa_toggled)
        self.mirror.setChecked(self.preview.mirror is not None); self.mirror.setEnabled(self.preview.mirror is not None)
        self.mirror.toggled.connect(lambda on:self.preview.set_mirror(on))
        row=QHBoxLayout(); box.addLayout(row)
        self.zoomButton=self.button(row,'conflictZoom','Aproximar do item',lambda:self.zoom_item())
        self.frameButton=self.button(row,'conflictFrame','Ver a UT',lambda:self.zoom_frame())
        self.editMap=self.button(row,'conflictEditMap','Editar no mapa',lambda:self.edit_on_map())
        self.mapUse=self.button(row,'conflictPanelMapUse','Usar esta geometria',lambda:self.finish_map_edit(True))
        self.mapCancel=self.button(row,'conflictPanelMapCancel','Cancelar a edição',lambda:self.finish_map_edit(False))
        self.mapUse.setVisible(False); self.mapCancel.setVisible(False)
        row.addStretch(1)
        self.problems=QLabel(); self.problems.setObjectName('conflictProblems'); self.problems.setWordWrap(True)
        self.problems.setStyleSheet('color: #a23434;'); self.problems.setTextFormat(Qt.TextFormat.PlainText); self.problems.hide()
        box.addWidget(self.problems)
        # A sobra vai para baixo (a lupa, quando ligada, tem fator próprio): a legenda e a
        # linha de "Mudou no lote ao redor" não se esticam e empurram os controles para fora.
        box.addStretch(1)
        # A legenda, a linha de "Mudou no lote ao redor" e os controles sem corte: a altura
        # mínima é a do layout, nunca uma fixa menor que ele.
        self.mapBox=frame
        return frame

    def _build_bottom(self,layout):
        row=QHBoxLayout(); layout.addLayout(row)
        row.addWidget(QLabel('Justificativa'))
        self.reason=QLineEdit(); self.reason.setObjectName('conflictReason'); self.reason.setAccessibleName('Justificativa')
        self.reason.setPlaceholderText('Vem pela escolha; complete-a ao descartar a edição do outro ou com valor digitado')
        row.addWidget(self.reason,1)
        row=QHBoxLayout(); layout.addLayout(row)
        self.edit=self.button(row,'resolveEdit','Gravar o resultado',lambda:self.decide_composed())
        self.deprecation=self.button(row,'resolveDeprecation','Aceitar a depreciação',lambda:self.decide('absent'))
        self.deprecation.setVisible(False)
        self.change=self.button(row,'resolveChange','Mudar decisão',lambda:self.change_decision())
        self.change.setVisible(False)
        row.addStretch(1)
        self.notice=QLabel(); self.notice.setWordWrap(True); self.notice.setObjectName('conflictNotice'); layout.addWidget(self.notice)
        row=QHBoxLayout(); layout.addLayout(row); row.addStretch(1)
        self.retry=self.button(row,'conflictRetry',self.action or 'Repetir',self.accept)
        self.retry.setVisible(bool(self.action) and not self.somenteLeitura)
        self.closeButton=self.button(row,'conflictClose','Fechar',self.reject)

    def use_buttons(self):
        return (self.useMine,self.useTheirs,self.useBase,self.allMine,self.allTheirs,self.allBase)

    # Infra -------------------------------------------------------------------------

    def _filter(self,layout,name,label):
        layout.addWidget(QLabel(label))
        combo=QComboBox(); combo.setObjectName(name); combo.setAccessibleName('Filtro: '+label); combo.addItem('Todos',None)
        combo.setMinimumWidth(110)
        combo.currentIndexChanged.connect(lambda _:self.guard(lambda:self.refresh_tree()))
        layout.addWidget(combo,1); return combo

    def button(self,layout,name,text,callback):
        button=QPushButton(text); button.setObjectName(name); button.setAutoDefault(False); button.setDefault(False)
        button.clicked.connect(lambda _=False:self.guard(callback))
        layout.addWidget(button); return button

    def guard(self,callback):
        try: return base._busy(callback)
        except Exception as error:
            self.message(model_rules.refusal_text(error.violations,'\n') if getattr(error,'violations',None) else refusal_message(error),True)

    def message(self,text,error=False):
        self.notice.setText(text); self.notice.setStyleSheet('color: #a23434;' if error else 'color: #176e69;')

    def refuse_read_only(self):
        if self.somenteLeitura: raise ValueError(READ_ONLY)

    def _context(self,atividade):
        if isinstance(atividade,activity_rules.ActivityContext): return atividade
        if isinstance(atividade,dict): return activity_rules.ActivityContext.from_package(atividade)
        return activity_rules.ActivityContext.discover(self.resolver)

    # Abrir e fechar (sinais) ------------------------------------------------------------

    def _main_window(self):
        if isinstance(self.owner,QMainWindow): return self.owner
        try:
            window=self.iface.mainWindow() if self.iface is not None else None
        except Exception:
            window=None
        return window if isinstance(window,QMainWindow) else None

    def open(self):
        """Mostra o painel encaixado à direita do mapa principal, sem esperar; o fim vem por
        `finished`, `accepted` e `rejected`. Um painel por vez: o anterior fecha sem aceitar."""
        current=ConflictDialog._current() if ConflictDialog._current is not None else None
        if current is not None and current is not self and current.code is None:
            current.reject()
        ConflictDialog._current=weakref.ref(self)
        window=self._main_window()
        if window is not None:
            window.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea,self)
            self.setFloating(False)
            try: window.resizeDocks([self],[DOCK_WIDTH],Qt.Orientation.Horizontal)
            except Exception: pass
        else:
            self.setFloating(True); base._fit(self,DOCK_WIDTH,880)
        self.show(); self.raise_()
        return self

    def exec(self):
        """Para quem ainda espera a resposta (o controlador do Finalizar e o SAP Gerente):
        abre o painel e espera o `finished` num laço de eventos local. Não é modal: o mapa
        principal e as ferramentas do QGIS seguem usáveis enquanto o painel está aberto."""
        self.open()
        if self.code is None:
            loop=QEventLoop(); self.finished.connect(loop.quit); loop.exec()
        return self.code if self.code is not None else REJECTED

    def result(self):
        return (self.code or REJECTED).value

    def is_open(self):
        return self.code is None and not self.finishing

    def accept(self):
        """O botão final: relê a sessão no servidor e só aceita com zero pendente (e a lista
        inteira lida); com pendente, diz quantos e não fecha. Devolve True quando aceitou."""
        if self.somenteLeitura or not self.action:
            self.message(READ_ONLY if self.somenteLeitura else 'Esta sessão se aplica ao finalizar a atividade.',True)
            return False
        read=self.guard(lambda:self.load(keep=nucleo.item_key(self.shown) if self.shown is not None else None) or True)
        pending=self.pending or 0
        if not read or pending>0 or self.truncated:
            if read:
                self.message('Ainda há '+plural(pending,'conflito pendente','conflitos pendentes')+': "'+self.action+
                             '" só segue com zero pendente.' if pending else
                             'A sessão passa do teto da lista: resolva pelo servidor antes de "'+self.action+'".',True)
            return False
        self.done(ACCEPTED)
        return True

    def reject(self):
        self.done(REJECTED)

    def done(self,code):
        if self.finishing or self.code is not None: return
        self.finishing=True
        code=ACCEPTED if code in (ACCEPTED,ACCEPTED.value) else REJECTED
        if self.map_edit is not None: self.finish_map_edit(False)
        for cleanup in (self.preview.remove,self.main_context.remove):
            try: cleanup()
            except Exception as error:
                QgsMessageLog.logMessage('Painel de conflito: limpeza do mapa incompleta: '+str(error),LOG_TAG,Qgis.MessageLevel.Info)
        self.code=code
        self.hide()
        window=self._main_window()
        if window is not None:
            try: window.removeDockWidget(self)
            except RuntimeError: pass
        if ConflictDialog._current is not None and ConflictDialog._current() is self: ConflictDialog._current=None
        self.finished.emit(code.value)
        (self.accepted if code==ACCEPTED else self.rejected).emit()

    def fit_heights(self):
        """A altura mínima das seções do divisor pela LARGURA de agora: os textos que quebram
        linha (o motivo do item, a legenda, "Mudou no lote ao redor") crescem com a largura
        estreita, e o divisor só conhece a altura mínima sem quebra; com ela, a grade subia
        por cima de "Neste campo:" (rodada de ponta a ponta de 2026-12-11). O que não cabe rola."""
        for box in (getattr(self,'itemBox',None),getattr(self,'mapBox',None)):
            if box is None or box.layout() is None: continue
            layout=box.layout(); width=max(box.width(),box.minimumSizeHint().width(),1)
            need=layout.totalMinimumSize().height()
            if layout.hasHeightForWidth():
                # A altura com as quebras na largura de agora, com a grade na altura mínima dela.
                spare=max(self.fields.sizeHint().height()-self.fields.minimumHeight(),0) if box is self.itemBox and self.fields.isVisible() else 0
                need=max(need,layout.totalHeightForWidth(width)-spare)
            if box.minimumHeight()!=need: box.setMinimumHeight(need)

    def resizeEvent(self,event):
        super().resizeEvent(event)
        self.fit_heights()

    def closeEvent(self,event):
        if self.code is None and not self.finishing: self.done(REJECTED)
        super().closeEvent(event)

    def keyPressEvent(self,event):
        if event.key() in (Qt.Key.Key_Return,Qt.Key.Key_Enter) and not event.modifiers()&~Qt.KeyboardModifier.KeypadModifier:
            event.accept(); self.guard(self.record); return
        super().keyPressEvent(event)

    # Contexto no mapa principal ---------------------------------------------------------

    def show_context(self):
        """A moldura da UT, a "Presença no lote" e o que mudou no lote ao redor, no mapa
        principal. Nenhum deles trava a decisão: a falha vira linha discreta ou log."""
        for name,step in (('moldura da UT',self.show_frame),('presença no lote',self.show_presence),
                          ('mudou no lote ao redor',self.show_changed)):
            try: step()
            except Exception as error:
                QgsMessageLog.logMessage('Painel de conflito: '+name+' não desenhada: '+str(error),LOG_TAG,Qgis.MessageLevel.Warning)

    def show_frame(self):
        geometry,crs=self.context.frame_geometry()
        if geometry is None: return None
        return self.main_context.show_frame(geometry,crs)

    def show_presence(self):
        """Atualiza (ou cria) a camada "Presença no lote" quando o lote é conhecido; sem ele, a
        camada que o operador já abriu pelo painel do versionamento fica como está."""
        if self.context.lot_id in (None,''): return mapa.find_presence_layer()
        try: answer=self.resolver.client.lot_presence(self.context.lot_id)
        except Exception as error:
            QgsMessageLog.logMessage('Presença no lote não lida: '+str(error),LOG_TAG,Qgis.MessageLevel.Info)
            return mapa.find_presence_layer()
        layer=mapa.find_presence_layer(); created=layer is None
        layer=mapa.presence_layer(answer,layer)
        if created: QgsProject.instance().addMapLayer(layer)
        return layer

    def show_changed(self):
        """"Mudou no lote ao redor": a rota do SAP (`divergencia/feicoes`) na caixa da UT; o
        antes e o depois de cada mudança vão ao mapa, nunca à lista de decisão. 404, 409 e
        503 viram a linha discreta do painel."""
        if self.context.activity_id in (None,''): return None
        try:
            answer=self.resolver.client.divergence_features(self.context.activity_id,self.context.frame_bbox_4326(),4326,
                                                            activity_rules.CHANGED_LIMIT)
        except Exception as error:
            self.contextNotice.setText(activity_rules.changed_unavailable_text(error))
            self.fit_heights()
            QgsMessageLog.logMessage('Mudou no lote ao redor não lido: '+str(error),LOG_TAG,Qgis.MessageLevel.Info)
            return None
        self.changed_answer=answer
        rows=mapa.changed_rows(answer,{nucleo.item_key(item) for item in self.items})
        self.main_context.show_changed(rows)
        self.contextNotice.setText(activity_rules.changed_summary(answer,rows))
        self.fit_heights()
        return rows

    def conflict_entries(self):
        """Um ponto por item da sessão (em EPSG:4326) para a camada "Conflitos da sessão"."""
        target=QgsCoordinateReferenceSystem('EPSG:4326'); mine,theirs=self.resolver.sides(); out=[]
        for index,item in enumerate(self.items):
            state=next((s for s in (item.get(mine),item.get(theirs),item.get('base'),item.get('result')) if s and s.get('geometry')),None)
            if state is None: continue
            try: geometry=nucleo.geometry_of(state['geometry'])
            except (ValueError,KeyError,TypeError): geometry=None
            if geometry is None or geometry.isEmpty(): continue
            point=geometry.pointOnSurface()
            srid=(self.resolver.spec(item['dataset']) or {}).get('srid')
            source=QgsCoordinateReferenceSystem('EPSG:'+str(int(srid))) if srid else target
            if source.isValid() and source!=target:
                try: point.transform(QgsCoordinateTransform(source,target,QgsProject.instance()))
                except Exception: continue
            out.append({'numero':index+1,'geometry':point,'feicao':nucleo.feature_label(item,(mine,theirs)),
                        'classe':nucleo.class_label(item.get('dataset'),self.resolver.spec(item['dataset'])),
                        'pendente':nucleo.is_pending(item)})
        return out

    def refresh_numbers_layer(self):
        try: return self.main_context.show_conflicts(self.conflict_entries())
        except Exception as error:
            QgsMessageLog.logMessage('Conflitos numerados não desenhados: '+str(error),LOG_TAG,Qgis.MessageLevel.Warning)
            return None

    def zoom_item(self):
        self.preview.zoom()
        if not self.preview.zoom_main(): raise ValueError('O item não tem geometria para aproximar.')

    def zoom_frame(self):
        box=self.main_context.frame_extent()
        canvas=base._main_canvas(self.iface)
        if box is None or canvas is None: raise ValueError('A moldura da UT não está no mapa principal.')
        box.grow(max(box.width(),box.height())*0.05); canvas.setExtent(box); canvas.refresh()

    def lupa_toggled(self,on):
        self.preview.canvas.setVisible(bool(on))
        if on: self.preview.zoom()

    # Carga, filtros e árvore ----------------------------------------------------------

    def load(self,initial=False,keep=None):
        items,counts,truncated=self.resolver.all_items()
        self.items=items; self.counts=counts if isinstance(counts,dict) else {}; self.truncated=truncated
        self.numbers={nucleo.item_key(item):index+1 for index,item in enumerate(items)}
        pending=sum(1 for item in items if nucleo.is_pending(item)); resolved=sum(1 for item in items if item.get('status')=='resolved')
        try: self.pending=int(self.counts.get('conflict',pending))
        except (TypeError,ValueError): self.pending=pending
        try: self.total=self.pending+int(self.counts.get('resolved',resolved))
        except (TypeError,ValueError): self.total=self.pending+resolved
        self.fill_filters()
        target=keep
        if initial:
            cursor=self.resolver.server_cursor()
            if cursor:
                key=(str(cursor['dataset']),str(cursor['id']))
                if any(nucleo.item_key(item)==key and nucleo.is_pending(item) for item in items):
                    target=key; self.cursor_key=key
        self.refresh_tree(target)
        self.update_counter()
        self.refresh_numbers_layer()

    def update_counter(self):
        pending=self.pending or 0
        self.counter.setText(plural(pending,'pendente','pendentes')+' de '+str(self.total))
        self.retry.setEnabled(pending==0 and not self.truncated)
        self.retry.setToolTip('' if pending==0 else 'Resolva os '+plural(pending,'pendente','pendentes')+' antes de "'+
                              str(self.action or 'repetir')+'".')
        if pending==0 and not self.somenteLeitura:
            self.message('Nenhum conflito pendente: '+final_hint(self.action))

    def class_label(self,dataset):
        try: spec=self.resolver.spec(dataset)
        except Exception: spec=None
        return nucleo.class_label(dataset,spec)

    def fill_filters(self):
        options={'class':sorted({str(item.get('dataset')) for item in self.items},key=self.class_label),
                 'kind':[k for k in nucleo.KINDS if any(k in nucleo.item_kinds(item) for item in self.items)],
                 'field':sorted({f for item in self.items for f in nucleo.conflict_fields(item)},key=lambda f:(f==GEOMETRY,f))}
        for combo,key,label in ((self.filterClass,'class',self.class_label),(self.filterKind,'kind',lambda k:nucleo.KINDS[k]),
                                (self.filterField,'field',base.field_label)):
            chosen=combo.currentData()
            combo.blockSignals(True); combo.clear(); combo.addItem('Todos',None)
            for value in options[key]: combo.addItem(label(value),value)
            index=combo.findData(chosen) if chosen is not None else 0
            combo.setCurrentIndex(max(0,index)); combo.blockSignals(False)

    def filtered(self):
        """Índices dos itens que passam nos filtros, na ordem da árvore."""
        dataset=self.filterClass.currentData(); kind=self.filterKind.currentData(); field=self.filterField.currentData()
        return [index for index,item in enumerate(self.items)
                if nucleo.item_matches(item,dataset,kind,field,self.only.isChecked())]

    def refresh_tree(self,target=None):
        if target is None and self.shown is not None: target=nucleo.item_key(self.shown)
        visible=self.filtered()
        groups={}
        for index in visible:
            item=self.items[index]
            groups.setdefault(str(item.get('dataset')),{}).setdefault(nucleo.item_kind(item),[]).append(index)
        def count(indices):
            pending=sum(1 for i in indices if nucleo.is_pending(self.items[i]))
            return ' ('+str(pending)+' de '+str(len(indices))+')'
        try: item_sides=self.resolver.sides()
        except Exception: item_sides=None
        self.table.blockSignals(True); self.table.clear()
        bold=QFont(); bold.setBold(True)
        for dataset in sorted(groups,key=self.class_label):
            kinds=groups[dataset]
            node=QTreeWidgetItem(self.table,[self.class_label(dataset)+count([i for v in kinds.values() for i in v]),''])
            node.setToolTip(0,dataset)
            for kind in [k for k in nucleo.KINDS if k in kinds]:
                kind_node=QTreeWidgetItem(node,[nucleo.KINDS[kind]+count(kinds[kind]),''])
                for index in sorted(kinds[kind]):
                    item=self.items[index]
                    leaf=QTreeWidgetItem(kind_node,[self.item_label(item),nucleo.status_text(item)])
                    leaf.setData(0,ROLE,index)
                    leaf.setToolTip(0,'\n'.join(['Feição '+str(item.get('feature_id'))]+
                                                [base.conflict_text(c) for c in item.get('conflicts') or []]))
                    if nucleo.is_pending(item): leaf.setFont(1,bold)
                    else: leaf.setForeground(1,QColor(23,110,105))
        self.table.expandAll(); self.table.resizeColumnToContents(0)
        self.table.blockSignals(False)
        targets=sum(1 for i in visible if nucleo.is_pending(self.items[i]) and not self.items[i].get('only_absent'))
        self.applyMine.setText('Aplicar a minha aos '+str(targets)); self.applyTheirs.setText('Aplicar a outra aos '+str(targets))
        for button in (self.applyMine,self.applyTheirs): button.setEnabled(targets>0 and not self.somenteLeitura)
        self.summary.setText(plural(len(visible),'feição','feições')+' no filtro; '+plural(self.pending or 0,'pendente','pendentes')+
                             ' na sessão.'+(' A sessão passa de '+str(self.resolver.MAX_ITEMS)+' itens: a lista mostra só os primeiros.'
                                           if self.truncated else ''))
        leaves=self.table.leaves()
        chosen=None
        if target is not None: chosen=next((leaf for leaf in leaves if nucleo.item_key(self.items[leaf.data(0,ROLE)])==tuple(target)),None)
        if chosen is None: chosen=next((leaf for leaf in leaves if nucleo.is_pending(self.items[leaf.data(0,ROLE)])),None)
        if chosen is None and leaves: chosen=leaves[0]
        if chosen is None:
            self.clear_item()
        elif chosen is self.table.currentItem():
            self.selected()
        else:
            self.table.setCurrentItem(chosen)

    def current(self):
        leaf=self.table.currentItem(); index=leaf.data(0,ROLE) if leaf is not None else None
        if index is None or not 0<=index<len(self.items): raise ValueError('Selecione uma feição na lista de conflitos.')
        return self.items[index]

    def select_item(self,dataset,feature_id):
        """Abre na árvore a feição (`dataset`, `feature_id`); False quando ela não está no filtro."""
        key=(str(dataset),str(feature_id))
        for leaf in self.table.leaves():
            if nucleo.item_key(self.items[leaf.data(0,ROLE)])==key:
                if leaf is self.table.currentItem(): self.selected()
                else: self.table.setCurrentItem(leaf)
                return True
        return False

    def selected(self):
        leaf=self.table.currentItem()
        if leaf is None or leaf.data(0,ROLE) is None: return
        item=self.items[leaf.data(0,ROLE)]
        self.guard(lambda:self.show_item(item))
        self.remember_cursor(item)

    def remember_cursor(self,item):
        """Guarda no servidor a posição na fila (a tela reabre nela); falha só vai ao log."""
        if self.somenteLeitura: return
        key=nucleo.item_key(item)
        if key==self.cursor_key: return
        self.cursor_key=key
        try: self.resolver.set_cursor(item)
        except Exception as error:
            QgsMessageLog.logMessage('Posição na fila não gravada: '+str(error),LOG_TAG,Qgis.MessageLevel.Info)

    def step(self,forward=True,from_key=None):
        leaves=self.table.leaves()
        if not leaves: raise ValueError('Nenhuma feição no filtro.')
        keys=[nucleo.item_key(self.items[leaf.data(0,ROLE)]) for leaf in leaves]
        position=keys.index(tuple(from_key)) if from_key is not None and tuple(from_key) in keys else self.table.currentRow()
        order=list(range(len(leaves)))
        order=(order[position+1:]+order[:position+1]) if forward else (list(reversed(order[:position]))+list(reversed(order[position:])))
        for row in order:
            if row==position: continue
            if nucleo.is_pending(self.items[leaves[row].data(0,ROLE)]):
                self.table.setCurrentItem(leaves[row]); return True
        self.message('Nenhum outro conflito pendente'+(' no filtro' if len(self.filtered())<len(self.items) else '')+'.')
        return False

    def next_pending(self,from_key=None):
        return self.step(True,from_key)

    def previous_pending(self):
        return self.step(False)

    # Um item -----------------------------------------------------------------------

    def clear_item(self):
        self.shown=None; self.rows=[]; self.sources={}; self.row_differs=[]; self.extra=[]; self.successors=[]; self.locked=False
        self.fields.blockSignals(True); self.fields.setRowCount(0); self.fields.blockSignals(False)
        self.reasons.clear(); self.preview.clear(); self.show_problems([])
        self.delete.blockSignals(True); self.delete.setChecked(False); self.delete.blockSignals(False)
        self.clear_special()
        self.edit.setVisible(not self.somenteLeitura)
        for button in self.use_buttons(): button.setVisible(not self.somenteLeitura)
        self.deprecation.setVisible(False); self.change.setVisible(False)
        self.fields.setVisible(True); self.delete.setVisible(True); self.onlyConflicting.setVisible(True)

    def item_label(self,item):
        """O rótulo estável do item, o mesmo na lista, no aviso, na camada de edição e no mapa:
        o número da lista e o nome original (`nucleo.feature_label`)."""
        number=self.numbers.get(nucleo.item_key(item))
        return (str(number)+'. ' if number else '')+nucleo.feature_label(item,self.resolver.sides())

    def decided_source(self,item,name):
        """A origem de um campo no resultado GRAVADO do item decidido: o lado que tem o mesmo
        valor (a minha, a outra, o original) ou 'edit' (o valor digitado, a geometria
        redesenhada). Antes, o lado igual dos dois vencia, e a geometria redesenhada voltava
        como a minha na prévia (rodada de ponta a ponta de 2026-12-11)."""
        value=versioning.state_value(item.get('result'),name)
        for side in ('mine','theirs','base'):
            state=self.side_state(side,item)
            if state is not None and versioning.same_value(versioning.state_value(state,name),value): return side
        return 'edit'

    def decided_locked(self,item):
        return item.get('status')=='resolved' and nucleo.item_key(item) not in self.unlocked

    def show_item(self,item,zoom=True):
        # Item grande: as geometrias que a página adiou, lidas agora (teto de vértices).
        hydrate=getattr(self.resolver,'hydrate',None)
        if callable(hydrate): hydrate(item)
        self.clear_item(); self.shown=item
        item_sides=self.resolver.sides()
        self.labels=nucleo.side_labels(item,item_sides)
        headers=['Campo','Resultado','Minha edição',nucleo.header_lines(self.labels['theirs']),'Original']
        self.fields.setHorizontalHeaderLabels(headers)
        header=self.fields.horizontalHeaderItem(THEIRS)
        if header is not None: header.setToolTip(self.labels['theirs'])
        kinds=nucleo.item_kinds(item); kind=kinds[0]; absent=bool(item.get('only_absent'))
        decided=self.decided_locked(item); locked=absent or decided or self.somenteLeitura
        self.locked=locked
        lines=[self.item_label(item)+' · '+self.class_label(item.get('dataset')),
               'Tipo: '+', '.join(nucleo.KINDS[k] for k in kinds)]+['Conflito · '+base.conflict_text(c) for c in item.get('conflicts') or []]
        recorded=self.recorded_panel_sides(item)
        deprecation=nucleo.is_deprecation(item)
        if absent and not recorded:
            lines.append('A depreciação não se desfaz por resolução: o único resultado aceito é a feição ausente. '
                         'Refaça a alteração nas feições sucessoras.')
        if recorded:
            # Fase 4: na depreciação, a geometria gravada só se mostra, e a saída é a da depreciação.
            lines.append(nucleo.recorded_text([RECORDED_NAMES[s] for s in recorded],deprecation))
        if item.get('status')=='resolved':
            lines.append('Decidido: o resultado gravado está na coluna "Resultado".'+
                         ('' if self.somenteLeitura else ' "Mudar decisão" refaz a escolha enquanto a sessão não for aplicada.'))
        self.reasons.setText('\n'.join(lines))
        grid=kind not in nucleo.PANEL_KINDS
        self.edit.setVisible(not absent and kind not in ('exclusao','inclusao') and not self.somenteLeitura)
        self.edit.setEnabled(not decided)
        for button in self.use_buttons():
            button.setVisible(grid and not absent and not self.somenteLeitura); button.setEnabled(not locked)
        self.deprecation.setVisible(absent and not self.somenteLeitura); self.deprecation.setEnabled(not decided)
        self.change.setVisible(item.get('status')=='resolved' and not self.somenteLeitura); self.change.setEnabled(decided)
        self.delete.setEnabled(not locked)
        self.fill_fields(item,item_sides,locked)
        self.fields.setVisible(grid); self.delete.setVisible(grid); self.onlyConflicting.setVisible(grid)
        self.build_special(item,kind,locked)
        self.fill_review(item)
        spec=self.resolver.spec(item['dataset']) or {}
        self.editMap.setEnabled(not locked and bool(spec.get('geometry_type')) and not item.get('only_absent') and self.map_edit is None)
        direction=nucleo.direction_protected_class(item['dataset']) or 'sentido' in kinds
        self.arrows.blockSignals(True); self.arrows.setChecked(direction); self.arrows.blockSignals(False)
        self.preview.set_arrows(direction)
        self.update_legend()
        self.update_preview(zoom)
        self.focus_first_conflict()
        self.update_reason_stub()
        self.fit_heights()

    def update_legend(self):
        other=self.labels.get('theirs','Outra edição')
        text=('No mapa principal: minha edição em azul tracejado; '+other.lower()[:1]+other[1:]+' em laranja pontilhado; '
              'resultado em verde contínuo; a moldura da UT em preto tracejado; os conflitos numerados como na lista; '
              'o que mudou no lote ao redor em roxo (o antes em cinza).')
        if self.mode.currentData()=='vertices':
            text+=' Vértices: '+'; '.join(style[1] for style in mapa.VERTEX_STYLES.values())+'.'
        if self.extra: text+=' Sucessoras da linhagem em roxo tracejado.'
        self.legend.setText(text)

    def recorded_panel_sides(self,item=None):
        """Os lados do painel ('mine', 'theirs', 'base') com a geometria como foi gravada (fase 4)."""
        item=item if item is not None else self.shown
        mine,theirs=self.resolver.sides()
        panel={mine:'mine',theirs:'theirs','base':'base'}
        return [panel[s] for s in nucleo.recorded_sides(item) if s in panel]

    def side_state(self,side,item=None):
        item=item if item is not None else self.shown
        if item is None: return None
        mine,theirs=self.resolver.sides()
        return item.get({'mine':mine,'theirs':theirs,'base':'base'}[side])

    def side_code(self,side,name):
        state=self.side_state(side)
        if state is None: return None
        return base.edit_text(versioning.state_value(state,name))

    def fill_fields(self,item,item_sides,locked=False):
        mine,theirs=item_sides
        rules=self.resolver.rules(item['dataset'])
        ours,others,original=item.get(mine),item.get(theirs),item.get('base')
        conflicted={c.get('field') for c in item.get('conflicts') or []}
        key=nucleo.item_key(item)
        recorded=item.get('status')=='resolved' and isinstance(item.get('result'),dict)
        self.rows=base.field_names(item,item_sides)+[GEOMETRY]; self.sources={}; self.row_differs=[]
        gravados=self.recorded_panel_sides(item); deprecation=nucleo.is_deprecation(item)
        bold=QFont(); bold.setBold(True)
        self.filling=True; self.fields.blockSignals(True); self.fields.setRowCount(len(self.rows))
        try:
            for row,name in enumerate(self.rows):
                geometry=name==GEOMETRY
                def shown(state,absent,name=name,geometry=geometry):
                    if state is None: return absent
                    value=versioning.state_value(state,name)
                    return base.geometry_text(value) if geometry else model_rules.shown_value(rules,name,value)
                differs=ours is None or others is None or not versioning.same_value(
                    versioning.state_value(ours,name),versioning.state_value(others,name))
                marked=name in conflicted or ('$feature' in conflicted and differs) or ('$existence' in conflicted and differs)
                self.row_differs.append(differs or marked)
                label=QTableWidgetItem(('Geometria' if geometry else name)+(' (conflito)' if marked else ''))
                label.setFlags(label.flags()&~Qt.ItemFlag.ItemIsEditable)
                if marked: label.setFont(bold)
                if differs: label.setBackground(QColor(*base.DIFFERENT))
                self.fields.setItem(row,FIELD,label)
                for side,state,absent in (('mine',ours,'(feição ausente)'),('theirs',others,'(feição ausente)'),
                                          ('base',original,'(sem original)')):
                    text=shown(state,absent)
                    as_recorded=geometry and side in gravados and state is not None
                    if as_recorded: text+=RECORDED_CELL_DEPRECATION if deprecation else RECORDED_CELL
                    cell=QTableWidgetItem(text)
                    saida=nucleo.RECORDED_DEPRECATION_EXIT if deprecation else nucleo.RECORDED_EXIT
                    cell.setToolTip(text+('' if locked or state is None or as_recorded else '\nDois cliques: usar este valor no resultado.')+
                                    ('\n'+saida if as_recorded else ''))
                    cell.setFlags(cell.flags()&~Qt.ItemFlag.ItemIsEditable)
                    if marked: cell.setFont(bold)
                    self.fields.setItem(row,SIDE_COLUMNS[side],cell)
                if geometry and key in self.overrides: source='edit'
                elif recorded:
                    # O item decidido mostra o que foi GRAVADO, e a prévia segue a geometria gravada.
                    source=self.decided_source(item,name)
                    if geometry and source=='edit': self.overrides[key]=copy.deepcopy(item['result'].get('geometry'))
                else: source=base.default_choice(item,item_sides,name)
                result=QTableWidgetItem()
                if source=='edit' and not geometry:
                    start=item.get('result') if item.get('result') is not None else (ours or others)
                    result.setData(CODE,base.edit_text(versioning.state_value(start,name)))
                self.fields.setItem(row,RESULT,result)
                self.sources[name]=source
                self.render_row(row)
        finally:
            self.fields.blockSignals(False); self.filling=False
        self.size_columns()
        self.apply_row_filter()

    def size_columns(self):
        self.fields.resizeColumnsToContents()
        widths={FIELD:150,RESULT:190,MINE:150,THEIRS:150,BASE:150}
        for column,limit in widths.items(): self.fields.setColumnWidth(column,min(max(self.fields.columnWidth(column),90),limit))
        self.fields.resizeRowsToContents()

    def typed_display(self,item,name,code,rules):
        try: value=base.typed_value(self.resolver.field_spec(item['dataset'],name),name,code)
        except ValueError: return code+' (não confere com o tipo do campo)'
        return model_rules.shown_value(rules,name,value)

    def render_row(self,row):
        """Desenha a célula do Resultado de um campo pela origem (`sources`) e marca, nos lados,
        de onde ele veio."""
        item=self.shown; name=self.rows[row]; source=self.sources[name]; geometry=name==GEOMETRY
        cell=self.fields.item(row,RESULT)
        if cell is None or item is None: return
        blocked=self.fields.blockSignals(True)
        try:
            rules=self.resolver.rules(item['dataset'])
            editable=not self.locked and not geometry and not self.delete.isChecked()
            if geometry:
                if source=='edit':
                    text=base.geometry_text(self.overrides.get(nucleo.item_key(item)))+' (redesenhada)'
                else:
                    state=self.side_state(source)
                    text=base.geometry_text(state.get('geometry')) if state is not None else '(feição ausente)'
            elif source=='edit':
                text=self.typed_display(item,name,str(cell.data(CODE) or ''),rules)
            else:
                state=self.side_state(source)
                value=versioning.state_value(state,name) if state is not None else None
                cell.setData(CODE,base.edit_text(value))
                text=model_rules.shown_value(rules,name,value) if state is not None else '(feição ausente)'
            cell.setText(text)
            cell.setFlags((cell.flags()|Qt.ItemFlag.ItemIsEditable) if editable else (cell.flags()&~Qt.ItemFlag.ItemIsEditable))
            cell.setBackground(QColor(*(TYPED_BACKGROUND if source=='edit' else RESULT_BACKGROUND)))
            font=QFont(); font.setBold(True); cell.setFont(font)
            cell.setToolTip(text+'\nVem de: '+SOURCE_TEXTS[source]+'.'+
                            (' Dois cliques (ou F2) para digitar o valor guardado: o código do domínio, o número ou o texto; '
                             'vazio é sem valor.' if editable else
                             ' A geometria se refaz por "Editar no mapa".' if geometry and not self.locked else ''))
            differs=self.row_differs[row] if row<len(self.row_differs) else False
            for side,column in SIDE_COLUMNS.items():
                side_cell=self.fields.item(row,column)
                if side_cell is None: continue
                chosen=side==source
                side_cell.setBackground(QColor(*(SOURCE_BACKGROUND if chosen else base.DIFFERENT if differs else (255,255,255))))
        finally:
            self.fields.blockSignals(blocked)

    def render_rows(self):
        for row in range(len(self.rows)): self.render_row(row)

    def result_changed(self,cell):
        """O operador digitou no Resultado: o valor que bate com um lado volta a ser dele; o
        resto fica como valor digitado ('edit')."""
        if self.filling or cell is None or cell.column()!=RESULT or self.shown is None: return
        row=cell.row()
        if not 0<=row<len(self.rows) or self.rows[row]==GEOMETRY: return
        name=self.rows[row]; code=str(cell.data(CODE) if cell.data(CODE) is not None else '')
        current=self.sources.get(name); source='edit'
        for side in ([current] if current in SIDE_COLUMNS else [])+['mine','theirs','base']:
            if self.side_code(side,name)==code: source=side; break
        self.sources[name]=source
        self.render_row(row)
        self.after_change()

    def after_change(self):
        self.update_preview(False)
        self.update_reason_stub()
        self.fit_heights()

    def apply_row_filter(self):
        only=self.onlyConflicting.isChecked()
        for row,differs in enumerate(self.row_differs): self.fields.setRowHidden(row,only and not differs)

    def focus_first_conflict(self):
        if not self.rows: return
        row=next((r for r,d in enumerate(self.row_differs) if d),0)
        self.fields.setCurrentCell(row,RESULT)

    def delete_toggled(self,checked):
        self.fields.setEnabled(not checked)
        self.render_rows()
        self.after_change()

    def choices(self):
        """A origem de cada campo do resultado ('mine', 'theirs', 'base' ou 'edit')."""
        return dict(self.sources)

    def result_editable(self,name):
        cell=self.fields.item(self.rows.index(name),RESULT)
        return cell is not None and bool(cell.flags()&Qt.ItemFlag.ItemIsEditable)

    def refuse_locked(self):
        self.refuse_read_only()
        if self.shown is not None and self.decided_locked(self.shown): raise ValueError(DECIDED)
        if self.shown is not None and self.shown.get('only_absent'): raise ValueError(PANEL_ONLY)

    def set_source(self,row,source):
        """Preenche o Resultado de um campo com `source` ('mine', 'theirs' ou 'base')."""
        self.refuse_locked()
        name=self.rows[row]; label=base.field_label(name)
        if source=='base' and (self.shown or {}).get('base') is None:
            raise ValueError(label+': não há original, a feição não existia antes das duas edições.')
        if self.side_state(source) is None:
            raise ValueError(label+': '+{'mine':'a minha','theirs':'a outra','base':'o original'}[source]+
                             ' não está disponível neste campo (o lado excluiu a feição).')
        if name==GEOMETRY and source in self.recorded_panel_sides():
            raise ValueError(label+': a geometria de '+RECORDED_NAMES[source]+' está como foi gravada, numa revisão anterior '
                             'do modelo, e não cabe na classe atual; não se usa como está. '+nucleo.RECORDED_EXIT)
        self.sources[name]=source
        self.render_row(row)
        self.after_change()

    def set_choice(self,name,choice):
        """Põe no resultado do campo `name` ('$geometry' para a geometria) o valor de `choice`
        ('mine', 'theirs' ou 'base'); 'edit' marca o valor atual como digitado (na geometria,
        a redesenhada no mapa)."""
        row=self.rows.index(name)
        if choice=='edit':
            self.refuse_locked()
            if name==GEOMETRY and nucleo.item_key(self.shown) not in self.overrides:
                raise ValueError('A geometria se refaz por "Editar no mapa" (ou "Inverter o resultado").')
            self.sources[name]='edit'; self.render_row(row); self.after_change(); return
        if choice not in SIDE_COLUMNS: raise ValueError(base.field_label(name)+': escolha indisponível.')
        self.set_source(row,choice)

    def set_typed(self,name,text):
        """Digita `text` no Resultado do campo `name` (como o operador, pela célula)."""
        cell=self.fields.item(self.rows.index(name),RESULT)
        if not self.result_editable(name): raise ValueError(base.field_label(name)+': o resultado deste campo não se digita aqui.')
        cell.setData(CODE,str(text))

    def cell_used(self,row,column):
        """Dois cliques na célula de um lado: o valor dela vai ao Resultado."""
        side=next((side for side,c in SIDE_COLUMNS.items() if c==column),None)
        if side is None or self.shown is None or self.somenteLeitura: return
        self.set_source(row,side)

    def choose_focused(self,choice):
        """1, 2 e 3 (e "Neste campo"): a minha, a outra e o original no campo em foco da grade."""
        self.refuse_read_only()
        if self.shown is not None and nucleo.item_kind(self.shown) in nucleo.PANEL_KINDS: raise ValueError(PANEL_ONLY)
        if not self.rows: raise ValueError('Selecione uma feição na lista de conflitos.')
        row=self.fields.currentRow()
        if row<0: row=next((r for r,d in enumerate(self.row_differs) if d),0)
        self.set_source(row,choice)
        following=next((r for r in range(row+1,len(self.rows)) if self.row_differs[r] and not self.fields.isRowHidden(r)),row)
        self.fields.setCurrentCell(following,RESULT)

    def use_all(self,source):
        """"Em todos os campos": o resultado inteiro a partir de um lado (ou do original); ainda
        não grava, o operador confere e grava."""
        self.refuse_locked()
        item=self.current()
        if nucleo.item_kind(item) in nucleo.PANEL_KINDS: raise ValueError(PANEL_ONLY)
        if source=='base' and item.get('base') is None:
            raise ValueError('Não há original: a feição não existia antes das duas edições.')
        if self.side_state(source,item) is None:
            raise ValueError({'mine':'A minha edição','theirs':'A outra edição'}.get(source,'O original')+' excluiu a feição: '
                             'marque "Excluir a feição no resultado" para ficar com a exclusão.')
        for name in self.rows: self.sources[name]=source
        self.render_rows()
        self.after_change()
        self.message('Resultado preenchido com '+SOURCE_TEXTS[source]+' em todos os campos. Confira e grave (Enter).')

    def result_geometry(self,item):
        """A geometria do resultado pela origem da linha da geometria (None com a exclusão)."""
        if self.delete.isChecked() or GEOMETRY not in self.sources: return None
        source=self.sources[GEOMETRY]
        if source=='edit': return self.overrides.get(nucleo.item_key(item))
        return (self.side_state(source,item) or {}).get('geometry')

    def _compose(self,item):
        choices=self.choices(); typed={}
        for row,name in enumerate(self.rows):
            if choices.get(name)!='edit': continue
            if name==GEOMETRY:
                typed[GEOMETRY]=self.overrides.get(nucleo.item_key(item)); continue
            code=self.fields.item(row,RESULT).data(CODE)
            typed[name]=base.typed_value(self.resolver.field_spec(item['dataset'],name),name,'' if code is None else str(code))
        return base.compose(item,self.resolver.sides(),choices,typed,self.delete.isChecked(),[n for n in self.rows if n!=GEOMETRY])

    def composition(self):
        """(resultado, exclui, decisão, resumo) do item mostrado, pelo Resultado da grade."""
        item=self.current()
        if self.shown is None or nucleo.item_key(self.shown)!=nucleo.item_key(item): self.show_item(item)
        return self._compose(item)

    def update_preview(self,zoom=True):
        item=self.shown
        if item is None: return
        mine,theirs=self.resolver.sides()
        states={'mine':(item.get(mine) or {}).get('geometry'),'theirs':(item.get(theirs) or {}).get('geometry'),
                'base':(item.get('base') or {}).get('geometry'),'result':self.result_geometry(item)}
        spec=self.resolver.spec(item['dataset']) or {}
        drawn=self.preview.show(states,spec.get('srid'),spec.get('z'),zoom,self.extra)
        if zoom and self.mirror.isChecked(): self.preview.zoom_main()
        return drawn

    def mode_changed(self):
        mode=self.mode.currentData() or 'overlay'
        self.preview.set_mode(mode)
        self.opacity.setVisible(mode=='overlay'); self.swipe.setVisible(mode=='swipe'); self.vertexPair.setVisible(mode=='vertices')
        if mode=='swipe' and self.preview.view.tool is not None:
            # A linha arrastada na lupa acompanha o controle (e o mapa principal).
            self.preview.view.tool.moved=lambda fraction:self.swipe.setValue(int(round(fraction*100)))
        if self.shown is not None: self.update_legend()

    def show_problems(self,problems):
        self.problems_found=list(problems or [])
        if self.problems_found:
            self.problems.setText('Não grava enquanto houver:\n- '+'\n- '.join(self.problems_found)); self.problems.show()
        else:
            self.problems.clear(); self.problems.hide()

    def check_model(self,item,result):
        rules=self.resolver.rules(item['dataset'])
        if rules is None or result is None: return
        from .. import values
        found=rules.check(item['feature_id'],{name:values.plain(value) for name,value in (result.get('properties') or {}).items()})
        if found: raise ValueError(model_rules.refusal_text(found,'\n'))

    # Justificativa pré-preenchida ---------------------------------------------------------

    def stub_parts(self):
        parts=[]
        for row,name in enumerate(self.rows):
            if row>=len(self.row_differs) or not self.row_differs[row]: continue
            source=self.sources.get(name); label=base.field_label(name)
            if source=='edit':
                parts.append('geometria redesenhada no mapa' if name==GEOMETRY else label+' = '+self.fields.item(row,RESULT).text()[:60])
            elif source in SIDE_COLUMNS:
                parts.append(label+' '+{'mine':'da minha','theirs':'da outra','base':'do original'}[source])
        return parts

    def update_reason_stub(self):
        """Pré-preenche a justificativa pela escolha do resultado; o que o operador escreveu
        depois do começo sugerido fica, e o texto que ele trocou não é tocado."""
        item=self.shown
        if item is None or self.somenteLeitura or self.locked or nucleo.item_kind(item) in nucleo.PANEL_KINDS: return
        try: _,delete,kind,_=self._compose(item)
        except Exception: return
        differing=[self.sources.get(name) for row,name in enumerate(self.rows) if row<len(self.row_differs) and self.row_differs[row]]
        stub=nucleo.reason_stub(kind,delete,self.stub_parts(),self.parent_name,bool(differing) and all(s=='base' for s in differing))
        old=self.reason_stub; text=self.reason.text()
        if not text.strip() or (old and text.strip()==old.strip()): self.reason.setText(stub)
        elif old and text.startswith(old): self.reason.setText(stub+text[len(old):])
        elif old and text.startswith(old.rstrip()): self.reason.setText(stub.rstrip()+text[len(old.rstrip()):])
        self.reason_stub=stub

    def reason_to_send(self,required):
        """A justificativa como vai ao serviço: o começo sugerido sem complemento conta como
        em branco quando ela é obrigatória (descarta a edição do outro, ou valor digitado)."""
        text=self.reason.text().strip()
        if required and self.reason_stub and not nucleo.reason_completion(text,self.reason_stub): return ''
        return text

    # Painéis próprios -------------------------------------------------------------------

    def clear_special(self):
        while self.specialLayout.count():
            child=self.specialLayout.takeAt(0)
            widget=child.widget()
            if widget is not None: widget.deleteLater()
            elif child.layout() is not None:
                inner=child.layout()
                while inner.count():
                    sub=inner.takeAt(0)
                    if sub.widget() is not None: sub.widget().deleteLater()
        self.special_buttons={}; self.special.setVisible(False)

    def _special(self,text,buttons,locked):
        label=QLabel(text); label.setWordWrap(True); label.setObjectName('conflictSpecialText'); self.specialLayout.addWidget(label)
        row=QHBoxLayout(); self.specialLayout.addLayout(row)
        for key,caption,callback in buttons:
            button=QPushButton(caption); button.setObjectName('conflictSpecial:'+key); button.setAutoDefault(False)
            button.clicked.connect(lambda _=False,callback=callback:self.guard(callback))
            button.setEnabled(not locked and not self.somenteLeitura); button.setVisible(not self.somenteLeitura or key=='successor')
            row.addWidget(button); self.special_buttons[key]=button
        row.addStretch(1)
        self.special.setVisible(True)

    def build_special(self,item,kind,locked):
        mine,theirs=self.resolver.sides(); other=self.labels['theirs']
        if kind=='exclusao':
            who=('Você excluiu a feição; '+other+' a alterou.' if item.get(mine) is None else
                 other+' excluiu a feição; você a alterou.')
            self._special(who+' Escolha o que fica.',[('keep','Manter a feição editada',self.keep_edited),
                                                       ('delete','Aceitar a exclusão',self.accept_deletion),
                                                       ('original','Voltar ao original',self.revert_original)],locked)
        elif kind=='inclusao':
            self._special(nucleo.both_text(item,(mine,theirs)),
                          [('mine','Ficar com a minha',lambda:self.decide('mine')),('theirs','Ficar com a outra',lambda:self.decide('theirs')),
                           ('both','Ficar com as duas',self.decide_both)],locked)
            allowed=getattr(self.resolver,'both_allowed',None)
            if callable(allowed) and not allowed(item):
                self.special_buttons['both'].setEnabled(False)
                self.special_buttons['both'].setToolTip('O servidor não oferece "ficar com as duas" neste item.')
        elif kind=='sentido':
            self._special('As setas mostram o sentido de cada versão. Escolha a geometria na grade, ou inverta o resultado.',
                          [('invert','Inverter o resultado',self.invert_result)],locked)
        elif kind=='linhagem':
            lineage=self.resolver.lineage(item)
            ids=[]
            for event in (lineage or {}).get('successors') or []:
                for member in event.get('successors') or []:
                    identity=member.get('id') if isinstance(member,dict) else member
                    if identity and identity not in ids: ids.append(identity)
            self.successors=ids
            features=self.resolver.features(item['dataset'],ids) if ids else {}
            self.extra=[feature.get('geometry') for feature in features.values() if feature.get('geometry')]
            text=(base.lineage_text(lineage) if lineage is not None else 'Linhagem não lida.')+(
                ' A edição que se perde precisa ser refeita na sucessora: abra-a no mapa principal.' if ids else '')
            self._special(text,[('successor','Abrir sucessora',self.open_successor)],locked=False)
            combo=QComboBox(); combo.setObjectName('conflictSuccessor')
            for identity in ids: combo.addItem(identity,identity)
            self.successorCombo=combo; self.specialLayout.addWidget(combo)
            self.special_buttons['successor'].setEnabled(bool(ids))

    def keep_edited(self):
        item=self.current(); mine,theirs=self.resolver.sides()
        self.decide('mine' if item.get(mine) is not None else 'theirs')

    def accept_deletion(self):
        item=self.current(); mine,theirs=self.resolver.sides()
        self.decide('mine' if item.get(mine) is None else 'theirs')

    def revert_original(self):
        item=self.current()
        if item.get('base') is None: raise ValueError('Não há original: a feição não existia antes das duas edições.')
        result=copy.deepcopy(item['base']); result['id']=item['feature_id']
        self.submit(item,'composed',self.reason.text(),result,False,'volta ao original')

    def decide_both(self,reason=None):
        self.refuse_read_only()
        item=self.current()
        if self.decided_locked(item): raise ValueError(DECIDED)
        answer=self.resolver.resolve(item,'both',self.reason.text() if reason is None else reason)
        self.decided(item,answer)

    def invert_result(self):
        self.refuse_read_only()
        item=self.current()
        geometry=self.result_geometry(item)
        if not geometry: raise ValueError('O resultado não tem geometria para inverter.')
        self.set_override(item,nucleo.reverse_lines(geometry))
        self.message('Sentido do resultado invertido. Grave com a justificativa.')

    def set_override(self,item,geojson):
        key=nucleo.item_key(item); self.overrides[key]=geojson
        if GEOMETRY in self.sources and self.shown is not None and nucleo.item_key(self.shown)==key:
            self.sources[GEOMETRY]='edit'
            self.render_row(self.rows.index(GEOMETRY))
            self.after_change()
        spec=self.resolver.spec(item['dataset']) or {}
        self.show_problems(nucleo.validate_result(item['dataset'],spec,{'geometry':geojson},item.get('base')))

    def open_successor(self,identity=None):
        """Seleciona a sucessora na camada da atividade e aproxima o mapa principal dela."""
        item=self.current()
        identity=identity or (self.successorCombo.currentData() if getattr(self,'successorCombo',None) is not None else None)
        if not identity: raise ValueError('Esta identidade não tem sucessora.')
        found=None
        for layer in base.repo_layers(self.resolver.client.url,self.resolver.home):
            try: dataset=versioning.parse_uri(layer.source())['dataset']
            except ValueError: continue
            if dataset!=item['dataset']: continue
            layer.selectByExpression('"'+versioning.ID_FIELD+'" = \''+str(identity).replace("'","''")+'\'')
            if layer.selectedFeatureCount(): found=layer; break
        if found is None: raise ValueError('A sucessora '+str(identity)+' não está aberta no projeto (camada '+item['dataset']+').')
        canvas=base._main_canvas(self.iface)
        if canvas is not None: canvas.zoomToSelected(found)
        iface=self.iface or self._iface()
        try: iface.setActiveLayer(found)
        except Exception: pass
        self.message('Sucessora '+str(identity)+' selecionada no mapa principal: refaça a edição nela com o painel aberto '
                     '(a sessão continua pendente).')
        return found

    def _iface(self):
        try:
            from qgis.utils import iface
            return iface
        except ImportError:
            return None

    # Revisado e histórico ---------------------------------------------------------------

    def fill_review(self,item):
        review=item.get('review') or {}
        for widget in (self.reviewed,self.reviewNote): widget.blockSignals(True)
        self.reviewed.setChecked(bool(review.get('reviewed'))); self.reviewNote.setText(str(review.get('note') or ''))
        for widget in (self.reviewed,self.reviewNote): widget.blockSignals(False)
        by=review.get('nome') or review.get('by')
        self.reviewed.setToolTip(('Revisado por '+str(by)+(' em '+nucleo.brasilia_full(review.get('at')) if review.get('at') else '')+'.')
                                 if review.get('reviewed') and by else 'Separa o que você já olhou do que decidiu.')

    def save_review(self):
        if self.shown is None: return
        item=self.shown
        try:
            self.refuse_read_only()
            answer=self.resolver.review(item,self.reviewed.isChecked(),self.reviewNote.text())
        except Exception:
            self.fill_review(item)
            raise
        item['review']=answer
        leaf=self.table.currentItem()
        if leaf is not None and leaf.data(0,ROLE) is not None: leaf.setText(1,nucleo.status_text(item))
        self.message('Marcado como revisado.' if answer.get('reviewed') else 'Marca de revisado retirada.')

    def note_changed(self):
        if self.shown is None or not self.reviewed.isChecked() or self.somenteLeitura: return
        if str((self.shown.get('review') or {}).get('note') or '')==self.reviewNote.text().strip(): return
        self.save_review()

    def show_decisions(self,show=True):
        item=self.current()
        rows=self.resolver.decisions(item)
        try: item_sides=self.resolver.sides()
        except Exception: item_sides=None
        dialog=DecisionsDialog(self,str(item['feature_id']),rows,item_sides,self.labels)
        if show: dialog.exec()
        return dialog

    # Editar no mapa -----------------------------------------------------------------------

    def edit_on_map(self):
        """A geometria do resultado numa camada temporária do mapa principal, em edição e com
        snapping; o painel fica aberto, e "Usar esta geometria" (no painel ou na barra de
        mensagens) traz o desenho ao resultado."""
        self.refuse_read_only()
        item=self.current()
        if self.decided_locked(item): raise ValueError(DECIDED)
        if self.map_edit is not None: raise ValueError('Já há uma edição no mapa aberta.')
        spec=self.resolver.spec(item['dataset']) or {}
        if not spec.get('geometry_type'): raise ValueError('A classe não tem geometria.')
        geometry=self.result_geometry(item) or (item.get(self.resolver.sides()[0]) or item.get(self.resolver.sides()[1]) or {}).get('geometry')
        layers=base.repo_layers(self.resolver.client.url,self.resolver.home)
        self.map_edit=mapa.MapEdit(self.iface or self._iface(),spec,geometry,self.item_label(item),layers)
        self.map_edit.finished.connect(self.finish_map_edit)
        self.editMap.setEnabled(False); self.mapUse.setVisible(True); self.mapCancel.setVisible(True)
        self.message('Edite a geometria na camada "'+self.map_edit.layer.name()+'" no mapa principal e clique em "Usar esta '
                     'geometria" (aqui ou na barra de mensagens do QGIS).')
        return self.map_edit

    def finish_map_edit(self,use=True):
        """Traz a geometria editada para o resultado ("Usar esta geometria") ou descarta, e tira a camada temporária."""
        edit=self.map_edit
        if edit is None: return None
        self.map_edit=None
        self.mapUse.setVisible(False); self.mapCancel.setVisible(False)
        self.editMap.setEnabled(self.shown is not None and not self.locked)
        try:
            if use:
                item=self.shown
                geojson=edit.result()
                self.set_override(item,geojson)
                self.message('Geometria redesenhada no resultado (verde). Grave com a justificativa.')
                return geojson
            self.message('Edição no mapa cancelada; o resultado ficou como estava.')
            return None
        except Exception as error:
            self.message(str(error),True)
            return None
        finally:
            edit.close()

    # Decisões ------------------------------------------------------------------------

    def submit(self,item,choice,reason,result=None,delete=False,summary=None):
        """Valida o resultado (geometria, tipo, anéis, sentido) e grava a decisão."""
        self.refuse_read_only()
        if self.decided_locked(item): raise ValueError(DECIDED)
        # Fase 4: o lado gravado numa revisão anterior recusa ANTES da validação do tipo, com a
        # saída ("Editar no mapa"); a frase da validação não diz o que fazer com ele.
        nucleo.refuse_recorded(item,result,delete)
        if result is not None and not delete:
            problems=nucleo.validate_result(item['dataset'],self.resolver.spec(item['dataset']) or {},result,item.get('base'))
            self.show_problems(problems)
            if problems: raise ValueError('O resultado não foi gravado:\n- '+'\n- '.join(problems))
        answer=self.resolver.resolve(item,choice,reason,result,summary)
        self.decided(item,answer)
        return answer

    def decide(self,choice,reason=None,edited=None,ask=True):
        """Grava a decisão do item selecionado. 'mine' e 'theirs' mandam um lado inteiro;
        'edit' com `edited` manda esse estado (None exclui); 'edit' sem ele, pela tela,
        é o Resultado da grade (`decide_composed`). A justificativa vem do campo da tela
        (ou do formulário da depreciação); o começo sugerido sem complemento conta como em
        branco, e em branco `resolution_reason` decide."""
        self.refuse_read_only()
        item=self.current()
        if reason is None and ask: reason=self.reason_to_send(True)
        if item.get('only_absent'):
            why=' '.join(c.get('message') or base.conflict_text(c) for c in item.get('conflicts') or [])
            if self.decided_locked(item): raise ValueError(DECIDED)
            if ask:
                dialog=base.Form(self,'Aceitar a depreciação: '+item['feature_id'],[('reason','Justificativa','multiline',reason or '')])
                note=QLabel(why+' A depreciação não se desfaz por resolução: o único resultado aceito é a feição ausente. '
                            'Refaça a alteração nas feições sucessoras.')
                note.setWordWrap(True); note.setTextFormat(Qt.TextFormat.PlainText); dialog.layout().insertWidget(0,note)
                if dialog.exec()!=QDialog.DialogCode.Accepted: return
                reason=dialog.values()['reason']
            return self.submit(item,choice,reason,None,True)
        if choice=='edit' and edited is None and ask:
            return self.decide_composed(reason)
        if choice=='absent':
            raise ValueError('Só um item contra depreciação se decide por "Aceitar a depreciação".')
        if choice in ('mine','theirs'):
            mine,theirs=self.resolver.sides(); state=item.get(mine if choice=='mine' else theirs)
            return self.submit(item,choice,reason,state,state is None)
        return self.submit(item,choice,reason,edited,edited is None)

    def decide_composed(self,reason=None):
        """Grava o Resultado da grade do item selecionado."""
        self.refuse_read_only()
        item=self.current()
        if item.get('only_absent'): return self.decide('absent',reason)
        result,delete,kind,summary=self.composition()
        if reason is None:
            discards=nucleo.discarded_fields(item,self.resolver.sides(),result,delete)
            reason=self.reason_to_send(kind=='edit' or bool(discards))
        if kind=='edit' and not str(reason or '').strip(): raise ValueError(base.EDIT_REASON_REQUIRED)
        if kind=='edit': self.check_model(item,result)
        return self.submit(item,kind,reason,result,delete,summary)

    def record(self):
        """Enter: grava o que está na tela."""
        self.refuse_read_only()
        item=self.current()
        if nucleo.item_kind(item) in ('exclusao','inclusao'): raise ValueError(PANEL_ONLY)
        if item.get('only_absent'): return self.decide('absent')
        return self.decide_composed()

    def change_decision(self):
        """Libera um item já decidido para nova escolha (o serviço aceita até aplicar a sessão)."""
        self.refuse_read_only()
        item=self.current()
        if item.get('status')!='resolved': raise ValueError('Só um item já decidido muda de decisão.')
        self.unlocked.add(nucleo.item_key(item))
        self.show_item(item,False)
        self.message('Refaça a escolha e grave: a decisão nova fica no histórico junto da anterior.')

    def decided(self,item,answer=None):
        self.reason.clear(); self.reason_stub=''
        key=nucleo.item_key(item); self.unlocked.discard(key); self.overrides.pop(key,None)
        self.load(keep=key)
        advanced=False
        if self.autoAdvance.isChecked() and self.pending:
            leaves=self.table.leaves()
            if any(nucleo.is_pending(self.items[leaf.data(0,ROLE)]) for leaf in leaves):
                advanced=self.next_pending(from_key=key)
        text='Decisão gravada para '+self.item_label(item)+'.'
        renumbered=(answer or {}).get('renumbered') if isinstance(answer,dict) else None
        text+=nucleo.renumbered_text(renumbered,self.resolver.sides(),item['feature_id'])
        if not self.pending: text+=' Nenhum conflito pendente: '+final_hint(self.action)
        else: text+=' Faltam '+plural(self.pending,'pendente','pendentes')+('; aberto o próximo.' if advanced else '.')
        self.message(text)

    # Lote ------------------------------------------------------------------------------

    def apply_filtered(self,side,ask=True,reason=None):
        """"Aplicar a minha (ou a outra) aos filtrados": cada pendente do filtro vira uma
        decisão própria, com a justificativa dada uma vez; para no primeiro erro."""
        self.refuse_read_only()
        item_sides=self.resolver.sides()
        indices=[i for i in self.filtered() if nucleo.is_pending(self.items[i])]
        skipped=[i for i in indices if self.items[i].get('only_absent')]
        targets=[self.items[i] for i in indices if not self.items[i].get('only_absent')]
        if not targets: raise ValueError('Nenhum conflito pendente no filtro para aplicar.')
        plans=[]
        hydrate=getattr(self.resolver,'hydrate',None)
        for item in targets:
            if callable(hydrate): hydrate(item)
            plans.append((item,)+tuple(batch_resolution(item,item_sides,side)))
        discards=any(nucleo.discarded_fields(item,item_sides,result,delete) for item,result,delete,_,_ in plans)
        name='a minha edição' if side=='mine' else 'a outra edição'
        if ask:
            text=('Aplicar '+name+' aos '+plural(len(targets),'conflito pendente','conflitos pendentes')+' do filtro? Cada item '
                  'fica com '+name+' nos campos em conflito (o resto, como o merge compôs) e vira uma decisão própria, que '
                  'ainda pode mudar.'+(' '+plural(len(skipped),'item de depreciação fica','itens de depreciação ficam')+
                                        ' de fora: decida-os um a um.' if skipped else ''))
            if QMessageBox.question(self,'Aplicar aos filtrados',text)!=QMessageBox.StandardButton.Yes: return None
            label='Justificativa para os '+str(len(targets))+(' (obrigatória: o resultado descarta a edição do outro)' if discards else ' (opcional)')
            dialog=base.Form(self,'Aplicar aos filtrados',[('reason',label,'multiline',reason or '')],
                             validate=lambda answer:(nucleo.DISCARD_REASON_REQUIRED+'.') if discards and not answer['reason'].strip() else None)
            if dialog.exec()!=QDialog.DialogCode.Accepted: return None
            reason=dialog.values()['reason']
        if discards and not str(reason or '').strip(): raise ValueError(nucleo.DISCARD_REASON_REQUIRED+'.')
        progress=QProgressDialog('Gravando as decisões...','Parar',0,len(plans),self)
        progress.setObjectName('conflictBatchProgress'); progress.setWindowModality(Qt.WindowModality.WindowModal); progress.setMinimumDuration(0)
        done=0; failed=None; stopped=False
        try:
            for item,result,delete,kind,summary in plans:
                if progress.wasCanceled(): stopped=True; break
                problems=[] if delete else nucleo.validate_result(item['dataset'],self.resolver.spec(item['dataset']) or {},result,item.get('base'))
                if problems: failed=(item,'; '.join(problems)); break
                try:
                    self.resolver.resolve(item,kind,reason,result,summary)
                except Exception as error:
                    failed=(item,refusal_message(error)); break
                done+=1; progress.setValue(done); QApplication.processEvents()
        finally:
            progress.close()
        self.last_batch={'total':len(plans),'done':done,'skipped':len(skipped),'stopped':stopped,
                         'failed':(nucleo.item_key(failed[0]),failed[1]) if failed else None}
        self.load(keep=nucleo.item_key(self.shown) if self.shown is not None else None)
        text='Aplicado a '+str(done)+' de '+str(len(plans))+'.'
        if failed:
            text+=(' Parou em '+str(failed[0]['feature_id'])+' ('+str(failed[0]['dataset'])+'): '+failed[1]+'. '+
                   plural(len(plans)-done-1,'item seguinte não foi enviado','itens seguintes não foram enviados')+'.')
        elif stopped:
            text+=' Parado a pedido; o resto continua pendente.'
        if skipped: text+=' '+plural(len(skipped),'depreciação ficou','depreciações ficaram')+' de fora.'
        self.message(text,bool(failed))
        return self.last_batch
