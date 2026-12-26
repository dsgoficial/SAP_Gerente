# CHANGELOG

## 2.18.0

- A cópia do versionamento do SAP Operador 4.18.0 reaproveita o catálogo e o modelo ao abrir as camadas, negocia páginas DSGP1 de até 5.000 feições e aceita shuffle-v1 e Zstandard. O acompanhamento continua em modo de consulta.
- A cópia incorpora também o aviso do Operador 4.17.1 ao sair da fila de finalização do lote.

## 2.17.0

O próximo trabalho entre todos os modos (SAP 3.0 3.81.0). O SAP não passa a exigir esta versão.

- A cópia do versionamento sai do SAP Operador 4.17.0: o acompanhamento reconhece o `/distribuicao/proximo` como o início da atividade. No SAP Gerente nada muda na tela; a versão sobe porque a cópia é a mesma do SAP Operador.

## 2.16.0

Uma parte por feição (decisão do chefe da DGEO de 2026-12-16). Vale com o SAP 3.71.0.

- A cópia do versionamento sai do SAP Operador 4.16.0: ao salvar, a feição de várias partes é dividida (a nova em feições novas, a existente pelo `lineage/split`), a recusa `multipart_not_allowed` diz o que fazer, e o desfazer recusa depois de um salvamento que dividiu. As multipartes que já estão numa base se dividem pelo SAP (`producao dividir_multipartes`, do CLI do SAP 3.0), que grava a qualidade de cada divisão.

## 2.15.0

A linha de produção editável com o lote rodando. Requer o SAP 3.67.0.

- A cópia do versionamento sai do SAP Operador 4.14.0: a camada cuja classe perde a escrita no clone (a camada tirada da subfase) fica somente leitura no QGIS, e o salvamento nela recusa antes de ir ao servidor. No SAP Gerente nada muda na tela; a versão sobe porque a cópia é a mesma do SAP Operador.

## 2.14.0

Classe e geometria (obra "o motor de versionamento versiona o modelo", fase 4). Requer o SAP 3.66.0; contra o 3.65.0, nenhuma revisão mexe em classe, e o plugin segue como na 2.13.0.

Novas funcionalidades:
- "Acompanhar Versionamento": a última publicação na base diz as classes renomeadas e as que saíram, o que o SAP passou ao nome novo (camadas, estilos e definições), o que ficou para o gerente (o estilo salvo pelo QGIS, o modelo de processamento, a definição que cita a classe dentro de um texto) e o aviso da classe que sai e ainda é camada de subfase.
- "Atualizar modelo do lote": o relatório da simulação diz o destino de cada classe (renomeada, retirada, transferida, dividida ou fundida), o tipo geométrico trocado e as feições que saem da classe, à parte dos valores; o resultado da subida repete o destino das classes.
- "Importar Camadas" não oferece a classe aposentada que o serviço ainda lista (`retired`, só de leitura).
- O diálogo da perda, copiado do SAP Operador 4.13.0, mostra as feições que mudam de classe e as sem destino.

Correções:
- "Devolver campo" com arquivo que foi a campo antes de uma revisão do modelo: o gesto de qualidade gravado em classe que o lote renomeou vai ao SAP com o nome novo (até aqui ia com o nome velho, e o SAP o gravava na classe que deixou de existir); o da classe transferida ou fundida vai como está, e o SAP 3.66.0 o leva à sucessora pela linhagem; quando a feição não tem sucessora única, o 409 `gesto_sem_sucessora` mostra a frase do SAP, a atividade não é finalizada e os gestos ficam pendentes no arquivo.
- Painel de conflitos (copiado do SAP Operador 4.13.0): o lado com a geometria como foi gravada numa revisão anterior do modelo aparece marcado, não se usa como está, e "Editar no mapa" abre uma feição por parte.
- O aceite da perda na finalização do campo: a recusa repetida com os mesmos valores e outras feições saindo da classe (identidade) é medida nova, e o diálogo pede o aceite de novo, em vez de subir como erro.

## 2.13.0

O roteiro declarado da migração (obra "o motor de versionamento versiona o modelo", fase 3, decisões do chefe da DGEO de 2026-12-12). Requer o SAP 3.65.0; contra o 3.64.0, nenhuma revisão perde valor, e a coluna "Perda aceita" diz "não informada".

