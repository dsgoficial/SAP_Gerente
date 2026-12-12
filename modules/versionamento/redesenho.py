"""Regras, sem QGIS, do que o salvamento confere antes de enviar (obra do metadado
de qualidade, decisão do chefe da DGEO de 2026-12-12):

1. REDESENHO. O operador apagou uma feição e desenhou outra no mesmo lugar, na
   mesma classe ou em outra, do mesmo tipo geométrico ou de outro. O salvamento
   cruza as apagadas e as inseridas dos buffers de TODAS as camadas do
   repositório e pergunta, numa tela só, com a escolha por par:
   - mesma feição (só na mesma classe): a identidade fica; a inserida vira a
     alteração de geometria da apagada, com os atributos da apagada;
   - mesma coisa do terreno em outra classe (só entre classes): reclassificação
     com linhagem (`lineage/reclassify` do motor);
   - outra coisa: segue como está, a apagada é excluída. O motor não exige
     depreciar uma exclusão comum ("Not the deletion of a wrong record, which
     is a plain save", `lineage_ops.rs`, `deprecate`), então nada se deprecia.
   Sem par, nenhuma tela.

2. "MESMO LUGAR". Cada geometria vira uma PEGADA: ela mesma alargada pela
   tolerância (ponto e linha viram área; o polígono também se alarga, para a
   medida ser simétrica). A pontuação do par:
   - mesma dimensão (ponto e ponto, linha e linha, polígono e polígono): a
     razão entre a área comum e a união das pegadas (IoU); mesmo lugar a
     partir de LIMIAR_MESMA_DIMENSAO;
   - dimensões diferentes (o polígono redesenhado como ponto, a margem dupla
     redesenhada como linha): a fração da pegada da de MENOR dimensão que cai
     dentro da outra; mesmo lugar a partir de LIMIAR_DIMENSAO_DIFERENTE.
   Cada feição entra em um par só: os pares saem da maior pontuação para a
   menor. A apagada que fica sem par porque a desenhada dela já casou com
   outra apagada é uma DISPUTA (duas ou mais apagadas no lugar de uma
   desenhada: uma fusão feita à mão), e o salvamento a recusa em vez de
   excluí-la calada. A conta das áreas é do QGIS (`salvamento.py`); aqui
   ficam a regra, os limiares e o casamento, provados sem QGIS por pegadas
   retangulares.

3. DIVIDIR E FUNDIR NATIVOS do QGIS nas camadas versionadas: corte e fusão só
   pelas ferramentas de linhagem (regra 8 do contrato da obra). O salvamento
   recusa (a) a feição nova que COPIA a identidade de outra (o dividir nativo
   que duplica o `dsg_id`, a cópia e colagem), (b) a DIVISÃO em N partes: uma
   feição que encolheu (ou foi apagada) mais N novas que cabem no que ela
   perdeu e cuja soma refaz a original (o dividir nativo, o "apagar uma e
   desenhar N") e (c) a FUSÃO de N: N excluídas que cabem numa feição que
   cresceu sobre elas (o mesclar nativo com alvo) ou numa feição nova (o
   mesclar sem alvo, o "apagar N e desenhar a união"). As contas somam TODAS
   as partes (até 2026-12-12 eram par a par, e a divisão em três e a fusão de
   três passavam). O dividir do QGIS 4 dá identificador novo às partes (o
   valor padrão do provedor; prova em QGIS real de 2026-12-12): (a) cobre a
   cópia e (b) cobre o identificador novo.

Sem import do QGIS nem do pacote do plugin: este diretório é copiado igual para
o SAP Gerente, e as provas o usam fora do QGIS.
"""
from dataclasses import dataclass,field

