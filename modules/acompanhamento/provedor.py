# -*- coding: utf-8 -*-
"""Provedor `sapacompanhamento`: uma camada de acompanhamento do SAP 3.0, SÓ LEITURA.

No molde do provedor `dsgversioning` (cópia em `modules/versionamento/provider.py`,
que não se edita aqui): registro por `QgsProviderMetadata`, endereço lido pelo
`QgsDataSourceUri`, iterador de feições sobre um cache SQLite local com R*Tree,
e extensão lida na abertura. Decisão do chefe, 2026-12-03: as camadas de
acompanhamento deixam de ser views do PostgreSQL abertas com credencial de
banco, e passam a vir das rotas `/api/camadas_acompanhamento` (`cliente.py`).

ENDEREÇO. A forma `key='valor'` do `QgsDataSourceUri`, com o esquema
`acompanhamento` e a tabela = o NOME DA CAMADA (`lote_<L>_subfase_<S>`,
`lote_<L>_linha_<P>`, `bloco`), a geometria `geom`, a chave `id`, o SRID 4674,
o filtro da camada em `sql` e o servidor do SAP no parâmetro `servidor`:

    key='id' srid=4674 table="acompanhamento"."lote_10_subfase_31" (geom) servidor='<servidor>/api'

Assim `dataProvider().uri().schema()/table()` casam a camada como casavam a
view do PostGIS, e as ferramentas do painel que acham a camada por esse nome
(`qgisApi.isActiveLayer`, `getScreenLayers`, `createNewMapView`,
`findVectorLayer`, `processing.getLayerUriFromTable`) seguem iguais. O endereço
NUNCA leva o token: ele vem da sessão do plugin a cada pedido (`cliente.py`).

LEITURA. A abertura lê só o descritor (`GET /:nome`: esquema e extensão). O
iterador com retângulo carrega a região (`/feicoes?bbox=`, página a página pelo
`proximo`); o sem retângulo, ou com retângulo que cobre a extensão da camada,
carrega a camada inteira uma vez; o pedido por fid lê de volta o que falta
(`/feicoes?ids=`). O fid é o próprio `id` da camada (inteiro positivo), estável
entre releituras. O filtro da camada (`setSubsetString`) é uma expressão do
QGIS avaliada sobre o cache, como no `dsgversioning`, e vai na chave `sql`.

DELTA. A primeira página de uma leitura sem `ids` traz o `cursor` da camada
inteira; o carregador guarda o MAIS ANTIGO ainda não consumido (região lida
depois é mais nova que ele, e o delta a partir dele só reenvia o que já está
certo). `agendador.py` pede `/delta?cursor=` a cada 10 s, aplica `alterados`
(upsert pelo id) e `removidos` no cache e redesenha; `recarregar: true` zera o
cache e relê o descritor (o esquema pode ter mudado).

Contagem: a rota não informa quantas feições a camada tem; até a camada ser lida
inteira, `featureCount` devolve -1 (contagem desconhecida, como o QGIS prevê).
"""
import atexit
import importlib
import json
import os
from pathlib import Path
import re
import sqlite3
import tempfile
import threading
import time
from uuid import uuid4
import weakref

from qgis.PyQt.QtCore import QDate, QDateTime, QMetaType, QTime, Qt
from qgis.core import (
    Qgis, QgsAbstractFeatureIterator, QgsAbstractFeatureSource, QgsCoordinateReferenceSystem,
    QgsCoordinateTransform, QgsCsException, QgsDataProvider, QgsDataSourceUri, QgsError, QgsExpression,
    QgsExpressionContext, QgsExpressionContextUtils, QgsFeatureIterator, QgsFeatureRequest, QgsField,
    QgsFields, QgsGeometry, QgsJsonUtils, QgsMessageLog, QgsProviderMetadata, QgsProviderRegistry,
    QgsRectangle, QgsVectorDataProvider, QgsWkbTypes
)

from SAP_Gerente.modules.acompanhamento import cliente
from SAP_Gerente.modules.acompanhamento.cliente import ErroAcompanhamento

CHAVE_PROVEDOR = 'sapacompanhamento'
ESQUEMA = 'acompanhamento'
COLUNA_GEOMETRIA = 'geom'
CHAVE = 'id'
SRID = 4674
LOG_TAG = 'SAP Acompanhamento'
# Página de uma região, e página da leitura da camada inteira (o servidor aceita até 5000).
LIMITE_PAGINA = 1000
LIMITE_INTEIRA = 5000
# Ids por pedido na releitura por fid (o servidor aceita até 1000).
LOTE_IDS = 200
PASTA_CACHE = Path(tempfile.gettempdir()) / 'sap_acompanhamento_qgis'
SEM_SESSAO = ' Entre no SAP Gerente com seu usuário: o token não é gravado no projeto.'


# --- Endereço ---------------------------------------------------------------------

