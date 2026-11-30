# -*- coding: utf-8 -*-
"""Log do plugin no painel "Mensagens de Log" do QGIS (aba "SAP Gerente").

Os módulos usam `logging.getLogger(__name__)`; os loggers do plugin são filhos de
"SAP_Gerente", e o handler abaixo, instalado uma vez em main.py, os encaminha ao QGIS.
Assim, um erro tratado e mostrado ao usuário também deixa a causa (com o traceback) no log.
"""
import logging
from qgis.core import Qgis, QgsMessageLog

LOGGER_NAME = 'SAP_Gerente'
TAG = 'SAP Gerente'

_NIVEIS = {
    logging.CRITICAL: Qgis.MessageLevel.Critical,
    logging.ERROR: Qgis.MessageLevel.Critical,
    logging.WARNING: Qgis.MessageLevel.Warning,
}


class QgisLogHandler(logging.Handler):
    """Envia os registros do logging para o QgsMessageLog."""

    def emit(self, record):
        try:
            nivel = _NIVEIS.get(record.levelno, Qgis.MessageLevel.Info)
            QgsMessageLog.logMessage(self.format(record), TAG, nivel)
        except Exception:
            self.handleError(record)


def setupLogging(level=logging.INFO):
    """Instala o handler (uma vez) no logger do plugin."""
    logger = logging.getLogger(LOGGER_NAME)
    if not any(isinstance(h, QgisLogHandler) for h in logger.handlers):
        handler = QgisLogHandler()
        handler.setFormatter(logging.Formatter('%(name)s: %(message)s'))
        logger.addHandler(handler)
    logger.setLevel(level)
    return logger


def teardownLogging():
    """Remove o handler (ao descarregar o plugin)."""
    logger = logging.getLogger(LOGGER_NAME)
    for handler in [h for h in logger.handlers if isinstance(h, QgisLogHandler)]:
        logger.removeHandler(handler)
