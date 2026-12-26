"""Cliente do serviço de versionamento PELO SAP 3.0 (só biblioteca padrão).

Portado de `versionamento/qgis_plugin/dsg_versioning_qgis/client.py`. Muda só o
endereço e a credencial: o QGIS não fala mais com o serviço, fala com o repasse
do SAP (`<servidor SAP>/api/versionamento/servico`), que repassa para
`VERSIONAMENTO_URL/api/*` e põe ele mesmo o segredo do serviço e o `X-Dsg-Actor`
(o login do token). O cliente manda `Authorization: Bearer <token do SAP>`, o
mesmo token das outras chamadas do plugin, e nenhum `actor` próprio.

O token é lido a cada pedido (`token` pode ser uma função), porque o SAP o
renova no novo login; um 401 chama `reauth` uma vez e repete o pedido.
O JSON do Python preserva os inteiros de 64 bits com sinal.
"""
import json
import gzip
import io
from functools import lru_cache
from http.client import IncompleteRead
import sys
import zlib
from urllib.error import HTTPError
from urllib.parse import parse_qs,quote,urlencode,urlsplit
from urllib.request import Request,urlopen

from .feature_page import FEATURE_BYTES,FEATURE_VERTICES,LEGACY_LIMIT,PAGE_BYTES,PAGE_LIMIT,PAGE_VERTICES

# Rota do repasse no SAP (contrato-sap.md, seção 5).
SERVICE_ROUTE='/api/versionamento/servico'
# Código estável do 409 de um `request_id` já usado com outro conteúdo
# (controle_acervo versionamento/backend/service/src/save.rs, `replay`, e
# error.rs, `REQUEST_REUSED`): o serviço recusa para não gravar em dobro, e
# nada foi gravado. Repetir com o mesmo identificador daria a mesma recusa.
REQUEST_REUSED='request_reused'
# Teto de uma resposta JSON: uma geometria no teto do serviço (32 MiB de WKB)
# vem em base64 (42,7 MB) pela rota da geometria de um item, um lado por pedido;
# o repasse do SAP lê até 64 MiB de uma resposta nomeada.
RESPONSE_BYTES=64*1024*1024
# Tempo limite do cliente (D7, decisão do chefe da DGEO, 2026-12-05). O POST
# grava (salvamento, cada parte do salvamento em partes, desfazer, divisão,
# fusão, resolução de conflito) numa
# transação interativa do serviço com 5 s de trava e 30 s POR INSTRUÇÃO
# (controle_acervo versionamento/backend/storage-pg-conn/src/tx.rs,
# INTERACTIVE_STATEMENT_TIMEOUT), e o repasse do SAP não põe teto: com 30 s no
# cliente, o lote grande sob carga desistia antes de o serviço terminar e
# deixava o operador sem saber se gravou. A leitura continua em 30 s.
READ_TIMEOUT=30
WRITE_TIMEOUT=120
REQUEST_REUSED_TEXT=('O serviço recusou o pedido porque o identificador dele já tinha sido usado com outro conteúdo '
                     '(é a proteção contra gravar em dobro). Nada foi gravado. Repita a ação: o plugin manda um '
                     'identificador novo.')


def refusal_message(error):
    """Texto de uma recusa do serviço para o operador: o do `request_reused`
    e as recusas do modelo versionado (`model_behind`, `open_session`,
    `field_out`, ..., e as do SAP: `modelo_atrasado`, `modelo_com_perda`;
    `evolucao.RECUSAS`) têm frase própria, o resto vai como o serviço disse."""
    if getattr(error,'code',None)==REQUEST_REUSED: return REQUEST_REUSED_TEXT
    from . import evolucao
    return evolucao.frase_do_erro(error) or str(error)


class ServiceError(ValueError):
    """Recusa ou falha do serviço, com o status HTTP (0 quando inacessível).

    `violations` lista o que o modelo do repositório (ou a permissão da etapa,
    código `permission`) recusou num salvamento (`{dataset, id, field, code,
    detail}` cada), vazia para outro erro. `code` é o código estável do
    serviço, sobre o qual o plugin decide; a mensagem só se mostra.
    `answer` é o corpo inteiro da resposta de erro (dict), ou None: o recibo
    de um salvamento em partes ainda incompleto (404 `save_staged`) traz em
    `staged` as partes que chegaram e as que faltam."""
    def __init__(self,message,status=0,violations=None,code=None,answer=None):
        super().__init__(message)
        self.status=status
        self.violations=list(violations or [])
        self.code=code
        self.answer=answer if isinstance(answer,dict) else None