DIMENSAO={'Point':0,'MultiPoint':0,'LineString':1,'MultiLineString':1,'Polygon':2,'MultiPolygon':2}
# Tolerância da pegada do redesenho: 0,2 mm na escala 1:25.000 (5 m), o erro de
# graficismo da carta. Em SRC geográfico, convertida pelo metro do grau no
# equador (o par se decide por RAZÃO de áreas, e a distorção é a mesma nas duas).
TOLERANCIA_METROS=5.0
METROS_POR_GRAU=111320.0
LIMIAR_MESMA_DIMENSAO=0.5
LIMIAR_DIMENSAO_DIFERENTE=0.8
# Tolerância da pegada na conferência das ferramentas nativas: pequena, para a
# faixa comum das duas partes ao longo do corte não pesar.
TOLERANCIA_NATIVA_METROS=0.5
# Folgas das contas da divisão e da fusão nativas (frações).
DENTRO=0.9          # a parte nova (ou a excluída) cabe na outra
FORA=0.1            # e quase nada dela fica na original de depois (divisão)
FORA_ANTES=0.5      # a excluída estava, na maior parte, fora da original de antes (fusão)
SOMA=0.1            # a soma das partes refaz a original

OPCAO_MESMA='mesma'
OPCAO_RECLASSIFICAR='reclassificar'
OPCAO_OUTRA='outra'
ROTULO_OPCAO={OPCAO_MESMA:'Mesma feição (mantém a identidade)',
              OPCAO_RECLASSIFICAR:'Mesma coisa em outra classe (reclassificar)',
              OPCAO_OUTRA:'Outra coisa (a apagada é excluída)'}
MOTIVO_PADRAO='Redesenhada em outra classe no salvamento'

TEXTO_IDENTIDADE_COPIADA=('A feição nova copia a identidade (dsg_id {0}) de outra feição da camada. Nas camadas versionadas, '
                          'dividir e copiar uma feição não podem repetir a identidade: use "Dividir feição" no painel do '
                          'versionamento, que registra a linhagem, ou desenhe a feição nova sem copiar o dsg_id.')
TEXTO_DIVISAO_NATIVA=('A edição parte a feição {0} em {1} ({2}). '
                      'Nas camadas versionadas o corte é só pela ferramenta de linhagem: desfaça a divisão e use '
                      '"Dividir feição" no painel do versionamento, que registra de onde vieram as partes.')
TEXTO_FUSAO_NATIVA=('A edição funde {1} {0} ({2}). Nas camadas '
                    'versionadas a fusão é só pela ferramenta de linhagem: desfaça a fusão e use "Fundir feições" no '
                    'painel do versionamento, que registra de onde veio o resultado. Se a excluída era um erro e a '
                    'original só cresceu por acaso, salve a exclusão primeiro e a alteração depois.')
TEXTO_DISPUTA=('A edição apaga {0} e desenha uma feição só no lugar delas ({1}): é uma fusão feita à mão, e a '
               'apagada sem par sairia da base sem linhagem. Nas camadas versionadas a fusão é só pela ferramenta '
               'de linhagem: desfaça e use "Fundir feições" no painel do versionamento (na mesma classe). Se as '
               'apagadas eram erro, salve a exclusão primeiro e o desenho depois.')
TEXTO_SEM_TELA=('Salvamento recusado: há {0} a decidir (feição apagada e outra desenhada no mesmo lugar) e não há '
                'tela para perguntar se é a mesma feição. Nada foi gravado; as edições continuam no buffer. Salve com '
                'o SAP Operador carregado no QGIS, ou salve a exclusão e o desenho em salvamentos separados.')
_EXTENSO={2:'duas',3:'três',4:'quatro',5:'cinco'}


def texto_divisao(identidade,partes,apagada=False):
    """A recusa da divisão nativa: `partes` é quantas feições saem dela (a original que ficou conta)."""
    quantas=_EXTENSO.get(partes,str(partes)+' partes')
    como=('a original foi apagada e as feições novas ocupam o lugar dela' if apagada else
          'a original encolheu e '+('a feição nova ocupa' if partes==2 else 'as feições novas ocupam')+' o que ela perdeu')
    return TEXTO_DIVISAO_NATIVA.format(identidade,quantas,como)


