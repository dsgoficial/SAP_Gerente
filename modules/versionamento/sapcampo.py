"""Contrato da tabela `sap_campo`: o pacote da atividade DENTRO do GeoPackage de campo.

Desde o SAP Operador 4.5.0 e o SAP Gerente 2.5.0 o trabalho de campo da base
versionada usa só o GeoPackage clonado, sem PostgreSQL local (decisão do chefe
da DGEO, 2026-12-03). O pacote que morava em `public.sap_local` do banco local
mora numa tabela do próprio arquivo. ESTE módulo é o contrato, num lugar só:
vive no SAP Operador e vai igual para o SAP Gerente pela cópia de
`modules/versionamento/` (`.dev/copiar_versionamento.py`, manifesto SHA-256).
Quem mudar a tabela muda aqui, sobe `VERSAO_CONTRATO` e copia.

Quem escreve o quê:

- "Preparar campo" (SAP Gerente) baixa o arquivo do clone, cria a tabela com a
  linha da atividade (`criar`) e SÓ ENTÃO calcula o SHA-256 do arquivo, que
  grava ao lado em `<arquivo>.sha256` (`gravarSha256`, formato do `sha256sum`).
  O SHA-256 não cabe dentro do arquivo: gravá-lo mudaria os bytes que ele mede.
- "Abrir campo" (SAP Operador) lê a linha (`ler`) e confere o arquivo contra o
  `.sha256` antes da primeira abertura (`campo.conferirArquivo`).
- O quadro "Controle" (SAP Operador) grava `nome_usuario`, `usuario_uuid`,
  `data_inicio` e `data_fim` (`gravarControle`).
- "Devolver campo" (SAP Gerente) exige o controle preenchido e válido
  (`faltasDoControle`) ANTES de chamar o servidor, sobe o arquivo e, com a
  devolução aceita, grava as marcas `enviado_*` (`gravarEnvio`).

A tabela, uma linha por arquivo (a chave `k` só aceita 1):

    coluna              tipo     quem grava  conteúdo
    k                   INTEGER  Gerente     1 (uma linha por arquivo)
    versao_contrato     INTEGER  Gerente     VERSAO_CONTRATO
    atividade_id        INTEGER  Gerente     id da atividade no SAP
    pacote              TEXT     Gerente     JSON do pacote da atividade SEM
                                             segredo (`contrato.pacoteParaCampo`
                                             do Gerente), o mesmo que ia ao
                                             `public.sap_local.json_atividade`
    moldura             TEXT     Gerente     a geometria da unidade de trabalho
                                             em WKT, EPSG:4326 (era a coluna
                                             `geom` do `sap_local`)
    data_inicio         TEXT     Operador    instante ISO 8601 em UTC
    data_fim            TEXT     Operador    ('2026-12-03T11:00:00Z')
    nome_usuario        TEXT     Operador    nome de quem executou
    usuario_uuid        TEXT     Operador    UUID v4 de quem executou (o
                                             `usuario_uuid` do SAP 3.0)
    enviado_sha256      TEXT     Gerente     SHA-256 do arquivo que subiu
    enviado_repo_id     TEXT     Gerente     `dsg_meta.repo_id` do que subiu
    enviado_seq         INTEGER  Gerente     `dsg_seq.last` do que subiu
    enviado_divergente  TEXT     Gerente     motivo, quando a resposta da
                                             devolução não confere com o arquivo

Os nomes das colunas de controle são os do `public.sap_local` e os do corpo do
`PUT /api/gerencia_producao/finalizar_modo_local`; as marcas `enviado_*` saíram
de dentro do pacote (`versionamento.enviado_*`) para colunas. O pacote leva em
`versionamento.arquivo` o nome do arquivo baixado, e não leva mais o `sha256`.

A tabela NÃO entra em `gpkg_contents`: é tabela de controle, como as `dsg_*` do
serviço, que também não entram; registrada como `attributes` ela viraria
camada de dado do usuário no QGIS, convite a editá-la. E o nome não casa com
os objetos de controle que o serviço compara na devolução (`dsg_*`, `v_*` e
`*_dsg_*`, `CONTROL_SCHEMA` em `versionamento/backend/service/src/field_file.rs`
do `controle_acervo`), nem com tabela de classe (`f_<hash>`): o serviço não a
compara, e uma escrita nela depois do download não vira `field_tampered`.

Gestos do operador em campo (versão 2 do contrato, SAP Operador 4.9.0 e SAP
Gerente 2.9.0, obra do metadado de qualidade de 2026-12-12): sem rede, o
"Marcar em dúvida", o "Resolver dúvida" e o "Vista e confirmada" ficam na tabela
`sap_gestos` do próprio arquivo, uma linha por gesto, e o "Devolver campo" do
SAP Gerente os manda ao SAP 3.0 (`POST /api/qualidade/gestos`) ANTES de
finalizar, porque a conclusão da atividade atesta a UT inteira menos o que está
em dúvida. O gesto é exceção: o arquivo não guarda um gesto por feição.

    coluna       tipo     quem grava  conteúdo
    id           INTEGER  Operador    chave (rowid; sem AUTOINCREMENT, que criaria a
                                      `sqlite_sequence` no arquivo)
    classe       TEXT     Operador    a classe (dataset do repositório)
    geocodigo    TEXT     Operador    o `dsg_id` da feição (UUID canônico)
    tipo         TEXT     Operador    'duvida', 'duvida_resolvida' ou 'confirmada'
    motivo       TEXT     Operador    obrigatório na dúvida
    ocorrido_em  TEXT     Operador    instante ISO 8601 em UTC
    enviado_em   TEXT     Gerente     instante em que o SAP 3.0 aceitou o gesto

A `sap_gestos` segue as regras da `sap_campo`: fora do `gpkg_contents` e com
nome que não casa com `dsg_*`, `v_*` nem `*_dsg_*` (o serviço não a compara, e
a escrita nela depois do download não vira `field_tampered`; a frente MOTOR da
obra prova isso no `field_file.rs`). O "Preparar campo" a cria vazia; um
arquivo da versão 1 (preparado por um SAP Gerente anterior) é lido, e a tabela
nasce no primeiro gesto. O SAP Gerente anterior à 2.9.0 recusa o arquivo da
versão 2 ("Atualize o plugin"), e por isso nenhum gesto se perde calado.

Sem dependência do QGIS nem do pacote do plugin (só a biblioteca padrão): o
módulo é copiado igual para o SAP Gerente, e as provas o usam fora do QGIS.
"""
import calendar
import datetime
import hashlib
import json
import os
import re
import sqlite3
from pathlib import Path