def montarUri(servidor, nome, filtro=''):
    uri = QgsDataSourceUri()
    uri.setDataSource(ESQUEMA, str(nome), COLUNA_GEOMETRIA, str(filtro or ''), CHAVE)
    uri.setSrid(str(SRID))
    uri.setParam('servidor', cliente.normalizar(servidor))
    return uri.uri(False).strip()


def lerUri(texto):
    fonte = QgsDataSourceUri(str(texto or ''))
    partes = {
        'servidor': cliente.normalizar(fonte.param('servidor')),
        'nome': fonte.table(),
        'filtro': (fonte.sql() or '').strip(),
    }
    faltam = [k for k in ('servidor', 'nome') if not partes[k]]
    if faltam:
        raise ValueError('Endereço de camada de acompanhamento incompleto: falta ' + ', '.join(faltam) + '.')
    return partes


# --- Tipos -------------------------------------------------------------------------

_TAMANHO = re.compile(r'\((\d+)(?:\s*,\s*(\d+))?\)')


def tipoDoCampo(formato):
    """(QMetaType, nome do tipo, tamanho, precisão) de um `format_type` do PostgreSQL.
    Tipo que não se conhece vira texto."""
    texto = str(formato or '').strip().lower()
    base = texto.split('(')[0].strip()
    medida = _TAMANHO.search(texto)
    tamanho = int(medida.group(1)) if medida else 0
    precisao = int(medida.group(2)) if medida and medida.group(2) else 0
    if base in ('integer', 'int', 'int4', 'smallint', 'int2'):
        return QMetaType.Type.Int, 'integer', 0, 0
    if base in ('bigint', 'int8'):
        return QMetaType.Type.LongLong, 'bigint', 0, 0
    if base in ('boolean', 'bool'):
        return QMetaType.Type.Bool, 'boolean', 0, 0
    if base in ('real', 'float4', 'double precision', 'float8', 'numeric', 'decimal'):
        return QMetaType.Type.Double, base, tamanho, precisao
    if base == 'date':
        return QMetaType.Type.QDate, 'date', 0, 0
    if base.startswith('timestamp'):
        return QMetaType.Type.QDateTime, base, 0, 0
    if base.startswith('time'):
        return QMetaType.Type.QTime, base, 0, 0
    if base in ('character varying', 'varchar', 'character', 'char'):
        return QMetaType.Type.QString, base, tamanho, 0
    return QMetaType.Type.QString, base or 'text', 0, 0


def valorQgis(tipo, valor):
    """Valor do GeoJSON no tipo do campo; None é NULL."""
    if valor is None:
        return None
    try:
        if tipo in (QMetaType.Type.Int, QMetaType.Type.LongLong):
            return int(valor)
        if tipo == QMetaType.Type.Double:
            return float(valor)
        if tipo == QMetaType.Type.Bool:
            if isinstance(valor, str):
                return valor.strip().lower() in ('true', 't', '1')
            return bool(valor)
        if tipo == QMetaType.Type.QDate:
            return QDate.fromString(str(valor)[:10], Qt.DateFormat.ISODate)
        if tipo == QMetaType.Type.QDateTime:
            return QDateTime.fromString(str(valor), Qt.DateFormat.ISODateWithMs)
        if tipo == QMetaType.Type.QTime:
            return QTime.fromString(str(valor), Qt.DateFormat.ISODateWithMs)
    except (TypeError, ValueError):
        return str(valor)
    if isinstance(valor, (dict, list)):
        return cliente.texto(valor)
    return str(valor)


def tipoGeometria(texto):
    """Qgis.WkbType de 'Polygon', 'MultiPolygon'...; Unknown quando não se lê."""
    return QgsWkbTypes.parseType(str(texto or ''))


def geometriaDe(geojson, tipoCamada):
    """QgsGeometry de uma geometria GeoJSON, no tipo da camada (simples ou multi)."""
    if not geojson:
        return None
    geometria = QgsJsonUtils.geometryFromGeoJson(json.dumps(geojson))
    if geometria is None or geometria.isNull():
        return None
    if tipoCamada != Qgis.WkbType.Unknown:
        if QgsWkbTypes.isMultiType(tipoCamada) and not geometria.isMultipart():
            geometria.convertToMultiType()
        elif not QgsWkbTypes.isMultiType(tipoCamada) and geometria.isMultipart():
            geometria.convertToSingleType()
    return geometria


def linhaDe(feicao, tipoCamada):
    """(fid, propriedades em texto, WKB, caixa) de uma feição GeoJSON da rota."""
    propriedades = dict(feicao.get('properties') or {})
    bruto = feicao.get('id', propriedades.get(CHAVE))
    if bruto is None:
        raise ValueError('Feição sem a chave "id".')
    fid = int(bruto)
    propriedades.setdefault(CHAVE, fid)
    geometria = geometriaDe(feicao.get('geometry'), tipoCamada)
    wkb = caixa = None
    if geometria is not None:
        wkb = bytes(geometria.asWkb())
        r = geometria.boundingBox()
        caixa = (r.xMinimum(), r.yMinimum(), r.xMaximum(), r.yMaximum())
    return fid, cliente.texto(propriedades), wkb, caixa


