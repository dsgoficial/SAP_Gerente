# -*- coding: utf-8 -*-
"""Execução do wizard "Novo Lote": cria tudo, na ordem certa, a partir de um único pedido.

Sem Qt: conversa só com o SAP (`sap`), com o controller do plugin (processamentos do DSGTools e
carga das unidades de trabalho) e com o `qgis` do plugin (conversão de geometria). O processo
guarda o que já criou; se um passo falhar, `executar()` pode ser chamado de novo e continua
dali, sem repetir o que já foi feito.

Ordem: projeto, banco de edição, lote e bloco, perfis e etapas, produtos, unidades de trabalho,
atividades.
"""
import uuid
import logging

from SAP_Gerente.modules.sap.wizard import novoLoteRapidoState as W

logger = logging.getLogger(__name__)


class ErroPasso(Exception):
    """Falha esperada de um passo, já escrita em linguagem de quem usa."""


class Pedido(object):
    """Tudo o que o wizard precisa para criar o lote (os campos têm padrão)."""

    def __init__(self, nome, linhaId, analise, projetoId=None, abreviacao=None, descricao=None,
                 bancoId=None, bancoNovo=None, blocoNome=W.DEFAULT_BLOCK_NAME,
                 blocoPrioridade=W.DEFAULT_BLOCK_PRIORITY, cq=W.CQ_DEFAULT, modeloId=None,
                 divisao=W.DEFAULT_SPLIT_PARAM, epsg=W.DEFAULT_WORK_UNIT_EPSG, sobreposicao=W.DEFAULT_OVERLAP):
        self.nome = nome.strip()
        self.linhaId = linhaId
        self.analise = analise              # saída de W.analisaIndices (sem erros)
        self.projetoId = projetoId          # None: cria um projeto com o nome do lote
        self.abreviacao = (abreviacao or W.sugereAbreviacao(nome)).strip()
        self.descricao = (descricao or nome).strip()
        self.bancoId = bancoId              # None: cadastra a conexão de `bancoNovo`
        self.bancoNovo = bancoNovo          # (endereço, porta, nome do banco, tipo)
        self.blocoNome = blocoNome.strip()
        self.blocoPrioridade = W.parseInt(blocoPrioridade)
        self.cq = cq
        self.modeloId = modeloId            # lote de onde copiar os perfis (None: não copia)
        self.divisao = divisao
        self.epsg = epsg
        self.sobreposicao = sobreposicao