TABELA='sap_campo'
VERSAO_CONTRATO=2
# As versões do contrato que este plugin lê: a 1 não tem a `sap_gestos`, que
# nasce no primeiro gesto.
VERSOES_LIDAS=(1,2)
SUFIXO_SHA256='.sha256'
COLUNAS_CONTROLE=('data_inicio','data_fim','nome_usuario','usuario_uuid')
COLUNAS_ENVIO=('enviado_sha256','enviado_repo_id','enviado_seq','enviado_divergente')
COLUNAS=('k','versao_contrato','atividade_id','pacote','moldura')+COLUNAS_CONTROLE+COLUNAS_ENVIO
DDL='''CREATE TABLE sap_campo (
  k INTEGER PRIMARY KEY CHECK (k = 1),
  versao_contrato INTEGER NOT NULL,
  atividade_id INTEGER NOT NULL,
  pacote TEXT NOT NULL,
  moldura TEXT NOT NULL,
  data_inicio TEXT,
  data_fim TEXT,
  nome_usuario TEXT,
  usuario_uuid TEXT,
  enviado_sha256 TEXT,
  enviado_repo_id TEXT,
  enviado_seq INTEGER,
  enviado_divergente TEXT
)'''
# Os gestos do operador em campo (versão 2 do contrato).
TABELA_GESTOS='sap_gestos'
DDL_GESTOS='''CREATE TABLE IF NOT EXISTS sap_gestos (
  id INTEGER PRIMARY KEY,
  classe TEXT NOT NULL,
  geocodigo TEXT NOT NULL,
  tipo TEXT NOT NULL CHECK (tipo IN ('duvida', 'duvida_resolvida', 'confirmada')),
  motivo TEXT,
  ocorrido_em TEXT NOT NULL,
  enviado_em TEXT
)'''
COLUNAS_GESTOS=('id','classe','geocodigo','tipo','motivo','ocorrido_em','enviado_em')
TIPOS_GESTO=('duvida','duvida_resolvida','confirmada')
# Teto do motivo, como o da justificativa das outras rotas do SAP 3.0.
MOTIVO_MAXIMO=1000
# Os padrões dos objetos de controle que o serviço compara na devolução
# (`field_file.rs`, CONTROL_SCHEMA). A tabela não pode casar com nenhum.
PADROES_DE_CONTROLE_DO_SERVICO=('dsg_*','v_*','*_dsg_*')
_UUID_CANONICO=re.compile('[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}')
# O `usuarioUuid()` do Joi do `finalizar_modo_local` é `guid({ version: 'uuidv4' })`.
_UUID_V4=re.compile('[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}',re.IGNORECASE)
_HEX64=re.compile('[0-9a-f]{64}')
_ROTULOS={'data_inicio':'a data de início','data_fim':'a data de fim','nome_usuario':'o nome do usuário',
          'usuario_uuid':'o UUID do usuário'}


