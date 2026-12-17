# GPS Pathfinding: Dijkstra vs. A* on Real Road Networks (Avengers Path)

**Course:** Artificial Intelligence (University Course Project)  
**Subject:** Shortest-Path Search on Real-World OpenStreetMap Road Networks — Dijkstra vs. A*

[GitHub repository](https://github.com/Mahmoud12344/dijkstra-vs-astar-osmnx)

---

## 1. Project Idea & Scope

### Problem Statement
Navigation systems compute shortest routes across directed road networks containing thousands of intersections and one-way or two-way streets. This project implements a Python pathfinding engine and Streamlit visualizer on real OpenStreetMap (OSM) street data—using Fayoum Center, Egypt (5,568 nodes, 14,935 directed edges) as the cached default graph—to compare hand-written Dijkstra and A* implementations side by side.

### Why Compare Dijkstra and A*?
Both algorithms compute minimum-distance paths on graphs with non-negative edge weights, making them a direct comparison between uninformed and informed search:

- **Dijkstra's algorithm** expands outward in order of accumulated road distance $g(n)$ from the start node, exploring equally in all directions.
- **A\* search** adds a geographic heuristic $h(n)$ (great-circle Haversine distance in meters to the target) and orders nodes by $f(n) = g(n) + h(n)$, focusing expansion toward the destination while preserving optimality.

The priority of the project is algorithm correctness, complexity analysis, heuristic admissibility/consistency, and empirical comparison (visited nodes, path distance, and runtime). The Streamlit interface provides visual playback and interactive comparison modes.

### Scope

| In Scope | Out of Scope |
| --- | --- |
| Hand-written `dijkstra()` and `astar()` using Python's `heapq` | Real-time traffic, turn restrictions, or speed-limit travel-time weights |
| OSM driving graph loading via OSMnx with local `.graphml` caching (`fayoum_center`) | Multi-city live map search UI beyond presets in `src/data/config.py` |
| Spherical Haversine heuristic in meters with admissibility and consistency proofs | Curved road-geometry sub-segments between intersections |
| Automated `pytest` suite (mock `MultiDiGraph`, NetworkX oracle, multi-route benchmarks) | User accounts, backend databases, or mobile-specific layouts |
| Interactive Streamlit map visualizer with playback controls, comparison charts, and 3 game modes | Cloud deployment or multi-user concurrency |

---

## 2. Team Members & Roles

| Member | ID | Primary Role | Contributions |
| --- | --- | --- | --- |
| **Mahmoud Mohsen Hashem** *(Team Leader)* | 2402637 | Graph + Data & Integration | Built OSMnx acquisition, `.graphml` caching, `neighbors()`, `coords()`, and `snap()` (`src/data/config.py`, `src/data/graph.py`), committed `fayoum_center.graphml`, defined the algorithm contract (`src/algorithms/interface.py`), drafted `haversine_m()`, and led UI upgrade and PR integration. |
| **Sara Mohammed Mostafa** | 2401628 | Dijkstra Algorithm | Implemented `dijkstra(G, source, target)` with `heapq`, lazy deletion, parallel-edge minimum selection, and path reconstruction (`src/algorithms/Dijkstra.py`). |
| **Aslam Mohamed Ali** | 2403878 | A\* & Heuristic | Implemented `astar(G, source, target)` with `heapq`, `h_cache` memoization, and tie-breaking (`src/algorithms/Astar.py`), and wrote the Haversine admissibility and consistency proof (`src/algorithms/heuristic.py`). |
| **Malak Mohammed Rabie** | 2402980 | Testing & Verification | Built the `pytest` suite (`src/tests/test_shortest_path.py`, `src/tests/conftest.py`, `pytest.ini`), including the 5-node mock `MultiDiGraph` fixture, contract and edge-case tests, and NetworkX oracle checks. |
| **Rawan Ahmed Ali** | 2401039 | UI & Visualization | Designed and built the Streamlit application (**Avengers Path**), including Mission Control, sidebar controls, interactive map workflow, comparison panels, game modes (*Algorithm race*, *Predict the winner*, *Beat the algorithm*), and initial algorithm integration (`src/app/`). |

---

## 3. Algorithms Used

### 3.1 Shared Algorithm Contract & Decoupling

Defined in `src/algorithms/interface.py`, both solvers share one signature and depend only on the graph structure and standard library modules:

```python
AlgoOutput = tuple[list[int], float, list[int]]
PathfindingAlgo = Callable[[nx.MultiDiGraph, int, int], AlgoOutput]
# algo(G, source, target) -> (path, cost_m, visited)
```

| Field | Type | Meaning |
| --- | --- | --- |
| `path` | `list[int]` | Ordered OSM node IDs from `source` to `target` (inclusive), or `[]` when unreachable. |
| `cost_m` | `float` | Shortest-path distance in meters, or `float("inf")` when unreachable. |
| `visited` | `list[int]` | Node IDs in the order they were finalized (popped from the heap). |

- **Edge cases:** `source == target` returns `([source], 0.0, [source])`; an unreachable target returns `([], float("inf"), visited)`.
- **Timing wrapper (`run_algorithm`):** Callers run solvers through `run_algorithm(name, algo, G, source, target)`, which measures runtime using `time.perf_counter()`, converts node IDs to `(lat, lon)` via `coords(G, u)`, and returns a frozen `RunResult` dataclass (`name`, `path`, `path_coords`, `visited`, `visited_coords`, `cost_m`, `elapsed_ms`, plus `found` and `visited_count`).
- **Why decouple solvers from the UI?** Keeping `src/algorithms/` self-contained lets `pytest` and benchmarks invoke and time both solvers directly, ensuring identical execution in CLI runs and the Streamlit app.

---

### 3.2 Dijkstra's Algorithm (`src/algorithms/Dijkstra.py`)

#### Implementation
- **Priority queue:** Python's binary min-heap (`heapq`) storing `(d, u)` tuples, where `d` is the tentative road distance in meters from `source` to `u`.
- **State:** `dist` maps each discovered node to its best known distance (`{source: 0.0}`), `parent` stores predecessor pointers for path reconstruction, and `visited` records finalized nodes in pop order.
- **Lazy deletion:** Because `heapq` provides push/pop operations rather than in-place decrease-key, improving `dist[v]` pushes a new `(nd, v)` tuple onto `heap`. A push occurs only on strict improvement (`nd < dist.get(v, float("inf"))`), strictly decreasing `dist[v]`. When tuples are popped, stale entries satisfy `d > dist[u]` and are skipped by the lazy-deletion check, so each reachable node is finalized at most once.
- **Parallel edges (`MultiDiGraph`):** For each neighbor `v` in `G[u].items()`, the loop computes `w = min(data["length"] for data in edges.values())` to pick the shortest parallel road segment.
- **Early exit:** With non-negative edge weights, the first finalized pop of `u == target` yields the optimal distance `d`. The function follows `parent` back to `source`, reverses the list, and returns `(path, d, visited)`.

![Dijkstra Algorithm Execution Flow](img/dijkstra-flowchart.svg)

#### Complexity Analysis (Dijkstra)
Let $V$ be the number of nodes and $E$ be the number of directed edges.

- **Time Complexity: $O((V + E) \log V)$**  
  Each reachable node is finalized once and each directed edge $(u, v)$ is inspected once during relaxation. Each strict improvement pushes one tuple onto `heap`, giving at most $E$ pushes and $E$ pops at $O(\log E) = O(\log V)$ each (for simple graphs $E \le V^2$; on road graphs $E = \Theta(V)$ with mean out-degree 2.68). Path reconstruction takes $O(V)$.
- **Space Complexity: $O(V + E)$**  
  `dist`, `parent`, and `visited` hold up to $O(V)$ entries. Lazy deletion leaves stale tuples in `heap` until popped, bounding heap size by $O(E)$ and total auxiliary space by $O(V + E)$ ($O(V)$ on sparse road networks).

---

### 3.3 A\* Search (`src/algorithms/Astar.py`) & Haversine Heuristic (`src/algorithms/heuristic.py`)

#### Implementation
- **Priority queue:** Binary min-heap (`heapq`) storing `(f, tie, node)` tuples, where $f(n) = g(n) + h(n)$ in meters and `tie = itertools.count()` provides a monotonic tie-breaker when two entries have equal $f$-scores.
- **State:** `g` holds best known path distances (`{source: 0.0}`), `parent` stores predecessors, `finalized` is an $O(1)$ `set` used for lazy deletion (`if u in finalized: continue`) and neighbor skipping, `visited` records pop order, and `h_cache` memoizes `h(n)` so trigonometric distance is computed once per discovered node.
- **Graph helpers:** Uses `neighbors(G, u)` and `coords(G, u)` from `src/data/graph.py` to read minimum parallel-edge lengths and `(lat, lon)` coordinates.

#### Haversine Heuristic & Units
In `src/algorithms/heuristic.py`, `haversine_m(lat1, lon1, lat2, lon2)` computes great-circle distance on a sphere of radius $R = 6{,}371{,}000.0\text{ m}$:

$$\Delta\phi = \phi_2 - \phi_1, \qquad \Delta\lambda = \lambda_2 - \lambda_1$$

$$a = \sin^2\!\left(\frac{\Delta\phi}{2}\right) + \cos(\phi_1)\cos(\phi_2)\sin^2\!\left(\frac{\Delta\lambda}{2}\right)$$

$$h(n) = 2 R \cdot \operatorname{atan2}\!\left(\sqrt{a},\,\sqrt{1 - a}\right)$$

- **Why Haversine?** OSM coordinates are WGS84 geodetic `(latitude, longitude)` degrees on a curved surface where longitude spacing scales by $\cos(\phi)$. Haversine converts coordinate pairs directly into surface distance in meters.
- **Why meters everywhere?** OSMnx stores edge `"length"` in meters, so $f(n) = g(n) + h(n)$ sums matching units. `EARTH_RADIUS_M = 6_371_000.0` is slightly below OSMnx's Earth radius (`6_371_009 m`), keeping $h(n)$ conservatively below or equal to OSMnx edge lengths.

#### Admissibility & Consistency Proof
Let $d(a, b) = \text{haversine\_m}(a, b)$, let $w(u, v)$ be the road length of edge $u \to v$ in meters, let $h^*(n)$ be the true shortest road distance from $n$ to `target`, and let $h(n) = d(n, \text{target})$.

Two properties hold:
1. **(F1 — Spherical Metric):** Great-circle distance obeys the triangle inequality, $d(a, c) \le d(a, b) + d(b, c)$, with $d(a, a) = 0$.
2. **(F2 — Geodesic Lower Bound):** A road segment between $u$ and $v$ is at least as long as the great-circle arc between its endpoints: $w(u, v) \ge d(u, v)$.

- **Consistency:** For every directed edge $u \to v$,
  $$h(u) = d(u, \text{target}) \stackrel{\text{(F1)}}{\le} d(u, v) + d(v, \text{target}) \stackrel{\text{(F2)}}{\le} w(u, v) + h(v).$$
- **Admissibility:** With $h(\text{target}) = 0$, applying consistency along an optimal path $n = p_0, p_1, \dots, p_k = \text{target}$ gives:
  $$h(n) = d(p_0, p_k) \le \sum_{i=0}^{k-1} d(p_i, p_{i+1}) \le \sum_{i=0}^{k-1} w(p_i, p_{i+1}) = h^*(n).$$
- **Graph check:** `test_haversine_edge_admissibility_on_fayoum` checks $w(u, v) \ge d(u, v)$ on all 14,935 directed edges of `fayoum_center.graphml`, finding 0 violations and minimum margin $\min(w - d) = 1.11 \times 10^{-6}\text{ m}$.
- **Consequences:** Consistency guarantees that each node's first pop from `pq` has optimal $g(u)$, so each node is finalized at most once, A\* returns the same optimal cost as Dijkstra (compared via `math.isclose` for IEEE-754 rounding), and A\* expands at most as many nodes as Dijkstra, up to ties among equal-cost nodes.

![A* Algorithm Execution Flow](img/astar-flowchart.svg)

#### Complexity Analysis (A\*)
- **Time Complexity: $O((V + E) \log V)$ worst case**  
  With a binary heap and lazy deletion, worst-case time matches Dijkstra at $O((V + E) \log V)$ (attained on unreachable targets or $h \equiv 0$). On reachable routes, consistent heuristic pruning limits expansion to a smaller subgraph $V_{\text{exp}} \le V$, giving practical time $O((V_{\text{exp}} + E_{\text{exp}}) \log V_{\text{exp}})$ plus $O(1)$ memoized trigonometric work per discovered node.
- **Space Complexity: $O(V + E)$ worst case**  
  Stores `g`, `parent`, `finalized`, `visited`, and `h_cache` ($O(V)$ each) plus up to $O(E)$ heap entries ($O(V)$ on sparse road graphs).

---

### 3.4 Dijkstra vs. A\* Comparison

| Aspect | Dijkstra (`src/algorithms/Dijkstra.py`) | A\* (`src/algorithms/Astar.py`) |
| --- | --- | --- |
| **Search strategy** | Uninformed (uniform-cost) | Informed (best-first with heuristic) |
| **Priority key** | $g(n)$ (meters from `source`) | $f(n) = g(n) + h(n)$ (meters) |
| **Optimality condition** | Non-negative edge weights $w(u, v) \ge 0$ | Admissible and consistent heuristic $h$ |
| **Search shape** | Expands radially around `source` | Pulls frontier directionally toward `target` |
| **Worst-case complexity** | $O((V + E) \log V)$ time, $O(V + E)$ space | $O((V + E) \log V)$ time, $O(V + E)$ space |
| **Best suited for** | Single-source-to-all queries, non-spatial graphs, or unreachable queries | Point-to-point spatial routing with a tight admissible heuristic |
| **Trade-off** | Visits many nodes away from the destination | Adds per-node trigonometric `haversine_m()` work and `h_cache`/`finalized` memory; slower than Dijkstra when a target is unreachable |

---

## 4. System Design

### 4.1 Architecture & Data Flow

The codebase separates graph data (`src/data/`), pathfinding solvers (`src/algorithms/`), tests (`src/tests/`), and the interactive frontend (`src/app/`):

1. **Graph Loading & Caching:** `load_graph("fayoum_center")` reads `src/data/cache/fayoum_center.graphml` via `ox.load_graphml()`. On a cache miss for a new preset, it queries OpenStreetMap via `ox.graph_from_point(..., simplify=True)` and saves the `.graphml` locally.
2. **Node Snapping:** Map clicks `(lat, lon)` are mapped to the closest intersection node ID by `snap(G, lat, lon)`, which scans `G.nodes` in $O(V)$ using `haversine_m()`.
3. **Pathfinding Execution:** `main.py` calls `run_algorithm()` for Dijkstra, A\*, or both (`Compare Both`) and receives `RunResult` records.
4. **Interactive Map & UI:** Built initially with `streamlit-folium` and upgraded to a persistent Streamlit Custom Component v2 (`st.components.v2.component`) using Leaflet 1.9.4 and dual HTML5 `<canvas>` overlays held in a JS `WeakMap`. `build_graph_topology(G)` serializes the graph once (`@st.cache_resource`) into dense coordinate and edge arrays (5,568 nodes, 7,934 unique undirected segments). Clicking **Find route** sends one trigger to Python and receives integer `visited_idx` and `path_idx` arrays for 60 fps playback (`Batch` or `Node by node`; `Dark map`, `Pure graph`, or `Street map`). When playback completes, the UI displays distance/time cards, an `st.echarts_chart` bar chart, game scores, and status badges (`Costs match`, `A* visited ≤ Dijkstra`).

![GPS Pathfinding System Architecture & Data Flow](img/system-architecture.svg)

### 4.2 Project Structure & Module Map

```text
gps_guess_shortest_path/
├── .gitignore
├── pytest.ini
├── requirements.txt
├── docs/
│   ├── DOCUMENTATION.md
│   ├── DOCUMENTATION.pdf
│   └── img/
└── src/
    ├── __init__.py
    ├── algorithms/
    │   ├── __init__.py
    │   ├── interface.py
    │   ├── heuristic.py
    │   ├── Dijkstra.py
    │   └── Astar.py
    ├── data/
    │   ├── __init__.py
    │   ├── config.py
    │   ├── graph.py
    │   └── cache/
    │       └── fayoum_center.graphml
    ├── tests/
    │   ├── conftest.py
    │   ├── test_shortest_path.py
    │   └── test_benchmarks.py
    └── app/
        ├── __init__.py
        ├── main.py
        └── map_component.py
```

| Path / Module | Responsibility & Key Exports |
| --- | --- |
| `src/data/config.py` | Area presets and cache path: `CACHE_DIR`, `PRESETS` (`fayoum_center`: `(29.3084, 30.8428)`, 2,000 m, `"drive"`), `DEFAULT_PRESET`. |
| `src/data/graph.py` | Graph loading, caching, and accessors: `load_graph()`, `neighbors()`, `coords()`, `snap()`, and `__main__` smoke test. |
| `src/data/cache/fayoum_center.graphml` | Pre-cached ~6.1 MB OSM driving graph (5,568 nodes, 14,935 directed edges, 7,934 undirected segments, 21 parallel-edge pairs, 8 strongly connected components). |
| `src/algorithms/interface.py` | Shared contract and timing wrapper: `AlgoOutput`, `PathfindingAlgo`, `RunResult`, `run_algorithm()`. |
| `src/algorithms/heuristic.py` | Haversine distance in meters (`EARTH_RADIUS_M = 6_371_000.0`, `haversine_m()`) and admissibility/consistency proof. |
| `src/algorithms/Dijkstra.py` | Manual Dijkstra solver: `dijkstra(G, source, target)`. |
| `src/algorithms/Astar.py` | Manual A\* solver: `astar(G, source, target)`. |
| `src/app/main.py` | Streamlit entry point: cached graph loading, CARTO tile URL setup, Mission Control, Game Mode, comparison cards, and ECharts chart. |
| `src/app/map_component.py` | CCv2 Leaflet + dual-Canvas component: `build_graph_topology()`, `map_nodes_to_indices()`, `route_map()`. |
| `src/tests/test_shortest_path.py` | Mock `MultiDiGraph` fixture (`sample_graph`), contract/edge-case tests, and NetworkX oracle tests (7 cases). |
| `src/tests/test_benchmarks.py` | Multi-route Fayoum benchmarks, all-edge admissibility test, and `python -m src.tests.test_benchmarks` CLI report (7 cases). |
| `pytest.ini` & `src/tests/conftest.py` | Registers the `slow` pytest marker and adds the repository root to `sys.path`. |

### 4.3 Key Design Decisions

- **Local `.graphml` caching:** Storing `fayoum_center.graphml` in the project keeps runs, tests, and benchmarks fast, offline-capable, and deterministic against Overpass API rate limits or upstream OSM edits.
- **Explicit parallel-edge reduction:** `fayoum_center.graphml` contains 21 ordered `(u, v)` pairs with multiple directed edges. Both `neighbors()` and `Dijkstra.py` take `min(length)` across parallel edges so every relaxation uses the shortest road segment.
- **NetworkX restricted to `src/tests/`:** Production routing uses only our hand-written `heapq` solvers, while `src/tests/` uses `nx.shortest_path_length(..., weight="length")` solely as an independent ground-truth oracle to validate optimal costs (`rel_tol=1e-6`).
- **Persistent CCv2 Leaflet + Canvas map:** Keeping one Leaflet map and dual `<canvas>` overlay alive in a `WeakMap` across Streamlit reruns lets the browser render all explored street segments smoothly at 60 fps across clicks and playback steps.

---

## 5. How to Run the Project

Tested on Linux with **Python 3.14.7**, **Streamlit 1.68.0**, **OSMnx 2.2.0**, **NetworkX 3.7**, and **pytest 9.2.0**.

### Prerequisites
- **Python 3.14.7** (the version tested in this project) and `pip`.
- Browser internet access for tile basemaps (`Dark map` and `Street map`); graph loading, algorithms, tests, benchmarks, and the `Pure graph` style run locally from the cached `.graphml`.

### Step 1 — Extract the Archive & Create a Virtual Environment

Extract the submitted archive and change into the project folder:

```bash
cd gps_guess_shortest_path
```

Create and activate a virtual environment:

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

### Step 2 — Install Dependencies

```bash
pip install -r requirements.txt
```

`requirements.txt` pins the full environment stack, including `osmnx==2.2.0`, `networkx==3.7`, `geopandas==1.2.1`, `pandas==3.1.2`, `streamlit==1.68.0`, and `pytest==9.2.0`.

### Step 3 — Configure the CARTO Basemaps API Key (Optional, for Dark Map)

By default, the app starts in **Street map** mode (OpenStreetMap tiles) when no CARTO API key is set, and **Pure graph** renders the cached road network directly on a dark canvas. To enable the **Dark map** style (CARTO Dark Matter tiles, which then becomes the default):

1. Request a free API key at https://carto.com/basemaps/apikey/ (sent via email).
2. Create `.streamlit/secrets.toml` in the project root (listed in `.gitignore` to keep keys local):
   ```toml
   carto_api_key = "YOUR_CARTO_API_KEY"
   ```
   Alternatively, export `CARTO_API_KEY="YOUR_CARTO_API_KEY"` in your shell; `get_dark_tile_url()` in `src/app/main.py` checks `CARTO_API_KEY` first and then `st.secrets["carto_api_key"]`.

### Step 4 — Test the Data Layer Offline

```bash
python -m src.data.graph
```

Output:

```text
Preset: fayoum_center
Nodes:  5568
Edges:  14935
Center snapped to node 6684952971 at (29.3085227, 30.8427658)
Neighbors of 6684952971: [(1122163813, 32.91383618819665), (6684952974, 18.075977016677644)]
```

### Step 5 — Launch the Streamlit App

```bash
streamlit run src/app/main.py
```

Open `http://localhost:8501` in a browser. Left-click to place Start and Destination markers, click **Find route**, and use **Auto play**, **Next step**, or **Finish** below the map.

### Step 6 — Run Tests & Benchmarks

```bash
# Full suite (mock graph + Fayoum oracle + benchmarks)
pytest -v

# Fast mock-graph unit tests only
pytest -v -m "not slow"

# Formatted Dijkstra vs. A* benchmark table and sample trace
python -m src.tests.test_benchmarks
```

---

## 6. Input / Output Samples

### Sample 1 — Real End-to-End Route Comparison (East to West Fayoum)

This sample matches the route shown in the four UI screenshots below and in `python -m src.tests.test_benchmarks`.

- **Selected Mode:** `Compare Both` (Dijkstra vs. A\*)
- **Start Input:** `(29.317664, 30.850979)` → Snapped OSM Node `4331114345` at `(29.3176852, 30.8507444)`
- **Destination Input:** `(29.320433, 30.825495)` → Snapped OSM Node `11730675220` at `(29.3203564, 30.8253086)`
- **Haversine Distance $h(\text{source})$:** 2,483.86 m
- **NetworkX Oracle Cost:** 3,784.38 m

| Metric | Dijkstra | A\* | Comparison |
| --- | --- | --- | --- |
| **Found** | `True` | `True` | Both found a route |
| **Shortest Distance (`cost_m`)** | 3,784.38 m (3.78 km) | 3,784.38 m (3.78 km) | Matches NetworkX (`rel_tol=1e-6`) |
| **Path Length** | 88 nodes (87 hops) | 88 nodes (87 hops) | Identical path (`d_res.path == a_res.path`) |
| **Visited Nodes** | **5,371** | **1,791** | **A\* visited 66.7% fewer nodes** (-3,580) |
| **Runtime (CLI median of 5 / UI run)** | 27.66 ms / 30.8 ms | 14.08 ms / 16.8 ms | **1.96× faster** (CLI) / **1.83× faster** (UI) |

**Resulting Route Node IDs (first 5 and last 5 of 88 nodes / 87 hops):**

```text
Start -> [4331114345, 6687643065, 4331114342, 4331114312, 5762505864, ...,
          7649964117, 6665456814, 6665456818, 8002952570, 11730675220] <- Target
```

#### UI Walkthrough of Sample 1

**1. Route Selection & Node Snapping (`select_start_end_find_rout.png`):**  
Start and Destination points are placed on the map and snapped to OSM nodes `4331114345` and `11730675220` in Mission Control.

![Route selection and snapped node confirmation in Mission Control](img/select_start_end_find_rout.png)

**2. Mid-Search Comparison at 30% Progress (`midway_two_algos.png`):**  
After 1,615 finalized nodes each, Dijkstra's coral-red frontier spreads radially in all directions while A\*'s sky-blue frontier concentrates westward toward the destination. The hover tooltip inspects pop order (`A* · visited #1,289`).

![Mid-search comparison showing radial Dijkstra web versus goal-directed A* web](img/midway_two_algos.png)

**3. A\* Reaches Destination First at 36% Progress (`Astar_finished_dijkstra_still_not.png`):**  
A\* finishes at 1,791 finalized nodes and highlights the 88-node (87-hop) optimal path in emerald green (`Optimal path · node #38 of 88`), while Dijkstra is at 1,938 / 5,371 nodes and continues expanding.

![A* reaches destination first and displays the optimal path while Dijkstra continues searching](img/Astar_finished_dijkstra_still_not.png)

**4. Completed Comparison Panel (`final_comparison_aStar_dijstra.png`):**  
When playback finishes, the Algorithm comparison section displays matching 3.78 km distances, execution times (30.8 ms vs. 16.8 ms), the visited-nodes bar chart (5,371 vs. 1,791), and green status badges (`Costs match`, `A* visited ≤ Dijkstra`).

![Completed Algorithm comparison cards, visited-nodes chart, and status badges](img/final_comparison_aStar_dijstra.png)

---

### Sample 2 — Edge Cases on `fayoum_center`

| Case | Snapped Nodes (`src → dst`) | Output (`path`, `cost_m`, `visited_count`) | Median Runtime (5 runs) |
| --- | --- | --- | --- |
| **Same node (`source == target`)** | `6684952971 → 6684952971` | Both: `([6684952971], 0.0, 1)` (`found=True`) | < 0.01 ms |
| **Unreachable target** *(one-way peripheral node)* | `6684952971 → 6657342801` `(29.291282, 30.848254)` | Both: `([], inf, 5,562)` (`found=False`) | Dijkstra 29.39 ms vs. A\* 44.26 ms |

---

## 7. Testing & Benchmark Results

### 7.1 Test Suite Coverage & Mock Graph (`src/tests/`)

The suite contains **14 test cases** across two modules:

1. **Core Tests (`src/tests/test_shortest_path.py` — 7 tests):**
   - **Mock `MultiDiGraph` Fixture (`sample_graph`):** A deterministic 5-node directed multigraph with Fayoum-area `(lat, lon)` coordinates for fast unit tests:
     - Parallel edges `1 → 2` (`key=0: 250.0 m`, `key=1: 100.0 m`) to test minimum-weight selection.
     - Alternative paths `1 → 2 → 4` (150.0 m) vs. `1 → 2 → 3 → 4` (300.0 m).
     - Isolated node `5` to test unreachable targets (`([], float("inf"), visited)`).
   - **Test functions:** `test_helpers_and_haversine` (zero self-distance, positive distance, `coords()`, minimum parallel edge in `neighbors()`), `test_contract_and_networkx_sample` (parametrized across Dijkstra and A\*; checks `found`, endpoints, NetworkX cost match, and sum of edge lengths along `path`), `test_edge_cases` (`2 → 2` and `1 → 5`), `test_astar_visits_no_more_than_dijkstra`, and `test_fayoum_center_against_networkx` (`@pytest.mark.slow`).
2. **Real-Graph Admissibility & Benchmarks (`src/tests/test_benchmarks.py` — 7 `@pytest.mark.slow` tests):**
   - `test_haversine_edge_admissibility_on_fayoum`: Checks $w(u, v) \ge \text{haversine\_m}(u, v)$ on all 14,935 directed edges.
   - `test_benchmark_route_correctness_and_efficiency` (5 parametrized Fayoum routes from 392.0 m to 5,074.6 m): Checks NetworkX cost match (`rel_tol=1e-6`), `haversine <= cost_m`, and `a_res.visited_count <= d_res.visited_count`.
   - `test_benchmark_real_graph_edge_cases`: Tests same-node and one-way unreachable cases on `fayoum_center`.

### 7.2 Real `pytest` Output

Command: `pytest -v`

```text
============================= test session starts ==============================
platform linux -- Python 3.14.7, pytest-9.2.0, pluggy-1.7.0
rootdir: /home/epic_dev/matrixArchiveClone/material/ai/projects/gps_guess_shortest_path
configfile: pytest.ini
plugins: anyio-4.16.0
collected 14 items

src/tests/test_benchmarks.py::test_haversine_edge_admissibility_on_fayoum PASSED [  7%]
src/tests/test_benchmarks.py::test_benchmark_route_correctness_and_efficiency[Short (Central Fayoum)-start_ll0-end_ll0] PASSED [ 14%]
src/tests/test_benchmarks.py::test_benchmark_route_correctness_and_efficiency[Short-Medium (Center -> NE)-start_ll1-end_ll1] PASSED [ 21%]
src/tests/test_benchmarks.py::test_benchmark_route_correctness_and_efficiency[Medium (Center -> Outer NE)-start_ll2-end_ll2] PASSED [ 28%]
src/tests/test_benchmarks.py::test_benchmark_route_correctness_and_efficiency[Long (East -> West, UI sample)-start_ll3-end_ll3] PASSED [ 35%]
src/tests/test_benchmarks.py::test_benchmark_route_correctness_and_efficiency[Cross-city (SW -> NE)-start_ll4-end_ll4] PASSED [ 42%]
src/tests/test_benchmarks.py::test_benchmark_real_graph_edge_cases PASSED [ 50%]
src/tests/test_shortest_path.py::test_helpers_and_haversine PASSED       [ 57%]
src/tests/test_shortest_path.py::test_contract_and_networkx_sample[Dijkstra-dijkstra] PASSED [ 64%]
src/tests/test_shortest_path.py::test_contract_and_networkx_sample[A*-astar] PASSED [ 71%]
src/tests/test_shortest_path.py::test_edge_cases[Dijkstra-dijkstra] PASSED [ 78%]
src/tests/test_shortest_path.py::test_edge_cases[A*-astar] PASSED        [ 85%]
src/tests/test_shortest_path.py::test_astar_visits_no_more_than_dijkstra PASSED [ 92%]
src/tests/test_shortest_path.py::test_fayoum_center_against_networkx PASSED [100%]

============================== 14 passed in 2.36s ==============================
```

Fast mock-only run (`pytest -v -m "not slow"`): **6 passed, 8 deselected in 0.79s**.

### 7.3 Empirical Benchmark Comparison (Dijkstra vs. A\* on `fayoum_center`)

Measured via `python -m src.tests.test_benchmarks` on `fayoum_center.graphml` (5,568 nodes, 14,935 directed edges). Timings are the median of 5 runs via `run_algorithm()` (`time.perf_counter()`). On all five reachable routes, Dijkstra, A\*, and NetworkX produced identical optimal costs.

| Route | Snapped Nodes (`src → dst`) | $h(s)$ | Road Cost | $h(s)/\text{Cost}$ | Nodes (Hops) | Dij Visited | A\* Visited | Reduction | Dij ms | A\* ms | Speedup |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **Short (Central)** | `6684952971 → 6685109603` | 295.8 m | 392.0 m | 75.5% | 9 (8) | 117 | 26 | **-77.8%** | 0.57 | 0.19 | **3.00×** |
| **Short-Medium** | `6684952971 → 6688433495` | 464.2 m | 1,488.2 m | 31.2% | 30 (29) | 2,244 | 474 | **-78.9%** | 11.97 | 3.53 | **3.39×** |
| **Medium (NE)** | `6684952971 → 7248836164` | 1,203.9 m | 1,785.1 m | 67.4% | 33 (32) | 3,446 | 336 | **-90.2%** | 18.45 | 2.71 | **6.81×** |
| **Long (UI sample)** | `4331114345 → 11730675220` | 2,483.9 m | 3,784.4 m | 65.6% | 88 (87) | 5,371 | 1,791 | **-66.7%** | 27.66 | 14.08 | **1.96×** |
| **Cross-city** | `1123524598 → 7248836171` | 4,165.6 m | 5,074.6 m | 82.1% | 108 (107) | 5,430 | 1,563 | **-71.2%** | 27.87 | 12.44 | **2.24×** |
| **Unreachable** | `6684952971 → 6657342801` | 1,991.5 m | ∞ | — | 0 (—) | 5,562 | 5,562 | 0.0% | 29.39 | 44.26 | **0.66×** |

#### Key Observations
- **Consistent gains on reachable routes:** Across all five reachable routes, A\* reduced finalized nodes by **66.7% to 90.2%** and ran **1.96× to 6.81× faster** than Dijkstra while returning identical optimal costs.
- **Heuristic ratio vs. node reduction:** Across the five routes, $h(s)/\text{cost}$ ranges from 31.2% (Short-Medium) to 82.1% (Cross-city) and does not monotonically rank node reduction: Short-Medium (31.2% ratio) reaches 78.9% reduction, while Cross-city (82.1% ratio) reaches 71.2% reduction (where Dijkstra visits 5,430 of 5,568 nodes, or 97.5% of the graph, and A\* visits 1,563). Reduction depends on both the heuristic and how many nodes sit within Dijkstra's search radius inside the 2,000 m graph boundary.
- **Overhead on unreachable queries:** On `6684952971 → 6657342801`, both solvers exhaust all 5,562 reachable nodes. Because A\* pays per-node `haversine_m()` and `neighbors()` overhead across every reachable node, it takes **44.26 ms** versus Dijkstra's **29.39 ms** (1.51× slower).

---

## 8. References

1. Dijkstra, E. W. (1959). *A note on two problems in connexion with graphs*. Numerische Mathematik, 1(1), 269–271. https://doi.org/10.1007/BF01386390
2. Hart, P. E., Nilsson, N. J., & Raphael, B. (1968). *A Formal Basis for the Heuristic Determination of Minimum Cost Paths*. IEEE Transactions on Systems Science and Cybernetics, 4(2), 100–107. https://doi.org/10.1109/TSSC.1968.300136
3. Russell, S., & Norvig, P. (2020). *Artificial Intelligence: A Modern Approach* (4th ed.). Pearson.
4. Cormen, T. H., Leiserson, C. E., Rivest, R. L., & Stein, C. (2022). *Introduction to Algorithms* (4th ed.). MIT Press.
5. Boeing, G. (2017). *OSMnx: New methods for acquiring, constructing, analyzing, and visualizing complex street networks*. Computers, Environment and Urban Systems, 65, 126–139. https://doi.org/10.1016/j.compenvurbsys.2017.05.004
6. OpenStreetMap Contributors. *OpenStreetMap*. https://www.openstreetmap.org
7. Hagberg, A. A., Schult, D. A., & Swart, P. J. (2008). *Exploring network structure, dynamics, and function using NetworkX*. Proceedings of the 7th Python in Science Conference (SciPy 2008), 11–15.
8. Streamlit Inc. *Streamlit Documentation*. https://docs.streamlit.io
