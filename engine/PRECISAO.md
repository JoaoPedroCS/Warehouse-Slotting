# Accuracy Report — Graphing Warehouses

This document records the physical and mathematical accuracy guarantees of the engine (`engine/picking/`), the reference numbers for the default warehouse (`warehouses/default/`) with the default synthetic history (`synthetic/orders/default.csv`, seed `1`, 20,000 orders, 3,000 SKUs) and the comparison between policies on the same geometry.

## 1. Criteria and independent proofs

1. **Real physical route entrance → exit (`test_precisao.py`, `test_serpentina.py`, `test_menor_caminho.py`):**
   - Every layout must declare `route.entry` and `route.exit`. In the default warehouse layout, the picker returns to the starting point (`route.exit == route.entry`).
   - The serpentine walks the streets in an S with a mandatory back connection between neighboring streets (`route.back_corridor_missing` validated in Python and TypeScript) and adds the shortest directed path from the S's end point to `route.exit`.
   - The serpentine crossing table is checked by independent brute force over all 1,024 combinations of 10 streets (`test_serpentina.py`).
   - No silent default: any node or stop without a valid path to `route.exit` raises `ValueError`, never distance `0`.
   - In `shortest`, orders with up to 10 stops use exact Held-Karp with per-edge orientation; above that, nearest neighbor + 2-opt with exact dynamic programming for orientation.
2. **Packing invariants (`test_precisao.py`, `test_empacotamento.py`):**
   - No shelf, level or region ends up with negative capacity (`footprint > binSize` goes to `sobra` with an explicit warning).
   - In `position-next-fit`, a SKU larger than any remaining region goes alone to `sobra` without discarding the others.
   - In `bin-first-fit` with `dispatch: "round-robin"`, physical allocation and route agree exactly.
   - `arranjo_guloso` refuses a surplus of shelves instead of exceeding street capacity.
   - `ler_pedidos` deduplicates `(pedido, sku)` globally across files.
   - Scenario comparison computes differences at full precision before rounding for display.
3. **Cross property at full size (`test_menor_caminho.py`):**
   - On the `aisles` layout, over the 20,000 default orders, the `shortest` policy produces a distance **less than or equal to the serpentine's in 100% of orders** (`0` violations; greedy, same arrangement: average `73.8674 m` versus `86.2703 m`, average gain of `12.4028 m/order`; the `serpentine` twin is built in memory by the test).
4. **Geometry and showcase (`test_grafo.py`, `test_precisao.py`, `test_vitrine.py`):**
   - `aisles` has no overlapping containers, `3 m` streets clear face to face and `3 m` corridors; the validator rejects `container.overlap` and `edge.crosses_container` in Python and TypeScript with the same fixtures.
   - `aisles` routes computed by hand: one street `53,800 mm`, neighboring streets `63,800 mm`, a distant street `143,800 mm`, plus `15,000 mm` for the special zone.
   - Across the `20,000` orders and in both the naive and optimized arrangements, the sum of the segments drawn by the showcase plus the fixed cost equals, in exact millimeters, the engine's distance (`test_vitrine.py`); the order of the streets comes from the same resolver that gives the cost.

## 2. Reference snapshot of the default warehouse (seed 1, 500 iterations)

Frozen in `engine/tests/reference/default/aisles.json` (100% synthetic measurements: `3 m` clear street, `5 m` pitch, `2.7 m` span, `21.9 m` street, `15 m` fixed cost for the `especial` tag, return to start, `shortest` policy):

| Layout | Policy | Naive (m/order) | Greedy (m/order) | Final (m/order) | Streets (m) | Crossings (m) | Excursions (m) | Fixed cost (m) | Final candidate | Shelves | Overflow |
|---|---|---:|---:|---:|---:|---:|---:|---:|---|---|---:|
| `aisles` | `shortest` | `129.3231` | `73.8674` | `73.8012` | `49.2575` | `21.5715` | `0.0000` | `2.9722` | `(layout fixo)` | `112/140` | `0` |

All 20,000 orders are active, and the exact sum of the components (`ruas + travessias + excursoes + custos_fixos`) matches `distancias_m.final` within `1e-9 m`.

