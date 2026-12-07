# GPS Guess Shortest Path

Hand-written **Dijkstra** and **A\*** shortest-path algorithms running on real OpenStreetMap road networks (default cached area: **Fayoum Center, Egypt** — 5,568 nodes, 14,935 edges), paired with a **Streamlit + Folium** map visualizer and interactive game modes.

The primary focus of this project is **algorithm correctness, complexity analysis, and empirical comparison** (80% algorithms & testing, 20% UI).

---

## Table of Contents

- [Project Rules (Non-Negotiable)](#project-rules-non-negotiable)
- [Shared Algorithm Contract (Day 1 Rule)](#shared-algorithm-contract-day-1-rule)
- [Repository Structure](#repository-structure)
- [Quick Setup (All Developers)](#quick-setup-all-developers)
- [Team Roles & How to Start](#team-roles--how-to-start)
  - [1. Mahmoud — Graph + Data](#1-mahmoud--graph--data)
  - [2. Sara — Dijkstra + Core](#2-sara--dijkstra--core)
  - [3. Aslam — A\* + Heuristic](#3-aslam--a-heuristic)
  - [4. Malk — Testing + Verification](#4-malk--testing--verification)
  - [5. Rwan — UI + Visualization](#5-rwan--ui--visualization)
- [Git & Team Workflow](#git--team-workflow)

---

## Project Rules (Non-Negotiable)

1. **Hand-written algorithms only (`heapq`)**: Implement Dijkstra and A\* manually. **Do NOT call any NetworkX shortest-path functions** (`nx.shortest_path`, `nx.dijkstra_path`, `nx.astar_path`, etc.) anywhere in `src/algorithms/` or `src/app/`.
2. **NetworkX is for tests only**: NetworkX shortest-path functions are allowed **only** inside `src/tests/` as the ground-truth reference to verify our implementations against.
3. **OSMnx stays in `src/data/`**: Only the data layer acquires and loads graphs. Never import `osmnx` inside `src/algorithms/` or `src/app/`.
4. **Keep algorithms independent of the UI**: `src/algorithms/` must never import `streamlit` or `folium`.
5. **Meters everywhere**: All edge weights (`length`) and the A\* heuristic (`haversine_m`) must be in **meters** so that A\* remains admissible and consistent.
6. **Use the committed cached graph**: Load `src/data/cache/fayoum_center.graphml` via `load_graph()` instead of re-downloading from Overpass. Never commit `environment/` or the top-level `/cache/` directory.
7. **Always run from the repo root**: Use module syntax (`python -m ...`) from the repository root so `src.*` imports resolve cleanly.
8. **Out of scope**: Authentication, user accounts, databases, real-time GPS tracking, mobile apps, or a production backend.

---

## Shared Algorithm Contract (Day 1 Rule)

Defined in [`src/algorithms/interface.py`](src/algorithms/interface.py), every pathfinding algorithm **must** follow this exact signature and return contract:

`algo(G, source, target) -> (path, cost_m, visited)`

| Field | Type | Requirement |
|---|---|---|
| `path` | `list[int]` | Ordered node IDs from `source` to `target` (inclusive). `[]` if unreachable. |
| `cost_m` | `float` | Total shortest-path distance in **meters**. `float("inf")` if unreachable. |
| `visited` | `list[int]` | Node IDs in the exact order they were **finalized (popped from the heap)**. |

Required edge cases:
- **Same node (`source == target`)**: return `([source], 0.0, [source])`.
- **Unreachable target**: return `([], float("inf"), visited)`.
- **Parallel edges (`MultiDiGraph`)**: Always iterate outgoing edges using `neighbors(G, u)` from `src.data.graph`, which already picks the shortest parallel edge length between `u` and `v`.
- **Timing & coordinates**: Do **not** time inside `dijkstra()` or `astar()`. Callers use `run_algorithm(name, algo, G, source, target)` from `src/algorithms/interface.py`, which measures `elapsed_ms` via `time.perf_counter()` and returns a `RunResult` containing `path_coords`, `visited_coords`, `cost_m`, `found`, `visited_count`, and `elapsed_ms`.

---

## Repository Structure

```text
gps_guess_shortest_path/
├── .gitignore
├── requirements.txt
└── src/
    ├── algorithms/
    │   ├── __init__.py
    │   ├── interface.py        # AlgoOutput, PathfindingAlgo, RunResult, run_algorithm()
    │   ├── heuristic.py        # haversine_m(lat1, lon1, lat2, lon2)
    │   ├── Dijkstra.py         # Sara: dijkstra(G, source, target)
    │   └── Astar.py            # Aslam: astar(G, source, target)
    ├── data/
    │   ├── __init__.py
    │   ├── config.py           # CACHE_DIR, PRESETS, DEFAULT_PRESET
    │   ├── graph.py            # load_graph(), neighbors(), coords(), snap()
    │   └── cache/
    │       └── fayoum_center.graphml   # Pre-cached road graph (tracked in git)
    ├── tests/                  # Malk: pytest suite, NetworkX checks, benchmarks
    └── app/                    # Rwan: Streamlit + Folium UI & game mode
```

---

## Quick Setup (All Developers)

1. **Clone the repository and enter the project root:**
   ```bash
   git clone <repo-url>
   cd gps_guess_shortest_path
   ```

2. **Create and activate a virtual environment:**
   - **Linux / macOS:**
     ```bash
     python3 -m venv environment
     source environment/bin/activate
     ```
   - **Windows (PowerShell):**
     ```powershell
     python -m venv environment
     .\environment\Scripts\Activate.ps1
     ```

3. **Install base dependencies:**
   ```bash
   pip install -r requirements.txt
   ```
   > **Note for Testing & UI:** `requirements.txt` currently covers the graph/OSMnx stack. Install your role's extra packages if needed:
   > - **Malk (Testing):** `pip install pytest`
   > - **Rwan (UI):** `pip install streamlit folium streamlit-folium`

4. **Verify your setup offline** (loads the committed `.graphml` cache without hitting the network):
   ```bash
   python -m src.data.graph
   ```
   Expected output:
   ```text
   Preset: fayoum_center
   Nodes:  5568
   Edges:  14935
   Center snapped to node 6684952971 at (29.3085227, 30.8427658)
   Neighbors of 6684952971: [(1122163813, 32.91383618819665), (6684952974, 18.075977016677644)]
   ```

---

## Team Roles & How to Start

### 1. Mahmoud — Graph + Data
**Owns:** OSMnx download, `.graphml` caching, node snapping, shared interface  
**Files:** `src/data/config.py`, `src/data/graph.py`, `src/algorithms/interface.py`

The data layer and shared contract are ready for teammates to import directly:
- `load_graph(preset=DEFAULT_PRESET)` — loads `src/data/cache/<preset>.graphml` if cached, otherwise downloads once and saves it.
- `neighbors(G, u)` — returns `[(v, cost_in_meters), ...]` with minimum parallel-edge weight.
- `coords(G, u)` — returns `(lat, lon)` for node `u`.
- `snap(G, lat, lon)` — returns the nearest node ID using `haversine_m`.
- `run_algorithm(name, algo, G, source, target)` — times execution and builds `RunResult` for the UI.

**If the team wants extra map areas:** add entries to `PRESETS` in `src/data/config.py`, trigger `load_graph("<preset_name>")` once to generate the `.graphml`, and commit it in `src/data/cache/`.

---

### 2. Sara — Dijkstra + Core
**Owns:** `dijkstra()`, complexity analysis, cross-reviewing A\*  
**Files:** `src/algorithms/Dijkstra.py`

`neighbors(G, u)` is already implemented in `src/data/graph.py`, so you can focus directly on Dijkstra, path reconstruction, and complexity analysis.

**How to start:**
- Implement `dijkstra(G, source, target)` in `src/algorithms/Dijkstra.py` using Python's `heapq` and `neighbors(G, u)` from `src.data.graph`.
- Track finalized nodes so you record each popped node once in `visited` (in pop order) and skip stale heap entries.
- Reconstruct `path` from `source` to `target` using a parent dictionary, returning `(path, cost_m, visited)`.
- Handle edge cases: `source == target` returning `([source], 0.0, [source])`, and unreachable `target` returning `([], float("inf"), visited)`.
- Verify your function using `load_graph()` and `snap()` from `src.data.graph`, and `run_algorithm()` from `src.algorithms.interface`.
- Document time and space complexity (in terms of $V$ and $E$ with a binary heap).

---

### 3. Aslam — A\* + Heuristic
**Owns:** `astar()`, Haversine heuristic in meters, admissibility/consistency proof, cross-reviewing Dijkstra  
**Files:** `src/algorithms/Astar.py`, `src/algorithms/heuristic.py`

`haversine_m(lat1, lon1, lat2, lon2)` is already drafted in `src/algorithms/heuristic.py` using `EARTH_RADIUS_M = 6_371_000.0` — review it and own the admissibility/consistency proof.

**How to start:**
- Implement `astar(G, source, target)` in `src/algorithms/Astar.py` using `heapq`, `neighbors(G, u)` and `coords(G, u)` from `src.data.graph`, and `haversine_m` from `src.algorithms.heuristic`.
- Order the priority queue by $f(n) = g(n) + h(n)$, where $g(n)$ is the path cost in meters from `source` and $h(n)$ is the Haversine distance in meters to `target`.
- Record nodes in `visited` in the order they are finalized (popped), reconstruct `path`, and return `(path, cost_m, visited)`.
- Handle edge cases: `source == target` returning `([source], 0.0, [source])`, and unreachable `target` returning `([], float("inf"), visited)`.
- Write out the admissibility and consistency justification (great-circle distance on a sphere never overestimates road distance and obeys the triangle inequality).

---

### 4. Malk — Testing + Verification
**Owns:** `pytest` suite, NetworkX reference cost verification, edge-case tests, Dijkstra vs. A\* benchmarks  
**Files:** `src/tests/`

You are the **final judge** of algorithm correctness. Remember: NetworkX shortest-path functions are allowed **only** in `src/tests/`.

**Setup & run:**
```bash
pip install pytest
PYTHONPATH=. pytest -v
```
*(Tip: add a `pytest.ini` at the repo root with `[pytest]` and `pythonpath = .` so `pytest` works without `PYTHONPATH=.`.)*

**How to start:**
- You can start immediately using tiny hand-made `nx.MultiDiGraph` fixtures before Dijkstra and A\* are finished.
- **Contract & edge-case tests:**
  - `source == target` returns `([source], 0.0, [source])`
  - Disconnected target returns `([], float("inf"), visited)`
  - Parallel edges between two nodes pick the shorter `length`
  - Returned `path` starts at `source`, ends at `target`, and the sum of edge lengths along `path` equals `cost_m`
- **NetworkX oracle tests on `fayoum_center`:** Compare `dijkstra` and `astar` costs against `nx.shortest_path_length(G, source, target, weight="length")` across multiple snapped coordinates.
- **Benchmarks:** Run both algorithms on short, medium, and long routes on `fayoum_center` via `run_algorithm()` and log `cost_m`, `visited_count`, and `elapsed_ms`.

---

### 5. Rwan — UI + Visualization
**Owns:** Streamlit interface, Folium map, click-to-pick source/target, path & visited visualization, legend, game mode  
**Files:** `src/app/`

You never need to touch graph internals or algorithm code — only `load_graph`, `snap`, `coords`, and `run_algorithm`.

**Setup & run:**
```bash
pip install streamlit folium streamlit-folium
streamlit run src/app/main.py
```

**How to start:**
- Build the Streamlit entry point in `src/app/main.py` and cache `load_graph()` with `@st.cache_resource` so the graph loads only once.
- Render a Folium map centered on Fayoum (`29.3084, 30.8428`) using `st_folium` to capture user clicks for source and target, then snap them with `snap(G, lat, lon)`. *(You can build and test the map + snapping UI right away before the algorithms are finished.)*
- Call `run_algorithm()` for both `dijkstra` and `astar`, then plot `res.path_coords` (route polyline) and `res.visited_coords` (explored nodes, ideally toggleable) with a clear map legend.
- Display `res.cost_m`, `res.visited_count`, and `res.elapsed_ms` for both runs.
- **Game-mode ideas to include in the UI layer:**
  1. **Algorithm Race:** Show Dijkstra vs. A\* side-by-side (`cost_m`, `visited_count`, `elapsed_ms`) with a winner badge.
  2. **Predict the Winner:** Ask the user who visits fewer nodes (*Dijkstra / A\* / Tie*) and track score in `st.session_state`.
  3. **Beat the Algorithm:** Let the user guess the shortest distance in meters and score accuracy against the optimal `cost_m`.

---

## Git & Team Workflow

- **Branch per feature:** e.g. `feat/dijkstra`, `feat/astar`, `feat/tests`, `feat/ui`.
- **Keep the repo clean:** `src/data/cache/*.graphml` is committed so nobody re-downloads Overpass data; `environment/` and `/cache/` are ignored in `.gitignore`.
- **Cross-review:** Sara and Aslam cross-review each other's implementations (`Dijkstra.py` and `Astar.py`).
- **Definition of done:** Both algorithms match `nx.shortest_path_length(..., weight="length")` across all `pytest` cases, A\* visits fewer (or equal) nodes than Dijkstra, and the Streamlit/Folium app visualizes both runs cleanly.
