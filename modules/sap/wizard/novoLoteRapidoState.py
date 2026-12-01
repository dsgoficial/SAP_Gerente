# Regras puras do "Novo Lote (rápido)" (sem Qt e sem HTTP, para serem exercitadas fora do QGIS).
import re

STATUS_EM_EXECUCAO = 1

# Padrão de controle de qualidade, como o backend entende (POST /projeto/etapas/padrao).
CQ_SEM_REVISAO = 1
CQ_REVISAO_CORRECAO = 2
CQ_REVISAO = 3

CQ_NAMES = {
    CQ_SEM_REVISAO: 'Sem controle de qualidade',
    CQ_REVISAO_CORRECAO: 'Uma Revisão e uma Correção',
    CQ_REVISAO: 'Uma Revisão'
}

CQ_DEFAULT = CQ_REVISAO_CORRECAO

# Banco de dados PostGIS com controle de permissões (dominio.tipo_dado_producao): o banco de
# edição da produção e o tipo padrão ao cadastrar uma conexão.
TIPO_DADO_PRODUCAO_PADRAO = 2

# Escalas do mapeamento sistemático: índice no enum do algoritmo dsgtools:gridzonegenerator
# (START_SCALE/STOP_SCALE) -> (denominador, rótulo). O mesmo índice vale para o INOM
# (partes do INOM - 2) e para o MI (ver `analisaIndices`).
ESCALAS = {
    2: (250000, '1:250.000'),
    3: (100000, '1:100.000'),
    4: (50000, '1:50.000'),
    5: (25000, '1:25.000'),
    6: (10000, '1:10.000'),
    7: (5000, '1:5.000'),
    8: (2000, '1:2.000'),
    9: (1000, '1:1.000'),
}

INDEX_TYPE_MI = 0    # MI (4 dígitos, 100k e abaixo) ou MIR (3 dígitos, 250k)
INDEX_TYPE_INOM = 1  # INOM completo (ex.: SF-23-Z-A-II-1)

# Divisão da folha em unidades de trabalho: índice do enum de dsgtools:splitpolygons
# (0 = 1/1, 1 = 1/4, 2 = 1/9, 3 = 1/16, 4 = 1/25). Padrão do wizard: a folha em nove.
SPLIT_OPTIONS = [('1/1', 0), ('1/4', 1), ('1/9', 2), ('1/16', 3), ('1/25', 4)]
DEFAULT_SPLIT_PARAM = 2
DEFAULT_OVERLAP = 0.0

# O `epsg` da unidade de trabalho é o do BANCO de produção, não o da geometria (sempre 4326).
# Um lote novo começa pela extração (Lat/Long), então o padrão é 4674.
DEFAULT_WORK_UNIT_EPSG = 4674

# Campos da camada de UT gerada pelo plugin: os nomes já são os do payload (mapeamento identidade).
WORK_UNIT_FIELDS = [
    'nome', 'epsg', 'observacao', 'dado_producao_id', 'bloco_id',
    'disponivel', 'prioridade', 'dificuldade', 'tempo_estimado_minutos'
]

# O SAP grava a geometria dos produtos e das unidades de trabalho sempre em EPSG:4326. O que o
# gerente escolhe é o `epsg` da unidade de trabalho (o do banco de produção).
EPSG_GEOMETRIA = 4326

# Sugestões para o EPSG do banco de produção: (código, rótulo). SIRGAS 2000 / UTM 17S a 25S = 31977 a 31985.
EPSG_OPCOES = [(4674, 'SIRGAS 2000 (geográfico)'), (4326, 'WGS 84 (geográfico)')] + [
    (31977 + i, 'SIRGAS 2000 / UTM {0}S'.format(17 + i)) for i in range(9)]

# Nomes de campo que costumam guardar o índice da folha, em ordem de preferência.
CAMPOS_INDICE = ('mi', 'inom', 'mir')

DEFAULT_BLOCK_NAME = 'Bloco 1'
DEFAULT_BLOCK_PRIORITY = 1

# As molduras nascem no CRS geodésico da DSG; o SAP guarda a geometria em 4326.
FRAME_CRS = 'EPSG:4674'


def parseInt(text, minimum=None):
    """Inteiro, ou None se inválido. `minimum` recusa valores abaixo do limite."""
    try:
        value = int(str(text).strip())
    except (AttributeError, TypeError, ValueError):
        return None
    if minimum is not None and value < minimum:
        return None
    return value