def check_url(url):
    """Base do repasse: http(s)://servidor[:porta]/caminho, sem credencial, consulta ou fragmento."""
    parsed=urlsplit(str(url or ''))
    if parsed.scheme not in ('http','https') or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise ValueError('Use o endereço HTTP do repasse do SAP (http://servidor/api/versionamento/servico), sem credenciais.')
    return str(url).rstrip('/')


def service_base(sap_server):
    """Base do repasse a partir do servidor do SAP (com ou sem o `/api` final)."""
    server=str(sap_server or '').rstrip('/')
    if server.endswith('/api'): server=server[:-4]
    return check_url(server+SERVICE_ROUTE)


def _refusal(error,limit=1024*1024):
    """(mensagem, código, violações, corpo) de uma resposta de erro do serviço ou do SAP."""
    violations=None; code=None; answer=None
    try:
        answer=json.loads(error.read(limit))
        message=answer.get('error') or answer.get('message')
        if not isinstance(message,str): raise KeyError('error')
        code=answer.get('code') if isinstance(answer.get('code'),str) else None
        listed=answer.get('violations')
        if isinstance(listed,list): violations=[item for item in listed if isinstance(item,dict)]
    except (ValueError,KeyError,TypeError,AttributeError,RecursionError):
        message='Falha HTTP '+str(error.code)
    return message,code,violations,(answer if isinstance(answer,dict) else None)


@lru_cache(maxsize=1)
def _zstd():
    """Usa a biblioteca do QGIS, sem instalar pacote Python ou procurar DLL na pasta do projeto."""
    try:
        import ctypes
        if sys.platform=='win32':
            from pathlib import Path
            executable=Path(sys.executable)
            paths=[executable.with_name('zstd.dll')] if executable.is_absolute() else []
            core=sys.modules.get('qgis.core')
            if core is not None:
                prefix=Path(core.QgsApplication.prefixPath())
                if prefix.is_absolute() and prefix.parent.name.lower()=='apps':
                    paths.append(prefix.parent.parent/'bin'/'zstd.dll')
            path=next((str(p) for p in paths if p.is_file()),None)
            if not path: return None
        else:
            from ctypes.util import find_library
            path=find_library('zstd')
            if not path: return None
        lib=ctypes.CDLL(path)
        lib.ZSTD_decompressBound.argtypes=[ctypes.c_char_p,ctypes.c_size_t]
        lib.ZSTD_decompressBound.restype=ctypes.c_ulonglong
        lib.ZSTD_decompress.argtypes=[ctypes.c_void_p,ctypes.c_size_t,ctypes.c_char_p,ctypes.c_size_t]
        lib.ZSTD_decompress.restype=ctypes.c_size_t
        lib.ZSTD_isError.argtypes=[ctypes.c_size_t]
        lib.ZSTD_isError.restype=ctypes.c_uint
    except (ImportError,AttributeError,OSError):
        return None
    return lib


def _decompress(content,coding,budget):
    """O teto vale sobre o DSGP/1 descomprimido, inclusive quando o quadro omite o tamanho."""
    if coding=='gzip':
        with gzip.GzipFile(fileobj=io.BytesIO(content)) as stream: content=stream.read(budget+1)
    elif coding=='zstd' and _zstd() is not None:
        import ctypes
        lib=_zstd()
        bound=lib.ZSTD_decompressBound(content,len(content))
        if not bound or bound==2**64-1: raise ValueError('Quadro Zstandard inválido.')
        buffer=ctypes.create_string_buffer(min(bound,budget+1))
        size=lib.ZSTD_decompress(buffer,len(buffer),content,len(content))
        if lib.ZSTD_isError(size): raise ValueError('Página Zstandard inválida ou acima do limite.')
        content=buffer[:size]
    elif coding!='identity': raise ServiceError('Codificação HTTP não suportada pelo cliente.')
    if len(content)>budget: raise ServiceError('Página descomprimida excede orçamento do cliente.')
    return content


