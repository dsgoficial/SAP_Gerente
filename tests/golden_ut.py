# -*- coding: utf-8 -*-
"""Retrato das três telas de edição de unidade de trabalho (Redesenhar, Cortar e Unir).

    python-qgis.bat tests/golden_ut.py --record     # antes de refatorar
    python-qgis.bat tests/golden_ut.py              # depois: compara
"""
import sys
import importlib

import golden_core as G

GRAVAR = '--record' in sys.argv
app = G.bootstrap(timeout=170)

import qgis.utils

VALIDO = 'SRID=4326;POLYGON((0 0,1 0,1 1,0 1,0 0))'
INVALIDO = 'SRID=4326;POLYGON((0 0,1 1,1 0,0 1,0 0))'

TELAS = [('reshapeUT', 'ReshapeUT'), ('cutUT', 'CutUT'), ('mergeUT', 'MergeUT')]


class Camada:
    def __init__(self, n):
        self.n = n

    def selectedFeatures(self):
        return [Feicao('f%d' % i) for i in range(self.n)]

    def crs(self):
        return self

    def authid(self):
        return 'EPSG:31982'


class Feicao:
    def __init__(self, nome):
        self.nome = nome

    def geometry(self):
        return self.nome


class Iface:
    n = 0

    def activeLayer(self):
        return Camada(Iface.n)


qgis.utils.iface = Iface()  # as telas fazem `from qgis.utils import iface` na importação


class Qgis:
    def geometryToEwkt(self, geom, de, para):
        G.EVENTOS.append(['geometryToEwkt', geom, de, para])
        return VALIDO


class Controller:
    valores = ''

    def getValuesFromLayer(self, camada, campo):
        G.EVENTOS.append(['getValuesFromLayer', camada, campo])
        return Controller.valores


def abrir(modulo, classe, falhar=False):
    cls = getattr(importlib.import_module('SAP_Gerente.widgets.' + modulo), classe)
    sap = G.FakeSap()
    sap.falhar_em = ('*',) if falhar else ()
    G.EVENTOS.clear()
    dlg = cls(Controller(), Qgis(), sap)
    dlg.show()
    app.processEvents()
    return dlg, sap


def run():
    retrato = {}
    for modulo, classe in TELAS:
        dlg, _ = abrir(modulo, classe)
        retrato['%s/abrir' % classe] = G.snapshot_widget(dlg)
        dlg.close()

        for valores in ('', '5', '5,6'):
            dlg, _ = abrir(modulo, classe)
            Controller.valores = valores
            dlg.extractFieldBtn.click()
            app.processEvents()
            retrato['%s/extrair_ids/%s' % (classe, valores)] = {
                'ids': dlg.workspacesIdLe.text(), 'eventos': list(G.EVENTOS)}
            dlg.close()

        for n in (0, 1, 2, 3):
            dlg, _ = abrir(modulo, classe)
            Iface.n = n
            dlg.extractEWKTBtn.click()
            app.processEvents()
            retrato['%s/extrair_ewkt/%d' % (classe, n)] = {
                'ewkt': dlg.ewktLe.text(), 'eventos': list(G.EVENTOS)}
            dlg.close()

        for ids in ('', '5', '5,6'):
            for ie, ewkt in enumerate(('', VALIDO, VALIDO + '|' + VALIDO, INVALIDO, VALIDO + '|' + INVALIDO)):
                for falhar in (False, True):
                    dlg, sap = abrir(modulo, classe, falhar)
                    dlg.workspacesIdLe.setText(ids)
                    dlg.ewktLe.setText(ewkt)
                    dlg.okBtn.click()
                    app.processEvents()
                    retrato['%s/ok/%s/%s/%s' % (classe, ids, ie, falhar)] = {
                        'eventos': list(G.EVENTOS),
                        'chamadas': [c for c in sap.calls if not c[0].startswith('get')]}
                    dlg.close()
    return G.comparar('ut', retrato, 'ut.json', GRAVAR)


if __name__ == '__main__':
    sys.exit(run())