def parseMiList(text):
    """Lê a lista de MI separada por vírgula (aceita ponto e vírgula e quebra de linha).

    Devolve (lista sem repetição e na ordem digitada, lista de repetidos).
    """
    if not text:
        return [], []
    raw = text.replace(';', ',').replace('\n', ',').replace('\t', ',')
    seen = []
    duplicated = []
    for part in raw.split(','):
        mi = part.strip()
        if not mi:
            continue
        if mi in seen:
            if mi not in duplicated:
                duplicated.append(mi)
            continue
        seen.append(mi)
    return seen, duplicated


def _classificaIndice(indice):
    """(tipo, índice da escala) de um MI/MIR/INOM, ou (None, None) se não reconhecer.

    - INOM (a primeira parte tem letras, ex.: SF-23-Z-A): escala = partes - 2 (4 partes = 250k).
    - MIR (3 dígitos, sozinho): 1:250.000.
    - MI (4 dígitos): 100k sozinho; cada parte a mais desce um nível (-1 = 50k, -1-NE = 25k...).
    """
    partes = indice.upper().split('-')
    primeira = partes[0]
    if re.fullmatch(r'[A-Z]{1,2}', primeira):
        escala = len(partes) - 2
        return (INDEX_TYPE_INOM, escala) if escala in ESCALAS else (None, None)
    if re.fullmatch(r'\d{3}', primeira) and len(partes) == 1:
        return INDEX_TYPE_MI, 2
    if re.fullmatch(r'\d{4}', primeira):
        escala = 3 + len(partes) - 1
        return (INDEX_TYPE_MI, escala) if escala in ESCALAS else (None, None)
    return None, None


def analisaIndices(text):
    """Lê a lista de MI (ou INOM) e descobre a escala das folhas.

    Devolve um dicionário: `indices` (sem repetição), `tipo` (0 = MI/MIR, 1 = INOM), `escalaIdx`,
    `denominador`, `rotulo` e `erros` (frases para quem preenche). Sem erros, todas as folhas têm
    a mesma escala e o mesmo tipo de índice.
    """
    indices, duplicados = parseMiList(text)
    resultado = {'indices': indices, 'tipo': None, 'escalaIdx': None, 'denominador': None, 'rotulo': '', 'erros': []}
    erros = resultado['erros']
    if not indices:
        erros.append('Informe ao menos um MI, separado por vírgula (ex.: 2965-1, 2965-2).')
        return resultado
    if duplicados:
        erros.append('MI repetido na lista: {0}.'.format(', '.join(duplicados)))
    invalidos = []
    classes = set()
    for indice in indices:
        classe = _classificaIndice(indice)
        if classe == (None, None):
            invalidos.append(indice)
        else:
            classes.add(classe)
    if invalidos:
        erros.append('Não reconheci como MI ou INOM: {0}. Exemplos: 2965-1 (1:50.000), 2965-1-NE (1:25.000), '
                     '534 (1:250.000, o MIR), SF-23-Z-A (INOM).'.format(', '.join(invalidos)))
        return resultado
    if len({tipo for tipo, _ in classes}) > 1:
        erros.append('A lista mistura MI e INOM. Use só um dos dois.')
    if len({escala for _, escala in classes}) > 1:
        rotulos = sorted({ESCALAS[escala][1] for _, escala in classes}, key=lambda r: -int(r[2:].replace('.', '')))
        erros.append('A lista mistura escalas ({0}). Um lote tem uma escala só; separe em lotes.'.format(', '.join(rotulos)))
    if erros:
        return resultado
    tipo, escala = next(iter(classes))
    resultado.update(tipo=tipo, escalaIdx=escala, denominador=ESCALAS[escala][0], rotulo=ESCALAS[escala][1])
    return resultado


_CONECTIVOS = {'com', 'de', 'da', 'do', 'das', 'dos', 'e', 'em', 'a', 'o', 'para', 'por'}


def sugereNomeLote(linhaProducao, rotuloEscala, ano):
    """Nome sugerido do lote: linha, escala e ano (ex.: 'Hidrografia 1:50.000 2026')."""
    return ' '.join(p for p in (str(linhaProducao or '').strip(), rotuloEscala or '', str(ano or '')) if p)


def sugereAbreviacao(nome):
    """Abreviação sugerida: palavras curtas e tokens com número ficam, as longas viram o prefixo de 4 letras
    com ponto, e os conectivos saem (ex.: 'BC 1:250.000 Hidrografia com Nome 2026' ->
    'BC 1:250.000 Hidr. Nome 2026')."""
    partes = []
    for palavra in (nome or '').split():
        if palavra.lower() in _CONECTIVOS:
            continue
        curta = len(palavra) <= 5 or any(c.isdigit() for c in palavra)
        partes.append(palavra if curta else palavra[:4] + '.')
    return ' '.join(partes)[:60].strip() or (nome or '').strip()