class SapCampoError(ValueError):
    """A tabela `sap_campo` do arquivo não pode ser usada: a mensagem diz por quê e o que fazer."""


def _nome(caminho):
    return os.path.basename(str(caminho))


def _leitura(caminho):
    """Leitura que não muda os bytes do arquivo (o SHA-256 dele é conferido depois)
    nem deixa arquivo ao lado dele.

    Sem `-wal`, `-shm` nem `-journal` ao lado, tudo o que foi gravado está no
    arquivo principal e ninguém o tem aberto em WAL: a leitura é `immutable`. A
    conexão `mode=ro` num GeoPackage em modo WAL (o do serviço) CRIA o `-wal` e o
    `-shm` e, só de leitura, não os apaga ao fechar: o "Preparar campo", que relê
    a `sap_campo` como prova da escrita, entregava a pasta com os dois ao lado."""
    uri=Path(caminho).resolve().as_uri()
    if not any(os.path.exists(str(caminho)+sufixo) for sufixo in ('-wal','-shm','-journal')):
        return sqlite3.connect(uri+'?immutable=1',uri=True)
    try:
        db=sqlite3.connect(uri+'?mode=ro',uri=True,timeout=5)
        db.execute('SELECT 1 FROM sqlite_master LIMIT 1')
        return db
    except sqlite3.Error:
        return sqlite3.connect(uri+'?immutable=1',uri=True)


def _escrita(caminho):
    if not os.path.isfile(str(caminho)):
        raise SapCampoError('GeoPackage de campo não encontrado: '+_nome(caminho)+'.')
    return sqlite3.connect(str(caminho),timeout=10,isolation_level=None)


def consolidar(caminho):
    """Leva o `-wal` para o arquivo principal (checkpoint TRUNCATE). Devolve True
    quando não sobrou nada no `-wal`; False quando outro programa segura o arquivo."""
    wal=str(caminho)+'-wal'
    if not (os.path.exists(wal) or os.path.exists(str(caminho)+'-shm')):
        return True
    db=sqlite3.connect(str(caminho),timeout=10)
    try:
        ocupado=db.execute('PRAGMA wal_checkpoint(TRUNCATE)').fetchone()[0]
    finally:
        db.close()
    return not ocupado and not (os.path.exists(wal) and os.path.getsize(wal)>0)


