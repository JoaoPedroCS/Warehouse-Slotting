# Graphing Warehouses

**Where should each product go in a warehouse so that picking an order takes fewer steps?**

This project answers that question by modeling the warehouse as a graph and optimizing slotting over the order history — and it includes a simple 3D visualization to follow the computed routes.

![Robot fleet picking orders in the 3D warehouse](visual/captura.gif)

> **Result on the example warehouse (out-of-sample validation, 70% train / 30% test):**
> - On the `aisles` layout (`parada="aresta"`), the average walking distance drops from **150.5 m** (`aleatorio_sku`, shuffling SKUs across all slots) and **129.3 m** (`ingenuo`) to **75.8 m** (**−49.64%** vs. random; **−41.39%** vs. naive).
> - With intra-aisle U-turns (`parada="baia"`) and a cross aisle (`cross_aisle`), the out-of-sample average drops from **120.3 m** (`aleatorio_sku`) to **50.0 m** with `afinidade_sa` / `busca_local` (**−58.46%** vs. random), gaining **+0.22 m/order** over the ABC `guloso` baseline.

---

## Why it matters

In many distribution centers, **order picking is the most expensive operation in the warehouse**, and most of that time is spent **walking** between shelves. Every meter saved per order, multiplied by thousands of orders a day, turns into hours of labor saved, faster deliveries and less wear on the people on the warehouse floor.

The problem is _slotting_: with thousands of products and thousands of orders, the number of possible arrangements exceeds 10⁶⁰. Nobody solves that by eye. That is where **Graphing Warehouses** comes in.

## What it does

1. **Draws the warehouse as a graph:** streets, aisles, shelves, entrance and exit, with the real measurements from the drawing.
2. **Reads the catalog and order history:** which products exist, what type they are and which ones tend to be ordered together.
3. **Optimizes slotting:** puts the most requested items in the easiest places to reach, respecting the capacity and type of each shelf.
4. **Measures every order for real:** computes the actual shortest route from entrance to exit, passing through all the items, for every order in the history.
5. **Visualizes the result in 3D:** a simple static page animates the computed routes to make the before and after in the warehouse easy to see.

## From the real warehouse to the engine, with AI help

In practice, the biggest friction in applying slotting optimization to a real warehouse is rarely the algorithm itself — it is translating floor plans, sketches and messy ERP/WMS spreadsheets into a structured format, without having to build custom integrations for each system.

This project is designed to use **AI assistants as the bridge between the physical warehouse and the engine**. Since all inputs are plain text files with an open, documented contract (`layout.json` in the `picking-graph` 2.0 format, `skus.csv` and `pedidos/*.csv`), you can hand the AI whatever material the operation already has and ask it to convert it:

- **Floor plan, sketch, photo, PDF or CAD export** → a `layout.json` with streets, crossings, shelves, capacities, entrance and exit in real measurements in millimeters (following the specification in `engine/schema/grafo.md` and `engine/schema/graph.schema.json`);
- **ERP/WMS product spreadsheet** → a `skus.csv` with class, footprint and tags for each item (or a local conversion script);
- **Exported order history** → CSV files in the `pedido,sku` format.

### Why this works in practice: AI + deterministic validator

The AI doesn't need to get the layout right on the first try. The engine includes a strict validator that closes the feedback loop automatically (see the full walkthrough in `docs/GUIA_IA.md` and a minimal working example in `warehouses/default/layouts/small/layout.json`):

1. **The AI generates the initial files** by reading the schema documentation (`engine/schema/grafo.md` and `engine/schema/graph.schema.json`).
2. **The validator checks schema, references, geometry and reachability** (`engine/run.py --validar <layout.json> --json`) — rejecting impossible layouts such as overlapping shelves (`container.overlap`), an aisle crossing a shelf (`edge.crosses_container`), a shelf with no access to the entrance/exit (`container.unreachable`) or a missing back connection (`route.back_corridor_missing`).
3. **Every error comes with a code and the exact JSON pointer** of the offending field, letting the AI fix that specific spot and revalidate until the errors reach zero.
4. **With the layout validated**, the engine computes the slotting and the real warehouse metrics (with a configurable `--minimo-pedidos` for tests or smaller operations), and the 3D visualization serves as a quick visual check that the generated drawing matches the physical space.

Beyond the initial modeling, the AI can generate **reusable local conversion scripts**, making periodic re-optimizations easy (for example, at seasonal changes) straight from new ERP/WMS exports.

> **Privacy:** everything runs locally from plain files. The public examples in this repository use only the synthetic default warehouse and deterministically generated orders — private operational data should stay on your machine only.

## Why you can trust the numbers

A visualization is only worth something if the numbers behind it are right. That is why **accuracy is the acceptance criterion** of the project:

- every distance is a real route in the graph, from entrance to exit, with the measurements from the drawing;
- the routes used in the visualization are checked to the **millimeter** against the engine's computation, across the entire order history;
- hand calculations, brute force and property tests check the engine independently;
- the validator rejects impossible layouts, such as overlapping shelves or an aisle crossing a shelf;
- there are **over 450 automated tests** in Python and TypeScript (including Python ↔ TypeScript contract proofs, incremental delta in millimeters, leak-free temporal split and brute-force comparison).

And the data is **100% synthetic**: catalog and orders generated deterministically with statistical patterns from the literature (ABC curve, orders of varying sizes, products that tend to be ordered together), verified byte by byte by an automated test.