# --- Cache local ---------------------------------------------------------------------

def _limparCachesVelhos():
    try:
        PASTA_CACHE.mkdir(parents=True, exist_ok=True)
        limite = time.time() - 86400
        for caminho in PASTA_CACHE.glob('*.sqlite*'):
            try:
                if caminho.stat().st_mtime < limite:
                    caminho.unlink()
            except OSError:
                pass
    except OSError:
        pass


_limparCachesVelhos()


class Cache:
    SCHEMA = '''
    CREATE TABLE features(fid INTEGER PRIMARY KEY, props TEXT NOT NULL, wkb BLOB,
                          minx REAL, miny REAL, maxx REAL, maxy REAL);
    CREATE VIRTUAL TABLE extent_index USING rtree(fid, minx, maxx, miny, maxy);
    '''

    def __init__(self):
        PASTA_CACHE.mkdir(parents=True, exist_ok=True)
        self.path = str(PASTA_CACHE / (uuid4().hex + '.sqlite'))
        self.db = sqlite3.connect(self.path, check_same_thread=False, isolation_level=None)
        self.db.execute('PRAGMA journal_mode=WAL')
        self.db.execute('PRAGMA synchronous=OFF')
        self.db.executescript(self.SCHEMA)
        self.lock = threading.RLock()

    def begin(self):
        self.lock.acquire()
        self.db.execute('BEGIN IMMEDIATE')

    def commit(self):
        try:
            self.db.execute('COMMIT')
        finally:
            self.lock.release()

    def rollback(self):
        try:
            self.db.execute('ROLLBACK')
        finally:
            self.lock.release()

    def guardar(self, fid, props, wkb, caixa):
        """Dentro de begin/commit: upsert pelo fid."""
        self.db.execute('DELETE FROM extent_index WHERE fid=?', (fid,))
        self.db.execute('INSERT OR REPLACE INTO features VALUES (?,?,?,?,?,?,?)',
                        (fid, props, wkb, *(caixa if caixa else (None, None, None, None))))
        if caixa:
            self.db.execute('INSERT INTO extent_index VALUES (?,?,?,?,?)',
                            (fid, caixa[0], caixa[2], caixa[1], caixa[3]))

    def remover(self, fid):
        """Dentro de begin/commit."""
        self.db.execute('DELETE FROM features WHERE fid=?', (fid,))
        self.db.execute('DELETE FROM extent_index WHERE fid=?', (fid,))

    def limpar(self):
        """Dentro de begin/commit."""
        self.db.execute('DELETE FROM features')
        self.db.execute('DELETE FROM extent_index')

    def _consultar(self, sql, parametros=()):
        # Leitura por uma conexão própria, só leitura: não espera a escrita em
        # andamento noutra linha (o WAL deixa ler o que já foi gravado).
        db = sqlite3.connect(Path(self.path).as_uri() + '?mode=ro', uri=True, check_same_thread=False)
        try:
            return db.execute(sql, parametros).fetchall()
        finally:
            db.close()

    def faltando(self, fids):
        return [linha[0] for linha in self._consultar(
            'SELECT value FROM json_each(?) WHERE value NOT IN (SELECT fid FROM features)',
            (json.dumps([int(f) for f in fids]),))]

    def contar(self):
        return self._consultar('SELECT count(*) FROM features')[0][0]

    def extensao(self):
        return self._consultar(
            'SELECT min(minx),min(miny),max(maxx),max(maxy) FROM features WHERE minx IS NOT NULL')[0]

    def gravar(self, linhas, limparAntes=False):
        """Grava (upsert) as linhas numa transação só."""
        self.begin()
        try:
            if limparAntes:
                self.limpar()
            for linha in linhas:
                self.guardar(*linha)
        except BaseException:
            self.rollback()
            raise
        self.commit()

    def fechar(self):
        try:
            self.db.close()
        except sqlite3.Error:
            pass
        for sufixo in ('', '-wal', '-shm'):
            try:
                os.remove(self.path + sufixo)
            except OSError:
                pass


_cachesAbertos = weakref.WeakSet()


@atexit.register
def _fecharCaches():
    for cache in list(_cachesAbertos):
        cache.fechar()


class LeituraCancelada(Exception):
    pass


def _conferirCancelamento(feedback):
    if feedback is not None and feedback.isCanceled():
        raise LeituraCancelada()


def _contem(fora, dentro):
    return fora[0] <= dentro[0] and fora[1] <= dentro[1] and fora[2] >= dentro[2] and fora[3] >= dentro[3]


