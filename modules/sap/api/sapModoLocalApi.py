# -*- coding: utf-8 -*-
"""Exportacao e encerramento do modo local (SAP Local).

Mixin do SapHttp: usa os helpers de SapHttpCore (_apiGet, httpGet etc.) via self."""
import json
import psycopg2
from SAP_Gerente.modules.sap.postgresql import Postgresql
from .sapHttpCore import TIMEOUT
import logging

logger = logging.getLogger(__name__)


class SapModoLocalApi(object):

    def exportToSAPLocal(self, activityData):
        pg = Postgresql(
            activityData['local_db']['database'],
            activityData['local_db']['username'],
            activityData['local_db']['host'],
            activityData['local_db']['port'],
            activityData['local_db']['password']
        )
        activityData['local_db']['host'] = 'localhost'
        try:
            pg.execute(
                '''
                    SELECT * FROM public.sap_local;
                ''',
                ()
            )
        except psycopg2.errors.UndefinedTable:
            raise Exception('Tabela "public.sap_local" não existe!')
            return
        result = pg.execute(
            '''
                SELECT count(*) FROM public.sap_local;
            ''',
            ()
        )
        if result[0][0] != 0:
            raise Exception('Há dados na tabela "public.sap_local"!')
            return
        pg.execute(
            '''
                INSERT INTO public.sap_local (
                        atividade_id, 
                        json_atividade,
                        geom
                    )
                    VALUES (
                        %s,
                        %s,
                        ST_Transform(ST_GeomFromEWKT(%s), 4326)
                    )
                    RETURNING *;
            ''',
            (
                activityData['dados']['atividade']['id'],
                json.dumps(activityData),
                activityData['dados']['atividade']['geom']
            )
        )

    def validDBEndLocalMode(
            self,
            database,
            host,
            port,
            username,
            password
        ):
        try:
            pg = Postgresql(
                database,
                username,
                host,
                port,
                password
            )
            result = pg.execute(
                '''
                    SELECT count(*) FROM public.sap_local;
                ''',
                ()
            )
            if result[0][0] == 0:
                return False
            result = pg.execute(
                '''
                    SELECT
                        EXTRACT (EPOCH FROM data_inicio),
                        EXTRACT (EPOCH FROM data_fim),
                        nome_usuario,
                        usuario_uuid 
                    FROM public.sap_local;
                ''',
                ()
            )
            if len([ d for d in result[0] if d is None]) > 0:
                return False
            return True
        except Exception:
            logger.warning('Falha ignorada em SapModoLocalApi.validDBEndLocalMode', exc_info=True)
            return False

    def endLocalMode(self, dbData):
        pg = Postgresql(
            dbData['database'],
            dbData['username'],
            dbData['host'],
            dbData['port'],
            dbData['password']
        )
        result = pg.execute(
            '''
                SELECT
                    atividade_id,
                    data_inicio::text,
                    data_fim::text,
                    usuario_uuid 
                FROM public.sap_local;
            ''',
            ()
        )
        result = result[0]
        response = self.httpPutJson(
            url="{0}/gerencia/finalizar_modo_local".format(self.getServer()),
            postData={
                'atividade_id': result[0],
                'data_inicio': result[1],
                'data_fim': result[2],
                'usuario_uuid': result[3]
            },
            timeout=TIMEOUT
        )
        if response:
            return response.json()['message']
        return None
