# The warehouse graph (format 2.0)

A single JSON file describes the layout: it is the engine's input and what the visual reads. The contract is `engine/schema/graph.schema.json` plus the rules below. The Python (`engine/picking/grafo.py`) and TypeScript (`visual/src/grafo.ts`) validators apply both over the same fixtures (`engine/schema/fixtures/`).

All numbers are **integers** and all lengths are in **millimeters** (fields `...Mm`, `x`, `y`). Extension fields start with `x-`, are accepted on any object and preserved.

## Parts

| Field | Content |
|-------|---------|
| `format`, `version` | `"picking-graph"` and `"2.0"`. An unknown major version (including `1.x`) is rejected before any other check |
| `meta` | `name`, `geometry` (`measured` or `synthetic`, generated drawing), `source`, `exportedWithErrors` (flag set by whoever exported the layout with errors) |
| `nodes` | Junctions: `id`, `x`, `y` |
| `edges` | Segments: `id`, `kind`, `from`, `to`, `direction` (`both` or `forward`), `lengthMm`, `host` |
| `containerTypes` | Size (`lengthMm`, `depthMm`) and `capacity` per class: `{bins, binSize}` (levels and positions per level) |
| `containers` | `id`, `type`, `area`, `x`, `y`, `rotation` (0, 90, 180, 270), `access` (list of `{edge}`), `side` and `number` (racks), `region` |
| `areas` | Who fills what: `id`, `fill`, `dispatch`, `regions` |
| `placement` | Candidate positions for movable structures (optional) |
| `route` | `policy` (`serpentine` or `shortest`), `entry`, `exit` and, for serpentine, `aisles`, `crossings`, `lastAisleEven` |
| `fixedCosts` | Fixed cost per order that has a SKU with the tag: `{id, skuFlag, costMm}` (`skuFlag` follows `^[A-Za-z][A-Za-z0-9_-]*$`) |

## Edges

- `aisle` (picking street), `cross` (crossing between streets), `link` (another walkable segment) and `excursion`.
- Length: `lengthMm`, if present, is a **fixed value** and overrides the drawing. Without it, the length is `|dx| + |dy|` between the nodes.
- `excursion` is a detour hanging off `host` (an edge or a port). It is not part of the path: each order that touches it pays `lengthMm` exactly once. `host` and `lengthMm` are required on it and `host` is forbidden on the others. `from`/`to` are only for the drawing.

## Areas: the fill rule

Each SKU class belongs to at most one area. An area's classes are the keys of `capacity` of its containers. A SKU whose class has no area is not allocated.

| `fill` | Rule | Requirements |
|--------|------|--------------|
| `rack-first-fit` | Interchangeable racks. SKUs by density (`penetration × capacity ÷ footprint`) go into the first level with space on a rack of their class; otherwise a new level or rack is opened. The arrangement of the racks in the streets is what the search optimizes | At most one area; containers with the same `capacity`, `side` and `number`; `number` unique per street |
| `bin-first-fit` | The levels of all containers, in file order, form a queue; each SKU (by `penetration ÷ footprint`) goes into the first open level with space, otherwise the next one is opened | One class; same `binSize` |
| `position-next-fit` | Regions in the order of `regions`, each with the sum of the positions of its containers; when it doesn't fit, it moves to the next region and never goes back | One class; every container with `region`; containers in a region with the same access |

With `dispatch: "round-robin"` (only in `bin-first-fit`), containers are grouped by access, in the order they appear, and SKUs are distributed round-robin directly across the physical levels of each group (the simulator and the physical map use the same allocation).

## Candidate positions (`placement`)

```json
{"id": "caixas", "ports": ["P1", "P2"], "maxPerPosition": 2,
 "positions": [{"id": "A02", "edge": "A02",
                "lengths": [{"edge": "X02", "lengthMm": 8000}, {"edge": "BF02", "lengthMm": 8000}],
                "removes": ["A02-11", "A02-12"]}],
 "preview": ["A02", "A02"],
 "comparisons": [{"name": "Início (rua 2)", "positions": ["A02", "A02"]}]}
```