class Carregador:
    """Enche o cache de uma camada a partir do servidor: regiões, a camada
    inteira, fids que faltam, e o delta. Seguro entre linhas: as de desenho, a
    principal e a do agendador passam pela mesma trava.

    `geracao` conta as vezes que o cache foi zerado (recarga): um delta pedido
    numa geração e devolvido noutra é descartado, porque o cursor dele é de um
    cache que não existe mais."""

    def __init__(self, servidor, nome, cache, tipoGeometria, extensao):
        self.servidor = servidor
        self.nome = nome
        self.cache = cache
        self.tipoGeometria = tipoGeometria
        self.extensao = extensao
        self.lock = threading.RLock()
        self.regioes = []
        self.inteira = False
        self.cursor = None
        self.geracao = 0
        self.leituras = {'inteira': 0, 'regiao': 0, 'paginas': 0, 'ids': 0, 'deltas': 0}

    def zerar(self, tipoGeometria=None, extensao=None):
        with self.lock:
            self.cache.gravar([], limparAntes=True)
            self.regioes = []
            self.inteira = False
            self.cursor = None
            self.geracao += 1
            if tipoGeometria is not None:
                self.tipoGeometria = tipoGeometria
            self.extensao = extensao

    def garantir(self, retangulo=None, feedback=None):
        """O cache passa a ter toda feição cuja caixa toca `retangulo`
        (minx, miny, maxx, maxy no CRS da camada), ou a camada inteira."""
        with self.lock:
            _conferirCancelamento(feedback)
            if self.inteira:
                return
            if retangulo is not None:
                if any(_contem(r, retangulo) for r in self.regioes):
                    return
                if self.extensao is not None and _contem(retangulo, self.extensao):
                    retangulo = None
            self._ler(retangulo, feedback)

    def _paginas(self, feedback, **parametros):
        """Todas as páginas de uma leitura, seguindo `proximo`. Devolve (linhas,
        cursor da primeira página). Nada vai ao cache antes da última página."""
        apos = None
        cursorNovo = None
        linhas = []
        primeira = True
        while True:
            _conferirCancelamento(feedback)
            dados = cliente.feicoes(self.servidor, self.nome, apos=apos, **parametros)
            _conferirCancelamento(feedback)
            if primeira:
                cursorNovo = dados.get('cursor')
                primeira = False
            for feicao in dados.get('features') or []:
                linhas.append(linhaDe(feicao, self.tipoGeometria))
            self.leituras['paginas'] += 1
            proximo = dados.get('proximo')
            if proximo is None:
                return linhas, cursorNovo
            proximo = int(proximo)
            if apos is not None and proximo <= apos:
                raise ErroAcompanhamento('Paginação sem avanço; leitura interrompida.')
            apos = proximo

    def _ler(self, retangulo, feedback):
        limite = LIMITE_INTEIRA if retangulo is None else LIMITE_PAGINA
        linhas, cursorNovo = self._paginas(feedback, bbox=retangulo, limite=limite)
        self.cache.gravar(linhas)
        # O cursor mais ANTIGO fica: o delta a partir dele cobre o que mudou
        # depois de qualquer região lida até aqui.
        if self.cursor is None and cursorNovo:
            self.cursor = cursorNovo
        if retangulo is None:
            self.inteira = True
            self.leituras['inteira'] += 1
        else:
            self.regioes.append(tuple(retangulo))
            self.leituras['regiao'] += 1

    def garantirFids(self, fids, feedback=None):
        """Lê de volta as feições pedidas por fid que o cache não tem."""
        with self.lock:
            _conferirCancelamento(feedback)
            if self.inteira:
                return
            faltam = self.cache.faltando(fids)
            for inicio in range(0, len(faltam), LOTE_IDS):
                lote = faltam[inicio:inicio + LOTE_IDS]
                linhas, _ = self._paginas(feedback, ids=lote, limite=LIMITE_PAGINA)
                self.leituras['ids'] += 1
                self.cache.gravar(linhas)

    # --- Delta (linha do agendador) --------------------------------------------

    def atualizarPeloDelta(self):
        """Pede o delta a partir do cursor e o aplica. Devolve
        {'alterados': n, 'removidos': m}, {'recarregar': motivo}, ou None sem
        cursor (nada lido ainda, nada a atualizar). Roda FORA da linha
        principal: só Python e SQLite, nada de Qt."""
        with self.lock:
            cursor = self.cursor
            geracao = self.geracao
        if not cursor:
            return None
        try:
            dados = cliente.delta(self.servidor, self.nome, cursor)
        except ErroAcompanhamento as erro:
            # 400: cursor recusado (servidor reiniciado com outro formato, por
            # exemplo). A camada se relê do zero.
            if erro.status == 400:
                return {'recarregar': 'cursor'}
            raise
        return self.aplicarDelta(geracao, dados)

    def aplicarDelta(self, geracao, dados):
        with self.lock:
            if geracao != self.geracao:
                return {'descartado': True}
            self.leituras['deltas'] += 1
            if dados.get('recarregar'):
                return {'recarregar': dados.get('motivo') or 'esquema'}
            alterados = [linhaDe(f, self.tipoGeometria) for f in (dados.get('alterados') or [])]
            removidos = [int(i) for i in (dados.get('removidos') or [])]
            self.cache.begin()
            try:
                for linha in alterados:
                    self.cache.guardar(*linha)
                for fid in removidos:
                    self.cache.remover(fid)
            except BaseException:
                self.cache.rollback()
                raise
            self.cache.commit()
            self.cursor = dados.get('cursor') or None
            return {'alterados': len(alterados), 'removidos': len(removidos)}


