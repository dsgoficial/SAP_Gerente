"""Peças da ferramenta de conflito do versionamento (obra F1 a F4, dezembro de 2026).

- `nucleo`: regras sem widget (tipo de conflito, rótulos dos lados, data em
  Brasília, o descarte da edição do outro, o sentido de linha, a diferença de
  vértices, a validação do resultado antes de gravar, o nome legível da classe
  e da feição, e o começo da justificativa sugerido pela escolha).
- `mapa`: o que se desenha nos mapas (sobrepor com transparência, cortina,
  vértices, setas de sentido), a edição do resultado numa camada temporária
  ("Editar no mapa"), a camada "Presença no lote" e o contexto no mapa
  principal (`MainMapContext`: moldura da UT, conflitos numerados e "Mudou no
  lote ao redor").
- `dialogo`: o painel de resolução (`ConflictDialog`, reexportado por `painel`),
  um `QgsDockWidget` encaixado à direita do mapa principal desde 2026-12-11,
  com o Resultado editável ao centro da grade e o botão final com o nome do que
  a sessão pede ("Finalizar" ou "Atualizar com o lote").
- `atividade`: a prévia antes de finalizar, o aviso de divergência com o lote e
  o contexto da atividade (`ActivityContext`: id, lote e UT do pacote).

Sem import do pacote do plugin (só relativo): o diretório `versionamento`
inteiro é copiado igual para o SAP Gerente (`.dev/copiar_versionamento.py`).
"""