def criar(caminho,atividade_id,pacote,moldura):
    """Cria a tabela no GeoPackage baixado, com a linha da atividade (SAP Gerente, "Preparar campo").

    O arquivo acabou de vir do servidor: uma `sap_campo` que ele já traga é de
    uma devolução anterior do mesmo clone, e é trocada pela desta preparação,
    na mesma transação. O `-wal` é consolidado no fim, para o SHA-256 que se
    calcula depois medir tudo."""
    if not isinstance(pacote,dict):
        raise SapCampoError('O pacote da atividade não é um objeto JSON.')
    if not (isinstance(moldura,str) and moldura.strip()):
        raise SapCampoError('A atividade '+str(atividade_id)+' não tem a geometria da unidade de trabalho (moldura).')
    db=_escrita(caminho)
    try:
        db.execute('BEGIN IMMEDIATE')
        try:
            db.execute('DROP TABLE IF EXISTS '+TABELA)
            db.execute(DDL)
            # Os gestos de uma ida anterior do mesmo clone não valem nesta.
            db.execute('DROP TABLE IF EXISTS '+TABELA_GESTOS)
            db.execute(DDL_GESTOS)
            db.execute('INSERT INTO '+TABELA+' (k, versao_contrato, atividade_id, pacote, moldura) VALUES (1, ?, ?, ?, ?)',
                       (VERSAO_CONTRATO,int(atividade_id),json.dumps(pacote,ensure_ascii=False),moldura.strip()))
            db.execute('COMMIT')
        except BaseException:
            db.execute('ROLLBACK')
            raise
    except sqlite3.Error as erro:
        raise SapCampoError('Não foi possível gravar a tabela '+TABELA+' no arquivo '+_nome(caminho)+': '+str(erro)) from None
    finally:
        db.close()
    if not consolidar(caminho):
        raise SapCampoError('O arquivo '+_nome(caminho)+' ficou com gravação no -wal, em uso por outro programa.')


def ler(caminho):
    """A linha da `sap_campo` do arquivo, com o `pacote` já lido do JSON. Não muda os bytes."""
    nome=_nome(caminho)
    if not os.path.isfile(str(caminho)):
        raise SapCampoError('GeoPackage de campo não encontrado: '+nome+'.')
    try:
        db=_leitura(caminho)
    except sqlite3.Error as erro:
        raise SapCampoError('O arquivo '+nome+' não abre como GeoPackage: '+str(erro)) from None
    try:
        try:
            linha=db.execute('SELECT '+', '.join(COLUNAS)+' FROM '+TABELA).fetchall()
        except sqlite3.Error:
            raise SapCampoError('O arquivo '+nome+' não tem a tabela '+TABELA+' com as colunas do contrato: não é um '
                                'arquivo de campo preparado pelo SAP Gerente 2.5.0 ou posterior ("Preparar campo").') from None
    finally:
        db.close()
    if len(linha)!=1:
        raise SapCampoError('A tabela '+TABELA+' do arquivo '+nome+' tem '+str(len(linha))+' linhas, e o contrato diz uma.')
    registro=dict(zip(COLUNAS,linha[0]))
    if registro['versao_contrato'] not in VERSOES_LIDAS:
        raise SapCampoError('A tabela '+TABELA+' do arquivo '+nome+' é da versão '+str(registro['versao_contrato'])+
                            ' do contrato, e este plugin lê as versões '+', '.join(str(v) for v in VERSOES_LIDAS)+
                            '. Atualize o plugin.')
    try:
        pacote=json.loads(registro['pacote'])
    except (TypeError,ValueError):
        pacote=None
    if not isinstance(pacote,dict):
        raise SapCampoError('O pacote da tabela '+TABELA+' do arquivo '+nome+' não é JSON legível.')
    registro['pacote']=pacote
    return registro


def _atualizar(caminho,valores):
    db=_escrita(caminho)
    try:
        cursor=db.execute('UPDATE '+TABELA+' SET '+', '.join(c+' = ?' for c in valores)+' WHERE k = 1',tuple(valores.values()))
        if cursor.rowcount!=1:
            raise SapCampoError('O arquivo '+_nome(caminho)+' não tem a linha da tabela '+TABELA+'.')
    except sqlite3.Error as erro:
        raise SapCampoError('Não foi possível gravar na tabela '+TABELA+' do arquivo '+_nome(caminho)+': '+str(erro)) from None
    finally:
        db.close()