Novas funcionalidades:
- "Atualizar modelo do lote" com perda: a simulação mede a perda por classe e mostra os passos do roteiro, com as linhas regravadas e os valores perdidos de cada um; o aceite abre o mesmo diálogo do SAP Operador, com o relatório da simulação, a medida por classe e o motivo (pelo menos 10 caracteres). Não aceitar não muda nada, e o aviso diz que o lote continua na revisão em que estava. Aplicada, a mensagem diz o que se perdeu por classe, o motivo e o recibo (a atualização do modelo nº).
- "Acompanhar Versionamento" ganha a coluna "Perda aceita" (decisão do chefe P2): a perda de edição não integrada que o operador aceitou na subida do modelo da atividade (e a do gerente, no lote), com quem aceitou; a dica diz cada aceite com a revisão, a hora de Brasília, o motivo, a medida por classe e o recibo.
- "Atualizar modelo do lote" só pede o aceite e o motivo pela perda NÃO integrada do lote. A perda que veio da base e que ela já aceitou aparece na confirmação e no diálogo como informação, com quem a aceitou, e sem perda não integrada a subida não pergunta motivo nem diz "Perda aceita".
- "Finalizar com o servidor" e a finalização em modo local do "Devolver campo" tratam o 409 `modelo_com_perda` da subida forçada do modelo do clone: abrem o mesmo diálogo da perda (a medida da atividade levada a campo, o motivo, aceitar ou não) e repetem o pedido com `aceitar_perda`. Não aceitar deixa tudo como estava e o aviso diz a medida e a saída.
- Quem decide se a subida do lote pede o aceite é o SAP (`exige_aceite` da linha da simulação); o plugin só conta a perda não integrada quando a chave não vem. Os avisos de regra de topologia (`avisos_de_regra`) aparecem no relatório da simulação do lote e no resultado, como aviso que não bloqueia.
- A 3.65.0 sobe o piso do SAP Gerente para 2.13.0: abaixo dele, o login recusa com a frase do SAP.
- O diretório do versionamento copiado do SAP Operador 4.12.0: as recusas do roteiro com o detalhe, e a camada só para ver que acompanha o clone na troca de domínio.

## 2.12.0

Campo e classe acrescentados numa revisão do modelo (obra "o motor de versionamento versiona o modelo", fase 2, decisão do chefe da DGEO de 2026-12-12). Requer o SAP 3.64.0, que tem migração de banco e sobe o piso do servidor; contra o 3.63.0, segue como na 2.11.0 (a coluna "Classes novas" fica vazia).

Novas funcionalidades:
- "Atualizar modelo do lote": a simulação lista as classes novas, e a subida diz que a classe nova chega aos operadores quando o gerente a cadastra em "Importar Camadas" (que lê os datasets vivos da base) e a põe nas propriedades de camada da subfase, com o estilo no "Gerenciador de Estilos" e o menu de aquisição no "Gerenciador de Menus".
- Receber classes no lote (decisão do chefe P12): com o lote em dia e classe cadastrada que o clone dele não tem, "Atualizar modelo do lote" recebe as classes (`receber_classes`), simulando antes (nada muda), mostrando o que o lote recebe e com quantas feições, e aplicando só com a confirmação. Com o lote atrás da base, a mesma atualização sobe e depois recebe, e a pergunta da simulação diz as classes que ele recebe. As atividades do lote recebem a classe no próximo Atualizar (ou no Finalizar), também as já iniciadas.
- "Acompanhar Versionamento" ganha a coluna "Classes novas" (P10 e P12, o aviso que dura enquanto durar o estado): na linha da base e do lote, a classe do modelo sem camada de subfase ("sem camada") e a cadastrada que o lote ainda não recebeu ("a receber"), em vermelho e com o que fazer na dica; "não se sabe" quando o SAP não conseguiu ler. O quadro do modelo diz, na linha da base, as classes sem camada.
- "Abrir Atividade do Operador": a camada só para ver ganha o campo novo quando o clone do operador sobe de revisão, sem reabrir a atividade (a recarga dos campos do diretório do versionamento, copiado do SAP Operador 4.11.0).
- A consulta da feição mostra, na aba Versões, a revisão do modelo de cada versão e se ela é lida projetada.