# --- Leitura -------------------------------------------------------------------------

class FonteDeFeicoes(QgsAbstractFeatureSource):
    """O que um iterador precisa, independente da vida do provedor."""

    def __init__(self, provedor):
        super().__init__()
        self.caminho = provedor._cache.path if provedor._cache else None
        self.carregador = provedor._carregador
        self.campos = QgsFields(provedor._campos)
        self.tipos = list(provedor._tipos)
        self.crs = QgsCoordinateReferenceSystem(provedor._crs)
        self.filtro = provedor._filtro

    def getFeatures(self, request=QgsFeatureRequest()):
        if self.filtro:
            return QgsFeatureIterator(IteradorComFiltro(self, request))
        return self.ler(request)

    def ler(self, request):
        return QgsFeatureIterator(IteradorDeFeicoes(self, request))


def expressaoDoFiltro(texto, campos):
    expressao = QgsExpression(texto)
    if expressao.hasParserError():
        raise ValueError('Filtro da camada inválido (' + expressao.parserErrorString() + '): ' + texto)
    indices = set()
    for nome in expressao.referencedColumns():
        if nome == QgsFeatureRequest.ALL_ATTRIBUTES:
            return expressao, None
        indice = campos.lookupField(nome)
        if indice < 0:
            raise ValueError('Filtro da camada cita o campo ' + nome + ', que a camada não tem: ' + texto)
        indices.add(indice)
    return expressao, indices


def _verdadeiro(valor):
    if valor is None:
        return False
    if isinstance(valor, (bool, int, float)):
        return bool(valor)
    try:
        return float(str(valor)) != 0
    except ValueError:
        return False


class IteradorComFiltro(QgsAbstractFeatureIterator):
    """O filtro da camada, avaliado sobre o que o cache devolve."""

    def __init__(self, fonte, request):
        super().__init__(request)
        self._expressao, indices = expressaoDoFiltro(fonte.filtro, fonte.campos)
        self._contexto = QgsExpressionContext()
        self._contexto.appendScope(QgsExpressionContextUtils.globalScope())
        self._contexto.setFields(fonte.campos)
        self._expressao.prepare(self._contexto)
        interno = QgsFeatureRequest(request)
        interno.setLimit(-1)
        flags = interno.flags()
        if flags & Qgis.FeatureRequestFlag.SubsetOfAttributes:
            if indices is None:
                interno.setFlags(flags & ~Qgis.FeatureRequestFlag.SubsetOfAttributes)
            else:
                interno.setSubsetOfAttributes(sorted(set(request.subsetOfAttributes()) | indices))
        if self._expressao.needsGeometry() and interno.flags() & Qgis.FeatureRequestFlag.NoGeometry:
            interno.setFlags(interno.flags() & ~Qgis.FeatureRequestFlag.NoGeometry)
        self._interno = fonte.ler(interno)

    def fetchFeature(self, feature):
        while self._interno.nextFeature(feature):
            self._contexto.setFeature(feature)
            if _verdadeiro(self._expressao.evaluate(self._contexto)):
                return True
        feature.setValid(False)
        return False

    def rewind(self):
        return self._interno.rewind()

    def close(self):
        return self._interno.close()