def instante(texto):
    """Instante ISO 8601 com fuso, normalizado em UTC ('2026-12-03T11:00:00Z'); SapCampoError sem fuso ou ilegível."""
    bruto=str(texto or '').strip()
    if not bruto:
        raise SapCampoError('instante vazio')
    legivel=bruto[:-1]+'+00:00' if bruto.endswith(('Z','z')) else bruto
    try:
        valor=datetime.datetime.fromisoformat(legivel)
    except ValueError:
        raise SapCampoError('instante ilegível: '+bruto) from None
    if valor.tzinfo is None:
        raise SapCampoError('instante sem fuso horário: '+bruto)
    return valor.astimezone(datetime.timezone.utc).replace(microsecond=0).strftime('%Y-%m-%dT%H:%M:%SZ')


def instanteDoGesto(texto=None):
    """O instante de um gesto em UTC COM o milissegundo ('2026-12-03T11:00:00.123Z'; sem fração
    quando ela é zero), o de agora sem `texto`. O SAP grava os gestos de uma devolução num ato
    só, com o índice único (ato, classe, geocódigo, tipo, ocorrido_em) e ON CONFLICT DO NOTHING
    (Desvios do contrato, frente SERVIDOR, (d)): com o segundo truncado, a dúvida marcada de
    novo no mesmo segundo da anterior seria descartada calada e o estado final mudaria."""
    if texto in (None,''):
        valor=datetime.datetime.now(datetime.timezone.utc)
    else:
        bruto=str(texto).strip()
        legivel=bruto[:-1]+'+00:00' if bruto.endswith(('Z','z')) else bruto
        try:
            valor=datetime.datetime.fromisoformat(legivel)
        except ValueError:
            raise SapCampoError('instante ilegível: '+bruto) from None
        if valor.tzinfo is None:
            raise SapCampoError('instante sem fuso horário: '+bruto)
    valor=valor.astimezone(datetime.timezone.utc)
    milis=valor.microsecond//1000
    return valor.strftime('%Y-%m-%dT%H:%M:%S')+('.%03d'%milis if milis else '')+'Z'


def segundos(texto):
    """Segundos desde 1970 de um instante do contrato, ou None (o quadro "Controle" lê assim)."""
    try:
        normal=instante(texto)
    except SapCampoError:
        return None
    return calendar.timegm(datetime.datetime.strptime(normal,'%Y-%m-%dT%H:%M:%SZ').timetuple())


def gravarControle(caminho,nome_usuario,usuario_uuid,data_inicio,data_fim):
    """Quadro "Controle" do SAP Operador: quem executou e quando, em UTC."""
    _atualizar(caminho,{'nome_usuario':str(nome_usuario or '').strip() or None,
                        'usuario_uuid':str(usuario_uuid or '').strip().lower() or None,
                        'data_inicio':instante(data_inicio),'data_fim':instante(data_fim)})


def faltasDoControle(registro):
    """O que impede a devolução no controle da linha: lista vazia quando tudo está
    preenchido e válido para o `finalizar_modo_local` (o Joi do servidor)."""
    faltas=[]
    for coluna in COLUNAS_CONTROLE:
        if not str(registro.get(coluna) or '').strip():
            faltas.append(_ROTULOS[coluna]+' ('+coluna+') está vazio')
    datas={}
    for coluna in ('data_inicio','data_fim'):
        if str(registro.get(coluna) or '').strip():
            try:
                datas[coluna]=instante(registro[coluna])
            except SapCampoError as erro:
                faltas.append(_ROTULOS[coluna]+' ('+coluna+'): '+str(erro))
    if len(datas)==2 and datas['data_fim']<datas['data_inicio']:
        faltas.append('a data de fim ('+datas['data_fim']+') é anterior à de início ('+datas['data_inicio']+')')
    uuid=str(registro.get('usuario_uuid') or '').strip()
    if uuid and not _UUID_V4.fullmatch(uuid):
        faltas.append('o UUID do usuário (usuario_uuid) não é um UUID v4: '+uuid)
    return faltas