## Where it can be applied

The idea works anywhere people or robots pick items from shelves:

- **e-commerce distribution centers**, with thousands of small orders a day;
- **pharmacy, auto parts and spare parts distributors**, with huge catalogs;
- **store and supermarket stockrooms** that pick for delivery;
- **seasonal reorganization**: redoing slotting when demand changes (Black Friday, back to school, summer);
- **design of new warehouses**: comparing layouts before building, with numbers instead of intuition;
- **robot fleet (AMR) planning**: understanding how far each robot travels and where traffic builds up;
- **teaching logistics and operations research**, with a visual and verifiable example.

## The 3D visualization

The project ships a simple static page, which runs directly in the browser with no server, to illustrate the warehouse and the routes computed by the engine:

- **Animated routes:** robots travel along the streets following the computed routes, from the entrance dock to the drop-off, with a **Pause/Resume** button (or the `Space` key).
- **Multiple scenarios and local files:** a selector between `aisles` and `cross_aisle` (with intra-aisle `baia` picking and a central cross aisle), plus local loading of `layout.json` + `vitrine.json` with on-demand validation.
- **Before × after:** compares side by side the same order without optimization and with optimized slotting, with **Previous / Next / Biggest gain** navigation and an explicit indicator that the animation uses a sample while the KPIs reflect the entire history.
- **Before × After heatmap:** colors the shelves by demand and toggles between the **Before** and **After** maps on the same scale.
- **Shelf inspection by click:** clicking any shelf opens details on class, occupancy, SKUs and Before/After penetration (`Esc` closes).
- **Controls and accessibility:** free camera, keyboard-navigable robot cards to follow with the camera, speed adjustment (`1×`, `4×`, `16×`), interface in Portuguese and English, and automatic graphics quality adjustment (or `?q=baixo` and `?perf=1`).

To open it on your machine (Node 24):

```bash
cd visual
npm ci
npm run dev        # opens at http://localhost:5173
```

## What could still be improved

This is a living project, and there is plenty of room to grow:

- **Real data:** the synthetic generator's parameters come from the literature, not from a real operation. Calibrating with data from an actual warehouse would be the next big step.
- **More complete operation:** shelf height and ergonomics, stock replenishment, order waves and batches, delivery windows.
- **Real traffic:** robots avoid crossing each other, but there is no congestion or waiting-time model.
- **Interactive visual editor:** making it easier to draw or adjust layouts directly in the web interface.
- **Mobile experience:** the visualization works best on large screens.

Suggestions, ideas and contributions are very welcome!

---

## For those who want to dig into the code

### How the project is organized

```text
synthetic/   deterministic generator of synthetic catalog and orders, with statistical tests
warehouses/     warehouses: skus.csv + layouts/<name>/layout.json (the example is warehouses/default/, aisles layout)
engine/       Python engine: parsing, graph validation, slotting, routing, optimization and tests
visual/      static 3D visualization in TypeScript + Vite + Three.js
```

The engine takes three inputs and returns the slotting of each SKU along with the metrics:

- **`skus.csv`:** `sku,classe,footprint,marcas` (shelf class, how many positions the item occupies, optional tags separated by `|`);
- **orders (`*.csv`):** `pedido,sku`, the order history for any period;
- **`layout.json`:** the warehouse as a graph, in the `picking-graph` 2.0 format (specification in `engine/schema/grafo.md`).

### Running the engine

You can also open everything ready to go in a DevContainer (`.devcontainer/devcontainer.json`, Python 3.14 + Node 24 + `uv`). Locally:

```bash
(cd engine && uv sync --frozen)               # Python 3.14, pinned dependencies
engine/.venv/bin/python synthetic/gerar.py    # regenerates the synthetic data (seed 1)
engine/.venv/bin/python engine/run.py --galpao default --layout aisles --dados default
```

Useful CLI options:

- `--validar <layout.json> --json`: validates only the graph and returns structured errors for automation/AI;
- `--parada baia`: enables intra-aisle picking (U-turn and *largest gap*) instead of the whole street (`aresta`);
- `--modelo afinidade_sa` (or `guloso` / `busca_local`): uses co-occurrence affinity + incremental Simulated Annealing;
- `--split-teste 0.3 --aleatorio-sku`: evaluates on the final 30% out of sample and compares against a real per-SKU shuffle (`10` seeds);
- `PYTHONPATH=engine engine/.venv/bin/python engine/benchmarks/comparar.py`: reproduces the full out-of-sample comparison table.

The results (`enderecamento.csv` and `metricas.json`) are written to `warehouses/default/layouts/<layout>/results/`. Use `--listar` to see the available warehouses, layouts and models.

To regenerate the routes that the visualization animates:

```bash
PYTHONPATH=engine engine/.venv/bin/python engine/run.py --galpao default --layout aisles --dados default \
  --iteracoes 500 --seed 1 --saida /tmp/aisles --vitrine
cp /tmp/aisles/vitrine.json warehouses/default/layouts/aisles/vitrine.json
```

### Tests

```bash
(cd engine && .venv/bin/ruff check picking tests benchmarks)
PYTHONPATH=engine:. engine/.venv/bin/python -m pytest -q synthetic/tests engine/tests
(cd visual && npm run typecheck && npm test && npm run build)
```

### Static build

`npm run build` produces `visual/dist/`, a static site that runs on any hosting, with no server.

Accuracy details in `engine/PRECISAO.md`.