Mudanças de comportamento:
- O mapa de valores que vem do modelo do repositório vale sobre o do estilo guardado na camada, também ao trocar de estilo.
- A recusa `phase_unsupported` diz a fase pedida e, com `max_phase`, até qual fase o repositório aplica; a recusa nova `class_unknown` tem frase própria, e a mudança nova `rule_added` (regra nova para campo ou classe que o repositório já tem) aparece pelo nome no relatório da simulação e da subida. A recusa que o SAP já reescreveu em frase própria (`dados.frase_do_sap`) fica com essa frase, e não com a genérica; o histórico de decisões da ferramenta de conflito diz o lado relido (`result_kind`) na orientação da sessão.

## 2.11.0

A revisão do modelo de cada repositório fica clara na tela (obra "o motor de versionamento versiona o modelo", fase 1, decisão do chefe da DGEO de 2026-12-12). Requer o SAP 3.63.0 (colunas `modelo_rev`, `pai_modelo_rev` e `modelo_atrasado` em `GET /versionamento/repositorios`, rotas `/versionamento/modelo/*` e `dados.modelo` na devolução de campo). Contra um SAP anterior, a coluna Modelo diz "não informada", a linha da base diz que não leu e o resto segue como na 2.10.0.

Novas funcionalidades:
- "Acompanhar Versionamento" ganha a coluna Modelo ("r2", ou "r1, atrasado: pai em r2", em vermelho, com o que fazer na dica; a atividade na revisão do lote dela diz "em dia com o lote (lote atrás da base)" quando o lote está atrás, sem cor de alerta, porque o atraso é só do lote, decisão do chefe de 2026-12-12), a linha da base com a revisão corrente e a última publicação (só para ver: publicar revisão nova é só no SAP web, que mostra o relatório inteiro) e a lista dos atrasados.
- "Atualizar modelo do lote", por ordem do gerente: simula (nada muda), mostra de qual revisão para qual, o que muda e as perdas, e só aplica com a confirmação; com perda, pede o motivo do aceite (pelo menos 10 caracteres), que fica na trilha. As atividades do lote sobem sozinhas no próximo Atualizar ou Finalizar.
- "Preparar campo" diz em que revisão do modelo o arquivo sai; "Devolver campo" diz em que revisão ele voltou e, com o lote à frente, que o clone do servidor se atualiza na finalização.

Mudanças de comportamento:
- Cópia do módulo de versionamento do SAP Operador 4.10.0.
- As recusas do modelo versionado (do SAP e do serviço) saem em frase com o que fazer; o `modelo_atrasado` é aviso.

## 2.10.0

O metadado de qualidade sai da feição e passa a morar no SAP (obra de 2026-12-12). Requer o SAP 3.62.0 (rotas `/api/qualidade`). Contra um SAP anterior, as três telas novas respondem 404 na janela e a devolução do arquivo de campo com gestos para antes de finalizar; o resto segue como na 2.9.0.

Novas funcionalidades:
- "Consulta da Feição": a tela de consulta do SAP Operador 4.9.0 (estado de qualidade, eventos, fontes, versões, linhagem e decisões de conflito), pela feição selecionada na camada ativa (clone aberto só para ver ou GeoPackage de campo) ou por classe e geocódigo digitados. Substitui o histórico da feição no painel "só para ver". Sem os gestos: quem marca é o operador.
- "Regras de Qualidade por Subfase": por subfase e tipo de etapa, o nível de validação, de confirmação da geometria e de confirmação dos atributos que a conclusão da atividade atesta, com os domínios lidos do SAP.
- "Gerenciador de Insumos" ganha a opção de linha "Qualidade do insumo", com os cinco campos (acurácia planimétrica e altimétrica, denominador da escala, data de referência e fonte).

Mudanças de comportamento:
- Cópia do módulo de versionamento do SAP Operador 4.9.0.
- "Devolver campo" lê os gestos de qualidade que o operador marcou no arquivo de campo (tabela `sap_gestos`) e os envia ao SAP (`POST /qualidade/gestos`) antes de finalizar a atividade; se o envio falha, a atividade não é finalizada e a devolução pode ser repetida (os gestos já enviados não vão de novo). O arquivo de campo gerado sai na versão 2 do contrato, que o SAP Operador anterior ao 4.9.0 recusa com "Atualize o plugin".
- As nove colunas de qualidade somem do formulário das feições sozinhas: os campos vêm do `spec` do repositório.

