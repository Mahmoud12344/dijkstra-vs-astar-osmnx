# GPS Guess Shortest Path

An educational project for implementing and comparing custom **Dijkstra** and **A\*** shortest-path algorithms on OpenStreetMap road networks (default cached area: **Fayoum Center, Egypt** — 5,568 nodes, 14,935 edges), paired with a **Streamlit + Folium** map visualizer and interactive game modes. The custom algorithms are pending; Demo Mode currently supplies clearly labeled synthetic visualization data.

The primary focus of this project is **algorithm correctness, complexity analysis, and empirical comparison** (80% algorithms & testing, 20% UI).

---

## Streamlit App

The app provides **Home** (interactive map, route selection, and race), **Algorithms**
(educational Dijkstra and A* explanations), **Comparison** (route metrics and charts),
and **About** (project and documented team roles).

Demo Mode remains available while the custom algorithms are pending. Its search points
and visited-node counts are **DEMO / SYNTHETIC DATA** for illustration only; they are
not algorithm results. Demo Mode does not generate route distance or execution-time
metrics. The Comparison page is structured to accept `RunResult` values when actual
algorithm runs become available.

---

## Table of Contents

- [GPS Guess Shortest Path](#gps-guess-shortest-path)
  - [Table of Contents](#table-of-contents)
  - [Streamlit App](#streamlit-app)
  - [Project Rules (Non-Negotiable)](#project-rules-non-negotiable)
  - [Shared Algorithm Contract (Day 1 Rule)](#shared-algorithm-contract-day-1-rule)
  - [Repository Structure](#repository-structure)
  - [Quick Setup (All Developers)](#quick-setup-all-developers)
  - [Team Roles \& How to Start](#team-roles--how-to-start)
    - [1. Mahmoud — Graph + Data](#1-mahmoud--graph--data)
    - [2. Sara — Dijkstra + Core](#2-sara--dijkstra--core)
    - [3. Aslam — A\* + Heuristic](#3-aslam--a--heuristic)
    - [4. Malk — Testing + Verification](#4-malk--testing--verification)
    - [5. Rwan — UI + Visualization](#5-rwan--ui--visualization)
  - [Git & GitHub Workflow (Branches & PRs)](#git--github-workflow-branches--prs)

---

## Project Rules (Non-Negotiable)

1. **Hand-written algorithms only (`heapq`)**: Implement Dijkstra and A\* manually. **Do NOT call any NetworkX shortest-path functions** (`nx.shortest_path`, `nx.dijkstra_path`, `nx.astar_path`, etc.) anywhere in `src/algorithms/` or `src/app/`.
2. **NetworkX is for tests only**: NetworkX shortest-path functions are allowed **only** inside `src/tests/` as the ground-truth reference to verify our implementations against.
3. **OSMnx stays in `src/data/`**: Only the data layer acquires and loads graphs. Never import `osmnx` inside `src/algorithms/` or `src/app/`.
4. **Keep algorithms independent of the UI**: `src/algorithms/` must never import `streamlit` or `folium`.
5. **Meters everywhere**: All edge weights (`length`) and the A\* heuristic (`haversine_m`) must be in **meters** so that A\* remains admissible and consistent.
6. **Use the committed cached graph**: Load `src/data/cache/fayoum_center.graphml` via `load_graph()` instead of re-downloading from Overpass. Never commit `environment/` or the top-level `/cache/` directory.
7. **Always run from the repo root**: Use module syntax (`python -m ...`) from the repository root so `src.*` imports resolve cleanly.

---

## Shared Algorithm Contract (Day 1 Rule)

Defined in [`src/algorithms/interface.py`](src/algorithms/interface.py), every pathfinding algorithm **must** follow this exact signature and return contract:

`algo(G, source, target) -> (path, cost_m, visited)`

| Field     | Type        | Requirement                                                                  |
| --------- | ----------- | ---------------------------------------------------------------------------- |
| `path`    | `list[int]` | Ordered node IDs from `source` to `target` (inclusive). `[]` if unreachable. |
| `cost_m`  | `float`     | Total shortest-path distance in **meters**. `float("inf")` if unreachable.   |
| `visited` | `list[int]` | Node IDs in the exact order they were **finalized (popped from the heap)**.  |

Required edge cases:

- **Same node (`source == target`)**: return `([source], 0.0, [source])`.
- **Unreachable target**: return `([], float("inf"), visited)`.
- **Parallel edges (`MultiDiGraph`)**: Always iterate outgoing edges using `neighbors(G, u)` from `src.data.graph`, which already picks the shortest parallel edge length between `u` and `v`.
- **Timing & coordinates**: Do **not** time inside `dijkstra()` or `astar()`. Callers use `run_algorithm(name, algo, G, source, target)` from `src/algorithms/interface.py`, which measures `elapsed_ms` via `time.perf_counter()` and returns a `RunResult` containing `path_coords`, `visited_coords`, `cost_m`, `found`, `visited_count`, and `elapsed_ms`.

---

## Repository Structure

```text
dijkstra-vs-astar-osmnx/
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
   git clone https://github.com/Mahmoud12344/dijkstra-vs-astar-osmnx.git
   cd dijkstra-vs-astar-osmnx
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
   >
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

**Before you work (read & understand):**

- [ ] Open `src/data/config.py` (`PRESETS`, `DEFAULT_PRESET`, `CACHE_DIR`) and confirm area coordinates, radius in meters, and `network_type`.
- [ ] Open `src/data/graph.py` (`load_graph`, `neighbors`, `coords`, `snap`) and verify the offline smoke test runs cleanly with `python -m src.data.graph`.
- [ ] Open `src/algorithms/interface.py` (`AlgoOutput`, `RunResult`, `run_algorithm`) to confirm the Day 1 algorithm contract matches what the UI and algorithms expect.
- [ ] Open `.gitignore` to confirm `/cache/` and `environment/` are ignored while `src/data/cache/*.graphml` stays tracked in git.

**Available helpers:**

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

**Before you work (read & understand):**

- [ ] Open `src/algorithms/interface.py` — understand `AlgoOutput` (`(path, cost_m, visited)`), that `visited` is pop/finalization order, and the required return values for `source == target` and unreachable targets.
- [ ] Open `src/data/graph.py` — read `neighbors(G, u)` and understand why we call it instead of raw `G[u]` (`MultiDiGraph` parallel edges, choosing the shortest `length` in meters).
- [ ] Open `src/algorithms/Dijkstra.py` — note the temporary placeholder snippet to replace with `dijkstra(G, source, target)`.
- [ ] Understand `heapq` lazy deletion (skipping already-finalized popped nodes) and why non-negative meter weights guarantee optimality on first pop.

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

**Before you work (read & understand):**

- [ ] Open `src/algorithms/interface.py` — understand `AlgoOutput` (`(path, cost_m, visited)`), `visited` = pop/finalization order, and edge-case return values.
- [ ] Open `src/algorithms/heuristic.py` — read `haversine_m(lat1, lon1, lat2, lon2)` and confirm it returns distance in meters (`EARTH_RADIUS_M = 6_371_000.0`).
- [ ] Open `src/data/graph.py` — read `coords(G, u)` (`(lat, lon)` from `y`/`x`) and `neighbors(G, u)` (`MultiDiGraph` parallel edges).
- [ ] Understand $f(n) = g(n) + h(n)$ in meters and why Haversine admissibility and consistency guarantee optimal paths with fewer visited nodes.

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

_(Tip: add a `pytest.ini` at the repo root with `[pytest]` and `pythonpath = .` so `pytest` works without `PYTHONPATH=.`.)_

**Before you work (read & understand):**

- [ ] Open `src/algorithms/interface.py` — understand `AlgoOutput`, `RunResult` (`found`, `visited_count`, `cost_m`, `elapsed_ms`), and `run_algorithm()`.
- [ ] Open `src/data/graph.py` and `src/data/config.py` — understand `load_graph()`, `snap()`, `neighbors()`, and how `nx.MultiDiGraph` stores edge weights under `"length"` in meters.
- [ ] Understand the NetworkX rule: `nx.shortest_path_length(..., weight="length")` is allowed **only** inside `src/tests/` as the reference oracle.
- [ ] Understand floating-point comparison (`math.isclose`) and how to build tiny hand-made `nx.MultiDiGraph` fixtures (parallel edges, disconnected nodes) alongside real `fayoum_center` tests.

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

**Before you work (read & understand):**

- [ ] Open `src/algorithms/interface.py` — understand `RunResult` (`path_coords`, `visited_coords`, `cost_m`, `visited_count`, `elapsed_ms`, `found`) and `run_algorithm()`.
- [ ] Open `src/data/graph.py` and `src/data/config.py` — understand `load_graph()`, `snap(G, lat, lon)`, `coords(G, u)`, and the Fayoum default center `(29.3084, 30.8428)`.
- [ ] Understand coordinate order: `coords()` and `RunResult.*_coords` return `(lat, lon)`, which matches Folium directly (OSMnx stores `y = lat`, `x = lon`).
- [ ] Understand Streamlit reruns & state: cache `load_graph()` with `@st.cache_resource` so the 5.9 MB `.graphml` isn't reloaded on every click, and store picked points + game score in `st.session_state`.

**How to start:**

- Build the Streamlit entry point in `src/app/main.py` and cache `load_graph()` with `@st.cache_resource` so the graph loads only once.
- Render a Folium map centered on Fayoum (`29.3084, 30.8428`) using `st_folium` to capture user clicks for source and target, then snap them with `snap(G, lat, lon)`. _(You can build and test the map + snapping UI right away before the algorithms are finished.)_
- Call `run_algorithm()` for both `dijkstra` and `astar`, then plot `res.path_coords` (route polyline) and `res.visited_coords` (explored nodes, ideally toggleable) with a clear map legend.
- Display `res.cost_m`, `res.visited_count`, and `res.elapsed_ms` for both runs.
- **Game-mode ideas to include in the UI layer:**
  1. **Algorithm Race:** Show Dijkstra vs. A\* side-by-side (`cost_m`, `visited_count`, `elapsed_ms`) with a winner badge.
  2. **Predict the Winner:** Ask the user who visits fewer nodes (_Dijkstra / A\* / Tie_) and track score in `st.session_state`.
  3. **Beat the Algorithm:** Let the user guess the shortest distance in meters and score accuracy against the optimal `cost_m`.

---

## Git & GitHub Workflow (Branches & PRs)

### What is a Feature Branch?

`main` is always the clean, working version of the project — **never push directly to `main`**. Instead, every developer works on their own **feature branch**, which is an isolated copy of the repo where you can build and test your part without breaking anyone else's code.

| Developer | Branch Name | Owns |
|---|---|---|
| **Mahmoud** | `feat/data` | `src/data/`, `src/algorithms/interface.py` |
| **Sara** | `feat/dijkstra` | `src/algorithms/Dijkstra.py` |
| **Aslam** | `feat/astar` | `src/algorithms/Astar.py`, `src/algorithms/heuristic.py` |
| **Malk** | `feat/tests` | `src/tests/` |
| **Rwan** | `feat/ui` | `src/app/` |

### Step-by-Step: Branch -> Work -> Pull Request

1. **Sync `main` first** so you start from the latest team code:
   ```bash
   git checkout main
   git pull origin main
   ```

2. **Create and switch to your feature branch** (`-b` creates a new branch and moves you onto it):
   ```bash
   git checkout -b feat/<your-part>
   ```

3. **Do your work and commit locally** (only stage files you own):
   ```bash
   git status
   git add <your-files>
   git commit -m "feat(<your-part>): short description of what you did"
   ```

4. **Push your branch to GitHub:**
   ```bash
   git push -u origin feat/<your-part>
   ```

5. **Open a Pull Request (PR):**
   A **Pull Request** is a request to review and merge your feature branch into `main`. It lets teammates inspect your diff, verify rules are followed, and catch bugs before your code becomes part of `main`.
   - Go to [Mahmoud12344/dijkstra-vs-astar-osmnx](https://github.com/Mahmoud12344/dijkstra-vs-astar-osmnx) on GitHub.
   - Click **Compare & pull request** and make sure it reads **`base: main`** ← **`compare: feat/<your-part>`**.
   - Write a short summary of **what you changed** and **how you tested it** (e.g., `pytest -v` output or `python -m src.data.graph`).
   - Request a reviewer (**Sara ↔ Aslam** cross-review `Dijkstra.py` and `Astar.py`).

6. **After the PR is approved & merged:**
   Switch back to `main` locally and pull the merged changes before starting anything new:
   ```bash
   git checkout main
   git pull origin main
   ```

### Git & PR Rules + Definition of Done

- **Never push directly to `main`** — all changes go through a branch and PR.
- **Keep PRs focused** — only touch files in your assigned area.
- **Keep the repo clean** — `src/data/cache/*.graphml` stays committed so nobody re-downloads Overpass data; `environment/` and `/cache/` stay ignored in `.gitignore`.
- **Definition of done:** Both algorithms match `nx.shortest_path_length(..., weight="length")` across all `pytest` cases, A\* visits fewer (or equal) nodes than Dijkstra, and the Streamlit/Folium app visualizes both runs cleanly.