## 3. Comparison between policies on the same geometry (500 iterations, seed 1)

The comparison uses the **same number of iterations** and the same seed (`500` iterations, `seed = 1`, 20,000 default orders); the geometry is the same and only the route policy changes:

| Layout | Policy | Naive (m/order) | Greedy (m/order) | Final (m/order) | Final candidate | Overflow (SKUs) |
|---|---|---:|---:|---:|---|---:|
| `aisles` | `shortest` | `129.3231` | `73.8674` | `73.8012` | `(layout fixo)` | `0` |
| `aisles` (`serpentine` twin) | `serpentine` | `150.5400` | `86.2703` | `85.0236` | `(layout fixo)` | `0` |

## 4. Evolutions: `baia` granularity, out-of-sample split and `afinidade_sa`

1. **Intra-street stop (`parada="baia"`, `engine/picking/rotas/subgrafo.py`, `test_subgrafo.py`):**
   - Models picking at the exact position of each container along the bidirectional street: crossing the whole street (`u->v` / `v->u`), U-turn from the front (`u->u`), U-turn from the back (`v->v`) or entering from both sides leaving the largest internal gap (*largest gap*).
   - `test_subgrafo.py` checks the resolver against brute force on 3 streets and proves `0` violations of `dist_baia <= dist_aresta` across all 20,000 orders in both `aisles` and `cross_aisle`.
2. **Out-of-sample temporal validation (`--split-teste`, `test_split.py`):**
   - `dividir_pedidos` deterministically reserves the final fraction of orders for testing without leaking information into training (`test_split_temporal_sem_vazamento_de_teste` guarantees byte-identical `enderecamento.csv` and training metrics even after tampering with the test orders).
3. **Real `aleatorio_sku` baseline and `afinidade_sa` optimizer (`engine/picking/afinidade.py`, `engine/picking/otimizadores.py`, `test_afinidade_sa.py`):**
   - `avaliar_aleatorio_sku` shuffles SKUs across all slots in the warehouse (`10` seeds), correcting the bias of the traditional `ingênuo` baseline that fills only the first streets.
   - `afinidade_sa` combines co-occurrence clustering with minimum support, SKU swaps and incremental *Simulated Annealing* on shelves, with an internal validation guard and **0 mm** divergence from the full evaluation (`test_delta_incremental_bate_exato_em_mm`).

Out-of-sample benchmark (`--split-teste 0.3`, `300` iterations, `10` seeds in `aleatorio_sku`, measured by `engine/benchmarks/comparar.py`):

| Layout | Stop | Random SKU (te) | Naive (te) | Greedy (tr / te) | Local search (tr / te) | Affinity SA (tr / te) | Gain vs Random | Gain vs Greedy |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| `aisles` | `aresta` | 150.5190 m | 129.3376 m | 73.5554 / 75.8058 m | 73.5485 / 75.8315 m | 73.5554 / 75.8058 m | −49.64% | +0.0000 m |
| `aisles` | `baia` | 125.3759 m | 83.7055 m | 49.5288 / 51.4545 m | 49.2637 / 51.2750 m | 49.5288 / 51.4545 m | −58.96% | +0.0000 m |
| `cross_aisle` | `aresta` | 134.8426 m | 115.7346 m | 62.0449 / 63.8584 m | 61.9422 / 63.8978 m | 61.9168 / 63.7831 m | −52.70% | +0.0754 m |
| `cross_aisle` | `baia` | 120.3459 m | 96.9792 m | 48.4749 / 50.2163 m | 48.0718 / 49.9636 m | 48.1860 / 49.9956 m | −58.46% | +0.2207 m |

## 5. How to reproduce

```bash
(cd engine && .venv/bin/ruff check picking tests benchmarks)
PYTHONPATH=engine:. engine/.venv/bin/python -m pytest -q engine/tests synthetic/tests
PYTHONPATH=engine engine/.venv/bin/python engine/benchmarks/comparar.py
(cd visual && npm run typecheck && npm test && npm run build)
```