## 2.9.0

A carta ortoimagem passa a ter um padrão único de classes, o da EDGV Topo 2.0, fixo no Ferramentas de Edição (decisão do chefe da DGEO, 2026-12-12). Requer o SAP 3.61.0, que recusa no login o SAP Gerente abaixo da 2.9.0.

Mudanças de comportamento:
- Sai a ação "Classes Complementares da Carta Ortoimagem" (widgets/mClassesComplementaresOrto.py), com os métodos do sapHttp.py e o universo de classes de widgets/metadadoHelpers.py: o SAP 3.0 deixou de ter o catálogo de listas e os perfis (`/metadados/classes_complementares_orto` e `/metadados/perfil_classes_complementares_orto`), e o JSON de edição não leva mais `classes_complementares`.
- "Criar Banco de Edição" perde o combo Modelo: o modelo é sempre a EDGV Topo 2.0, e o SAP 3.0 tira do lote se aplica o corte da Carta Ortoimagem (o valor `edgv_topo_20_orto` deixou de existir). O corpo do `POST /versionamento/banco_edicao` não leva `modelo`, que o servidor 3.61.0 recusa, e a tela diz que o tipo de carta sai do lote. A coluna Modelo de "Importar Banco como Base" mostra sempre `edgv_topo_20`.
- Fumaça e conferidores (tests/versionamento) seguem o contrato da 3.61.0: o servidor falso recusa `modelo` no corpo, e o conferidor de chamadas não o aceita.

## 2.8.1

Correção (achada pelo guia "Configurar a produção no SAP 3.0", ensaio de 2026-12-11):
- "Carregar Unidades de Trabalho", "Cortar", "Fundir" e "Remodelar Unidade de Trabalho" e "Carregar Insumos" mandavam a geometria em EPSG:4326, e o SAP 3.0 exige 4674 (`producao/trabalho_schema.js` e `insumo_schema.js`): o servidor recusava a carga inteira. Agora a geometria vai em 4674, e a feição MultiPolygon de uma parte vai como POLYGON, como a coluna pede; com mais de uma parte, o plugin recusa com o número de partes.
- "Carregar Unidades de Trabalho" e "Criar Todas as Atividades" mandavam o `lote_id` como texto (o id chega do servidor como texto, BIGINT), e as duas rotas cobram número estrito: o lote vai como número.
- "Editar Linhas de Produção › Adicionar" aceita o JSON oficial do `configuracoes_producao` como está: `tipo_produto_id` vira `subtipo_produto_id` (mesmos códigos) e `versao` sai, sem cópia editada à mão. O arquivo é lido em UTF-8, e a falha do servidor aparece na janela, que não fecha mais sozinha.
- "Insumos › Carregar" monta a camada no SRID do EWKT que o servidor devolve (4674), e não em 4326.

## 2.8.0

Mudanças de comportamento:
- Cópia do módulo de versionamento do SAP Operador 4.8.0: o painel de conflito "só para ver" rotula em português os motivos do merge complementar (`invalid_result_geometry:repeated_vertex` e `:not_simple`, `simplicity_budget_exceeded`, `unsupported_complementary_geometry` e as demais recusas do núcleo), nenhum em "Outro conflito", e a leitura da sessão guarda à parte os itens que o serviço compôs sozinho (`merged`), sem mudar a lista de decisão. A janela "Composto automaticamente", a contagem por classe no aviso de divergência e a presença ao iniciar a atividade são do SAP Operador.

## 2.7.0

Mudanças de comportamento:
- "Abrir sessão só para ver" usa o painel de conflito novo do SAP Operador 4.7.0 (cópia do módulo de versionamento), encaixado ao lado do mapa e em modo só leitura: Resultado ao centro, rótulo único por conflito, moldura da UT e "Mudou no lote ao redor" no mapa principal.

## 2.6.0

