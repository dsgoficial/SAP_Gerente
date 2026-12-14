# CLAUDE.md - SAP_Gerente

## Visão Geral

Plugin QGIS para gerenciamento de produção cartográfica do Exército Brasileiro (DSG).
Gerencia atividades, unidades de trabalho, perfis, workflows e integração com SAP backend.

## Stack

- **QGIS 4.0+** / PyQt6 / Python 3
- **REST API** do **SAP 3.0** (via `requests`), e só dele: a 2.0.0 não fala com o SAP 2.3.5
- **Sem PostgreSQL desde a 2.5.0:** as camadas de acompanhamento vêm da API do SAP pelo provedor
  `sapacompanhamento` (seção "Camadas de acompanhamento"), sem `psycopg2` (o banco local do campo
  saiu) e sem banco de produção desde a 2.4.0 (toda produção é base versionada)

## Estrutura do Projeto

```
SAP_Gerente/
├── main.py                  # Entry point do plugin (classFactory)
├── config.py                # Constantes de configuração
├── controllers/
│   └── mToolCtrl.py         # Controller principal (~1400 linhas)
├── factories/               # Singletons e factories globais
│   ├── dockDirector.py      # Builder do dock widget
│   └── widgetFactory.py     # Instanciação de dialogs
├── functionsSettings/       # Registro de funções de workflow
├── modules/
│   ├── sap/api/sapHttp.py   # Cliente REST do SAP (~3000 linhas)
│   ├── qgis/                # Camada de integração QGIS
│   ├── dsgTools/            # Processing launchers
│   ├── versionamento/       # CÓPIA do provedor do SAP Operador (não edite aqui)
│   ├── acompanhamento/      # Provedor `sapacompanhamento` e o delta de 10 s
│   └── utils/               # Mensagens e utilitários
├── widgets/                 # 100+ dialogs especializados
├── uis/                     # Arquivos Qt Designer (.ui)
├── rules/                   # Templates de regras
├── tests/versionamento/     # Fumaça no QGIS 4 real, servidor falso e conferidores
└── .dev/                    # Setup de dev e copiar_versionamento.py
```

## Convenções de Código

- **Classes:** `PascalCase` (ex: `LoadWorkUnit`, `ErrorMessageBox`)
- **Métodos:** `camelCase` (ex: `getActivityDataById`, `loadProjects`)
- **Constantes:** `UPPER_SNAKE_CASE` (ex: `SSL_VERIFY`, `TIMEOUT`)
- **Interfaces:** prefixo `I` (ex: `IQgisCtrl`, `IMessage`)
- **Singletons:** sufixo `Singleton` (ex: `LoginSingleton`)
- **Factories:** sufixo `Factory` (ex: `WidgetFactory`)
- **Dialogs gerenciais:** prefixo `M` (ex: `MStyles`, `MRules`)
- **Imports:** absolutos com caminho completo (`from SAP_Gerente.modules...`)
- **Idioma:** português brasileiro em UI, commits e nomes de configuração
- **Sem type hints** nem docstrings extensivas

## Padrões Arquiteturais

- **Factory:** WidgetFactory, MessageFactory, MapFunctionsFactory
- **Singleton:** Login, API clients, Settings (via factories/)
- **Builder:** DockDirector + MDockBuilder para dock widget
- **MVC:** Controllers em controllers/, Views em widgets/ (o `dataModels/` saiu na 2.4.0: o `SapActivity` não tinha uso)
- **Interface contracts:** Classes abstratas com prefixo `I`

## Comandos Úteis

```bash
# Setup de dev (Windows)
.dev/setup_dev_windows.bat

# Ver mudanças
git diff

# Branch viva (QGIS 4 / Qt6): é daqui que se ramifica
git checkout qgis4

# Branch antiga (QGIS 3 / PyQt5), congelada
git checkout master
```

## Git

- **Branch viva:** `qgis4` (QGIS 4 / Qt6, contrato do SAP 2.3.5). Todo trabalho novo sai daqui.
- **`sap3`:** a 2.0.0, porte para o contrato do SAP 3.0 (só QGIS 4), saída da `qgis4`.
- **`master`:** congelado na 1.31.6 (PyQt5, último commit 2026-02-26). Não corrija bugs nele: parte do que está lá já foi consertado na `qgis4`.
- **Commits:** em português, com referência a versão (ex: "1.31.6 - alteração fluxo")
- **Sem CI/CD.** O núcleo do wizard (`modules/sap/wizard/`) é escrito sem Qt e sem HTTP para poder ser exercitado fora do QGIS, e `tests/versionamento/` tem a suíte do plugin (seção "Versionamento" abaixo).

