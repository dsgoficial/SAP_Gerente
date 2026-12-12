# -*- coding: utf-8 -*-
"""Logica pura (sem Qt/qgis) dos widgets de metadado da carta.

Fica separada dos widgets para ser testavel fora do QGIS (os widgets importam
daqui). Cobre a limpeza das listas de texto e a conversao do quadro de fases.
O universo de classes complementares saiu na 2.9.0: a carta ortoimagem tem
padrao unico de classes, fixo no Ferramentas de Edicao.
"""


def _strip(valor):
    return str(valor).strip() if valor is not None else ''


def cleanStringList(values):
    """Strip + descarta vazios, preservando a ordem. Usado pelos editores de
    lista (dados_terceiro, observacoes) no lugar do split por linha."""
    saida = []
    for v in (values or []):
        s = _strip(v)
        if s:
            saida.append(s)
    return saida


def quadroFasesFromDict(qf):
    """Normaliza o quadro_fases (dict {'fases':[...]}, lista nua ou None) numa
    lista de fases [{'nome', 'executantes':[{'nome','ano'}]}] para a arvore."""
    if isinstance(qf, dict):
        fases = qf.get('fases') or []
    elif isinstance(qf, list):
        fases = qf
    else:
        fases = []
    saida = []
    for fase in fases:
        if not isinstance(fase, dict):
            continue
        executantes = []
        for ex in (fase.get('executantes') or []):
            if not isinstance(ex, dict):
                continue
            executantes.append({'nome': _strip(ex.get('nome')), 'ano': _strip(ex.get('ano'))})
        saida.append({'nome': _strip(fase.get('nome')), 'executantes': executantes})
    return saida


def quadroFasesToDict(fases):
    """Converte a lista de fases da arvore em {'fases':[...]}, descartando fases
    e executantes vazios (sem nome/ano)."""
    saida = []
    for fase in (fases or []):
        nome = _strip(fase.get('nome'))
        executantes = []
        for ex in (fase.get('executantes') or []):
            exNome = _strip(ex.get('nome'))
            exAno = _strip(ex.get('ano'))
            if exNome or exAno:
                executantes.append({'nome': exNome, 'ano': exAno})
        if nome or executantes:
            saida.append({'nome': nome, 'executantes': executantes})
    return {'fases': saida}