Mudanças de comportamento:
- O bloco sai do SAP 3.0 e tudo passa a pendurar no lote (decisão do chefe da DGEO, 2026-12-07). A produção fica com dois níveis: o lote, que é a unidade de entrega e de integração, e a atividade sobre a unidade de trabalho. Requer o SAP 3.57.0, que recusa no login o SAP Gerente abaixo da 2.6.0.
- "Prioridade dos Lotes" (no lugar de "Criar Bloco"): lista os lotes com produção na ordem da fila (`GET /producao/prioridade_lote`, só os não encerrados, ou todos com "Exibir lotes encerrados"), edita a prioridade de cada um (`PUT`, que cria a linha que falta) e devolve o lote ao fim da fila (`DELETE`). O lote sem prioridade aparece como "sem prioridade (fim da fila)"; "Adicionar" dá prioridade a um lote que ainda não tem unidade de trabalho nem etapa.
- "Associar Usuários a Lotes" (no lugar de "Associar Usuários à Blocos"): a mesma tela, sobre `/gerencia_producao/habilitacao_lote`, com o nome do lote e a prioridade dele vindos da própria habilitação. "Adicionar Múltiplos" não oferece quem já está habilitado no lote escolhido, porque a dupla pessoa e lote é única no servidor.
- "Associar Insumos ao Lote" (no lugar de "Associar Insumos ao Bloco"): o mesmo diálogo, com o combo de lote, por `POST /producao/lote/insumos`.
- "Carregar Camadas de Acompanhamento": o filtro Bloco vira o filtro Lote. A camada única `lote` (uma feição por lote com unidade de trabalho, com prioridade e habilitados) substitui a `bloco`, no grupo "Lotes"; com um lote escolhido o catálogo vem por `?lote=` e a camada filtra o lote pelo `id`. As camadas de linha passam a abrir também com um lote escolhido (o servidor já as recorta), e a subfase não tem mais coluna de bloco a filtrar. "Criar Telas" acha a camada `lote`.
- "Gerar Unidades de Trabalho" e "Gerar Unidades de Trabalho Avançado" perdem o combo Blocos, e a camada gerada perde o campo `bloco_id` (e a repetição de `epsg` e `dado_producao_id`); "Carregar Unidades de Trabalho" perde o mapeamento de `bloco_id`. O lote vai no nível de cima do POST, como já ia.
- Versionamento: "Acompanhar Versionamento" perde a coluna e o filtro Bloco; "Conflitos do Versionamento" é só por lote (sai a escolha do nível), e "Presença no bloco" vira "Presença no lote", por `GET /versionamento/lote/:id/presenca`, com a camada "Presença no lote <nome>". O módulo `modules/versionamento/` foi recopiado do SAP Operador 4.6.0 (frases do lote, e "Atualizar com a base" na integração do lote).
- "Fila Prioritária" e "Status dos Operadores" perdem a coluna Bloco (o lote já estava na tela).
- "Criar Banco de Edição": sai a opção "EDGV Orto 3.0", que deixou de existir (decisão do chefe da DGEO, 2026-12-07), e o servidor 3.57.0 a recusa com 400. A carta ortoimagem passa a ser editada na EDGV Topo 2.0, pelo modelo `edgv_topo_20_orto`: o mesmo criador de banco da carta topográfica, com o mapa de corte da carta ortoimagem. O combo Modelo oferece "EDGV Topo 2.0 (Carta Topográfica)", que manda `edgv_topo_20`, e "EDGV Topo 2.0, corte da Carta Ortoimagem", que manda `edgv_topo_20_orto`. O servidor recusa o modelo que não é o da linha de produção do lote, e o nome padrão do banco passa a `edicao_l<lote>_<topo20|orto20>_<srid>`.

Remoção:
- "Criar Bloco" (e o formulário de bloco), "Alterar Bloco de Unidade de Trabalho", "Versionar Bloco" e "Criar Integração do Bloco", com os métodos `alterBlock`, `getBlocks`, `getAllBlocks`, `createBlocks`, `updateBlocks`, `deleteBlocks`, `createBlockInputs`, os quatro de `habilitacao_bloco`, `versionarBloco`, `criarIntegracaoBloco`, `getConflitosBloco` e `getPresencaBloco` do `sapHttp.py`, o ramo de bloco da exportação de conflitos e o filtro `bloco_id` dos repositórios.

Correção:
- "Carregar Metadados de Insumos" chamava um `getBlockId()` que o diálogo nunca teve; a validação agora pede a camada, o tipo e o grupo do insumo.