## Contrato do servidor (SAP 3.0)

A fonte da verdade é o router e os schemas Joi do servidor SAP 3.0 (repositório `controle_acervo`,
`server/src/routes.js` e as pastas `producao/`, `gerencia_producao/`, `acompanhamento_producao/`,
`perigo/`, `metadado/`, `microcontrole/`, `projeto/`, `login/`), e o porquê de cada quebra está em
`docs/decisoes.md` de lá ("Os plugins sobem em LOCKSTEP com o servidor").

- **O validador do servidor é ESTRITO:** chave desconhecida no corpo vira 400. O SAP 2.3.5 descartava
  a chave calado, então corpo que reenvia a linha lida do GET (com `id` e nomes de exibição) quebra
  aqui. Monte o item só com os campos do schema de criação.
- Prefixos: `/api/producao/*` (era `/api/projeto/*`) e `/api/gerencia_producao/*` (era `/api/gerencia/*`).
  `perfil_producao*` e o perfil de operador por bloco do SAP 2.3.5 viraram `habilitacao`,
  `habilitacao_etapa`, `habilitacao_usuario` e, desde a 2.6.0 (SAP 3.57.0), `habilitacao_lote`.
- **O bloco saiu do SAP 3.0 na 2.6.0 (SAP 3.57.0, decisão do chefe, 2026-12-07):** tudo o que pendurava
  no bloco pendura no lote, e a produção tem dois níveis, o lote (entrega e integração) e a UT/atividade.
  Saíram "Criar Bloco", "Alterar Bloco de Unidade de Trabalho", "Versionar Bloco", "Criar Integração do
  Bloco" e o combo de bloco de gerar e carregar UT (a UT pendura no lote escolhido em "Carregar Unidades
  de Trabalho", `lote_id` no nível de cima do POST). Nasceram "Prioridade dos Lotes"
  (`GET/PUT/DELETE /producao/prioridade_lote`, `{prioridades: [{lote_id, prioridade}]}` e
  `{lote_ids}`; o lote sem linha vai para o fim da fila), "Associar Usuários a Lotes"
  (`/gerencia_producao/habilitacao_lote`, `{habilitacao_lote: [{[id,] usuario_uuid, lote_id}]}` e
  `{habilitacao_lote_ids}`) e "Associar Insumos ao Lote" (`POST /producao/lote/insumos {lote_id,
  subfase_ids, grupo_insumo_id, estrategia_id, caminho_padrao}`). A fila prioritária e o status dos
  operadores perderam a coluna Bloco (o lote já estava lá). O servidor recusa no login o Gerente abaixo
  da 2.6.0. Provas: `g0_bloco_fora_do_painel_e_das_telas`, `g1_prioridade_dos_lotes`,
  `g2_associar_usuarios_a_lotes`, `g3_associar_insumos_ao_lote` e `acompanhamento_filtro_por_lote`.
- Pessoa é `usuario_uuid` (e `uuid` em `/api/usuarios`, que é só do administrador). A lista de usuários
  do gerente que não é administrador é montada em `sapHttp._usuariosDoGerente`. Telas exibem `rotulo`.
- Projeto e lote são do ACERVO (`/api/projetos/projeto`, `/api/projetos/lote`, perfil no módulo
  Acervo); o lote não tem linha de produção, escala nem nome abreviado, e o par (lote, linha) nasce da
  etapa. Quem não lê o acervo recebe os seletores do acompanhamento (`sapHttp.leAcervo`).
- Status é `status_execucao_id` (`dominio.tipo_status_execucao`); "em andamento" é não encerrado
  (`contrato.emAndamento`, encerrado é 3 e 4).
- Metadado aponta a VERSÃO (`versao_id`), e não o produto.
- Login (`POST /api/login`, cliente `sap_fg`): aceita administrador ou perfil 3 (gerente) em `producao`;
  só versão de servidor com major `3`. Token vencido é 401; 403 é falta de perfil.
- O que não atravessou responde por `contrato.naoDisponivel` (em `sapHttp.py`) e por
  `dockDirector.indisponivel` (no painel), com o motivo: produtos, PIT, relatórios de `/rh`,
  projeto QGIS de acompanhamento, importação e sincronização de usuários, varreduras de produto e lote.
  O campo da base versionada atravessou (seção seguinte).