- A **port** is an attachment point for a movable structure. Containers (`access.edge`) and excursions (`host`) can point to a port.
- A **candidate** is a choice of positions, one per port, with repetition up to `maxPerPosition`. Enumeration is the combination with repetition in the order of `positions`; port `k` receives the `k`-th position of the candidate. That order is the tiebreaker of the ranking.
- Effects of an occupied position: the port becomes the edge `edge`; the `lengths` replace lengths (once); the `k`-th structure at the same position removes container `removes[k]` (racks only).
- The total number of racks must be equal across all candidates.
- `preview` is where the drawing shows the structures. `comparisons` are scenarios the engine compares.
- The engine uses the **last** candidate as the naive scenario, and the final sweep only among candidates with the same capacity per street.

## Route

- `serpentine`: `aisles` (streets in order, at most 20, all of the same length) and `crossings` (crossing `k` leads to street `k`). Each container has exactly one access, which reaches a street or crossing from these lists; a rack (`rack-first-fit`) sits directly on a street.
  - A SKU "touches" its container's access. Excursion: charges the excursion and moves on to the `host`. Street `k`: enters the vertical path and reaches `k`. Crossing `k`: only reaches `k`.
  - Order distance = streets walked in the serpentine (skipping in pairs; `lastAisleEven` defines the final parity) × street length + sum of crossings from the entrance to the farthest reach + shortest path in the graph from the S's end point to `exit` + touched excursions + fixed costs.
  - An order with no touch and no fixed cost is left out of the average (counted in `cobertura.pedidos_sem_sku_alocado`).
- `shortest`: shortest path from `entry` to `exit` in any directed graph. Accepts more than one access per container.
- `entry` (start) and `exit` (end) are required under every policy, and every active route goes from `entry` to `exit`.

## Errors

Each error has a **code** and the **JSON pointer** of the field. Messages are per language. Validation stops at the first stage with errors: reading, version, schema, identity (ids and numbers), references, structure and reachability.

| Code | When |
|------|------|
| `json.invalid` | Not valid UTF-8 JSON (includes `NaN`, `Infinity`, lone surrogate and more than 100 levels of nesting) |
| `version.unsupported` | Major version other than 2 |
| `schema.<word>` | JSON Schema violation (`required` and `additionalProperties` point to the field) |
| `id.duplicate` | Repeated id in the same collection (edges and ports share the namespace) |
| `number.not_integer`, `number.out_of_range` | Fractional number or beyond 2^53 − 1, including in extensions |
| `ref.missing` | Reference to something that doesn't exist (dangling edge, type, area, port, position, container) |
| `edge.host_missing`, `edge.host_forbidden`, `edge.length_missing`, `edge.host_invalid` | `excursion` rules |
| `area.empty`, `area.multiple_rack`, `area.class_conflict`, `area.multiclass`, `area.mixed_bin_size`, `area.dispatch_forbidden`, `area.regions_forbidden`, `area.regions_missing`, `area.region_empty` | Area rules |
| `capacity.missing` | Racks of an area with different capacities (one of them lacks a capacity) |
| `container.label_missing`, `container.label_duplicate`, `container.region_invalid`, `region.mixed_access` | Container rules |
| `placement.too_small`, `placement.arity`, `placement.over_max`, `placement.removes_short`, `placement.removes_invalid`, `placement.slots_vary`, `placement.length_invalid` | Candidate positions |
| `route.field_missing`, `route.aisle_invalid`, `route.crossing_invalid`, `route.aisle_count`, `route.aisle_lengths`, `route.multiple_access`, `route.rack_access` | Route |
| `container.unreachable`, `route.exit_unreachable`, `route.back_corridor_missing` | No path from the entrance to the access, from the access to the exit, or no back connection between neighboring streets in the serpentine |
| `container.overlap`, `edge.crosses_container` | Geometry (structure stage): two containers with an intersection area greater than zero (the error points to the second one, in file order; touching at the edge is allowed), or a non-excursion edge whose drawn segment crosses the interior of a container. Rotation 90/270 swaps length and depth |

## Canonical form

Reading and rewriting loses nothing and always yields the same bytes in both languages: UTF-8 without BOM, 2-space indentation, `\n` at the end; keys in schema order; extensions and map keys afterwards, in Unicode code point order; list order preserved (it has meaning).

## Schema version

The current version is **2.0.0**, frozen at the tag `schema-v2.0.0`. The schema's `$id` carries the version, and `engine/schema/VERSIONS.json` stores the SHA-256 of each published version. Changing the schema without publishing a new version makes the suite fail in both languages. A new version goes at the end of `VERSIONS.json`, and old ones are never rewritten.