class Client:
    def __init__(self,url,token='',reauth=None):
        self.url=check_url(url)
        self._token=token
        self._reauth=reauth
        self.renewals=0
        self.binary_features=False
        self.shuffle_features=False
        self.page_features=LEGACY_LIMIT
        self.page_vertices=PAGE_VERTICES
        # Orçamento da página binária (decisão de 2026-12-05): a de várias
        # feições e a de uma feição só, no teto de uma geometria, como o
        # `/info` anuncia; sem anúncio (serviço anterior), 2 MiB nas duas.
        self.page_bytes=self.feature_page_bytes=PAGE_BYTES
        self.feature_vertices=None

    @property
    def token(self):
        value=self._token() if callable(self._token) else self._token
        return (value or '').strip()

    def _headers(self,extra=None):
        headers=dict(extra or {})
        token=self.token
        if token: headers['Authorization']='Bearer '+token
        return headers

    def _retry(self,error):
        """Um 401 com renovação de login disponível: renova e diz se vale repetir."""
        if error.code!=401 or not callable(self._reauth): return False
        try:
            if not self._reauth(): return False
        except Exception: return False
        self.renewals+=1
        return True

    def sap_base(self):
        """Base das rotas do SAP (`<servidor SAP>/api`), tirada do endereço do repasse: as
        rotas da atividade e do lote no SAP aceitam o mesmo token."""
        if not self.url.endswith(SERVICE_ROUTE):
            raise ServiceError('O endereço do repasse não termina em '+SERVICE_ROUTE+': as rotas do SAP ficam fora do alcance.',404)
        return self.url[:-len(SERVICE_ROUTE)]+'/api'

    def sap_get(self,path):
        """GET numa rota do SAP (`path` depois de `/api`), com o `dados` do envelope."""
        answer=json.loads(self.request_text(path,base=self.sap_base()))
        if isinstance(answer,dict) and 'dados' in answer: return answer['dados']
        return answer

    def sap_post(self,path,body,method='POST'):
        """POST (ou PUT) numa rota do SAP (`path` depois de `/api`) com o corpo JSON, devolvendo
        o `dados` do envelope (o gesto do operador, obra do metadado de qualidade). A
        recusa sai como ServiceError com o status e a frase do SAP (`message`)."""
        text=json.dumps(body,ensure_ascii=False,allow_nan=False)
        answer=json.loads(self.request_text(path,text,method,base=self.sap_base()))
        if isinstance(answer,dict) and 'dados' in answer: return answer['dados']
        return answer

    def divergence_features(self,activity_id,bbox=None,srid=4326,limit=None):
        """O que o lote mudou ao redor da atividade desde a última atualização do clone
        (`GET /api/versionamento/atividade/:id/divergencia/feicoes`, contrato da obra da
        tela de conflito de 2026-12-11): `{since_seq, parent_seq, mudancas: [{dataset,
        feature_id, operacao, antes, depois, autor, quando}], truncado}`, geometria em
        GeoJSON 4326. Sem `bbox`, o SAP usa a caixa da UT da atividade. Os erros do
        contrato (404 sem clone vivo ou rota ausente, 409 clone sem pai, 503 serviço
        fora) saem como ServiceError com o status."""
        params={}
        if bbox is not None:
            params['bbox']=','.join(repr(float(value)) for value in bbox); params['srid']=int(srid or 4326)
        if limit: params['limite']=int(limit)
        path='/versionamento/atividade/'+quote(str(activity_id),safe='')+'/divergencia/feicoes'
        return self.sap_get(path+(query(**params) if params else ''))

    def lot_presence(self,lot_id):
        """As UTs do lote com edição não integrada (`GET /api/versionamento/lote/:id/presenca`, GeoJSON 4326)."""
        return self.sap_get('/versionamento/lote/'+quote(str(lot_id),safe='')+'/presenca')

    def request_text(self,path,body_text=None,method=None,timeout=None,base=None):
        """Manda `body_text` (JSON já serializado) e devolve o texto da resposta.
        Sem `timeout`, o POST espera WRITE_TIMEOUT e o resto, READ_TIMEOUT (D7).
        `base` troca o endereço do repasse por outro do mesmo servidor (o das rotas do SAP)."""
        data=None if body_text is None else body_text.encode('utf-8')
        verb=method or ('GET' if data is None else 'POST')
        if timeout is None: timeout=WRITE_TIMEOUT if verb.upper()=='POST' else READ_TIMEOUT
        for attempt in (0,1):
            request=Request((base or self.url)+path,data=data,method=verb,
                            headers=self._headers({'Content-Type':'application/json'}))
            try:
                with urlopen(request,timeout=timeout) as response:
                    content=response.read(RESPONSE_BYTES+1)
                    if len(content)>RESPONSE_BYTES:
                        raise ServiceError('Resposta excede orçamento do cliente; reduza a página.')
                    return content.decode('utf-8')
            except HTTPError as error:
                if attempt==0 and self._retry(error): continue
                message,code,violations,answer=_refusal(error)
                raise ServiceError(message,error.code,violations,code,answer) from None
            except OSError as error:
                raise ServiceError('Servidor SAP inacessível: '+str(getattr(error,'reason',error))) from None

    def request(self,path,body=None,method=None):
        text=None if body is None else json.dumps(body,ensure_ascii=False,allow_nan=False)
        result=json.loads(self.request_text(path,text,method))
        if path=='/info':
            capabilities=result.get('capabilities')
            if not isinstance(capabilities,list): capabilities=[]
            self.binary_features='features_dsgp1' in capabilities
            self.shuffle_features=self.binary_features and 'features_dsgp1_shuffle_v1' in capabilities
            limits=result.get('limits') if isinstance(result.get('limits'),dict) else {}
            def positive(key,default,ceiling):
                value=limits.get(key)
                return min(value,ceiling) if type(value) is int and value>0 else default
            self.page_features=positive('page_features_max',LEGACY_LIMIT,PAGE_LIMIT if self.binary_features else LEGACY_LIMIT)
            self.page_bytes=positive('binary_page_bytes',PAGE_BYTES,PAGE_BYTES)
            self.page_vertices=positive('binary_page_vertices',PAGE_VERTICES,PAGE_VERTICES)
            self.feature_page_bytes=positive('binary_feature_bytes',self.page_bytes,FEATURE_BYTES)
            self.feature_vertices=positive('geometry_vertices',self.page_vertices,FEATURE_VERTICES)
        return result

    def feature_page(self,path,materialize_geometry=True):
        from . import values
        params=parse_qs(urlsplit(path).query)
        limit=min(self.page_features,int(params.get('limit',[self.page_features])[0]))
        if not self.binary_features:
            try:
                page=values.loads(self.request_text(path))
                if not isinstance(page,dict) or not isinstance(page.get('items'),list) or len(page['items'])>limit:
                    raise ValueError('Quantidade de feições inválida.')
                return page
            except ServiceError:raise
            except (ValueError,RecursionError) as error:
                raise ServiceError('Página JSON recebida inválida ou incompleta: '+str(error)) from None
        from .feature_page import decode,MEDIA_TYPE
        shuffle=self.shuffle_features and params.get('map_geometry')==['false']
        suffix='format=dsgp1'+('&packing=shuffle-v1' if shuffle else '')
        encodings='gzip, zstd' if _zstd() is not None else 'gzip'
        for attempt in (0,1):
            request=Request(self.url+path+('&' if '?' in path else '?')+suffix,
                            headers=self._headers({'Accept':MEDIA_TYPE,'Accept-Encoding':encodings}))
            try:
                with urlopen(request,timeout=READ_TIMEOUT) as response:
                    if response.headers.get_content_type()!=MEDIA_TYPE:
                        raise ServiceError('Tipo de página incompatível com o serviço.')
                    # Uma feição acima do orçamento da página vem sozinha, até o teto anunciado.
                    budget=max(self.page_bytes,self.feature_page_bytes)
                    coding=response.headers.get('Content-Encoding','identity').strip().lower()
                    # Fluxos incompressíveis podem crescer um pouco no transporte.
                    wire=budget if coding=='identity' else budget+budget//128+1024
                    content=response.read(wire+1)
                    if len(content)>wire: raise ServiceError('Página binária excede orçamento do cliente.')
                    length=response.headers.get('Content-Length')
                    if length is not None and int(length)!=len(content): raise ValueError('Tamanho HTTP divergente.')
                    content=_decompress(content,coding,budget)
                    return decode(content,values.loads,materialize_geometry,self.page_bytes,
                                  self.feature_page_bytes,self.feature_vertices,max_features=limit,
                                  max_vertices=self.page_vertices,allow_shuffle=shuffle,dataset=params.get('dataset',[None])[0])
            except HTTPError as error:
                if attempt==0 and self._retry(error): continue
                message,code,_,_=_refusal(error)
                raise ServiceError(message,error.code,None,code) from None
            except ServiceError:
                raise
            except (EOFError,IncompleteRead,gzip.BadGzipFile,zlib.error,ValueError) as error:
                raise ServiceError('Página recebida inválida ou incompleta: '+str(error)) from None
            except OSError as error:
                raise ServiceError('Servidor SAP inacessível: '+str(getattr(error,'reason',error))) from None


def query(**values):
    return '?'+urlencode(values)