- **Sem FME desde a 2.3.0** (decisão do chefe, 2026-10-14: o FME e o gerenciador saíram do SAP 3.0).
  Saíram as telas de servidor e de perfil de rotina, o módulo e as rotas. A cópia entre lotes não
  manda `copiar_fme` (até 2026-12-05 mandava `false` fixo, que o servidor aceitava por uma versão; o
  servidor de agora recusa a chave). Prova: cenário `fme_fora_do_painel_e_da_copia_do_lote` da fumaça
  e o `conferir_chamadas.py` contra os Joi do servidor.
- **Toda produção é base versionada desde a 2.4.0** (decisão do chefe, 2026-10-15: os tipos 1 'Não
  controlado', 2 'PostGIS com controle de permissão' e 3 'PostGIS' de `dominio.tipo_dado_producao`
  deixam de existir, e o domínio será aposentado). Saíram "Redefinir Permissões", "Revogar Permissões"
  e "Revogar Permissões Usuários" (com as rotas `atividades/permissoes` e `banco_dados/revogar_*`), a
  escolha de tipo e os campos de IP, porta e banco do cadastro (com o teste psycopg2 e
  `GET /producao/tipo_dado_producao`), `GET /producao/banco_dados` e `GET /producao/login`, a lista de
  conexões PostgreSQL do "Importar Camadas", o `modules/databases`, o `CopySetupToLocalMode` órfão e o
  `SapActivity` sem uso. "Bases versionadas", "Gerar Unidades de Trabalho" (simples e
  avançado) e "Importar Camadas" listam só a base versionada (`contrato.basesVersionadas`, porque o
  servidor 3.37.0 ainda devolve as linhas antigas), e o cadastro não manda o tipo: o servidor grava o
  4 e recusa a chave `tipo_dado_producao_id` desde 2026-12-05 (até ali o Gerente a mandava fixa). "Preparar campo" exige a pasta do campo e
  recusa, antes de iniciar o modo local, atividade que não seja de base versionada. Desde a 2.5.0,
  reiniciar e voltar mostram o descarte do clone do versionamento (`dados.versionamento {ok,
  descartados, falhas, providencia}`, `ciclo_atividade.descartarDasAtividades` do servidor 3.38.0); a
  falha sai como ERRO, com a atividade, o repositório e a providência (`contrato.mensagemComDescarte`),
  e a leitura da `revogacao`, que o servidor parou de mandar, saiu. Desde a 2.4.1 a ação que
  cadastra a base se chama "Bases versionadas" (era "Configurações de Conexão"; decisão do chefe,
  2026-10-15), com o formulário "Adicionar Base Versionada"; a wiki do `doc_dgeo`
  (`docs/sap/config_proj.md`) documenta o SAP 2.3.5 em produção e guarda o nome antigo. Prova: cenários
  `tipos_1_a_3_fora_do_painel_e_das_rotas`, `item1_combos_gerar_ut_so_base_versionada`,
  `item2_bases_versionadas_so_repo`, `bases_versionadas_so_lista_base_versionada`,
  `item3_importar_camadas_so_base_versionada` e `item7_preparar_recusa_atividade_fora_da_base_versionada`.

## Camadas de acompanhamento (desde a 2.5.0)

Decisão do chefe, 2026-12-03: as camadas de acompanhamento vêm das rotas `/api/camadas_acompanhamento`
do SAP 3.0 (`server/src/camadas_acompanhamento/` do `controle_acervo`) por um provedor Python próprio,
só leitura, no molde do `dsgversioning`, e não mais das views do PostgreSQL abertas com a credencial
de `GET /gerencia_producao/banco_dados` e a lista de `/view_acompanhamento`.

- **Código:** `modules/acompanhamento/` (`cliente.py` HTTP, `provedor.py` provedor e cache,
  `agendador.py` delta, `camadas.py` abrir e estilo). O `initGui` chama `acompanhamento.registrar(...)`
  com `getServer`, `getToken` e `_reAuth` do `sapHttp` (lidos a cada pedido); o `unload` chama
  `desregistrar()`, que para o temporizador e esquece a sessão (a API Python do QGIS não tira provedor
  do registro). Depois do login, `revalidarCamadas()` reabre as camadas do projeto que abriram sem sessão.