def texto_fusao(destino,excluidas,nova=False):
    """A recusa da fusão nativa: `destino` é a identidade da que cresceu (None na nova), `excluidas` as identidades."""
    excluidas=[str(e) for e in excluidas]
    quais=('a feição '+excluidas[0]) if len(excluidas)==1 else ('as feições '+', '.join(excluidas[:-1])+' e '+excluidas[-1])
    if nova:
        return TEXTO_FUSAO_NATIVA.format('numa feição nova',quais,'as excluídas cabem na feição desenhada e a soma delas a refaz')
    return TEXTO_FUSAO_NATIVA.format('na feição '+str(destino),quais,
                                     'a original cresceu sobre '+('a excluída' if len(excluidas)==1 else 'as excluídas'))


def texto_disputa(disputas):
    """A recusa das disputas de `pares_e_disputas`: [(apagada sem par, par que levou a desenhada)]."""
    apagadas=[]; desenhadas=[]
    for apagada,par in disputas:
        for item in (par.apagada,apagada):
            if item.rotulo not in apagadas: apagadas.append(item.rotulo)
        if par.inserida.rotulo not in desenhadas: desenhadas.append(par.inserida.rotulo)
    return TEXTO_DISPUTA.format(', '.join(apagadas),'desenhada: '+', '.join(desenhadas))


def texto_sem_tela(quantos):
    return TEXTO_SEM_TELA.format(str(quantos)+(' par de redesenho' if quantos==1 else ' pares de redesenho'))


def dimensao(tipo):
    """0 ponto, 1 linha, 2 polígono, None sem geometria (o tipo GeoJSON da classe)."""
    return DIMENSAO.get(str(tipo or ''))


def tolerancia(geografico,metros=TOLERANCIA_METROS):
    """A tolerância nas unidades do SRC da conta (grau no geográfico, metro no projetado)."""
    return float(metros)/METROS_POR_GRAU if geografico else float(metros)


def caixas_tocam(a,b,folga=0.0):
    """As caixas (xmin, ymin, xmax, ymax) se tocam, alargadas pela folga."""
    if a is None or b is None: return False
    return not (a[2]+folga<b[0]-folga or b[2]+folga<a[0]-folga or a[3]+folga<b[1]-folga or b[3]+folga<a[1]-folga)


def pontuacao(dim_a,dim_b,area_a,area_b,area_comum):
    """Quanto as pegadas coincidem, de 0 a 1 (regra 2 do cabeçalho)."""
    area_a=max(float(area_a),0.0); area_b=max(float(area_b),0.0); comum=max(float(area_comum),0.0)
    if dim_a==dim_b:
        uniao=area_a+area_b-comum
        return min(1.0,comum/uniao) if uniao>0 else 0.0
    menor=area_a if dim_a<dim_b else area_b
    return min(1.0,comum/menor) if menor>0 else 0.0


def limiar(dim_a,dim_b):
    return LIMIAR_MESMA_DIMENSAO if dim_a==dim_b else LIMIAR_DIMENSAO_DIFERENTE


def mesmo_lugar(dim_a,dim_b,valor):
    return valor>=limiar(dim_a,dim_b)


@dataclass(eq=False)
class Item:
    """Uma apagada ou uma inserida do buffer. `chave` identifica a feição no buffer
    (camada e fid), `classe` é o dataset, `tipo` o tipo geométrico da classe,
    `caixa` a caixa da geometria no SRC da conta, `rotulo` o texto da tela e
    `dados` o que o chamador quiser levar (a geometria do QGIS, o provedor)."""
    chave: object
    classe: str
    tipo: str
    caixa: tuple
    rotulo: str=''
    dados: object=None
    identidade: str=None

    @property
    def dimensao(self): return dimensao(self.tipo)


