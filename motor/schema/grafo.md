# O grafo do armazém (formato 2.0)

Um único arquivo JSON descreve o layout: é a entrada do motor e o que a visual lê. O contrato é `motor/schema/graph.schema.json` mais as regras abaixo. Os validadores de Python (`motor/picking/grafo.py`) e de TypeScript (`visual/src/grafo.ts`) aplicam as duas coisas sobre as mesmas fixtures (`motor/schema/fixtures/`).

Todos os números são **inteiros** e todos os comprimentos são em **milímetros** (campos `...Mm`, `x`, `y`). Campos de extensão começam com `x-`, são aceitos em qualquer objeto e preservados.

## Partes

| Campo | Conteúdo |
|-------|----------|
| `format`, `version` | `"picking-graph"` e `"2.0"`. Versão maior desconhecida (incluindo `1.x`) é recusada antes de qualquer outra checagem |
| `meta` | `name`, `geometry` (`measured` ou `synthetic`, desenho gerado), `source`, `exportedWithErrors` (marca de quem exportou o layout com erros) |
| `nodes` | Junções: `id`, `x`, `y` |
| `edges` | Trechos: `id`, `kind`, `from`, `to`, `direction` (`both` ou `forward`), `lengthMm`, `host` |
| `containerTypes` | Tamanho (`lengthMm`, `depthMm`) e `capacity` por classe: `{bins, binSize}` (andares e posições por andar) |
| `containers` | `id`, `type`, `area`, `x`, `y`, `rotation` (0, 90, 180, 270), `access` (lista de `{edge}`), `side` e `number` (longarinas), `region` |
| `areas` | Quem preenche o quê: `id`, `fill`, `dispatch`, `regions` |
| `placement` | Posições candidatas das estruturas móveis (opcional) |
| `route` | `policy` (`serpentine` ou `shortest`), `entry`, `exit` e, na serpentina, `aisles`, `crossings`, `lastAisleEven` |
| `fixedCosts` | Custo fixo por pedido que tenha SKU com a marca: `{id, skuFlag, costMm}` (`skuFlag` segue `^[A-Za-z][A-Za-z0-9_-]*$`) |

## Arestas

- `aisle` (rua de picking), `cross` (travessia entre ruas), `link` (outro trecho caminhável) e `excursion`.
- Comprimento: `lengthMm`, se presente, é um **valor fixado** e vale sobre o desenho. Sem ele, o comprimento é `|dx| + |dy|` entre os nós.
- `excursion` é um desvio pendurado em `host` (uma aresta ou uma porta). Não entra no caminho: cada pedido que a toca paga `lengthMm` uma única vez. `host` e `lengthMm` são obrigatórios nela e `host` é proibido nas outras. `from`/`to` servem só ao desenho.

## Áreas: a regra de preenchimento

Cada classe de SKU pertence a no máximo uma área. As classes de uma área são as chaves de `capacity` dos seus containers. SKU de classe sem área não é alocado.

| `fill` | Regra | Exigências |
|--------|-------|------------|
| `rack-first-fit` | Longarinas intercambiáveis. SKUs por densidade (`penetração × capacidade ÷ footprint`) entram no primeiro andar com espaço de uma longarina da sua classe; senão abrem andar ou longarina nova. O arranjo das longarinas nas ruas é o que a busca otimiza | No máximo uma área; containers com a mesma `capacity`, `side` e `number`; `number` único por rua |
| `bin-first-fit` | Os andares de todos os containers, na ordem do arquivo, formam uma fila; cada SKU (por `penetração ÷ footprint`) entra no primeiro andar aberto com espaço, senão abre o próximo | Uma classe; mesmo `binSize` |
| `position-next-fit` | Regiões na ordem de `regions`, cada uma com a soma das posições dos seus containers; ao não caber, passa à região seguinte e não volta | Uma classe; todo container com `region`; containers de uma região com o mesmo acesso |

Com `dispatch: "round-robin"` (só em `bin-first-fit`), os containers são agrupados pelo acesso, na ordem em que aparecem, e os SKUs são distribuídos em rodízio diretamente nos andares físicos de cada grupo (simulador e mapa físico usam a mesma alocação).

## Posições candidatas (`placement`)

```json
{"id": "caixas", "ports": ["P1", "P2"], "maxPerPosition": 2,
 "positions": [{"id": "A02", "edge": "A02",
                "lengths": [{"edge": "X02", "lengthMm": 8000}, {"edge": "BF02", "lengthMm": 8000}],
                "removes": ["A02-11", "A02-12"]}],
 "preview": ["A02", "A02"],
 "comparisons": [{"name": "Início (rua 2)", "positions": ["A02", "A02"]}]}
```