- **Endereço:** forma do `QgsDataSourceUri`, `key='id' srid=4674 table="acompanhamento"."<nome>" (geom)
  servidor='<SAP>/api'`, com o filtro no `sql`. Assim `uri().schema()` é `acompanhamento` e
  `uri().table()` é o nome no servidor (`lote_<L>_subfase_<S>`, `lote_<L>_linha_<P>`, `lote`), como era
  o da view: `isActiveLayer`, `findVectorLayer`, `getScreenLayers`, `getLayersByName` e o
  `functionsSettings` acham a camada como antes. O rótulo na árvore segue o nome da subfase, "lote -
  linha" ou "lote". A camada única `lote` (tipo `lotes` no catálogo, uma feição por lote com UT;
  desde a 2.6.0, era a `bloco`) fica no grupo "Lotes": com um lote escolhido em "Carregar Camadas de
  Acompanhamento" o catálogo vem com `?lote=<id>` e a camada filtra `"id" = <id>`; sem ele, filtra
  `lote_status` fora de 'Concluído' e 'Concluído parcialmente'. O token NUNCA vai no endereço nem no projeto salvo: vai como `Bearer`, só ao
  servidor da sessão.
- **Provedor:** campos pelo `format_type` do descritor, geometria pelo esquema, fid é o `id`. Cache
  SQLite com R*Tree por camada; região lida pelo `bbox` página a página (`proximo`), camada inteira
  quando o retângulo cobre a extensão, `ids` para o fid que falta. Contagem é desconhecida até a
  leitura inteira (a API não conta). O filtro (`setSubsetString`) é expressão QGIS sobre o cache.
- **Delta:** UM `QTimer` de 10 s; cada camada lida pede `/:nome/delta?cursor` numa linha à parte e
  aplica alterados e removidos no cache; remoção emite `dataChanged`, `recarregar` (ou 400 de cursor)
  relê o descritor, zera o cache, atualiza os campos e reaplica o estilo. Erro: nenhuma caixa, log uma
  vez no painel de mensagens (`SAP Acompanhamento`) e espera em dobro até 5 min; 401 renova o login na
  linha principal. O temporizador para quando a última camada sai e no `unload`.
- **Saíram:** "Atualizar Camadas de Acompanhamento" (`PUT /gerencia_producao/refresh_views`, widget e
  .ui), `getLayersQgisProject`, `loadPostgresLayer` e `getUri`. As rotas `/banco_dados`,
  `/view_acompanhamento` e `/refresh_views` seguem no servidor para o SAP web e o CLI.
- Prova: cenários `acompanhamento_*` e `acoes_obsoletas_fora_do_painel_e_do_codigo` da fumaça.

## Abrir a atividade no SAP Operador (só para ver)

Decisão do chefe, 2026-12-03: "Abrir Atividade" e "Abrir Atividade do Operador" chamam
`startPluginExternally(activityData, sessao={'servidor', 'token', 'reautenticar', 'somente_leitura': True})`
do SAP Operador (`mToolCtrl.sessaoParaOperador`, `externalPlugins/ferramentaProducao.py`): o token do
GERENTE vai como função, nunca como texto fixo, e `servidor` é o endereço sem o `/api`. Operador que não
aceita `sessao` (anterior à 4.5.0) não abre, e o aviso pede a atualização. Desde a 2.5.0 "Alterações de
Fluxo" e "Problemas Reportados" abrem pelo mesmo caminho (`controller.openSapActivity`), com o cursor de
espera devolvido em `finally`. Prova: cenários `abrir_atividade_do_operador_so_para_ver` e
`item1_alteracoes_e_problemas_abrem_so_para_ver`.

## Versionamento (base versionada, dado de produção tipo 4)

Contrato: `versionamento/docs/contrato-sap.md` do `controle_acervo` (seções 5, 7 e 9). O QGIS fala só
com o SAP: o ciclo é rota do SAP (`/api/versionamento/*`) e o serviço é alcançado pelo repasse
`/api/versionamento/servico/*`. Código em `widgets/versionamento.py`, `sapHttp.py` (fim do arquivo) e
`contrato.py`.

- **Ciclo do gerente:** Versionar Lote e Acompanhar Versionamento (tarefa longa em QgsTask, descarte
  com motivo) e Criar Integração do Lote (`POST /lote/:id/integracao {subfase_id, dado_producao_id?}`,
  merge do lote na base). O clone da atividade é filho do clone do lote; "Versionar Bloco" e "Criar
  Integração do Bloco" saíram na 2.6.0 com o bloco. Releases e funções da base ficam no SAP web e no CLI.