class IteradorDeFeicoes(QgsAbstractFeatureIterator):

    def __init__(self, fonte, request):
        super().__init__(request)
        self._fonte = fonte
        self._request = QgsFeatureRequest(request)
        self._db = None
        self._cursor = None
        self._fechado = False
        self._transformacao = QgsCoordinateTransform()
        destino = request.destinationCrs()
        if destino.isValid() and fonte.crs.isValid() and destino != fonte.crs:
            self._transformacao = QgsCoordinateTransform(fonte.crs, destino, request.transformContext())
        try:
            self._retangulo = self.filterRectToSourceCrs(self._transformacao)
        except QgsCsException:
            self._fechado = True
            return
        self._distancia = None
        if request.spatialFilterType() == Qgis.SpatialFilterType.DistanceWithin:
            referencia = QgsGeometry(request.referenceGeometry())
            if self._transformacao.isValid():
                referencia.transform(self._transformacao, Qgis.TransformDirection.Reverse)
            self._distancia = (referencia, request.distanceWithin())
        flags = request.flags()
        self._exato = bool(flags & Qgis.FeatureRequestFlag.ExactIntersect) and not self._retangulo.isNull()
        self._querGeometria = not bool(flags & Qgis.FeatureRequestFlag.NoGeometry)
        self._precisaGeometria = self._querGeometria or self._exato or self._distancia is not None
        total = len(fonte.campos)
        if flags & Qgis.FeatureRequestFlag.SubsetOfAttributes:
            self._atributos = sorted(i for i in request.subsetOfAttributes() if 0 <= i < total)
        else:
            self._atributos = list(range(total))
        self._encher()
        self._iniciar()

    def _encher(self):
        carregador = self._fonte.carregador
        if self._fechado or carregador is None:
            return
        tipo = self._request.filterType()
        feedback = self._request.feedback()
        try:
            if tipo == Qgis.FeatureRequestFilterType.Fid:
                carregador.garantirFids([self._request.filterFid()], feedback)
                return
            if tipo == Qgis.FeatureRequestFilterType.Fids:
                carregador.garantirFids(list(self._request.filterFids()), feedback)
                return
            r = self._retangulo
            retangulo = None if r.isNull() else (r.xMinimum(), r.yMinimum(), r.xMaximum(), r.yMaximum())
            carregador.garantir(retangulo, feedback)
        except LeituraCancelada:
            self._fechado = True
        except (ErroAcompanhamento, ValueError, KeyError, TypeError, sqlite3.Error) as erro:
            self._fechado = True
            registrarUmaVez(carregador.nome, 'Leitura da camada pelo SAP falhou: ' + str(erro))

    def _iniciar(self):
        if self._fechado or not self._fonte.caminho:
            self._fechado = True
            return
        try:
            if self._db is None:
                self._db = sqlite3.connect(Path(self._fonte.caminho).as_uri() + '?mode=ro', uri=True,
                                           check_same_thread=False)
        except sqlite3.Error:
            self._fechado = True
            return
        colunas = 'f.fid,' + ('f.props' if self._atributos else 'NULL') + ',' + \
            ('f.wkb' if self._precisaGeometria else 'NULL')
        sql = 'SELECT ' + colunas + ' FROM features f'
        onde = []
        parametros = []
        if not self._retangulo.isNull():
            sql += ' JOIN extent_index r ON r.fid=f.fid'
            caixa = [self._retangulo.xMaximum(), self._retangulo.xMinimum(),
                     self._retangulo.yMaximum(), self._retangulo.yMinimum()]
            # O R*Tree guarda float32 arredondado para fora; as colunas REAL
            # tornam o teste de caixa exato.
            onde.append('r.minx<=? AND r.maxx>=? AND r.miny<=? AND r.maxy>=?')
            onde.append('f.minx<=? AND f.maxx>=? AND f.miny<=? AND f.maxy>=?')
            parametros += caixa + caixa
        tipo = self._request.filterType()
        if tipo == Qgis.FeatureRequestFilterType.Fid:
            onde.append('f.fid=?')
            parametros.append(int(self._request.filterFid()))
        elif tipo == Qgis.FeatureRequestFilterType.Fids:
            onde.append('f.fid IN (SELECT value FROM json_each(?))')
            parametros.append('[' + ','.join(str(int(f)) for f in self._request.filterFids()) + ']')
        if onde:
            sql += ' WHERE ' + ' AND '.join(onde)
        sql += ' ORDER BY f.fid'
        try:
            self._cursor = self._db.execute(sql, parametros)
        except sqlite3.Error:
            self._fechado = True

    def fetchFeature(self, feature):
        feedback = self._request.feedback()
        if feedback is not None and feedback.isCanceled():
            self.close()
        if self._fechado or self._cursor is None:
            feature.setValid(False)
            return False
        while True:
            try:
                linha = self._cursor.fetchone()
            except sqlite3.Error:
                linha = None
            if linha is None:
                self.close()
                feature.setValid(False)
                return False
            fid, props, wkb = linha
            geometria = None
            if wkb is not None and self._precisaGeometria:
                geometria = QgsGeometry()
                geometria.fromWkb(wkb)
                if self._exato and not geometria.intersects(self._retangulo):
                    continue
                if self._distancia and geometria.distance(self._distancia[0]) > self._distancia[1]:
                    continue
            elif self._exato or self._distancia:
                continue
            feature.setFields(self._fonte.campos, True)
            feature.setId(fid)
            atributos = [None] * len(self._fonte.campos)
            if props is not None:
                valores = json.loads(props)
                for indice in self._atributos:
                    nome, tipo = self._fonte.tipos[indice]
                    atributos[indice] = valorQgis(tipo, valores.get(nome))
            feature.setAttributes(atributos)
            if geometria is not None and self._querGeometria:
                if self._transformacao.isValid():
                    try:
                        geometria.transform(self._transformacao)
                    except QgsCsException:
                        continue
                feature.setGeometry(geometria)
            else:
                feature.clearGeometry()
            feature.setValid(True)
            return True

    def rewind(self):
        if self._fechado and self._db is None:
            return False
        self._fechado = False
        self._iniciar()
        return not self._fechado

    def close(self):
        self._fechado = True
        if self._db is not None:
            try:
                self._db.close()
            except sqlite3.Error:
                pass
            self._db = None
            self._cursor = None
        return True


# --- Registro de erro sem inundar o log -----------------------------------------

_ultimosErros = {}
_trava = threading.Lock()


def registrarUmaVez(chave, mensagem, nivel=Qgis.MessageLevel.Warning):
    """Loga a mensagem só quando ela muda para a mesma chave (camada)."""
    with _trava:
        if _ultimosErros.get(chave) == mensagem:
            return False
        _ultimosErros[chave] = mensagem
    QgsMessageLog.logMessage('{0}: {1}'.format(chave, mensagem), LOG_TAG, nivel)
    return True