- Uma **porta** é um ponto de encaixe de estrutura móvel. Containers (`access.edge`) e excursões (`host`) podem apontar para uma porta.
- Uma **candidata** é uma escolha de posições, uma por porta, com repetição até `maxPerPosition`. A enumeração é a combinação com repetição na ordem de `positions`; a porta `k` recebe a `k`-ésima posição da candidata. Essa ordem é o desempate do ranking.
- Efeitos de uma posição ocupada: a porta vira a aresta `edge`; os `lengths` substituem comprimentos (uma vez); a `k`-ésima estrutura na mesma posição retira o container `removes[k]` (só longarinas).
- O total de longarinas tem de ser igual em todas as candidatas.
- `preview` é onde o desenho mostra as estruturas. `comparisons` são cenários que o motor compara.
- O motor usa como cenário ingênuo a **última** candidata, e a varredura final só entre candidatas com a mesma capacidade por rua.

## Rota

- `serpentine`: `aisles` (ruas em ordem, no máximo 20, todas com o mesmo comprimento) e `crossings` (a travessia `k` leva à rua `k`). Cada container tem exatamente um acesso, que chega a uma rua ou travessia dessas listas; longarina (`rack-first-fit`) fica direto numa rua.
  - Um SKU "toca" o acesso do seu container. Excursão: cobra a excursão e passa ao `host`. Rua `k`: entra no percurso vertical e alcança `k`. Travessia `k`: só alcança `k`.
  - Distância do pedido = ruas percorridas na serpentina (pulando em pares; `lastAisleEven` define a paridade final) × comprimento da rua + soma das travessias da entrada até o maior alcance + menor caminho no grafo do ponto final do S até `exit` + excursões tocadas + custos fixos.
  - Pedido sem nenhum toque nem custo fixo fica fora da média (contado em `cobertura.pedidos_sem_sku_alocado`).
- `shortest`: caminho mínimo de `entry` a `exit` num grafo dirigido qualquer. Aceita mais de um acesso por container.
- `entry` (início) e `exit` (fim) são obrigatórios em toda política, e todo percurso ativo vai de `entry` a `exit`.

## Erros

Cada erro tem um **código** e o **ponteiro JSON** do campo. As mensagens são de cada linguagem. A validação para na primeira etapa com erro: leitura, versão, schema, identidade (ids e números), referências, estrutura e alcance.

| Código | Quando |
|--------|--------|
| `json.invalid` | Não é um JSON válido em UTF-8 (inclui `NaN`, `Infinity`, surrogate solto e mais de 100 níveis de aninhamento) |
| `version.unsupported` | Versão maior diferente de 2 |
| `schema.<palavra>` | Violação do JSON Schema (`required` e `additionalProperties` apontam o campo) |
| `id.duplicate` | Id repetido na mesma coleção (arestas e portas dividem o espaço de nomes) |
| `number.not_integer`, `number.out_of_range` | Número fracionário ou além de 2^53 − 1, inclusive em extensões |
| `ref.missing` | Referência a algo que não existe (aresta solta, tipo, área, porta, posição, container) |
| `edge.host_missing`, `edge.host_forbidden`, `edge.length_missing`, `edge.host_invalid` | Regras de `excursion` |
| `area.empty`, `area.multiple_rack`, `area.class_conflict`, `area.multiclass`, `area.mixed_bin_size`, `area.dispatch_forbidden`, `area.regions_forbidden`, `area.regions_missing`, `area.region_empty` | Regras de área |
| `capacity.missing` | Longarinas de uma área com capacidades diferentes (falta capacidade numa delas) |
| `container.label_missing`, `container.label_duplicate`, `container.region_invalid`, `region.mixed_access` | Regras de container |
| `placement.too_small`, `placement.arity`, `placement.over_max`, `placement.removes_short`, `placement.removes_invalid`, `placement.slots_vary`, `placement.length_invalid` | Posições candidatas |
| `route.field_missing`, `route.aisle_invalid`, `route.crossing_invalid`, `route.aisle_count`, `route.aisle_lengths`, `route.multiple_access`, `route.rack_access` | Rota |
| `container.unreachable`, `route.exit_unreachable`, `route.back_corridor_missing` | Sem caminho da entrada ao acesso, do acesso à saída, ou sem ligação de fundo entre ruas vizinhas na serpentina |
| `container.overlap`, `edge.crosses_container` | Geometria (etapa de estrutura): dois containers com interseção de área maior que zero (o erro aponta o segundo, na ordem do arquivo; encostar na borda é permitido), ou aresta que não é excursão cujo segmento desenhado atravessa o interior de um container. Rotação 90/270 troca comprimento e profundidade |

## Forma canônica

Ler e regravar não perde nada e dá sempre os mesmos bytes nas duas linguagens: UTF-8 sem BOM, indentação de 2 espaços, `\n` no fim; chaves na ordem do schema; extensões e chaves de mapas depois, em ordem de código Unicode; ordem das listas preservada (ela tem significado).

## Versão do schema

A versão atual é a **2.0.0**, congelada na tag `schema-v2.0.0`. O `$id` do schema traz a versão, e `motor/schema/VERSIONS.json` guarda o SHA-256 de cada versão publicada. Mudar o schema sem publicar uma versão nova faz a suíte falhar nas duas linguagens. Uma versão nova entra no fim de `VERSIONS.json`, e as antigas não são reescritas.