def abreviacaoUnica(abreviacao, usadas):
    """A abreviação, com um número no fim se já estiver em uso (a do projeto é UNIQUE)."""
    usadas = {str(u).lower() for u in usadas}
    candidata, n = abreviacao, 1
    while candidata.lower() in usadas:
        n += 1
        candidata = '{0} {1}'.format(abreviacao, n)
    return candidata


def validaPedido(nome, abreviacao, linhaId, analise, projetoCriado, bancoExistente, bancoNovo,
                 blocoNome, blocoPrioridade, nomesDeLotes=()):
    """Erros do formulário, em linguagem de quem preenche. `bancoNovo` = (endereço, porta, nome do banco)."""
    erros = []
    if not (nome or '').strip():
        erros.append('Informe o nome do lote.')
    elif (nome or '').strip().lower() in {str(n).lower() for n in nomesDeLotes}:
        erros.append('Já existe um lote chamado "{0}". Escolha outro nome.'.format(nome.strip()))
    if not (abreviacao or '').strip():
        erros.append('Informe a abreviação do lote.')
    if not linhaId:
        erros.append('Escolha a linha de produção.')
    erros += analise['erros']
    if bancoExistente is None:
        erros += validaBancoNovo(*bancoNovo)
    if not (blocoNome or '').strip():
        erros.append('Informe o nome do bloco.')
    if parseInt(blocoPrioridade) is None:
        erros.append('A prioridade do bloco deve ser um número inteiro.')
    return erros


def validaBancoNovo(ip, port, dbName):
    erros = []
    if not (ip or '').strip():
        erros.append('Informe o endereço do banco.')
    if parseInt(port, minimum=1) is None:
        erros.append('A porta do banco deve ser um número inteiro.')
    name = (dbName or '').strip()
    if not name:
        erros.append('Informe o nome do banco.')
    elif name[0].isdigit() or name != name.lower() or not name.replace('_', '').isalnum():
        erros.append('O nome do banco deve ser minúsculo, sem acento, sem espaço e não pode começar com número.')
    return erros


def findByName(records, name, key='nome'):
    """Acha o registro recém-criado na relista (o POST não devolve o id)."""
    for record in records or []:
        if record.get(key) == name:
            return record
    return None


def modelLotCandidates(lots, productionLineId, targetLotId=None):
    """Lotes que podem servir de modelo: mesma linha de produção e não o próprio.

    Espelha a regra do backend em copiarConfiguracaoLote. O mais novo (maior id) vem primeiro.
    """
    candidates = [lot for lot in lots
                  if lot.get('linha_producao_id') == productionLineId and lot.get('id') != targetLotId]
    return sorted(candidates, key=lambda lot: lot.get('id') or 0, reverse=True)


def activityFlags(cq):
    """Quais atividades de controle de qualidade criar, conforme as etapas do padrão escolhido.

    Revisão/Correção (padrão 2) cria etapa tipo 4; Revisão (padrão 3) cria etapa tipo 2.
    A Revisão final não é criada pelo padrão, então não é pedida aqui.
    """
    return {
        'atividades_revisao': cq == CQ_REVISAO,
        'atividades_revisao_correcao': cq == CQ_REVISAO_CORRECAO,
        'atividades_revisao_final': False
    }


def copyPayload(sourceLotId, targetLotId):
    payload = {'lote_id_origem': sourceLotId, 'lote_id_destino': targetLotId}
    for flag in ('copiar_estilo', 'copiar_menu', 'copiar_regra', 'copiar_modelo',
                 'copiar_workflow', 'copiar_alias', 'copiar_linhagem', 'copiar_finalizacao',
                 'copiar_tema', 'copiar_fme', 'copiar_configuracao_qgis', 'copiar_monitoramento'):
        payload[flag] = True
    return payload


def parseEpsg(text):
    """Código EPSG de um texto como '4674' ou '4674 - SIRGAS 2000 (geográfico)'; None se não houver."""
    m = re.match(r'\s*(?:EPSG:)?(\d{4,5})\b', str(text or ''), re.IGNORECASE)
    return int(m.group(1)) if m else None


def campoDeIndice(nomesDeCampos):
    """O campo da camada que guarda o MI/INOM (mi, inom ou mir, nessa ordem), ou None."""
    por_nome = {str(n).strip().lower(): n for n in nomesDeCampos}
    for candidato in CAMPOS_INDICE:
        if candidato in por_nome:
            return por_nome[candidato]
    return None


def valoresDeIndice(valores):
    """Índices lidos das feições: sem vazios, sem NULL e sem repetição, na ordem em que vieram."""
    saida = []
    for valor in valores:
        texto = '' if valor is None else str(valor).strip()
        if texto and texto.upper() != 'NULL' and texto not in saida:
            saida.append(texto)
    return saida
