# Relatório de Precisão — Picking em Grafo

Este documento registra as garantias de precisão física e matemática do motor (`motor/picking/`), os números de referência do galpão padrão (`galpoes/padrao/`) com o histórico sintético padrão (`sintetico/pedidos/padrao.csv`, seed `1`, 20.000 pedidos, 3.000 SKUs) e a comparação entre políticas na mesma geometria.

## 1. Critérios e provas independentes

1. **Percurso físico real entrada → saída (`test_precisao.py`, `test_serpentina.py`, `test_menor_caminho.py`):**
   - Todo layout declara obrigatoriamente `route.entry` e `route.exit`. No layout do galpão padrão, o separador retorna ao ponto de partida (`route.exit == route.entry`).
   - A serpentina percorre as ruas em S com ligação de fundo obrigatória entre ruas vizinhas (`route.back_corridor_missing` validada em Python e TypeScript) e soma o menor caminho dirigido do ponto final do S até `route.exit`.
   - A tabela de travessias da serpentina é conferida por força bruta independente em todas as 1.024 combinações de 10 ruas (`test_serpentina.py`).
   - Nenhum default silencioso: qualquer nó ou parada sem caminho válido até `route.exit` levanta `ValueError`, nunca distância `0`.
   - Em `shortest`, pedidos com até 10 paradas usam Held-Karp exato com orientação por aresta; acima disso, vizinho mais próximo + 2-opt com programação dinâmica exata de orientação.
2. **Invariantes de empacotamento (`test_precisao.py`, `test_empacotamento.py`):**
   - Nenhuma estante, andar ou região fica com capacidade negativa (`footprint > binSize` vai para `sobra` com aviso explícito).
   - Em `position-next-fit`, um SKU maior que qualquer região restante vai só ele para `sobra` sem descartar os demais.
   - Em `bin-first-fit` com `dispatch: "round-robin"`, alocação física e rota concordam exatamente.
   - `arranjo_guloso` recusa excedente de estantes em vez de ultrapassar a capacidade das ruas.
   - `ler_pedidos` deduplica `(pedido, sku)` globalmente entre arquivos.
   - Comparação de cenários calcula diferenças em precisão total antes de arredondar para exibição.
3. **Propriedade cruzada em tamanho real (`test_menor_caminho.py`):**
   - No layout `corredores`, sobre os 20.000 pedidos padrão, a política `shortest` produz distância **menor ou igual à da serpentina em 100% dos pedidos** (`0` violações; guloso, mesmo arranjo: média `73,8674 m` contra `86,2703 m`, ganho médio de `12,4028 m/pedido`; a gêmea `serpentine` é montada em memória pelo teste).
4. **Geometria e vitrine (`test_grafo.py`, `test_precisao.py`, `test_vitrine.py`):**
   - `corredores` não tem containers sobrepostos, ruas de `3 m` livres face a face e corredores de `3 m`; o validador recusa `container.overlap` e `edge.crosses_container` em Python e TypeScript com as mesmas fixtures.
   - Percursos de `corredores` calculados à mão: uma rua `53.800 mm`, ruas vizinhas `63.800 mm`, rua distante `143.800 mm`, mais `15.000 mm` da zona especial.
   - Nos `20.000` pedidos e nos arranjos ingênuo e otimizado, a soma dos segmentos desenhados pela vitrine mais o custo fixo é igual, em milímetros exatos, à distância do motor (`test_vitrine.py`); a ordem das ruas vem do mesmo resolvedor que dá o custo.

## 2. Retrato de referência do galpão padrão (seed 1, 500 iterações)

Congelado em `motor/tests/referencia/padrao/corredores.json` (medidas 100% sintéticas: rua livre de `3 m`, passo de `5 m`, vão de `2,7 m`, rua de `21,9 m`, custo fixo de `15 m` para marca `especial`, volta ao início, política `shortest`):

| Layout | Política | Ingênuo (m/ped) | Guloso (m/ped) | Final (m/ped) | Ruas (m) | Travessias (m) | Excursões (m) | Custo fixo (m) | Candidata final | Estantes | Sobra |
|---|---|---:|---:|---:|---:|---:|---:|---:|---|---|---:|
| `corredores` | `shortest` | `129.3231` | `73.8674` | `73.8012` | `49.2575` | `21.5715` | `0.0000` | `2.9722` | `(layout fixo)` | `112/140` | `0` |

Todos os 20.000 pedidos são ativos, e a soma exata dos componentes (`ruas + travessias + excursoes + custos_fixos`) bate com `distancias_m.final` dentro de `1e-9 m`.

## 3. Comparação entre políticas na mesma geometria (500 iterações, seed 1)

A comparação usa o **mesmo número de iterações** e a mesma semente (`500` iterações, `seed = 1`, 20.000 pedidos padrão); a geometria é a mesma e muda só a política de rota:

| Layout | Política | Ingênuo (m/ped) | Guloso (m/ped) | Final (m/ped) | Candidata final | Sobra (SKUs) |
|---|---|---:|---:|---:|---|---:|
| `corredores` | `shortest` | `129.3231` | `73.8674` | `73.8012` | `(layout fixo)` | `0` |
| `corredores` (gêmea `serpentine`) | `serpentine` | `150.5400` | `86.2703` | `85.0236` | `(layout fixo)` | `0` |

## 4. Como reproduzir

```bash
PYTHONPATH=motor motor/.venv/bin/pytest -q sintetico/tests motor/tests
(cd visual && npm run typecheck && npm test && npm run build)
```