class NovoLoteProcesso(object):
    PASSOS = ('projeto', 'banco', 'lote', 'perfis', 'produtos', 'unidades', 'atividades')
    ROTULOS = {
        'projeto': 'Projeto', 'banco': 'Banco de edição', 'lote': 'Lote e bloco',
        'perfis': 'Perfis e etapas', 'produtos': 'Produtos', 'unidades': 'Unidades de trabalho',
        'atividades': 'Atividades'
    }

    def __init__(self, sap, controller, qgis, pedido, log=None, testarBanco=None):
        self.sap = sap
        self.controller = controller
        self.qgis = qgis
        self.pedido = pedido
        self._log = log or (lambda texto, erro=False: None)
        self.testarBanco = testarBanco     # função (endereço, porta, banco) -> bool; pede login e senha
        self.ids = {'projeto': None, 'banco': None, 'lote': None, 'bloco': None}
        self.feitos = []
        self.produtos = 0
        self.unidades = 0
        self.avisos = []

    # ---- execução -----------------------------------------------------------

    def concluido(self):
        return len(self.feitos) == len(self.PASSOS)

    def executar(self):
        """Roda os passos que faltam. Devolve True se terminou tudo."""
        for passo in self.PASSOS:
            if passo in self.feitos:
                continue
            self._log('{0}...'.format(self.ROTULOS[passo]))
            try:
                getattr(self, '_' + passo)()
            except ErroPasso as e:
                self._log('{0}: {1}'.format(self.ROTULOS[passo], e), True)
                return False
            except Exception as e:
                logger.warning('Falha ignorada em NovoLoteProcesso.%s', passo, exc_info=True)
                self._log('{0}: falha inesperada ({1}).'.format(self.ROTULOS[passo], e), True)
                return False
            self.feitos.append(passo)
        return True

    def resumo(self):
        texto = 'Lote "{0}" cadastrado: {1} produto(s), {2} unidade(s) de trabalho, atividades criadas.'.format(
            self.pedido.nome, self.produtos, self.unidades)
        if self.avisos:
            texto += '\n' + '\n'.join(self.avisos)
        return texto

    # ---- passos -------------------------------------------------------------

    def _projeto(self):
        p = self.pedido
        if p.projetoId:
            self.ids['projeto'] = p.projetoId
            self._log('Projeto existente escolhido.')
            return
        todos = self.sap.getAllProjects() or []
        existente = W.findByName(todos, p.nome)
        if existente:
            if existente.get('status_id') != W.STATUS_EM_EXECUCAO:
                raise ErroPasso('já existe um projeto finalizado chamado "{0}". Escolha outro nome para o lote.'.format(p.nome))
            self.ids['projeto'] = existente['id']
            self._log('Projeto "{0}" já existia e foi reaproveitado.'.format(p.nome))
            return
        abreviacao = W.abreviacaoUnica(p.abreviacao, [x.get('nome_abrev') for x in todos])
        self.sap.createProjects([{
            'nome': p.nome, 'nome_abrev': abreviacao, 'descricao': p.descricao,
            'status_id': W.STATUS_EM_EXECUCAO
        }])
        criado = W.findByName(self.sap.getProjects(), p.nome)
        if not criado:
            raise ErroPasso('o projeto foi enviado mas não apareceu na relista. Confira o login e o servidor.')
        self.ids['projeto'] = criado['id']
        self._log('Projeto "{0}" criado.'.format(p.nome))

    def _banco(self):
        p = self.pedido
        if p.bancoId:
            self.ids['banco'] = p.bancoId
            self._log('Conexão existente escolhida.')
            return
        endereco, porta, banco, tipo = p.bancoNovo
        configuracao = '{0}:{1}/{2}'.format(endereco.strip(), str(porta).strip(), banco.strip())
        existente = W.findByName(self.sap.getProductionData(), configuracao, key='configuracao_producao')
        if existente:
            self.ids['banco'] = existente['id']
            self._log('A conexão {0} já estava cadastrada.'.format(configuracao))
            return
        if self.testarBanco is None or not self.testarBanco(endereco.strip(), str(porta).strip(), banco.strip()):
            raise ErroPasso('sem conexão com o banco. Confira endereço, porta, nome, login e senha.')
        self.sap.createProductionData([{'configuracao_producao': configuracao, 'tipo_dado_producao_id': tipo}])
        criado = W.findByName(self.sap.getProductionData(), configuracao, key='configuracao_producao')
        if not criado:
            raise ErroPasso('a conexão foi enviada mas não apareceu na relista.')
        self.ids['banco'] = criado['id']
        self._log('Conexão {0} cadastrada.'.format(configuracao))

    def _lote(self):
        p = self.pedido
        denominador = p.analise['denominador']
        lote = W.findByName(self.sap.getAllLots(), p.nome)
        if lote:
            igual = (lote.get('linha_producao_id') == p.linhaId and lote.get('projeto_id') == self.ids['projeto']
                     and lote.get('denominador_escala') == denominador)
            if not igual:
                raise ErroPasso('já existe um lote chamado "{0}" com outra linha, projeto ou escala.'.format(p.nome))
            self._log('Lote "{0}" já existia (tentativa anterior) e foi reaproveitado.'.format(p.nome))
        else:
            self.sap.createLots([{
                'nome': p.nome, 'nome_abrev': p.abreviacao, 'descricao': p.descricao,
                'denominador_escala': denominador, 'projeto_id': self.ids['projeto'],
                'linha_producao_id': p.linhaId, 'status_id': W.STATUS_EM_EXECUCAO
            }])
            lote = W.findByName(self.sap.getAllLots(), p.nome)
            if not lote:
                raise ErroPasso('o lote foi enviado mas não apareceu na relista. Confira o login e o servidor.')
        self.ids['lote'] = lote['id']

        blocos = [b for b in self.sap.getAllBlocks() if b.get('lote_id') == lote['id']]
        bloco = W.findByName(blocos, p.blocoNome)
        if not bloco:
            self.sap.createBlocks([{
                'nome': p.blocoNome, 'prioridade': p.blocoPrioridade, 'lote_id': lote['id'],
                'status_id': W.STATUS_EM_EXECUCAO
            }])
            blocos = [b for b in self.sap.getAllBlocks() if b.get('lote_id') == lote['id']]
            bloco = W.findByName(blocos, p.blocoNome)
            if not bloco:
                raise ErroPasso('o bloco foi enviado mas não apareceu na relista.')
        self.ids['bloco'] = bloco['id']
        self._log('Lote "{0}" e bloco "{1}" prontos.'.format(p.nome, p.blocoNome))

    def _perfis(self):
        p = self.pedido
        fases = [f for f in self.sap.getPhases() if f.get('linha_producao_id') == p.linhaId]
        if not fases:
            raise ErroPasso('a linha de produção não tem fases cadastradas.')
        if p.modeloId:
            self.sap.copySetupLot(W.copyPayload(p.modeloId, self.ids['lote']))
            self._log('Perfis copiados do lote-modelo.')
        else:
            self.avisos.append('Não havia lote-modelo nesta linha: configure os perfis (estilos, menus, regras, '
                               'modelos) nos gerenciadores.')
            self._log('Sem lote-modelo: os perfis não foram copiados.')
        for fase in fases:
            self.controller.createDefaultStep(p.cq, fase['fase_id'], self.ids['lote'])
        self._log('Etapas criadas em {0} fase(s) ("{1}").'.format(len(fases), W.CQ_NAMES[p.cq]))

    def _produtos(self):
        p = self.pedido
        existentes = self.sap.getProductsByLot(self.ids['lote'])
        if existentes:
            self.produtos = len(existentes)
            self._log('O lote já tinha {0} produto(s) (tentativa anterior).'.format(self.produtos))
            return
        a = p.analise
        try:
            molduras = self.controller.generateFramesFromIndex({
                'scaleIndex': a['escalaIdx'], 'index': ','.join(a['indices']),
                'crs': W.FRAME_CRS, 'indexType': a['tipo']
            })
        except Exception as e:
            logger.warning('Falha ignorada em NovoLoteProcesso._produtos', exc_info=True)
            raise ErroPasso('não foi possível gerar as molduras ({0}). Confira os MI.'.format(e))
        produtos = []
        for feicao in molduras.getFeatures():
            geometria = self._multi(feicao.geometry())
            produtos.append({
                'uuid': str(uuid.uuid4()),
                # O nome da folha (topônimo) não se deduz do MI: fica em branco, para ser
                # preenchido depois em Gerenciar Produtos.
                'nome': '',
                'mi': self._texto(feicao['mi']),
                'inom': self._texto(feicao['inom']),
                'denominador_escala': str(a['denominador']),
                'edicao': '1',
                'geom': self.qgis.geometryToEwkt(geometria, W.FRAME_CRS, 'EPSG:4326')
            })
        if not produtos:
            raise ErroPasso('nenhuma moldura foi gerada. Confira os MI.')
        faltando = self._faltando(a, produtos)
        if faltando:
            raise ErroPasso('não foi possível gerar a moldura de: {0}.'.format(', '.join(faltando)))
        self.sap.createProducts(self.ids['lote'], produtos)
        criados = self.sap.getProductsByLot(self.ids['lote'])
        if not criados:
            raise ErroPasso('nenhum produto apareceu no lote. Confira o login e os dados.')
        self.produtos = len(criados)
        self.avisos.append('O nome das folhas ficou em branco (preencha em Gerenciar Produtos) e o uuid foi '
                           'gerado automaticamente.')
        self._log('{0} produto(s) criados (1:{1}; geometria em EPSG:{2}).'.format(self.produtos, a['denominador'], W.EPSG_GEOMETRIA))

    def _unidades(self):
        p = self.pedido
        existentes = self.sap.getWorkUnitsByLot(self.ids['lote'])
        if existentes:
            self.unidades = len(existentes)
            self._log('O lote já tinha {0} unidade(s) de trabalho (tentativa anterior).'.format(self.unidades))
            return
        subfases = sorted({s['subfase_id'] for s in self.sap.getSubphases() if s.get('linha_producao_id') == p.linhaId})
        if not subfases:
            raise ErroPasso('a linha de produção não tem subfases cadastradas.')
        camadas = []
        try:
            molduras = self._camadaMolduras(self.sap.getProductsByLot(self.ids['lote']))
            camadas.append(molduras)
            camadaUt = self.controller.createWorkUnitSimple({
                'layerId': molduras.id(), 'layer': molduras, 'overlap': p.sobreposicao,
                'epsg': str(p.epsg), 'bloco_id': self.ids['bloco'], 'dado_producao_id': self.ids['banco'],
                'param': p.divisao, 'onlySelected': False
            })
            camadas.append(camadaUt)
            campos = [campo.name() for campo in camadaUt.fields()]
            faltando = [c for c in W.WORK_UNIT_FIELDS if c not in campos]
            if faltando:
                raise ErroPasso('a camada de unidades gerada não tem os campos {0}.'.format(', '.join(faltando)))
            self.controller.loadSapWorkUnits(
                camadaUt, self.ids['lote'], subfases, False, {c: c for c in W.WORK_UNIT_FIELDS})
            unidades = self.sap.getWorkUnitsByLot(self.ids['lote'])
        except ErroPasso:
            raise
        except Exception as e:
            logger.warning('Falha ignorada em NovoLoteProcesso._unidades', exc_info=True)
            raise ErroPasso('não foi possível gerar ou carregar as unidades de trabalho ({0}).'.format(e))
        finally:
            self._removeCamadas(camadas)
        if not unidades:
            raise ErroPasso('nenhuma unidade de trabalho apareceu no lote. Confira o login e as mensagens do QGIS.')
        self.unidades = len(unidades)
        self._log('{0} unidade(s) de trabalho criadas (folha dividida em {1}, EPSG {2}; geometria em {3}).'.format(
            self.unidades, dict((v, k) for k, v in W.SPLIT_OPTIONS).get(p.divisao, p.divisao), p.epsg, W.EPSG_GEOMETRIA))

    def _atividades(self):
        dados = {'lote_id': self.ids['lote']}
        dados.update(W.activityFlags(self.pedido.cq))
        self.sap.createAllActivities(dados)
        self._log('Atividades criadas.')

    # ---- apoio --------------------------------------------------------------

    @staticmethod
    def _texto(valor):
        if valor is None or str(valor) == 'NULL':
            return ''
        return str(valor)

    @staticmethod
    def _multi(geometria):
        from qgis import core
        geometria = core.QgsGeometry(geometria)
        # O SAP recusa POLYGON no produto; o gridzonegenerator devolve POLYGON.
        geometria.convertToMultiType()
        return geometria

    @staticmethod
    def _faltando(analise, produtos):
        """Índices pedidos que não geraram moldura (compara sem zeros à esquerda)."""
        if analise['tipo'] == W.INDEX_TYPE_INOM:
            gerados = {x['inom'].upper() for x in produtos}
            return [i for i in analise['indices'] if i.upper() not in gerados]
        gerados = {x['mi'].lstrip('0').upper() for x in produtos}
        return [i for i in analise['indices'] if i.lstrip('0').upper() not in gerados]

    @staticmethod
    def _camadaMolduras(produtos):
        """Camada temporária (no projeto, que o processamento exige) com as molduras dos produtos."""
        from qgis import core
        if not produtos:
            raise ErroPasso('o lote não tem produtos.')
        camada = core.QgsVectorLayer('MultiPolygon?crs=EPSG:4326', 'molduras do lote', 'memory')
        feicoes = []
        for produto in produtos:
            feicao = core.QgsFeature()
            feicao.setGeometry(core.QgsGeometry.fromWkt(produto['geom'].split(';', 1)[-1]))  # tira SRID=4326;
            feicoes.append(feicao)
        camada.dataProvider().addFeatures(feicoes)
        camada.updateExtents()
        core.QgsProject.instance().addMapLayer(camada)
        return camada

    @staticmethod
    def _removeCamadas(camadas):
        """As camadas temporárias só servem à geração: saem do projeto ao final."""
        from qgis import core
        for camada in camadas:
            try:
                core.QgsProject.instance().removeMapLayer(camada.id())
            except Exception:
                logger.warning('Falha ignorada em NovoLoteProcesso._removeCamadas', exc_info=True)
