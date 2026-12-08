from qgis.PyQt.QtCore import QObject
from SAP_Gerente.factories.functionsSettingsSingleton import FunctionsSettingsSingleton
from SAP_Gerente.factories.widgetFactory import WidgetFactory
from SAP_Gerente.modules.utils.factories.utilsFactory import UtilsFactory
from SAP_Gerente.modules.dsgTools.factories.processingQgisFactory import ProcessingQgisFactory
from qgis.utils import iface
from qgis import gui, core
from SAP_Gerente.modules.sap.api.contrato import (
    datasetParaCamada, mensagemComDescarte, descarteFalhou, basesVersionadas,
    descartesEmAndamento, semDescartesConcluidos
)

from PyQt6 import sip
import os
import re

class MToolCtrl(QObject):

    def __init__(self,
            qgis,
            sapCtrl,
            functionsSettings=None,
            messageFactory=None,
            widgetFactory=None,
            processingFactoryDsgTools=None
        ):
        super(MToolCtrl, self).__init__()
        self.qgis = qgis
        self.processingFactoryDsgTools = processingFactoryDsgTools or ProcessingQgisFactory()
        self.messageFactory = messageFactory or UtilsFactory().createMessageFactory()
        self.widgetFactory = widgetFactory or WidgetFactory()
        self.functionsSettings = functionsSettings or FunctionsSettingsSingleton.getInstance()
        self.sapCtrl = sapCtrl
        self.dockSap = None
        self.aProfProdRelDlg = None
        self.cProfProdDlg = None
        self.userProfEditDlg = None
        self.menuBarActions = []
        self.createActionsMenuBar()
        self.createMenuBar() 
        self.qgis.on('ReadProject', self.removeDockSap)
        self.qgis.on('NewProject', self.removeDockSap)

    def showErrorMessageBox(self, parent, title, message):
        parent = self.qgis.getMainWindow() if not parent else parent
        errorMessageBox = self.messageFactory.createMessage('ErrorMessageBox')
        errorMessageBox.show(parent, title, message)

    def showInfoMessageBox(self, parent, title, message):
        parent = self.qgis.getMainWindow() if not parent else parent
        infoMessageBox = self.messageFactory.createMessage('InfoMessageBox')
        infoMessageBox.show(parent, title, message)

    def _executeCrud(self, widgetName, sapMethod, refreshMethod, data):
        try:
            message = sapMethod(data)
            self.showInfoMessageBox(None, 'Aviso', message)
        except Exception as e:
            self.showErrorMessageBox(None, 'Aviso', str(e))

    def createMenuBar(self):
        self.menuBarMain = self.qgis.addMenuBar('SAP Gerente')
        for action in self.getMenuBarActions():
            self.menuBarMain.addAction(action)
        self.menuBarMain.setDisabled(True)

    def createActionsMenuBar(self):
        menuBarActions = []
        for actionConfig in self.getMenuBarActionSettings():
            action = self.qgis.createAction(
                actionConfig['name'],
                actionConfig['iconPath'],
                actionConfig['callback'],
                actionConfig['shortcut']
            )
            menuBarActions.append(action)
        self.setMenuBarActions(menuBarActions)

    def setMenuBarActions(self, menuBarActions):
        self.menuBarActions = menuBarActions

    def getMenuBarActions(self):
        return self.menuBarActions

    def getMenuBarActionSettings(self):
        return []

    def loadDockSap(self):
        self.dockSap = self.widgetFactory.create(
            'DockSap', 
            self, 
            self.qgis,
            self.sapCtrl
        )
        self.qgis.addDockWidget(self.dockSap)
        self.disableMenuBar(False)

    def removeDockSap(self):
        self.qgis.removeDockWidget(self.dockSap) if self.dockSap else ''

    def disableMenuBar(self, b):
        self.menuBarMain.setDisabled(b)

    def getValuesFromLayer(self, functionName, fieldName, raiseOnError=False):
        # A chave da função vem do widget: uma chave sem configuração (a
        # 2.5.0 tinha "resetEstimatedTimeAndDifficultys", com um "s" a mais)
        # vira mensagem, e nunca um KeyError que derruba o botão.
        values = []
        try:
            try:
                fieldSettings = self.functionsSettings.getSettings(functionName, fieldName)
            except KeyError:
                raise Exception(
                    'A função "{0}" não tem camada configurada para extrair "{1}".'.format(functionName, fieldName)
                ) from None
            for layerOptions in fieldSettings:
                values = self.qgis.getFieldValuesFromLayer(
                    layerOptions['layerName'],
                    layerOptions['fieldName'],
                    layerOptions['allSelection'],
                    layerOptions['chooseAttribute']
                )
                if values:
                    break
            return ",".join([ str(fid) for fid in values ])
        except Exception as e:
            if raiseOnError:
                raise
            if self.dockSap:
                self.dockSap.showError('Aviso', str(e))
            else:
                self.showErrorMessageBox(None, 'Aviso', str(e))
            return ''

    def createWorkUnitSimple(self, data):
        if data['onlySelected']:
            extractSelectedFeatures = self.processingFactoryDsgTools.createProcessing('ExtractSelectedFeatures')
            result = extractSelectedFeatures.run(data)
            data['layer'] = result['OUTPUT']
        splitPolygons = self.processingFactoryDsgTools.createProcessing('SplitPolygons')
        result = splitPolygons.run(data)

        temporaryLayer = self.qgis.generateWorkUnitSimple(
            result['OUTPUT'], 
            data['epsg'], 
            data['dado_producao_id']
        )
        deaggregator = self.processingFactoryDsgTools.createProcessing('Deaggregator')
        deaggregator.run({'layerId': temporaryLayer.id()})
        return temporaryLayer


    def applyStylesOnLayers(self, stylesData):
        self.qgis.applyStylesOnLayers(stylesData)

    def updateSapStyles(self, data):
        self._executeCrud('MStyles', self.sapCtrl.updateStyles, self.sapCtrl.getStyles, data)

    def loadLayersQgisProject(self, projectInProgress, lot, lotInProgress):
        # SAP 3.0, 2.5.0 (decisão do chefe, 2026-12-03): as camadas vêm do
        # catálogo `GET /camadas_acompanhamento` e abrem pelo provedor
        # `sapacompanhamento` (só leitura, delta de 10 s), sem a credencial do
        # banco (`/banco_dados`) e sem camada `postgres`. O nome no servidor
        # (`lote_<L>_linha_<P>`, `lote_<L>_subfase_<S>`, `lote`) é o
        # `uri().table()` da camada, como era o da view, e o rótulo na árvore
        # continua o nome da subfase, da linha ou "lote".
        #
        # O LOTE NO LUGAR DO BLOCO (2.6.0, SAP 3.57.0): a camada única `lote`
        # (tipo `lotes`, uma feição por lote do acervo com unidade de trabalho)
        # substitui a `bloco`. Com um lote escolhido, o catálogo vem com
        # `?lote=<id>` (só as camadas de linha e de subfase daquele lote, já
        # recortadas no servidor) e a camada `lote` filtra a feição por
        # `"id" = <id>`; a subfase não tem mais coluna de bloco a filtrar.
        catalogo = self.sapCtrl.getCamadasAcompanhamento(projectInProgress, lot, lotInProgress)
        camadas = (catalogo or {}).get('camadas') or []

        if not camadas:
            self.showInfoMessageBox(self.dockSap, 'Aviso', 'Sem camadas de acompanhamento!')
            return

        server = self.sapCtrl.getServer()

        # O id no fim do nome é o da subfase ou o da linha de produção.
        subphaseNames = {
            s['subfase_id']: s['subfase'] for s in self.sapCtrl.getSubphases()
        }
        lineNames = {
            l['linha_producao_id']: l['linha_producao'] for l in self.sapCtrl.getProductionLines()
        }

        groupBase = self.qgis.addLayerGroup('Acompanhamento')
        groupLotes = self.qgis.addLayerGroup('Lotes', groupBase)
        groupLote = self.qgis.addLayerGroup('Lote', groupBase)
        groupSubfase = self.qgis.addLayerGroup('Subfase', groupBase)

        layout = {
            'lotes': [],
            'lote': {},
            'subfase': {}
        }

        for camada in camadas:
            tipo = camada['tipo']
            if tipo == 'lotes':
                layout['lotes'].append((camada['nome'], 'lote'))
                continue
            projectName = camada['projeto']
            loteName = camada['lote']
            idNoFim = int(camada['nome'].split('_')[-1])
            if tipo == 'lote':
                # um lote do acervo atravessa linhas: uma camada por linha
                layout['lote'].setdefault(projectName, []).append((
                    camada['nome'],
                    '{0} - {1}'.format(loteName, lineNames.get(idNoFim, idNoFim))
                ))
            elif tipo == 'subfase':
                if idNoFim not in subphaseNames:
                    continue
                layout['subfase'].setdefault(projectName, {}).setdefault(loteName, []).append((
                    camada['nome'], subphaseNames[idNoFim]
                ))

        falhas = []

        def carregar(nome, rotulo, grupo):
            try:
                return self.qgis.loadAcompanhamentoLayer(server, nome, rotulo, grupo)
            except Exception as e:
                falhas.append(str(e))
                return None

        for nome, rotulo in layout['lotes']:
            lotsMapLayer = carregar(nome, rotulo, groupLotes)
            if lotsMapLayer is None:
                continue
            if lot:
                lotsMapLayer.setSubsetString('"id" = {}'.format(int(lot['id'])))
            else:
                # O status do lote é dominio.tipo_status_execucao (o nome dele
                # na coluna `lote_status`), e "em andamento" é não encerrado.
                lotsMapLayer.setSubsetString("lote_status NOT IN ('Concluído', 'Concluído parcialmente')")

        for project in layout['lote']:
            group = self.qgis.addLayerGroup(project, groupLote)
            for nome, rotulo in layout['lote'][project]:
                carregar(nome, rotulo, group)

        for project in layout['subfase']:
            group = self.qgis.addLayerGroup(project, groupSubfase)
            for lote in layout['subfase'][project]:
                groupLoteSubfase = self.qgis.addLayerGroup(lote, group)
                groupLoteSubfase.setIsMutuallyExclusive(True)
                for nome, rotulo in sorted(layout['subfase'][project][lote], key=lambda item: int(item[0].split('_')[-1])):
                    subphaseMapLayer = carregar(nome, rotulo, groupLoteSubfase)
                    if subphaseMapLayer is None:
                        continue
                    iface.setActiveLayer(subphaseMapLayer)

        groupSubfase.removeChildrenGroupWithoutLayers()
        if falhas:
            self.showErrorMessageBox(
                self.dockSap, 'Aviso',
                'Camadas de acompanhamento não carregadas:\n{0}'.format('\n'.join(falhas))
            )

    def activeRemoveByClip(self):
        self.qgis.activeMapToolByToolName('removeByClip')

    def activeRemoveByIntersect(self):
        self.qgis.activeMapToolByToolName('removeByIntersect')

    def getSapLayers(self, parent=None):
        try:
            return self.sapCtrl.getLayers()
        except Exception as e:
            self.showErrorMessageBox(parent, 'Aviso', str(e))
        return []

    def importLayers(self, layersImported, parent=None):
        # Quem chama é o próprio diálogo "Importar Camadas", que se recarrega
        # depois. A fábrica de widgets não tem `MImportLayers` (devolvia None e
        # o import quebrava DEPOIS de gravar no servidor).
        try:
            message = self.sapCtrl.importLayers(layersImported)
            if message:
                self.showInfoMessageBox(parent, 'Aviso', message)
            return message
        except Exception as e:
            self.showErrorMessageBox(parent, 'Aviso', str(e))
        return None

    def getLayersFromVersionamento(self, repoId, parent=None):
        # Toda produção é base versionada (dado de produção tipo 4, desde a
        # 2.4.0): as camadas são os datasets do repositório no serviço, lidos
        # pelo repasse do SAP, sem PostGIS.
        try:
            return [
                datasetParaCamada(nome)
                for nome in self.sapCtrl.getVersionamentoDatasets(repoId)
            ]
        except Exception as e:
            self.showErrorMessageBox(parent, 'Aviso', str(e))
        return []

    def getSapSubphases(self):
        return self.sapCtrl.getSubphases()

    def getActiveProductionLines(self):
        return self.sapCtrl.getActiveProductionLines()

    def getSapPhases(self):
        return self.sapCtrl.getPhases()

    def getSapStepsByFeatureId(self, featureIdList):
        subphaseIdSet = set()
        for featureId in featureIdList:
            featid = self.qgis.getActiveLayerAttribute(featureId, 'subfase_id')
            subphaseIdSet.add(featid)
            if len(subphaseIdSet) > 1:
                break

        if len(subphaseIdSet) > 1:
            raise Exception("Verificar unidades de trabalho selecionadas para que a seleção contenha apenas uma subfase")
        featureId = featureIdList[0]
        subphaseId = self.qgis.getActiveLayerAttribute(featureId, 'subfase_id')
        loteId = self.qgis.getActiveLayerAttribute(featureId, 'lote_id')
        steps = self.getSapSteps()
        return [ 
            step for step in steps \
                if step['subfase_id'] == subphaseId and step['lote_id'] == loteId
        ]

    def getSapSteps(self):
        return self.sapCtrl.getSteps()

    def getSapStepsByTag(self, tag, withDuplicate=False, numberTag='', tagFilter=('', ''), sortByTag='', exactMatch=False):
        def defaultOrder(elem):
            return elem['ordem_fase']
        def atoi(text):
            return int(text) if text.isdigit() else text
        def orderBy(elem):
            return [ atoi(c) for c in re.split(r'(\d+)', elem[sortByTag].lower()) ]
        steps = self.sapCtrl.getSubphases()
        steps.sort(key=defaultOrder)
        if tagFilter[0] and tagFilter[1]:
            steps = [ s for s in steps if s[tagFilter[0]] == tagFilter[1]]
        selectedSteps = []
        for step in steps:
            value = step[tag]
            if exactMatch:
                tagTest = [ t[tag] for t in selectedSteps if str(value).lower() == str(t[tag]).lower() ]
            else:
                tagTest = [ t[tag] for t in selectedSteps if str(value).lower() in str(t[tag]).lower() ]
            if not(withDuplicate) and tagTest:
                continue
            if numberTag:
                number = len([ t for t in selectedSteps if str(step[numberTag]).lower() in str(t[numberTag]).lower() ]) + 1
                step[numberTag] = "{0} {1}".format(step[numberTag], number)
            selectedSteps.append(step)
        if sortByTag:
            selectedSteps.sort(key=orderBy)
        return selectedSteps

    def getQgisComboBoxPolygonLayer(self):
        return self.qgis.getWidgetByName('comboBoxPolygonLayer')

    def getQgisComboBoxProjection(self):
        return self.qgis.getWidgetByName('comboBoxProjection')

    def loadSapWorkUnits(self, layer, lotId, subphaseIds, onlySelected, associatedFields):
        features = self.qgis.dumpFeatures(layer, onlySelected)
        fieldsType = {
            'disponivel' : bool,
            'dado_producao_id' : int,
            'prioridade' : int,
            'dificuldade' : int,
            'tempo_estimado_minutos' : int
        }
        workUnits = []
        for feat in features:
            data = {}
            for field in associatedFields:
                value = str(feat[ associatedFields[field]])
                try:
                    data[field] = fieldsType[field](value) if field in fieldsType else value
                except Exception:
                    self.showErrorMessageBox(self.dockSap, 'Aviso', f'Tipo do campo ${field} inválido!')
                    return
            data['geom'] = self.qgis.geometryToEwkt( feat['geometry'], layer.crs().authid(), 'EPSG:4326' )
            if not self.qgis.isValidEpsg(data['epsg']):
                self.showErrorMessageBox(self.dockSap, 'Aviso', 'Há "EPSG" inválido!')
                return
            workUnits.append(data)
        invalidWorkUnits = [ 
            p for p in workUnits 
            if [
                True for k in p.keys()
                if p[k] is None
            ]
        ]
        if invalidWorkUnits:
            self.showErrorMessageBox(self.dockSap, 'Aviso', 'Há feições com dados nulo. Para carregar unidades de trabalho as feições só podem ter a observação nula.')
            return
        try:
            message = self.sapCtrl.loadWorkUnit(lotId, subphaseIds, workUnits)
            self.showInfoMessageBox(None, 'Aviso', message)
        except Exception as e:
            self.showErrorMessageBox(None, 'Aviso', str(e))

    def advanceSapActivityToNextStep(self, activityIds, endStep):
        self.sapCtrl.advanceActivityToNextStep(
            activityIds, 
            endStep
        )

    def getSapLots(self):
        return self.sapCtrl.getLots()

    def getSapAssociationStrategies(self):
        return self.sapCtrl.getAssociationStrategies()

    def associateSapInputs(self, workspacesIds, inputGroupId, associationStrategyId, defaultPath):
        self.sapCtrl.associateInputs(workspacesIds, inputGroupId, associationStrategyId, defaultPath)

    def deleteSapUserActivities(self, userId):
        self.sapCtrl.deleteUserActivities(userId)

    def copySapWorkUnit(self, workspacesIds, stepIds, associateInputs):
        self.sapCtrl.copyWorkUnit(workspacesIds, stepIds, associateInputs)

    def getSapProductionProfiles(self):
        return self.sapCtrl.getProductionProfiles()

    def createSapPriorityGroupActivity(self, activityIds, priority, profileId):
        self.sapCtrl.createPriorityGroupActivity(
            activityIds, 
            priority, 
            profileId
        )

    def deleteSapActivities(self, activityIds):
        self.sapCtrl.deleteActivities(
            activityIds
        )

    def deleteSapAssociatedInputs(self, workspacesIds, inputGroupId):
        self.sapCtrl.deleteAssociatedInputs(workspacesIds, inputGroupId) 

    def deleteSapWorkUnits(self, workspacesIds):
        self.sapCtrl.deleteWorkUnits(workspacesIds)       

    def fillSapCommentActivity(self, activityIds, commentActivity, commentWorkspace):
        self.sapCtrl.fillCommentActivity(
            activityIds, 
            commentActivity, 
            commentWorkspace
        )

    def getSapCommentsByActivity(self, activityId):
        return self.sapCtrl.getCommentsByActivity(activityId)

    def lockSapWorkspace(self, workspacesIds):
        self.sapCtrl.lockWorkspace(workspacesIds)

    def sessaoParaOperador(self):
        # Decisão do chefe, 2026-12-03: a atividade aberta pelo Gerente no SAP
        # Operador é SÓ PARA VER, com a sessão do GERENTE. O token vai como
        # FUNÇÃO (lido a cada pedido, renovado pelo re-login do Gerente num
        # 401), nunca como texto fixo. `servidor` é o endereço do SAP sem o
        # `/api` final, como o usuário o digita no login.
        servidor = self.sapCtrl.getServer() or ''
        if servidor.endswith('/api'):
            servidor = servidor[:-len('/api')]
        return {
            'servidor': servidor,
            'token': self.sapCtrl.getToken,
            'reautenticar': self.sapCtrl._reAuth,
            'somente_leitura': True
        }

    def openSapActivity(self, activityId):
        try:
            self.qgis.startSapFP(
                self.sapCtrl.getActivityDataById(activityId),
                self.sessaoParaOperador()
            )
        except Exception as e:
            self.showErrorMessageBox(None, 'Aviso', str(e))

    def openSapNextActivityByUser(self, userId, nextActivity):
        try:
            activityData = self.sapCtrl.getNextActivityDataByUser(userId, nextActivity)
            if not activityData['dados']:
                raise Exception('Usuário sem atividades!')
            self.qgis.startSapFP(
                activityData,
                self.sessaoParaOperador()
            )
            return True
        except Exception as e:
            self.showErrorMessageBox(None, 'Aviso', str(e))
            return False

    # Pausar, reiniciar e voltar devolvem o que mostrar: `{'texto', 'alerta'}`
    # com a mensagem do servidor e, quando vier, o resultado do descarte do
    # clone do versionamento (`alerta` quando ele falhou, com a providência),
    # ou False quando a chamada falhou e o erro já foi mostrado por `checkError`.
    def _resultadoMaquinaEstado(self, resposta):
        if not resposta:
            return False
        resposta = self._repetirDescartesEmAndamento(resposta)
        return {
            'texto': mensagemComDescarte(resposta),
            'alerta': descarteFalhou(resposta)
        }

    def _repetirDescartesEmAndamento(self, resposta):
        # O descarte do clone que reiniciar ou voltar deixou seguindo no serviço
        # (`dados.versionamento.em_andamento`, obra retomável 3 do servidor): o
        # gerente o repete sozinho pelo descarte do repositório, que confere a
        # MESMA tarefa e espera com a barra de progresso (decisão do chefe de
        # 2026-12-06). O que o gerente parar de esperar, ou falhar, fica na
        # mensagem para o "Descartar" de "Acompanhar Versionamento".
        concluidos = []
        for item in descartesEmAndamento(resposta):
            motivo = (
                'Repetição do descarte do clone da atividade {0}, que seguia no serviço de versionamento '
                'depois da operação do gerente.'.format(item.get('atividade_id'))
            )
            if not self.sapCtrl.descartarRepositorio(item['repositorio_id'], motivo):
                break
            concluidos.append(item['repositorio_id'])
        return semDescartesConcluidos(resposta, concluidos)

    def pauseSapActivity(self, workspacesIds):
        return self._resultadoMaquinaEstado(self.sapCtrl.pauseActivity(workspacesIds))

    def restartSapActivity(self, workspacesIds):
        return self._resultadoMaquinaEstado(self.sapCtrl.restartActivity(workspacesIds))

    def returnSapActivityToPreviousStep(self, activityIds, preserveUser):
        return self._resultadoMaquinaEstado(
            self.sapCtrl.returnActivityToPreviousStep(activityIds, preserveUser)
        )

    def setSapPriorityActivity(self, activityIds, priority, userId):
        self.sapCtrl.setPriorityActivity(activityIds, priority, userId)

    def unlockSapWorkspace(self, workspacesIds):
        self.sapCtrl.unlockWorkspace(workspacesIds)
    
    def getSapProductionData(self):
        return self.sapCtrl.getProductionData()

    def getSapBasesVersionadas(self):
        # Os dados de produção que o Gerente opera: só a base versionada (tipo
        # 4). Um servidor 3.37.0 ainda lista linhas antigas dos tipos 1 a 3, que
        # ficam de fora de toda tela.
        return basesVersionadas(self.getSapProductionData())

    def getSapInputGroups(self):
        return self.sapCtrl.getInputGroups()

    def getSapStyleProfiles(self):
        try:
            return self.sapCtrl.getStyleProfiles()
        except Exception as e:
            self.dockSap.showError('Aviso', str(e))
            return []

    def deleteSapStyleProfiles(self, ids):
        self._executeCrud('MStyleProfiles', self.sapCtrl.deleteStyleProfiles, self.getSapStyleProfiles, ids)

    def getScreenLayers(self, functionName, fieldName):
        selectedlayers = self.qgis.getSelectedLayersTreeView()
        layerSettings = self.functionsSettings.getSettings(functionName, fieldName)
        values = []
        try:
            for layer in selectedlayers:
                tableName = layer.dataProvider().uri().table()
                for layerOptions in layerSettings:
                    if ( 
                            layerOptions['layerName'] != '*' and 
                            not( layerOptions['layerName'] in tableName ) 
                        ):
                        continue
                    values.append( tableName )
                    break
            return ",".join([ name for name in values ])
        except Exception as e:
            self.dockSap.showError('Aviso', str(e))
            return ''    

    def createScreens(self, primaryLayerNames, secundaryLayerNames):
        self.qgis.createScreens( primaryLayerNames, secundaryLayerNames )

    def getSapProjects(self):
        return self.sapCtrl.getProjects()

    def openAddProfileProductionSetting(self, parent, callback):
        if self.aProfProdRelDlg and not sip.isdeleted(self.aProfProdRelDlg):
            self.aProfProdRelDlg.close()
        self.aProfProdRelDlg = self.widgetFactory.create(
            'AddProfileProductionSetting', 
            self,
            parent
        )
        self.aProfProdRelDlg.loadProductionLines( self.getActiveProductionLines() )
        self.aProfProdRelDlg.loadSubphases( [] )
        self.aProfProdRelDlg.loadSteps( self.getSapStepType() )
        self.aProfProdRelDlg.save.connect(callback)
        self.aProfProdRelDlg.show()

    def openEditProfileProductionSetting(self, data, parent, callback):
        if self.aProfProdRelDlg and not sip.isdeleted(self.aProfProdRelDlg):
            self.aProfProdRelDlg.close()
        self.aProfProdRelDlg = self.widgetFactory.create(
            'AddProfileProductionSetting', 
            self,
            parent
        )
        self.aProfProdRelDlg.loadProductionLines( self.getActiveProductionLines() )
        self.aProfProdRelDlg.loadSubphases( self.getSapSubphases() )
        self.aProfProdRelDlg.loadSteps( self.getSapStepType() )
        self.aProfProdRelDlg.activeEditMode(True)
        self.aProfProdRelDlg.setCurrentId(data['id'])
        self.aProfProdRelDlg.setData(data)
        self.aProfProdRelDlg.save.connect(callback)
        self.aProfProdRelDlg.show()

    def getSapStepType(self):
        return self.sapCtrl.getStepType()

    def getSapQualityControlTypes(self):
        return self.sapCtrl.getQualityControlTypes()

    def openProductionProfileEditor(self, parent, callback):
        if self.userProfEditDlg and not sip.isdeleted(self.userProfEditDlg):
            self.userProfEditDlg.close()
        self.userProfEditDlg = self.widgetFactory.create(
            'ProductionProfileEditor', 
            self,
            parent
        )
        self.userProfEditDlg.loadProfiles( self.getSapProductionProfiles() )
        self.userProfEditDlg.save.connect(callback)
        self.userProfEditDlg.show()

    def openCreateProfileProduction(self, parent, callback):
        if self.cProfProdDlg and not sip.isdeleted(self.cProfProdDlg):
            self.cProfProdDlg.close()
        self.cProfProdDlg = self.widgetFactory.create(
            'CreateProfileProduction', 
            self,
            parent
        )
        self.cProfProdDlg.save.connect(callback)
        self.cProfProdDlg.show()

    def openEditProfileProduction(self, data, parent, callback):
        if self.cProfProdDlg and not sip.isdeleted(self.cProfProdDlg):
            self.cProfProdDlg.close()
        self.cProfProdDlg = self.widgetFactory.create(
            'CreateProfileProduction', 
            self,
            parent
        )
        self.cProfProdDlg.activeEditMode(True)
        self.cProfProdDlg.setData(data)
        self.cProfProdDlg.save.connect(callback)
        self.cProfProdDlg.show()

    def createSapProductionProfiles(self, data, parent):
        self.sapCtrl.createProductionProfiles(data)

    def updateSapProductionProfiles(self, data):
        self.sapCtrl.updateProductionProfiles(data)

    def deleteSapProductionProfiles(self, data, parent):
        self.sapCtrl.deleteProductionProfiles(data)

    def getSapProfileProductionStep(self):
        data = self.sapCtrl.getProfileProductionStep()
        subphases = self.getSapSubphases()
        stepTypes = self.getSapStepType()
        for d in data:
            subphase = next((s for s in subphases if s['subfase_id'] == d['subfase_id']), None)
            if subphase:
                d['subfase'] = subphase['subfase']
            stepType = next((s for s in stepTypes if s['code'] == d['tipo_etapa_id']), None)
            if stepType:
                d['tipo_etapa'] = stepType['nome']
        return data
            
    def createSapProfileProductionStep(self, data, parent):
        parent = parent if parent else self.qgis.getMainWindow()
        try:
            self.sapCtrl.createProfileProductionStep(data)
            self.showInfoMessageBox(parent, 'Aviso', 'Relacionamento criado com sucesso!')
        except Exception as e:
            self.showErrorMessageBox(parent, 'Aviso', str(e))
        
    def updateSapProfileProductionStep(self, data, parent):
        parent = parent if parent else self.qgis.getMainWindow()
        try:
            self.sapCtrl.updateProfileProductionStep(data)
            self.showInfoMessageBox(parent, 'Aviso', 'Relacionamento atualizado com sucesso!')
        except Exception as e:
            self.showErrorMessageBox(parent, 'Aviso', str(e))

    def deleteSapProfileProductionStep(self, data, parent):
        parent = parent if parent else self.qgis.getMainWindow()
        try:
            self.sapCtrl.deleteProfileProductionStep(data)
            self.showInfoMessageBox(parent, 'Aviso', 'Relacionamento deletado com sucesso!')
        except Exception as e:
            self.showErrorMessageBox(parent, 'Aviso', str(e))

    def getSapUserProfileProduction(self):
        data = self.sapCtrl.getUserProfileProduction()
        profiles = self.getSapProductionProfiles()
        for d in data:
            profile = next((p for p in profiles if p['id'] == d['habilitacao_id']), None)
            if profile:
                d['habilitacao'] = profile['nome']
        return data

    def deleteSapUserProfileProduction(self, data, parent):
        parent = parent if parent else self.qgis.getMainWindow()
        try:
            self.sapCtrl.deleteUserProfileProduction(data)
            self.showInfoMessageBox(parent, 'Aviso', 'Relacionamento deletado com sucesso!')
        except Exception as e:
            self.showErrorMessageBox(parent, 'Aviso', str(e))

    def createAllActivities(self, lotId):
        return self.sapCtrl.createAllActivities(lotId)

    def createDefaultStep(self, padraoCq, phaseId, lotId):
        return self.sapCtrl.createDefaultStep(padraoCq, phaseId, lotId)
    
    def deleteSAPUTWithoutActivity(self):
        self.sapCtrl.deleteUTWithoutActivity()