def corpoDaFinalizacao(registro):
    """O corpo do `PUT /api/gerencia_producao/finalizar_modo_local`, da linha já conferida."""
    return {'atividade_id':int(registro['atividade_id']),'data_inicio':instante(registro['data_inicio']),
            'data_fim':instante(registro['data_fim']),'usuario_uuid':str(registro['usuario_uuid']).strip().lower()}


def gravarEnvio(caminho,enviado_sha256,enviado_repo_id=None,enviado_seq=None,enviado_divergente=None):
    """Marcas da devolução aceita (SAP Gerente, "Devolver campo")."""
    _atualizar(caminho,{'enviado_sha256':enviado_sha256,'enviado_repo_id':enviado_repo_id,
                        'enviado_seq':None if enviado_seq is None else int(enviado_seq),
                        'enviado_divergente':enviado_divergente})


def sha256(caminho,bloco=1<<20):
    digest=hashlib.sha256()
    with open(str(caminho),'rb') as arquivo:
        for parte in iter(lambda:arquivo.read(bloco),b''):
            digest.update(parte)
    return digest.hexdigest()


def caminhoSha256(caminho):
    return str(caminho)+SUFIXO_SHA256


def gravarSha256(caminho,valor):
    """`<arquivo>.sha256` ao lado do arquivo, no formato do `sha256sum` (confere com `sha256sum -c`)."""
    with open(caminhoSha256(caminho),'w',encoding='utf-8',newline='\n') as arquivo:
        arquivo.write(valor+'  '+_nome(caminho)+'\n')


def lerSha256(caminho):
    """O SHA-256 do `<arquivo>.sha256` ao lado, ou None quando ele não existe ou não é legível."""
    try:
        with open(caminhoSha256(caminho),encoding='utf-8') as arquivo:
            texto=arquivo.read().strip()
    except OSError:
        return None
    valor=(texto.split() or [''])[0].lower()
    return valor if _HEX64.fullmatch(valor) else None


# Gestos do operador em campo (versão 2 do contrato) ------------------------------

def conferirGesto(classe,geocodigo,tipo,motivo=None):
    """(classe, geocódigo, tipo, motivo) conferidos; SapCampoError com o motivo da recusa.
    A dúvida exige o motivo; nos outros dois ele é opcional."""
    classe=str(classe or '').strip()
    geocodigo=str(geocodigo or '').strip().lower()
    if not classe:
        raise SapCampoError('O gesto precisa da classe da feição.')
    if not _UUID_CANONICO.fullmatch(geocodigo):
        raise SapCampoError('O geocódigo da feição ('+str(geocodigo)+') não é um UUID canônico: salve a feição antes do gesto.')
    if tipo not in TIPOS_GESTO:
        raise SapCampoError('Gesto desconhecido: '+str(tipo)+'.')
    texto=str(motivo or '').strip() or None
    if tipo=='duvida' and not texto:
        raise SapCampoError('Informe o motivo da dúvida: ele fica registrado e tira a feição da atestação da atividade.')
    if texto is not None and len(texto)>MOTIVO_MAXIMO:
        raise SapCampoError('O motivo passa de '+str(MOTIVO_MAXIMO)+' caracteres.')
    return classe,geocodigo,tipo,texto


def gravarGesto(caminho,classe,geocodigo,tipo,motivo=None,ocorrido_em=None):
    """Grava um gesto na `sap_gestos` (criada aqui no arquivo da versão 1). Devolve a linha gravada."""
    classe,geocodigo,tipo,texto=conferirGesto(classe,geocodigo,tipo,motivo)
    quando=instanteDoGesto(ocorrido_em)
    db=_escrita(caminho)
    try:
        db.execute('BEGIN IMMEDIATE')
        try:
            if db.execute('SELECT count(*) FROM sqlite_master WHERE type = ? AND name = ?',('table',TABELA)).fetchone()[0]!=1:
                raise SapCampoError('O arquivo '+_nome(caminho)+' não tem a tabela '+TABELA+': não é um arquivo de campo do SAP.')
            db.execute(DDL_GESTOS)
            cursor=db.execute('INSERT INTO '+TABELA_GESTOS+' (classe, geocodigo, tipo, motivo, ocorrido_em) VALUES (?, ?, ?, ?, ?)',
                              (classe,geocodigo,tipo,texto,quando))
            identificador=cursor.lastrowid
            db.execute('COMMIT')
        except BaseException:
            db.execute('ROLLBACK')
            raise
    except sqlite3.Error as erro:
        raise SapCampoError('Não foi possível gravar o gesto na tabela '+TABELA_GESTOS+' do arquivo '+_nome(caminho)+': '+str(erro)) from None
    finally:
        db.close()
    return {'id':identificador,'classe':classe,'geocodigo':geocodigo,'tipo':tipo,'motivo':texto,'ocorrido_em':quando,'enviado_em':None}