def esquecerErro(chave):
    with _trava:
        return _ultimosErros.pop(chave, None)


# --- O provedor -----------------------------------------------------------------------

class ProvedorAcompanhamento(QgsVectorDataProvider):

    @classmethod
    def providerKey(cls):
        return CHAVE_PROVEDOR

    @classmethod
    def description(cls):
        return 'Acompanhamento do SAP: camada de acompanhamento da produção (só leitura)'

    @classmethod
    def createProvider(cls, uri, providerOptions, flags=Qgis.DataProviderReadFlags()):
        return ProvedorAcompanhamento(uri, providerOptions, flags)

    def __init__(self, uri='', providerOptions=QgsDataProvider.ProviderOptions(),
                 flags=Qgis.DataProviderReadFlags()):
        super().__init__(uri, providerOptions, flags)
        self._uri = uri
        self._valido = False
        self._campos = QgsFields()
        self._tipos = []
        self._tipoGeometria = Qgis.WkbType.Unknown
        self._crs = QgsCoordinateReferenceSystem('EPSG:{0}'.format(SRID))
        self._extensao = QgsRectangle()
        self._extensaoDescrita = None
        self._cache = None
        self._carregador = None
        self._filtro = ''
        self._contado = None
        self._indiceChave = -1
        self._impressao = None
        self._emitindo = False
        self._recarregadoAgora = False
        self.descritor = None
        self.erroAbertura = None
        self._partes = {'servidor': '', 'nome': '', 'filtro': ''}
        try:
            self._partes = lerUri(uri)
            self._abrir()
            if self._partes['filtro']:
                expressaoDoFiltro(self._partes['filtro'], self._campos)
                self._filtro = self._partes['filtro']
            self._valido = True
            # `QgsVectorLayer.reload()` chega em `reloadData`, que emite
            # `dataChanged`: é esse sinal que relê a camada do servidor.
            self.dataChanged.connect(self._dadosMudaram)
        except (ErroAcompanhamento, ValueError, KeyError, TypeError, sqlite3.Error) as erro:
            mensagem = str(erro) or type(erro).__name__
            if isinstance(erro, ErroAcompanhamento) and erro.status == 401:
                mensagem += SEM_SESSAO
            self.setError(QgsError('Acompanhamento do SAP: ' + mensagem, CHAVE_PROVEDOR))
            self.erroAbertura = mensagem

    # --- Abertura ---------------------------------------------------------------

    def _abrir(self):
        descritor = cliente.descritor(self._partes['servidor'], self._partes['nome'])
        self._aplicarDescritor(descritor)
        self._cache = Cache()
        _cachesAbertos.add(self._cache)
        weakref.finalize(self, self._cache.fechar)
        self._carregador = Carregador(self._partes['servidor'], self._partes['nome'], self._cache,
                                      self._tipoGeometria, self._extensaoDescrita)

    def _aplicarDescritor(self, descritor):
        if not isinstance(descritor, dict) or descritor.get('nome') != self._partes['nome']:
            raise ValueError('Descritor da camada {0} inesperado.'.format(self._partes['nome']))
        esquema = descritor['esquema']
        if esquema.get('chave') != CHAVE:
            raise ValueError('A camada {0} não tem a chave "id".'.format(self._partes['nome']))
        geometria = esquema.get('geometria') or {}
        campos = QgsFields()
        tipos = []
        for campo in esquema.get('campos') or []:
            if campo['nome'] == geometria.get('coluna'):
                continue
            tipo, nomeTipo, tamanho, precisao = tipoDoCampo(campo.get('tipo'))
            campos.append(QgsField(campo['nome'], tipo, nomeTipo, tamanho, precisao))
            tipos.append((campo['nome'], tipo))
        indice = campos.lookupField(CHAVE)
        if indice < 0:
            raise ValueError('O esquema da camada {0} não tem o campo "id".'.format(self._partes['nome']))
        self._campos = campos
        self._tipos = tipos
        self._indiceChave = indice
        self._tipoGeometria = tipoGeometria(geometria.get('tipo'))
        self._crs = QgsCoordinateReferenceSystem('EPSG:{0}'.format(int(geometria.get('srid') or SRID)))
        caixa = descritor.get('extensao')
        if caixa:
            self._extensaoDescrita = tuple(float(v) for v in caixa)
            self._extensao = QgsRectangle(*self._extensaoDescrita)
        else:
            self._extensaoDescrita = None
            self._extensao = QgsRectangle()
        self._impressao = esquema.get('impressao')
        self._contado = None
        self.descritor = descritor

    # --- QgsDataProvider / QgsVectorDataProvider -------------------------------

    def name(self):
        return CHAVE_PROVEDOR

    def isValid(self):
        return self._valido

    def crs(self):
        return QgsCoordinateReferenceSystem(self._crs)

    def extent(self):
        return QgsRectangle(self._extensao)

    def updateExtents(self):
        if self._carregador is not None and self._carregador.inteira:
            caixa = self._cache.extensao()
            self._extensao = QgsRectangle() if not caixa or caixa[0] is None else QgsRectangle(*caixa)

    def wkbType(self):
        return self._tipoGeometria

    def fields(self):
        return QgsFields(self._campos)

    def featureCount(self):
        if self._carregador is None or not self._carregador.inteira:
            return int(Qgis.FeatureCountState.UnknownCount)
        if self._filtro:
            return self._contarComFiltro()
        return self._cache.contar()

    def _contarComFiltro(self):
        estado = (self._filtro, self._carregador.geracao, self._carregador.leituras['deltas'])
        if self._contado is not None and self._contado[0] == estado:
            return self._contado[1]
        pedido = QgsFeatureRequest().setFlags(Qgis.FeatureRequestFlag.NoGeometry)
        total = sum(1 for _ in FonteDeFeicoes(self).getFeatures(pedido))
        self._contado = (estado, total)
        return total

    def dataSourceUri(self, expandAuthConfig=False):
        return self._uri

    def storageType(self):
        return 'Camada de acompanhamento do SAP (só leitura, pelo servidor)'

    def supportsSubsetString(self):
        return True

    def subsetString(self):
        return self._filtro

    def setSubsetString(self, subset, updateFeatureCount=True):
        """Filtro da camada: expressão do QGIS sobre os campos dela (o painel
        filtra o bloco por `"id" = N` e a subfase por `"bloco" = '...'`),
        avaliada sobre o cache. Recusado, mantendo o filtro atual, quando não
        se lê ou cita campo que a camada não tem."""
        texto = str(subset or '').strip()
        if texto:
            try:
                expressaoDoFiltro(texto, self._campos)
            except ValueError as erro:
                self.pushError(str(erro))
                return False
        self._filtro = texto
        self._contado = None
        self._partes = dict(self._partes, filtro=texto)
        self._uri = montarUri(self._partes['servidor'], self._partes['nome'], texto)
        self.setDataSourceUri(self._uri)
        return True

    def pkAttributeIndexes(self):
        return [self._indiceChave] if self._indiceChave >= 0 else []

    def featureSource(self):
        return FonteDeFeicoes(self)

    def getFeatures(self, request=QgsFeatureRequest()):
        return FonteDeFeicoes(self).getFeatures(request)

    def capabilities(self):
        # SÓ LEITURA: nada de AddFeatures, DeleteFeatures, ChangeAttributeValues
        # ou ChangeGeometries; `startEditing` da camada recusa.
        c = Qgis.VectorProviderCapability
        return c.SelectAtId | c.ReloadData

    # --- Recarga ------------------------------------------------------------------

    def reloadProviderData(self):
        self._recarregadoAgora = True
        self.recarregar()

    def _dadosMudaram(self):
        if self._emitindo:
            return
        if self._recarregadoAgora:
            self._recarregadoAgora = False
            return
        try:
            self.recarregar()
        except (ErroAcompanhamento, ValueError, KeyError, TypeError, sqlite3.Error) as erro:
            self.pushError('Recarga da camada pelo SAP falhou: ' + str(erro))

    def recarregar(self):
        """Relê o descritor (o esquema pode ter mudado) e zera o cache; as
        feições voltam na próxima leitura."""
        if self._carregador is None:
            return
        descritor = cliente.descritor(self._partes['servidor'], self._partes['nome'])
        with self._carregador.lock:
            self._aplicarDescritor(descritor)
            self._carregador.zerar(self._tipoGeometria, self._extensaoDescrita)

    def emitirMudanca(self):
        """`dataChanged` para a camada (tabela de atributos, seleção) sem disparar
        a releitura do servidor que o mesmo sinal faz quando vem de `reload()`."""
        self._emitindo = True
        try:
            self.dataChanged.emit()
        finally:
            self._emitindo = False

    # --- Para o agendador e para os testes -------------------------------------

    @property
    def carregador(self):
        return self._carregador

    @property
    def partes(self):
        return dict(self._partes)


# --- Registro -------------------------------------------------------------------------

_estado = {'metadado': None}


def _criar(uri, providerOptions, flags=Qgis.DataProviderReadFlags()):
    # Resolve a classe no módulo CARREGADO agora: o QGIS não desregistra
    # provedor, e um plugin recarregado registraria a classe velha para sempre.
    modulo = importlib.import_module('SAP_Gerente.modules.acompanhamento.provedor')
    return modulo.ProvedorAcompanhamento(uri, providerOptions, flags)


def registrarProvedor():
    """Registra o provedor uma vez por sessão do QGIS (o QGIS não tem
    `unregisterProvider` na API Python). Idempotente."""
    registro =QgsProviderRegistry.instance()
    if CHAVE_PROVEDOR in registro.providerList():
        return False
    metadado = QgsProviderMetadata(CHAVE_PROVEDOR, ProvedorAcompanhamento.description(), _criar)
    _estado['metadado'] = metadado
    return registro.registerProvider(metadado)