- **Campo do tipo 4 sem banco local (desde a 2.5.0, decisão do chefe, 2026-12-03):** o GeoPackage de
  campo é o PRÓPRIO clone da atividade no serviço, em arquivo, e leva o pacote DENTRO, na tabela
  `sap_campo`. O contrato da tabela está num lugar só, `modules/versionamento/sapcampo.py` (cópia do
  SAP Operador, como o resto do módulo): uma linha, fora do `gpkg_contents` e com nome que não casa
  com o que o `field_file.rs` compara (`dsg_*`, `v_*`, `*_dsg_*`). "Preparar campo"
  (`sapHttp.prepareFieldFile`) confere a pasta, a base versionada e a moldura (a geometria da unidade
  de trabalho em WKT no EPSG:4326) ANTES de `iniciar_modo_local` (que cria o clone e o marca em
  campo), relê o pacote (antes dele o `repo_id` vem nulo), baixa `GET /versionamento/atividade/:id/campo`
  em fluxo para a pasta, grava a `sap_campo` (pacote sem segredo, `contrato.pacoteParaCampo`) e SÓ
  ENTÃO calcula o SHA-256 e o grava ao lado, em `<arquivo>.sha256`, que o SAP Operador confere na
  primeira abertura; relê tudo do arquivo antes de dizer pronto, e apaga o que criou se falhar.
  "Devolver campo" (`sapHttp.returnFieldFile`) escolhe o arquivo, consolida o `-wal`, lê a `sap_campo`
  e recusa, SEM chamar o servidor, controle incompleto (`data_inicio`, `data_fim`, `nome_usuario`,
  `usuario_uuid` UUID v4, fim não antes do início: `sapcampo.faltasDoControle`). Depois sobe o arquivo
  (`POST .../campo`, binário em fluxo) e SÓ ENTÃO chama `finalizar_modo_local`; `field_diverged`,
  `field_tampered` e `campo_pendente` viram mensagem, e o 409 `conflito_versionamento` abre o
  `ConflictDialog` do módulo comum na sessão do `repo_id` do 409. A devolução aceita grava na
  `sap_campo` `enviado_sha256`, `enviado_repo_id` e `enviado_seq` (`dsg_meta.repo_id` e `dsg_seq.last`
  do arquivo) DEPOIS da subida, e confere a resposta do servidor (`repo_id` e `pending_versions`
  iguais aos do arquivo; senão marca `enviado_divergente` e não finaliza). Na finalização repetida
  vale a identidade do repositório, não os bytes (a própria marca muda os bytes): mesma identidade e
  nenhuma versão capturada depois da devolução, só finaliza; edição nova depois da devolução recusa
  com o motivo, porque o servidor não aceita uma segunda devolução. Desde a decisão do chefe de
  2026-12-05 (contrato do versionamento, seção 15) o servidor decide a devolução em aberto: o mesmo
  arquivo, byte a byte, é aceito como foi (a marca que falhou é gravada e a atividade finaliza), e
  outro arquivo é 409 `campo_ja_devolvido` (o primeiro devolvido vale), que para com a mensagem de
  `contrato.mensagemErroCampo`, sem conferir pela geração nem finalizar. Sem a marca e com
  `nao_em_campo` (fora de campo e sem arquivo devolvido desta ida: o campo foi cancelado), o arquivo
  não sobe e é conferido com o clone pelo repasse (`GET status`: `generation` é `dsg_seq.last` mais
  `schema_generation`); igual, grava a marca e finaliza; diferente, recusa com o motivo. "Cancelar
  campo" (`widgets/cancelarCampo.py`, `sapHttp.cancelFieldWork`, `POST .../campo/cancelar` com
  `{motivo}` de 3 a 1000 caracteres) tira a marca de campo sem arquivo quando o arquivo se perdeu,
  depois de uma confirmação que diz que o trabalho de campo não devolvido se perde; reiniciar, pausar
  e soltar pela zona de perigo atividade em campo é 409 `em_campo`, e o `checkError` acrescenta à
  frase do servidor o caminho pelo painel (`contrato.DICA_EM_CAMPO`). "Finalizar com o que o
  servidor recebeu" (decisão do chefe de 2026-12-05; `widgets/finalizarCampoServidor.py`,
  `sapHttp.fieldReturnOnServer` e `finishFieldWithServerCopy`) finaliza SEM arquivo quando o
  devolvido se perdeu ou foi alterado depois da devolução. Primeira barreira no Gerente, para a
  mensagem rápida e para a confirmação: lê o pacote (só base versionada, com clone vivo) e o `status`
  do clone pelo repasse, e recusa sem `field_returned`; confirma dizendo quando o arquivo voltou,
  quantas versões e que as edições que não chegaram ao servidor se perdem. A AUTORIDADE é a rota do
  servidor `POST /versionamento/atividade/:id/campo/finalizar_com_servidor` (`{usuario_uuid, motivo}`,
  Joi estrito, motivo de 3 a 1000 caracteres, obrigatório na tela; contrato do versionamento, seção
  15), que exige a atividade levada a campo e o arquivo já recebido, recusa com 409
  `atividade_finalizada`, `nao_foi_a_campo`, `campo_pendente` ou `campo_nao_devolvido` (a tela
  acrescenta o caminho pelo painel), finaliza pelo mesmo miolo do `finalizar_modo_local` na hora do
  servidor e grava o evento próprio com o motivo. O 409 de conflito abre a mesma resolução do
  "Devolver campo". A finalização depois do cancelamento com um arquivo que nada
  traz além do servidor continua em "Devolver campo". Atividade levada a campo por
  um Gerente anterior à 2.5.0 (pacote em `public.sap_local`) não se devolve por esta versão:
  finalize-a com a 2.4.2 antes de atualizar, ou cancele o campo e reinicie a atividade.
