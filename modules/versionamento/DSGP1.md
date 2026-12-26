# Leitura do clone pelo QGIS

O SAP Operador abre a atividade pelo provedor `dsgversioning`. Ao abrir a atividade
do operador pelo Gerente, o Gerente entrega ao Operador a sessão e a indicação
de somente leitura. Os dois usam o repasse autenticado do SAP. Este diretório
é compartilhado pelos plugins.

## Negociação por conexão

O provedor consulta `/info` antes da primeira leitura.

| Anúncio | Pedido de feições |
| --- | --- |
| Sem `features_dsgp1` | JSON, até 500 feições |
| `features_dsgp1` | `format=dsgp1`, com o tipo `application/vnd.dsg.features.v1` |
| As duas capacidades `features_dsgp1` e `features_dsgp1_shuffle_v1` | Acrescenta `packing=shuffle-v1` quando `map_geometry=false` |

O cliente usa `limits.page_features_max` até 5.000 feições por página binária.
Sem limite positivo inteiro no anúncio, pede 500. Um limite menor prevalece.
Uma página comum comporta até 2 MiB e 100 mil vértices. Uma feição sozinha
pode usar até 66 MiB e 2 milhões de vértices quando o serviço anuncia esses
limites. Uma página curta pode ter continuação. O leitor segue `next` até
o fim, confere a geração e desfaz a leitura parcial se ela mudar.

O cliente anuncia gzip e, quando encontra a biblioteca do sistema ou do QGIS,
Zstandard. O serviço escolhe Zstandard quando ambos têm o mesmo peso. Também
se aceita `identity`. O leitor limita o corpo recebido e a descompressão.
Uma resposta inválida, incompleta ou acima do limite encerra a leitura. A escolha
de JSON ou DSGP/1 clássico acontece antes do pedido, conforme o anúncio.

## Variação da página

O cabeçalho mantém a versão 1. Com a negociação de `shuffle-v1`, o campo
`source.encoding` pode ser `delta-i32-shuffle-v1` para XY em 4326 ou 4674 na
grade exata de 10⁻⁷ grau. Os quatro planos contêm, em ordem, os bytes menos
significativos de todos os deltas XY intercalados, depois os segundos bytes,
os terceiros e os mais significativos. Os vetores `rings`, `parts` e `features`
trazem diferenças u32 little-endian a partir de zero. Uma diferença zero em
`features` conserva a posição da feição sem geometria.

O leitor também aceita páginas clássicas na mesma sequência, inclusive
`delta-i64` e `f64`. Confere tamanhos e índices antes de reconstruir a geometria.
Para o cache nativo, produz WKB e a caixa da feição sem criar a lista GeoJSON.

## Abertura e edição

Ao abrir várias camadas de uma atividade, `abrirCamadas` consulta `/datasets`
e, quando disponível, `/model` uma vez para o conjunto. Cada classe mantém
seu pedido de `/extent`. Duas consultas de `/status`, antes e depois, conferem
o estado do clone e do modelo. Uma alteração de geração, repositório, modelo
ou acesso interrompe a abertura antes de publicar as camadas. Se a sessão
for renovada após 401, o conjunto recomeça uma vez.

O compartilhamento termina antes de incluir as camadas no projeto. Recargas
e aberturas posteriores consultam o serviço, aproveitando apenas o mecanismo
existente de documentos imutáveis por digest. O desenho e `getFeatures()`
preenchem o cache local sob demanda. A edição continua no buffer do QGIS.
Salvar usa as rotas de escrita existentes e relê as identidades afetadas.

## Verificação

Na raiz do SAP Operador, use o Python do QGIS 4 com `QT_QPA_PLATFORM=offscreen`.
O ensaio usa o servidor local de teste e dispensa o DsgTools.

```text
python-qgis.bat tests/versionamento/prova_dsgp1.py
```

Repita com `DSG_QGIS_NATIVE_CACHE=0` para exercitar o cache SQLite alternativo.
O teste de Zstandard é omitido quando a biblioteca não está disponível.
Os cenários `versionado`, `gerente`, `teto_leitura` e `teto_falha_leitura` de
`prova_qgis.py` complementam a prova com o fluxo do plugin.
