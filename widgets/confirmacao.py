# -*- coding: utf-8 -*-
"""Confirmação explícita para ações destrutivas das telas de ação (dock)."""
from qgis.PyQt import QtWidgets

AVISO_PADRAO = 'Esta ação não pode ser desfeita.'


def confirmar(parent, texto, aviso=AVISO_PADRAO):
    """Mostra um aviso com o que vai acontecer. O padrão é Cancelar; devolve True só se o
    usuário escolher continuar."""
    QMB = QtWidgets.QMessageBox
    caixa = QMB(
        QMB.Icon.Warning,
        'Atenção',
        '{}\n\n{} Deseja continuar?'.format(texto, aviso),
        QMB.StandardButton.Yes | QMB.StandardButton.No,
        parent
    )
    caixa.button(QMB.StandardButton.Yes).setText('Sim, continuar')
    caixa.button(QMB.StandardButton.No).setText('Cancelar')
    caixa.setDefaultButton(QMB.StandardButton.No)
    caixa.setEscapeButton(QMB.StandardButton.No)
    return caixa.exec() == QMB.StandardButton.Yes