- **Justificativa da resolução (desde a 2.4.2, cópia do SAP Operador 4.4.1):** o serviço recusa
  `reason` em branco (409 "Justificativa obrigatória para resolução.", `controle_acervo`
  `versionamento/backend/sync/src/exchange.rs`, `resolve`), e a 2.4.1 mandava `''` em "Manter o meu"
  e "Manter o deles". A tela de conflito ganhou o campo "Justificativa" (`conflictReason`): opcional
  em "Manter o meu", "Manter o deles" e na depreciação, que em branco vão com o nome da decisão
  (`painel.UNJUSTIFIED`, "... (sem justificativa)", os textos do dsg-edit), e obrigatória em "Editar
  resultado", recusada no formulário antes de enviar (`painel.EDIT_REASON_REQUIRED`). O servidor falso
  recusa como o real. Prova: cenários `item7_resolucao_*` da fumaça (9) e
  `item7_finalizar_tipo4_conflito_abre_resolucao`, que reprovam a 2.4.1.
- **Sem segredo no arquivo de campo:** `contrato.pacoteParaCampo` tira o login e a senha do gerente,
  `login_info`, `local_db`, `fme` e `insumos` antes de gravar o pacote na `sap_campo`; o arquivo viaja.
- **O provedor é cópia:** `modules/versionamento/` vem de `SAP_Operador/modules/versionamento/` por
  `python .dev/copiar_versionamento.py`, que grava `manifesto.json` (commit de origem e SHA-256 de
  cada arquivo, com fim de linha LF). Nunca edite a cópia: mude no Operador e rode o script.
  `tests/versionamento/conferir_copia_versionamento.py` confere a cópia contra o manifesto e contra o
  irmão (`--provar` degrada e exige reprovação).
- **Testes:** `QT_QPA_PLATFORM=offscreen "<QGIS 4>/bin/python-qgis.bat" tests/versionamento/fumaca_painel.py --saida <json>`
  abre cada ação do painel e roda os cenários contra `servidor_falso.py` (`--plugin <outra pasta
  SAP_Gerente>` roda os mesmos cenários contra outra versão, para provar que reprovam).
  `conferir_chamadas.py --fumaca <json> --servidor <controle_acervo/server>` confere cada chamada no
  roteador e nos Joi reais e, além delas, TODA URL que o `sapHttp.py` monta (lida do fonte por
  `urls_sap_http.py`; `--sem-sap-http` desliga), e `provar_conferidor.py` degrada o registro e o fonte
  e exige reprovação (rode com `PYTHONIOENCODING=utf-8` no console do Windows). As rotas falsas do
  acompanhamento estão em `servidor_falso_acompanhamento.py`. Uma instância de QGIS por vez. Desde a
  2.5.0 o extrator lê o fonte inteiro (o endereço na linha de baixo da chamada, como em pausar,
  reiniciar, voltar, versionar e integrar, ficava de fora), os caminhos do repasse (`_servicoUrl`,
  `versionamentoServicoGet`) e as rotas de `modules/acompanhamento/cliente.py` (`--acompanhamento`); a
  rota do versionamento ainda ausente do servidor vale pelo `CONTRATO` do conferidor, e sai listada.