@dataclass
class Par:
    apagada: Item
    inserida: Item
    pontuacao: float

    @property
    def mesma_classe(self): return self.apagada.classe==self.inserida.classe


def pares(apagadas,inseridas,medir,folga=0.0):
    """Os pares de redesenho (sem as disputas; ver `pares_e_disputas`)."""
    return pares_e_disputas(apagadas,inseridas,medir,folga)[0]


def pares_e_disputas(apagadas,inseridas,medir,folga=0.0):
    """(pares, disputas) do redesenho. `medir(apagada, inserida)` devolve (área da pegada da
    apagada, da inserida, comum); só se mede o par cujas caixas se tocam (com a
    folga da tolerância). Cada feição em um par só, da maior pontuação para a
    menor; o empate se decide pela ordem das listas, para a tela sair igual.
    `disputas` é [(apagada, par)]: a apagada que estava no mesmo lugar de uma
    desenhada e ficou sem par porque essa desenhada casou com outra apagada (N
    apagadas e uma desenhada: fusão à mão). A desenhada que sobra não é disputa:
    ela só entra como feição nova, sem apagar nada."""
    candidatos=[]
    for i,apagada in enumerate(apagadas):
        if apagada.dimensao is None: continue
        for j,inserida in enumerate(inseridas):
            if inserida.dimensao is None or not caixas_tocam(apagada.caixa,inserida.caixa,folga): continue
            area_a,area_b,comum=medir(apagada,inserida)
            valor=pontuacao(apagada.dimensao,inserida.dimensao,area_a,area_b,comum)
            if mesmo_lugar(apagada.dimensao,inserida.dimensao,valor):
                candidatos.append((-valor,i,j,Par(apagada,inserida,valor)))
    candidatos.sort(key=lambda c:(c[0],c[1],c[2]))
    usadas=set(); usadas_ins={}; saida=[]
    for _,i,j,par in candidatos:
        if i in usadas or j in usadas_ins: continue
        usadas.add(i); usadas_ins[j]=par; saida.append((i,j,par))
    disputas=[]
    for _,i,j,par in candidatos:
        if i in usadas or j not in usadas_ins: continue
        usadas.add(i); disputas.append((i,(par.apagada,usadas_ins[j])))
    saida.sort(key=lambda c:(c[0],c[1]))
    disputas.sort(key=lambda c:c[0])
    return [par for _,_,par in saida],[d for _,d in disputas]


def opcoes(par):
    """As saídas que valem para o par: a identidade só se mantém na mesma classe, e a
    reclassificação só existe entre classes."""
    return (OPCAO_MESMA,OPCAO_OUTRA) if par.mesma_classe else (OPCAO_RECLASSIFICAR,OPCAO_OUTRA)


def sugestao(par):
    """A escolha que a tela traz marcada: a primeira saída do par (o operador troca)."""
    return opcoes(par)[0]


@dataclass
class Plano:
    """O que cada escolha manda fazer: listas de Par por saída."""
    mesma: list=field(default_factory=list)
    reclassificar: list=field(default_factory=list)
    outra: list=field(default_factory=list)


def plano(lista,escolhas):
    """O plano das escolhas (`escolhas[i]` é a saída do par `lista[i]`); ValueError
    quando falta escolha ou a escolha não vale para o par."""
    feito=Plano()
    for indice,par in enumerate(lista):
        escolha=escolhas.get(indice) if isinstance(escolhas,dict) else (escolhas[indice] if indice<len(escolhas) else None)
        if escolha not in opcoes(par):
            raise ValueError('Escolha inválida para o par '+str(indice+1)+' ('+par.apagada.rotulo+' e '+par.inserida.rotulo+'): '+
                             str(escolha)+'.')
        getattr(feito,escolha).append(par)
    return feito


