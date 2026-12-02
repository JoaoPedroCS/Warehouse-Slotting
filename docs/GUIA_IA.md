# Practical Guide: From the Real Warehouse to the Engine with AI Help

This guide explains how to use an AI assistant to convert real floor plans, ERP/WMS spreadsheets and order histories into files accepted by the engine — **keeping all real data on your machine only**.

---

## 1. What the engine expects (3 files)

1. **`layout.json`** (`picking-graph` 2.0 format, all integer measurements in **millimeters**):
   - Full specification: [`engine/schema/grafo.md`](../engine/schema/grafo.md) and [`engine/schema/graph.schema.json`](../engine/schema/graph.schema.json)
   - Minimal reference example (~2 KB): [`warehouses/default/layouts/small/layout.json`](../warehouses/default/layouts/small/layout.json)
2. **`skus.csv`** (UTF-8):
   - Required columns: `sku,classe,footprint,marcas` (and optional `descricao`)
   - `classe`: must match the keys of `capacity` in `layout.json` (e.g. `PALLET`, `PRATELEIRA`, `ESCANINHO`)
   - `footprint`: integer `>= 1` indicating how many positions the item occupies on the floor level
   - `marcas`: empty or tags separated by `|` (e.g. `especial` for items in a `fixedCosts` zone)
3. **`pedidos/*.csv`** (UTF-8):
   - Required columns: `pedido,sku`

---

## 2. Prompt template to copy and paste into the AI

Attach your floor plan (image, PDF or measurements) + a sample of the product/order spreadsheets and send:

```text
Convert my warehouse and spreadsheets to the Graphing Warehouses format:

1. Read the contract in engine/schema/grafo.md, the schema in engine/schema/graph.schema.json
   and the minimal example in warehouses/default/layouts/small/layout.json.
2. Generate a valid layout.json in integer millimeters (format: "picking-graph",
   version: "2.0") with nodes, edges, containerTypes, containers, areas and route
   (entry and exit are mandatory).
3. Generate a local Python conversion script that reads my raw ERP/WMS files
   and produces skus.csv (sku,classe,footprint,marcas) and pedidos.csv (pedido,sku).
4. Run the validator in a loop until all errors are gone:
   engine/.venv/bin/python engine/run.py --validar meu_layout.json --json
   Fix each error using the code and JSON pointer returned.
```

---

## 3. Validation loop and quick run

### Step 1 — Validate only the layout (no CSVs needed)

```bash
PYTHONPATH=engine engine/.venv/bin/python engine/run.py --validar meu_layout.json --json
```

Output when there is an error (`exit code 1`):

```json
{
  "valido": false,
  "arquivo": "meu_layout.json",
  "erros": [
    {
      "codigo": "container.overlap",
      "ponteiro": "/containers/4",
      "mensagem": "container sobreposto a outro"
    }
  ]
}
```

Output when valid (`exit code 0`):

```json
{
  "valido": true,
  "arquivo": "meu_layout.json",
  "erros": []
}
```

### Step 2 — Smoke test with a small sample (`--minimo-pedidos`)

To quickly test the pipeline with few orders before running the full history:

```bash
PYTHONPATH=engine engine/.venv/bin/python engine/run.py \
  --grafo meu_layout.json \
  --skus meus_skus.csv \
  --pedidos minha_amostra_pedidos.csv \
  --saida /tmp/teste_galpao \
  --minimo-pedidos 10 \
  --iteracoes 200 \
  --vitrine
```

### Step 3 — Run on the full history

Remove `--minimo-pedidos` (or keep the default `1000` for statistical stability) and run with the full history:

```bash
PYTHONPATH=engine engine/.venv/bin/python engine/run.py \
  --grafo meu_layout.json \
  --skus meus_skus.csv \
  --pedidos pasta_pedidos/ \
  --saida results/my_warehouse \
  --modelo afinidade_sa \
  --vitrine
```

---

## 4. Privacy

Keep `meu_layout.json`, `meus_skus.csv` and `pedidos/` **only on your local machine** (or in a Git-ignored folder). Never commit real operational data to public repositories.