- **Acompanhar Versionamento (2.5.0):** colunas "Sessão de conflito" (`sessao_id` do repositório) e
  "Integração na base" (na linha do lote, a mais nova de `GET /versionamento/integracoes_base`, a
  trilha do portão), e o filtro "Só com pendência". Prova: `item4_acompanhar_mostra_sessao_integracao_e_filtra_pendencia`.
- **Conflitos do versionamento para o Gerente (obra F3 e F4, 2026-12-03):** o Gerente vê, destrava e
  audita, e não resolve. "Conflitos do Versionamento" (também pelo botão "Conflitos por lote" de
  "Acompanhar Versionamento") lê `GET /versionamento/lote/:id/conflitos` e mostra a contagem
  por tipo, por operador e as sessões abertas da mais velha para a mais nova, com a parada há mais de
  `contrato.IDADE_ALERTA_DIAS` (2) destacada. "Abrir sessão só para ver" procura a sessão no
  repositório e no pai e abre a tela de conflito do Operador com o sinal só leitura, se a cópia de
  `modules/versionamento/` o tiver (`somenteLeitura`), ou o `SessaoSomenteLeitura` deste plugin (itens
  e campos pelo repasse, sem botão de decisão, com autor e data de cada edição). "Histórico de
  decisões": a sessão da atividade por `GET /versionamento/atividade/:id/sessao/decisoes`, a outra e a
  feição pelo repasse (`sessions/:sid/decisions`, `features/:classe/:dsg_id/decisions`). "Exportar
  conflitos" grava `GET .../exportar_conflitos?formato=geojson|csv` onde o gerente escolhe, e "Presença
  no lote" vira camada de memória de `GET /versionamento/lote/:id/presenca` (com `nao_lidos` na
  tela). As formas são as do servidor 3.56.0 (`server/src/versionamento/conflitos.js` do
  `controle_acervo`): o tipo de conflito é o `kind` do serviço (ou o `reason` até o primeiro ':'), com
  rótulo em português em `contrato.TIPOS_CONFLITO` e a chave crua só para tipo novo; o nome que o SAP
  não conhece vem nulo e a tela mostra o login; sessão `truncado` e histórico `truncated` avisam "lista
  truncada". O histórico pede `?estados=1` (atividade, sessão e feição): na linha escolhida, os campos
  lado a lado (Original, Minha (destino), Outra (origem), Resultado) com a diferença ao Original
  destacada, e "Ver no mapa" desenha os lados em bandas temporárias, do SRID da classe (lido de
  `GET repos/:repo/datasets` pelo repasse) para o CRS do projeto, apagadas ao fechar. "Abrir sessão só
  para ver" abre a `ConflictDialog` do Operador com `somenteLeitura=True` e o `iface` quando a cópia em
  `modules/versionamento/` a tiver (detecção pela assinatura), senão o visualizador próprio. Datas em
  Brasília (`contrato.horaBrasilia`, UTC-3 fixo). Prova: cenários `f3_*` e
  `f4_presenca_no_lote_como_camada_de_memoria`.
