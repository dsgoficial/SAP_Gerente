
class FunctionsSettings:

    def __init__(self):
        super(FunctionsSettings, self).__init__()

    def getSettings(self, functionName, fieldName):
        functionNames = {
            'advanceActivityToNextStep': self.getAdvanceActivityToNextStepSettings,
            'createPriorityGroupActivity': self.getCreatePriorityGroupActivitySettings,
            'fillComments': self.getFillCommentsSettings,
            'openActivity': self.getOpenActivitySettings,
            'lockWorkspace': self.getLockWorkspaceSettings,
            'pauseActivity': self.getPauseActivitySettings,
            'unlockWorkspace': self.getUnlockWorkspaceSettings,
            'restartActivity': self.getRestartActivitySettings,
            'setPriorityActivity': self.getSetPriorityActivitySettings,
            'returnActivityToPreviousStep': self.getReturnActivityToPreviousStepSettings,
            'deleteActivities': self.getDeleteActivities,
            'alterBlock': self.getAlterBlock,
            'createActivities': self.getCreateActivities,
            'deleteWorkUnits': self.getDeleteWorkUnitsSettings,
            'associateInputs': self.getAssociateInputsSettings,
            'copyWorkUnit': self.getCopyWorkUnitSettings,
            'deleteAssociatedInputs': self.getDeleteAssociatedInputsSettings,
            'insumosPorUT': self.getInsumosPorUTSettings,
            'createScreens': self.getCreateScreensSettings,
            'deleteWorkUnitActivities': self.getDeleteWorkUnitActivities,
            'editUT': self.getEditUTSettings,
            'sapLocalActivity': self.getSAPLocalActivitySettings,
            'resetEstimatedTimeAndDifficulty': self.getResetEstimatedTimeAndDifficultySettings
        }
        return functionNames[functionName]()[fieldName]

    def getAdvanceActivityToNextStepSettings(self):
        return {
            'activity': [
                {
                    "layerName" : "subfase_",
                    "fieldName" : "atividade_id",
                    "allSelection" : True,
                    "chooseAttribute" : True
                }
            ]
        }

    def getCreatePriorityGroupActivitySettings(self):
        return {
            'activity': [
                {
                    "layerName" : "subfase_",
                    "fieldName" : "atividade_id",
                    "allSelection" : True,
                    "chooseAttribute" : True
                }
            ]
        }

    def getFillCommentsSettings(self):
        return {
            'activity': [
                {
                    "layerName" : "subfase_",
                    "fieldName" : "atividade_id",
                    "allSelection" : True,
                    "chooseAttribute" : True
                }
            ]
        }

    def getOpenActivitySettings(self):
        return {
            'activity': [
                {
                    "layerName" : "subfase_",
                    "fieldName" : "atividade_id",
                    "allSelection" : False,
                    "chooseAttribute" : True
                }
            ]
        }

    def getLockWorkspaceSettings(self):
        return {
            'workUnit': [
                {
                    "layerName" : "subfase_",
                    "fieldName" : "id",
                    "allSelection" : True,
                    "chooseAttribute" : False
                }
            ]
        }

    def getPauseActivitySettings(self):
        return {
            'activity': [
                {
                    "layerName" : "subfase_",
                    "fieldName" : "id",
                    "allSelection" : True,
                    "chooseAttribute" : False
                }
            ]
        }

    def getUnlockWorkspaceSettings(self):
        return {
            'workUnit': [
                {
                    "layerName" : "subfase_",
                    "fieldName" : "id",
                    "allSelection" : True,
                    "chooseAttribute" : False
                }
            ]
        }

    def getRestartActivitySettings(self):
        return {
            'activity': [
                {
                    "layerName" : "subfase_",
                    "fieldName" : "id",
                    "allSelection" : True,
                    "chooseAttribute" : False
                }
            ]
        }

    def getSetPriorityActivitySettings(self):
        return {
            'activity': [
                {
                    "layerName" : "subfase_",
                    "fieldName" : "atividade_id",
                    "allSelection" : True,
                    "chooseAttribute" : True
                }
            ]
        }

    def getReturnActivityToPreviousStepSettings(self):
        return {
            'activity': [
                {
                    "layerName" : "subfase_",
                    "fieldName" : "atividade_id",
                    "allSelection" : True,
                    "chooseAttribute" : True
                }
            ]
        }

    def getDeleteActivities(self):
        return {
            'activity': [
                {
                    "layerName" : "subfase_",
                    "fieldName" : "atividade_id",
                    "allSelection" : True,
                    "chooseAttribute" : True
                }
            ]
        }

    def getAlterBlock(self):
        return {
            'workUnit': [
                {
                    "layerName" : "subfase_",
                    "fieldName" : "id",
                    "allSelection" : True,
                    "chooseAttribute" : False
                }
            ]
        }

    def getCreateActivities(self):
        return {
            'activity': [
                {
                    "layerName" : "subfase_",
                    "fieldName" : "id",
                    "allSelection" : True,
                    "chooseAttribute" : False
                }
            ]
        }

    def getDeleteWorkUnitsSettings(self):
        return {
            'workUnit': [
                {
                    "layerName" : "subfase_",
                    "fieldName" : "id",
                    "allSelection" : True,
                    "chooseAttribute" : False
                }
            ]
        }

    def getAssociateInputsSettings(self):
        return {
            'workUnit': [
                {
                    "layerName" : "subfase_",
                    "fieldName" : "id",
                    "allSelection" : True,
                    "chooseAttribute" : False
                }
            ]
        }

    def getCopyWorkUnitSettings(self):
        return {
            'workUnit': [
                {
                    "layerName" : "subfase_",
                    "fieldName" : "id",
                    "allSelection" : True,
                    "chooseAttribute" : False
                }
            ]
        }

    def getDeleteAssociatedInputsSettings(self):
        return {
            'workUnit': [
                {
                    "layerName" : "subfase_",
                    "fieldName" : "id",
                    "allSelection" : True,
                    "chooseAttribute" : False
                }
            ]
        }

    def getInsumosPorUTSettings(self):
        return {
            'workUnit': [
                {
                    "layerName" : "subfase_",
                    "fieldName" : "id",
                    "allSelection" : True,
                    "chooseAttribute" : False
                }
            ]
        }

    def getCreateScreensSettings(self):
        return {
            'primary': [
                {
                    "layerName" : "subfase_"
                },
                {
                    "layerName" : "lote_"
                },
                {
                    "layerName" : "bloco"
                }
            ],
            'secundary': [
                {
                    "layerName" : "*"
                }
            ]
        }

    def getDeleteWorkUnitActivities(self):
        return {
            'workUnit': [
                {
                    "layerName" : "subfase_",
                    "fieldName" : "id",
                    "allSelection" : True,
                    "chooseAttribute" : False
                }
            ]
        }

    def getEditUTSettings(self):
        return {
            'workUnit': [
                {
                    "layerName" : "subfase_",
                    "fieldName" : "id",
                    "allSelection" : True,
                    "chooseAttribute" : False
                }
            ]
        }

    def getSAPLocalActivitySettings(self):
        return {
            'activity': [
                {
                    "layerName" : "subfase_",
                    "fieldName" : "atividade_id",
                    "allSelection" : False,
                    "chooseAttribute" : True
                }
            ]
        }

    def getResetEstimatedTimeAndDifficultySettings(self):
        return {
            'activity': [
                {
                    "layerName" : "subfase_",
                    "fieldName" : "id",
                    "allSelection" : True,
                    "chooseAttribute" : False
                }
            ]
        }