def lerGestos(caminho,pendentes=False):
    """Os gestos do arquivo, na ordem em que foram gravados; [] sem a tabela (arquivo da versão 1
    sem gesto). `pendentes`: só os que o SAP 3.0 ainda não aceitou."""
    if not os.path.isfile(str(caminho)):
        raise SapCampoError('GeoPackage de campo não encontrado: '+_nome(caminho)+'.')
    try:
        db=_leitura(caminho)
    except sqlite3.Error as erro:
        raise SapCampoError('O arquivo '+_nome(caminho)+' não abre como GeoPackage: '+str(erro)) from None
    try:
        try:
            existe=db.execute('SELECT count(*) FROM sqlite_master WHERE type = ? AND name = ?',('table',TABELA_GESTOS)).fetchone()[0]
            if not existe: return []
            linhas=db.execute('SELECT '+', '.join(COLUNAS_GESTOS)+' FROM '+TABELA_GESTOS+
                              (' WHERE enviado_em IS NULL' if pendentes else '')+' ORDER BY id').fetchall()
        except sqlite3.Error as erro:
            raise SapCampoError('A tabela '+TABELA_GESTOS+' do arquivo '+_nome(caminho)+' não tem as colunas do contrato: '+str(erro)) from None
    finally:
        db.close()
    return [dict(zip(COLUNAS_GESTOS,linha)) for linha in linhas]


def estadoDosGestos(gestos):
    """{(classe, geocódigo): o último gesto}, o que vale para cada feição (a dúvida aberta é a
    marcada sem resolução depois dela)."""
    estado={}
    for gesto in gestos:
        estado[(gesto['classe'],gesto['geocodigo'])]=gesto
    return estado


def corpoDosGestos(atividade_id,gestos):
    """O corpo do `POST /api/qualidade/gestos` (contrato da obra, seção 6): um item por gesto,
    na ordem em que foram feitos, com o instante de cada um."""
    itens=[]
    for gesto in gestos:
        classe,geocodigo,tipo,motivo=conferirGesto(gesto['classe'],gesto['geocodigo'],gesto['tipo'],gesto.get('motivo'))
        item={'classe':classe,'geocodigo':geocodigo,'tipo':tipo,'atividade_id':int(atividade_id),
              'ocorrido_em':instanteDoGesto(gesto['ocorrido_em'])}
        if motivo is not None: item['motivo']=motivo
        itens.append(item)
    return {'gestos':itens}


def marcarGestosEnviados(caminho,ids,enviado_em=None):
    """Marca os gestos aceitos pelo SAP 3.0 (SAP Gerente, "Devolver campo"): a devolução repetida
    não os manda de novo."""
    ids=[int(i) for i in ids]
    if not ids: return 0
    quando=instante(enviado_em) if enviado_em else datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    db=_escrita(caminho)
    try:
        cursor=db.execute('UPDATE '+TABELA_GESTOS+' SET enviado_em = ? WHERE enviado_em IS NULL AND id IN ('+
                          ', '.join('?' for _ in ids)+')',(quando,*ids))
        return cursor.rowcount
    except sqlite3.Error as erro:
        raise SapCampoError('Não foi possível marcar os gestos enviados no arquivo '+_nome(caminho)+': '+str(erro)) from None
    finally:
        db.close()