- **Preparo da base de edição (2.5.0, decisão do chefe, 2026-12-03), no grupo das bases versionadas:**
  "Criar Banco de Edição" (lote, MI do lote ou todos, sem escolha de modelo: desde a 2.9.0 e o SAP
  3.61.0 o modelo é sempre a EDGV Topo 2.0 e o servidor tira do lote se aplica o corte da Carta
  Ortoimagem, e o corpo não leva `modelo`, que o servidor recusa; SRID SIRGAS
  2000 UTM sugerido pelo fuso do INOM e só na faixa que o servidor aceita, EPSG:31965 a 31985, com
  escolha obrigatória quando as folhas caem em mais de um fuso; base de extração "Automática" ou uma
  das bases versionadas, que vai em `dado_producao_id_extracao` e é obrigatória quando as UTs do lote
  apontam duas ou nenhuma, caso em que o servidor responde 400; `POST /versionamento/banco_edicao` e a
  tarefa do SAP em `GET /banco_edicao/job/:id`, id UUID, com `progresso.feito` PERCENTUAL e as
  contagens por classe) e "Importar Banco como Base" (`GET /origens_importacao`, sem a removida,
  com estado, perda e bases; só a origem 'pronta' se importa, por `POST /versionamento/base
  {origem_importacao_id, nome}`, com a tarefa `import` do serviço e a base nova aberta em "Bases
  versionadas"; `DELETE /origens_importacao/:id` para a origem sem base). A origem em que o conversor
  relatou perda fica 'com_perda' (decisão do chefe, 2026-12-03): o diálogo mostra o relatório por
  classe, lido da tarefa dela, e "Aceitar perda" a libera com motivo obrigatório
  (`POST /origens_importacao/:id/aceitar_perda {motivo}`); `POST /base` com ela dá 409. Os códigos
  EPSG do UTM foram lidos do `proj.db` do QGIS 4.2.1 (`contrato.SIRGAS_UTM`). Prova:
  `item6_criar_banco_de_edicao_com_tarefa_e_contagens` e `item6_importar_banco_como_base_e_excluir_origem`.

## Plugins exigidos no login, por cliente (2.5.0)

Decisão do chefe, 2026-12-03: "Gerenciador Plugins" escolhe o cliente (SAP Operador `sap_fp`, padrão,
SAP Gerente `sap_fg` desde 2026-12-05, ou Ferramentas de Edição `ferramentas_edicao`, os nomes de
cliente do login) e mostra e edita só a lista dele; o plugin novo ou editado vai com `cliente` no corpo
de `POST`/`PUT /gerencia_producao/plugins`. A lista vem inteira de `GET /plugins` e se filtra pelo
`cliente` de cada linha (`contrato.pluginsDoCliente`; linha sem `cliente` é do `sap_fp`). "Configurar
Atualizador de Plugins" segue com UM caminho (`qgis.plugin_path`, linha `code = 1`). Prova:
`plugins_exigidos_por_cliente`.

**O Gerente obedece aos pisos que publica (decisão do chefe, 2026-12-05).** O SAP 3.0 cobra do `sap_fg`
a lista dele (nasce com `SAP_Gerente 2.5.0`) e o QGIS mínimo, e a recusa do login aponta a tela web
"Versões mínimas" do SAP (`#/producao/versoes_minimas`, perfil gerente), por onde o gerente trancado
fora do QGIS corrige o piso pelo navegador. Aqui, gravar um piso do `sap_fg` acima da versão daquele
plugin aberta nesta máquina (ou de plugin que nem está habilitado aqui), ou um QGIS mínimo acima do QGIS
em uso, pede confirmação explícita (`contrato.avisoPisoDoGerente` e `contrato.avisoQgisMinimo`, padrão
"Não"), dizendo que o gerente pode se trancar fora e que a correção é pela tela web. A versão comparada
é a que o login manda (`qgisApi.getPluginsVersions`, que desde então lê o `metadata.txt` por
`read_file`: o `readfp` saiu no Python 3.12 do QGIS 4.2.1 e a lista ia vazia). Prova:
`piso_do_sap_fg_no_gerenciador_com_confirmacao`, `qgis_minimo_acima_do_qgis_em_uso_pede_confirmacao` e
`login_manda_a_versao_do_proprio_gerente`.

## Pontos de Atenção

- `sapHttp.py` e `mToolCtrl.py` são os arquivos mais críticos e extensos
- SSL verification está desabilitado (`SSL_VERIFY=False`)
- O plugin leva a campo (modo local, sem rede no campo) só a base versionada, pelo GeoPackage com a `sap_campo`
- `widgetFactory.py` cria só quatro dialogs desde a 2.5.0 (o resto é instanciado no `dockDirector.py`):
  na 2.5.0 saíram 18 widgets, 15 telas `.ui`, dois mapTools e os métodos e stubs sem chamador. O
  `subphasesSelector` fica: é widget promovido do `associateLotInputs.ui` (o de insumos do lote, que na
  2.6.0 substituiu o do bloco). Prova: `item7_codigo_morto_fora`.
- "Remover Feições em Área" (2.5.0) só toca camada que o provedor deixa editar, leva a área ao SRC de
  cada camada e pede as feições pelo retângulo dela (`mapTools/edicaoEmArea.py`). Prova:
  `item3_remover_feicoes_so_em_camada_editavel_e_na_area`.
- `functionsSettings.py` registra todas as funções de workflow — atualizar ao criar novas

## Painel lateral

Os grupos e a ordem das ferramentas de cada aba ficam em `factories/dockOrganizacao.py` (`ORGANIZACAO`). Ferramenta nova registrada no `DockDirector` deve ser incluída ali; sem isso ela aparece no fim, em "Outras" (o `tests/test_dock.py` falha se faltar).