def motivo_reclassificacao(digitado,par):
    """O motivo da reclassificação do redesenho: o digitado ou o padrão, com as classes."""
    texto=str(digitado or '').strip()
    return texto or (MOTIVO_PADRAO+' (de '+par.apagada.classe+' para '+par.inserida.classe+').')


# Dividir e fundir nativos -------------------------------------------------------

def identidades_copiadas(inseridas,existentes):
    """[(chave, identidade)] das inseridas cuja identidade já existe (em `existentes`, as
    vivas da camada) ou se repete entre as inseridas. `inseridas` é [(chave, identidade)];
    identidade vazia não conta (o provedor dá uma nova)."""
    vistas=set(); achadas=[]
    for chave,identidade in inseridas:
        texto=str(identidade or '').strip()
        if not texto: continue
        if texto in existentes or texto in vistas: achadas.append((chave,texto))
        vistas.add(texto)
    return achadas


def partes_da_divisao(partes):
    """As inseridas que contam numa divisão: [(área, na antiga, na nova)] das que cabem na
    original de antes e quase nada deixam na de depois."""
    return [p for p in partes if p[0]>0 and p[1]>=DENTRO*p[0] and p[2]<=FORA*p[0]]


def e_divisao(dim,antiga,nova,partes):
    """Uma feição e as inseridas são uma DIVISÃO em N: `antiga` e `nova` são as áreas
    da original antes e depois (`nova` 0 quando ela foi APAGADA), `partes` é
    [(área da inserida, área dela dentro da antiga, dentro da nova)]. Contam as
    inseridas que cabem na antiga e quase nada deixam na nova; é divisão quando a
    original encolheu (ou sumiu) e a soma dela com TODAS as que contam refaz a de
    antes. A original apagada pede duas ou mais (uma só é o redesenho, que se
    pergunta), e nenhuma delas sozinha pode refazer a original: aí é o redesenho mais
    uma feição desenhada dentro (a ilha no lago), não divisão. Áreas das pegadas
    (tolerância nativa); ponto não se divide."""
    if dim is None or dim<1 or antiga<=0: return False
    contam=partes_da_divisao(partes)
    if len(contam)<(2 if nova<=0 else 1): return False
    if nova<=0 and any(p[0]>=(1-SOMA)*antiga for p in contam): return False
    if nova>=antiga: return False
    return abs(max(nova,0.0)+sum(p[0] for p in contam)-antiga)<=SOMA*antiga


def excluidas_da_fusao(apagadas):
    """As excluídas que contam numa fusão: [(área, na nova, na antiga)] das que cabem na
    feição de depois e estavam, na maior parte, fora da de antes."""
    return [a for a in apagadas if a[0]>0 and a[1]>=DENTRO*a[0] and a[2]<=FORA_ANTES*a[0]]


def e_fusao(dim,antiga,nova,apagadas):
    """Uma feição e as excluídas são uma FUSÃO de N: `antiga` e `nova` são as áreas
    da feição que recebe antes e depois (`antiga` 0 quando ela é NOVA, desenhada ou
    criada pelo mesclar sem alvo), `apagadas` é [(área da excluída, área dela
    dentro da nova, dentro da antiga)]. Contam as excluídas que cabem na nova e
    estavam fora da antiga; é fusão quando a feição cresceu sem passar da soma dela
    com TODAS as que contam. A feição nova pede duas ou mais excluídas (uma só é o
    redesenho, que se pergunta), e nenhuma delas sozinha pode refazer a nova: aí é o
    redesenho de uma mais a exclusão de outra que estava dentro dela (a ilha do lago).
    Ponto não se funde."""
    if dim is None or dim<1 or nova<=0: return False
    contam=excluidas_da_fusao(apagadas)
    if len(contam)<(2 if antiga<=0 else 1): return False
    if antiga<=0 and any(a[0]>=(1-SOMA)*nova for a in contam): return False
    if nova<=antiga: return False
    return nova<=(max(antiga,0.0)+sum(a[0] for a in contam))*(1+SOMA)
