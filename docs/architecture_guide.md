# Avengers Path — Complete Architecture & Technical Deep Dive

This document explains how the current Avengers Path frontend works from the ground up: the rendering protocol between Python and the browser, how the Streamlit Custom Component v2 (CCv2) is constructed and persisted, how the dual-canvas connected-graph Web Mercator renderer achieves 60 fps zero-blink visualization of 100% of explored nodes and street edges, how mouse/touchpad navigation and CARTO secrets work, and every architectural difference from the original `streamlit-folium` version.

---

## 1. High-Level Architecture

The frontend splits responsibilities cleanly across two layers that live in the same browser DOM (with **no `<iframe>`**):

1. **Python / Streamlit Orchestration Layer** ([`src/app/main.py`](../src/app/main.py))
   - Loads and caches the Fayoum OpenStreetMap road graph once (`@st.cache_resource`) and pre-builds its compact indexed topology (`5,568` nodes, `7,934` unique undirected street segments).
   - Reads the CARTO Dark Matter API key securely from `.streamlit/secrets.toml` or `CARTO_API_KEY` (`get_dark_tile_url()`), keeping credentials out of source control.
   - Snaps user coordinates to graph nodes (`snap`) and runs the real hand-written `dijkstra()` and `astar()` algorithms (`run_algorithm`) without altering the Day-1 algorithm contract.
   - Owns authoritative game state (`st.session_state`): scores, predictions, distance guesses, algorithm selection, and spoiler-free metric/chart reveal.
   - Renders all native Streamlit UI: Sidebar, Header, Mission Control, Game Mode, and Algorithm Comparison cards + `st.echarts_chart`.
2. **Browser / Persistent Leaflet + Dual-Canvas CCv2 Layer** ([`src/app/map_component.py`](../src/app/map_component.py))
   - Built on **Streamlit Custom Components v2** (`st.components.v2.component`).
   - Mounts **one single persistent Leaflet 1.9.4 map instance** plus a **dual-canvas HiDPI Web Mercator overlay** that survive every Streamlit rerun via a JavaScript `WeakMap`.
   - Owns high-frequency, zero-latency browser interactions: local click caching (Start & Destination), custom mouse/touchpad/touch navigation, instant client-side map style switching (`Dark map` / `Pure graph` / `Street map`) and `Graph web` toggle, 60 fps `requestAnimationFrame` connected-subgraph playback, hover node inspection tooltips, live progress bars, and playback controls.

```mermaid
flowchart LR
    subgraph PY["Python Process (Streamlit Server)"]
        G["Cached Road Graph (@st.cache_resource)"]
        T["Cached Topology (5,568 nodes, 7,934 edges)"]
        SEC["st.secrets / CARTO_API_KEY"]
        A["Dijkstra & A* (src/algorithms)"]
        CB["CCv2 Trigger Callbacks (run before script body)"]
        UI["Native Streamlit UI (Mission Control, Game Mode, ECharts)"]
        WRAP["route_map() wrapper (src/app/map_component.py)"]
    end

    subgraph BR["Browser Tab (Single DOM Tree, No iframe)"]
        HOST["Streamlit React Host"]
        CC["CCv2 Renderer (export default function)"]
        WM["WeakMap State Store (persists across reruns)"]
        LF["Single Leaflet L.map (Dark / Pure Graph / Street)"]
        C1["Canvas 1: Static Graph Web (redrawn on pan/zoom/style only)"]
        C2["Canvas 2: Dynamic Search + Optimal Path (60fps batched draw)"]
        NAV["Navigation + Hover Engine (Right-drag, 2-finger swipe, Pinch, Space+drag)"]
        BARS["Toolbar + Style Switcher + Live Playback HUD (--st-* CSS tokens)"]
    end

    G --> T
    CB -->|"snap + run_algorithm"| A
    G --> A
    T --> WRAP
    SEC -->|"dark_tile_url"| WRAP
    A -->|"compact visited_idx + path_idx"| WRAP
    UI -->|"unlocked / lock_reason"| WRAP
    WRAP -->|"1. data prop (JSON over WebSocket)"| HOST
    HOST --> CC
    CC <--> WM
    WM --> LF
    WM --> C1
    WM --> C2
    WM --> NAV
    NAV --> LF
    C2 -->|"60fps DOM updates"| BARS
    BARS -->|"2. setTriggerValue (5 discrete events only)"| HOST
    HOST -->|"WebSocket event"| CB
```

---

## 2. The Rendering Protocol (Python ↔ Browser)

### Why Streamlit Apps Normally "Blink"
Streamlit uses a **server-driven rerun model**: whenever a widget emits a value back to Python, Streamlit re-executes `main.py` top to bottom and sends UI deltas over a WebSocket.

- In a **v1 component** like `streamlit-folium`, the map lives inside a sandboxed **`<iframe>`**. Whenever its input HTML changes, the browser tears down and recreates the iframe document, reloading Leaflet and repainting tiles from scratch (flashing white).
- In **Streamlit Custom Components v2 (`st.components.v2.component`)**, there is **no `<iframe>`**. Streamlit injects the component's HTML/CSS directly into a mounted container (`parentElement`) once, and on every Python rerun it simply invokes `export default function (component)` with the updated `data` prop while keeping `parentElement`, the Leaflet map, and both `<canvas>` buffers alive in memory.

### Unidirectional Protocol Design
Communication follows a strict two-channel contract defined in [`map_component.py:2472-2518`](../src/app/map_component.py#L2472-L2518) and [`main.py:462-555`](../src/app/main.py#L462-L555):

#### Channel 1: Python → JS (`data` prop, pushed on reruns)
Every time `main.py` runs, `route_map()` passes a compact JSON object to the mounted JS component:

```json
{
  "center": [29.3084, 30.8428],
  "zoom": 14,
  "topology": {
    "id": "fayoum_center",
    "nodes": [29.30852, 30.84277, 29.30891, 30.84312],
    "edges": [0, 1, 1, 2]
  },
  "dark_tile_url": "https://{s}.basemaps.cartocdn.com/dark_all/{z}/{x}/{y}{r}.png?key=...",
  "clear_nonce": 0,
  "committed_start": [29.308412, 30.842805],
  "committed_destination": [29.315980, 30.851020],
  "race": {
    "route_id": 1,
    "round_id": 1,
    "algorithm": "Compare Both",
    "compare": true,
    "show_d": true,
    "show_a": true,
    "unlocked": true,
    "lock_reason": "",
    "needs_lock": false,
    "completed": false,
    "dijkstra": {
      "total": 3171,
      "visited_idx": [412, 415, 419],
      "path_idx": [412, 415, 988],
      "found": true
    },
    "astar": {
      "total": 230,
      "visited_idx": [412, 415, 502],
      "path_idx": [412, 415, 988],
      "found": true
    }
  }
}
```

| Field | Role in Sync Protocol |
| --- | --- |
| `topology` | Cached flat arrays of all `5,568` intersections (`nodes`: `[lat, lon, ...]`, 5-decimal precision) and `7,934` deduplicated undirected road edges (`edges`: `[u_idx, v_idx, ...]`) (~171 KB total). Unpacked **once** per tab into typed arrays (`Float64Array` / `Int32Array`), guarded by `topology.id`. |
| `dark_tile_url` | Authenticated CARTO Dark Matter raster tile template built server-side from `st.secrets` / `CARTO_API_KEY`. |
| `clear_nonce` | Monotonic integer incremented only when Python explicitly clears the route; tells JS to wipe markers, drafts, and race overlays. |
| `committed_start` / `committed_destination` | Last server-accepted coordinates; only hydrate local draft markers when `route_id` or `clear_nonce` changes. |
| `race.route_id` | Increments once per **Find route** computation. Compiles connected search edges, triggers a one-time `map.fitBounds(...)`, and resets playback to 0%. |
| `race.round_id` | Increments per route **or** round restart. Scopes triggers so stale events from an earlier round are ignored by Python. |
| `race.unlocked` / `lock_reason` | Controlled by Python's Game Mode (`Predict the winner` / `Beat the algorithm`). Disables playback controls until the user commits a prediction or distance guess. |
| `race.needs_lock` | `true` in Predict/Beat modes so JS emits `race_started` once playback begins, locking input widgets against mid-race edits. |
| `race.completed` | Authoritative server completion flag so later widget reruns preserve the completed visual state. |
| `visited_idx` / `path_idx` | Compact integer indices referencing `topology.nodes` for **100% of finalized nodes and optimal path vertices** — zero coordinate duplication and zero downsampling. |

#### Channel 2: JS → Python (`setTriggerValue`, 5 discrete events)
Instead of syncing every mouse click, map style toggle, or animation frame back to Python, JS emits **transient trigger events** (`setTriggerValue`) only at meaningful lifecycle boundaries:

| Trigger Name | When JS Emits It | Python Callback (`main.py`) | Map Rebuild? |
| --- | --- | --- | --- |
| `find_route` | User clicks **Find route** after picking both Start and Destination | `handle_find_route()` → validates coords, snaps nodes, runs Dijkstra/A\*, maps node IDs to indices, increments `route_id` & `round_id` | **No (0 blinks)** |
| `clear_route` | User clicks **Clear** while Python holds an active route *(local-only drafts emit 0 triggers)* | `handle_clear_route()` → clears session state, increments `clear_nonce` | **No (0 blinks)** |
| `race_started` | First play/step in Predict or Beat mode (`needs_lock: true`) | `handle_race_started()` → sets `ss["race_locked"] = True` to disable prediction/guess inputs | **No (0 blinks)** |
| `race_completed` | Exactly once when playback reaches 100% (or user clicks **Finish**) | `handle_race_completed()` → calls `finish_round()` (scores game, reveals metrics & ECharts) | **No (0 blinks)** |
| `race_restarted` | User clicks **Restart** on a locked or finished round *(restarting mid-race in free mode emits 0 triggers)* | `handle_race_restarted()` → calls `restart_race()`, increments `round_id` | **No (0 blinks)** |

> [!TIP]
> **Why zero `st.rerun()` calls are needed in `main.py`:**
> In Streamlit, `on_<trigger>_change` callbacks execute **before** the script body runs. When JS fires `find_route`, `handle_find_route()` computes the route and updates `st.session_state` *before* the layout renders, so Mission Control, Game Mode, Route Map, and Algorithm Comparison all render fresh state in **one single pass**.

### End-to-End Session Protocol Timeline

```mermaid
sequenceDiagram
    participant U as User
    participant JS as "CCv2 Dual-Canvas Map (Browser)"
    participant PY as "Streamlit Server (main.py)"

    Note over PY,JS: Initial load: topology (5,568 nodes, 7,934 edges) unpacked once into Float64Array / Int32Array
    U->>JS: Switch Dark map / Pure graph / Street map or toggle Graph web
    JS-->>JS: Swap tile layer + redraw staticWebCanvas (0 network traffic)

    U->>JS: Left-click 1 on map (Start)
    JS-->>JS: Save draftStart, drop green SVG pin, update Start chip (0 network traffic)
    U->>JS: Left-click 2 on map (Destination)
    JS-->>JS: Save draftDest, drop red SVG pin + dashed line, enable Find route (0 network traffic)

    U->>JS: Click "Find route"
    JS->>PY: setTriggerValue("find_route", {start, destination, seq})
    PY-->>PY: handle_find_route() -> snap() + dijkstra() + astar() + map_nodes_to_indices()
    PY->>JS: Re-invoke default export with visited_idx & path_idx (route_id=1)
    JS-->>JS: Keep L.map & canvases, compile O(E) sorted edges, fitBounds() once (0 blinks)

    U->>JS: Click "Auto play"
    loop 60fps requestAnimationFrame (0 Python reruns)
        JS-->>JS: Advance shownFloat by dt * rate
        JS-->>JS: Binary-search revealed edges + batch draw Dijkstra & A* webs + frontier pulse
        JS-->>JS: Update Progress %, Explored count, Dijkstra & A* bars
        Note over JS: When A* finishes -> draw glowing emerald optimal path + vertex dots + banner
        Note over JS: When Dijkstra finishes -> confirm optimal path (or draw coral diff underneath)
    end

    JS->>PY: setTriggerValue("race_completed", {round_id: 1, seq})
    PY-->>PY: handle_race_completed() -> finish_round() (score + reveal metrics & ECharts)
    PY->>JS: Re-invoke default export (completed=true) -> preserves mounted canvas (0 blinks)
```

---

## 3. How the Frontend Is Built from the Ground Up

Everything for the custom map lives cleanly in one self-contained module: [`src/app/map_component.py`](../src/app/map_component.py).

### Layer 1: Module-Level Component Registration
At [`map_component.py:2418-2424`](../src/app/map_component.py#L2418-L2424), the component is registered **once** at Python module import time:

```python
_ROUTE_MAP_COMPONENT = st.components.v2.component(
    "avengers_route_map",
    html=_MAP_HTML,
    css=_MAP_CSS,
    js=_MAP_JS,
    isolate_styles=False,
)
```

- **Multi-line inline strings:** Streamlit CCv2 treats single-line path-like strings as file paths to an installed package's `asset_dir`. Multi-line strings guarantee inline rendering with **zero frontend build step** (no Vite/npm bundler required).
- **Why `isolate_styles=False`?** Leaflet 1.9.4 pointer gestures and light-DOM event targets work natively outside Shadow DOM. All custom CSS is strictly scoped under `.avengers-map-shell`, and `isolation: isolate` traps Leaflet's internal z-indices inside the map container.

### Layer 2: Semantic HTML Shell (`_MAP_HTML`)
Defined at [`map_component.py:23-154`](../src/app/map_component.py#L23-L154), the DOM tree consists of six sibling blocks inside `.avengers-map-shell`:

1. **`.avengers-route-bar`** (`role="toolbar"`) — Start & Destination coordinate chips (with active `"Next click"` indicator) + **Find route** and **Clear** `<button type="button">` controls.
2. **`.avengers-toolbar-sub`** — Live status text (`aria-live="polite"`) paired with the client-side **Visual style** segmented controls (`Dark map`, `Pure graph`, `Street map`) and the **`Graph web`** toggle button.
3. **`.avengers-map-stage`** (`data-style-mode="dark|graph|street"`) — Contains the `550px`-tall `.avengers-map-canvas` (`role="region"`), the floating `.avengers-hover-tip` node inspection pill, the `"A* reached the destination first"` banner (`pointer-events: none`), and an offline/CDN fallback error alert (`role="alert"`).
4. **`.avengers-legend-row`** — Accessible color + text legend (`Start`, `Destination`, `Dijkstra web`, `A* web`, `Optimal path + nodes`) plus the right-aligned controls hint.
5. **`.avengers-playback-bar`** — Hidden until a route is computed; holds the Predict/Beat lock notice, live `Progress %` & `Explored` stats, client-side `Fast / Normal / Slow` speed selector, Dijkstra & A\* `role="progressbar"` lanes, and the 4 playback controls (`Auto play`, `Next step`, `Finish`, `Restart`).

> [!NOTE]
> Keeping the route bar, style bar, and playback bar **outside** `.avengers-map-canvas` guarantees that clicking any UI button can never bubble into Leaflet's `map.on("click")` handler.

### Layer 3: Scoped Theme-Aware CSS (`_MAP_CSS`)
Defined at [`map_component.py:156-658`](../src/app/map_component.py#L156-L658):

- **Strict scoping & stacking containment:** Every rule is prefixed with `.avengers-map-shell`, and `isolation: isolate; z-index: 0;` prevents Leaflet's internal panes (`200`–`1000`) from overlapping Streamlit's welcome `@st.dialog`, sidebar, or dropdowns.
- **Map stage themes:** `data-style-mode` switches the stage background seamlessly (`#0b0e14` for `Dark map`, `#05070b` obsidian black for `Pure graph`, `#eef1f5` for `Street map`) and styles Leaflet's attribution and scale bar for high contrast in dark modes.
- **Tile protection & gesture cursors:** `max-width: none !important` protects Leaflet tiles from host CSS resets; `.avengers-map-canvas` uses `cursor: crosshair; touch-action: none; user-select: none;` and switches to `.is-grab` (`Space` held) or `.is-panning` (`grabbing` while panning).
- **Streamlit `--st-*` token inheritance:** All toolbar surfaces, borders, text, fonts, radii, and primary accents automatically adapt when the user toggles Streamlit Light/Dark themes.

### Layer 4: Singleton Leaflet Asset Loader (`ensureLeaflet()`)
At [`map_component.py:730-766`](../src/app/map_component.py#L730-L766):
- Injects Leaflet 1.9.4 CSS into `document.head` once and loads `leaflet.js` once per browser tab via a shared `window.__avengersLeafletPromise` singleton.
- Replaces Folium's 5 external CDN libraries (Leaflet + jQuery + Bootstrap + FontAwesome + AwesomeMarkers) with **only Leaflet 1.9.4** and inline SVG pin icons (`makePinIcon`).

### Layer 5: Instance Persistence via `WeakMap` & Clean Lifecycle
At [`map_component.py:728`](../src/app/map_component.py#L728) and [`map_component.py:2285-2415`](../src/app/map_component.py#L2285-L2415):

- `INSTANCES = new WeakMap()` keyed by `parentElement` preserves the Leaflet `L.map`, both `<canvas>` contexts, unpacked typed-array topology (`mercXY`, `edges`, `screenXY`), compiled search edge tables, draft clicks, map style, and active `requestAnimationFrame` handle across every Streamlit rerun.
- On every subsequent rerun, the default export refreshes `state.setStateValue` / `state.setTriggerValue` and calls `syncFromData(state, data)`.
- On component unmount, `state.cleanup()` cancels any active animation frame, detaches all canvas and `window` input listeners (`detachNavigation()`), disconnects the `ResizeObserver`, calls `state.map.remove()`, and deletes the `WeakMap` entry.

---

## 4. Deep Dive: Dual-Canvas Connected-Graph Engine, Navigation & Playback

### 4.1 Compact Topology & Fast Web Mercator Projection
In Python ([`map_component.py:2427-2461`](../src/app/map_component.py#L2427-L2461) and [`main.py:67-69`](../src/app/main.py#L67-L69)):
- `build_graph_topology()` converts the `MultiDiGraph` once into:
  - `nodes`: flat `[lat_0, lon_0, lat_1, lon_1, ...]` (5,568 nodes, rounded to 5 decimal places ≈ 1.1 m precision).
  - `edges`: deduplicated undirected `[u_idx, v_idx, ...]` (7,934 unique street segments across both one-way and two-way roads).
  - `node_to_idx`: dictionary mapping OSM node IDs to dense `0..N-1` indices.
- In JS (`unpackTopology()`, [`map_component.py:805-828`](../src/app/map_component.py#L805-L828)):
  - Pre-computes normalized Web Mercator coordinates `(mx, my) ∈ [0, 1]` into a `Float64Array(2 * N)` **once per tab**.
  - On pan, zoom, or resize (`projectGraphToScreen()`, [`map_component.py:934-960`](../src/app/map_component.py#L934-L960)), all 5,568 nodes project to viewport screen pixels `Float32Array` (`screenXY`) using pure multiplication/subtraction (`mx * 256 * 2^z - origin.x`) with **zero trig calls and zero object allocations** (~0.04 ms total!).
  - During animated Leaflet zoom transitions (`+`/`−` buttons or `fitBounds`), the `zoomanim` listener applies GPU CSS scaling (`L.DomUtil.setTransform`) to `overlayDiv` and snaps razor-sharp on `zoomend`.

### 4.2 Two-Canvas Layer Stack
Inside `initMap()` ([`map_component.py:2125-2146`](../src/app/map_component.py#L2125-L2146)), two stacked HiDPI (`devicePixelRatio` capped at 2) `<canvas>` elements mount inside a single Leaflet `graphOverlayPane` (`zIndex: 420`):

```text
z-index 600  │ markerPane          → Crisp inline SVG pins (Start = green, Destination = red) + dashed preview
z-index 420  │ graphOverlayPane
             │   ├── raceCanvas    → Dynamic 60fps layer:
             │   │                   1. Dijkstra connected road web + dots + coral frontier pulse
             │   │                   2. A* connected road web + dots + sky-white frontier pulse (on top)
             │   │                   3. Glowing emerald optimal path + bright 3-layer vertex dots
             │   └── webCanvas     → Static constellation layer (all 7,934 edges + 5,568 nodes)
             │                       Redrawn ONLY on pan, zoom, resize, or style/web toggle (0ms per anim frame)
z-index 200  │ tilePane            → CARTO Dark Matter (Dark map) / Hidden (Pure graph) / OSM (Street map)
```

### 4.3 `O(E)` Connected Search Edge Compilation (Zero Algorithm Changes)
To display connected exploration edges without altering `Dijkstra.py`, `Astar.py`, or `interface.py`:
- Python passes only `visited_idx` (finalized node indices in exact pop order) and `path_idx` (optimal path node indices) — **100% of nodes, zero downsampling**.
- When a new route arrives, `buildSortedVisitedEdges()` ([`map_component.py:830-890`](../src/app/map_component.py#L830-L890)) builds an `Int32Array` `rank[node] = pop_order`, scans the 7,934 static graph edges once, assigns each explored edge `(u, v)` its reveal step `max(rank[u], rank[v])`, and bucket-sorts those edges by reveal step in `O(E)` (~0.2 ms).
- During playback, `drawExploredSubgraph()` ([`map_component.py:1044-1110`](../src/app/map_component.py#L1044-L1110)) uses binary search (`upperBound(edgeStep, shown)`) to find all revealed edges up to the current node count and renders them in a **single batched `ctx.beginPath()` / `ctx.stroke()` call**, followed by batched `ctx.arc()` fills for explored intersections and a glowing **frontier pulse** on the newest ~4% (4–24) active nodes at the wave edge.

### 4.4 Glowing Optimal Path with Visible Vertex Dots (`drawOptimalPath`)
Defined at [`map_component.py:1112-1204`](../src/app/map_component.py#L1112-L1204):
- Draws a soft outer emerald glow stroke (`6.5–10px`), a razor-crisp emerald core line (`2.3–3.4px`), and **three-layer highlighted vertex dots at every single node along `path_idx`**:
  1. Outer emerald glow halo (`nodeR + 2.4px`)
  2. Crisp emerald body (`3.0–5.0px`, zoom-scaled)
  3. Bright luminous inner core (`#dcfce7` / `#ecfdf5` / `#ffffff`)
- In **Compare Both** mode, A\*'s emerald optimal path lights up the moment A\* reaches the destination (while Dijkstra's coral web continues expanding). If Dijkstra and A\* ever find distinct equal-cost tie-break paths (`!compiled.pathsIdentical`), Dijkstra's alternate path draws underneath in coral so both paths stay visible.

### 4.5 Visual Styles & CARTO Secrets Configuration
Three client-side palettes (`PALETTES` at [`map_component.py:674-726`](../src/app/map_component.py#L674-L726), switched in `applyMapStyle()` with **0 Python reruns**):
- **`Dark map` (default):** CARTO Dark Matter tiles (`dark_all`, `maxZoom: 20`) + subtle translucent constellation web + glowing coral Dijkstra / sky-blue A\* / emerald optimal path.
- **`Pure graph`:** Pitch-black `#05070b` canvas with crisp white connected nodes (`rgba(255,255,255,0.86)`) and hairline edges (`rgba(255,255,255,0.22)`), 0 tile requests (works completely offline).
- **`Street map`:** OpenStreetMap light tiles with high-contrast darker web hairlines and vivid search/path strokes.
- **`Graph web` toggle:** Instantly hides or shows `webCanvas` without disturbing active search layers.

**CARTO API key setup (never hard-coded):**
- `.streamlit/secrets.toml` is listed in [`.gitignore`](../.gitignore#L9) so keys are never committed.
- Add locally in `.streamlit/secrets.toml`:
  ```toml
  carto_api_key = "YOUR_CARTO_API_KEY"
  ```
  *(Or set the `CARTO_API_KEY` environment variable.)*
- `get_dark_tile_url()` ([`main.py:71-82`](../src/app/main.py#L71-L82)) URL-encodes the key into `?key=...` and falls back gracefully without crashing if absent.

### 4.6 Hover Node Inspection (`updateHoverTooltip`)
Defined at [`map_component.py:1746-1849`](../src/app/map_component.py#L1746-L1849):
- On non-touch pointer hover (disabled while panning), scans `screenXY` within a `10px` radius in strict priority order: **Optimal path vertex** (`Optimal path · node #X of Y`) → **A\* visited node** (`A* · visited #N`) → **Dijkstra visited node** (`Dijkstra · visited #N`).
- Positions a single reusable floating `.avengers-hover-tip` pill using GPU `translate3d(...)` with zero DOM churn.

### 4.7 Custom Input & Navigation System (`attachNavigationInput`)
Defined at [`map_component.py:1851-2084`](../src/app/map_component.py#L1851-L2084) with Leaflet configured as `{ dragging: false, scrollWheelZoom: false, doubleClickZoom: false, zoomSnap: 0.25, zoomDelta: 1 }`:

| Device | Action | Mechanism |
| --- | --- | --- |
| **Mouse / Touchpad / Touch** | **Place Start & Destination** | Left-click / tap (`button === 0`), guarded against `spaceHeld` and a 250 ms post-pan cooldown (`suppressNextClickUntil`) so panning never drops an accidental pin. |
| **Mouse** | **Move (pan) map** | Right-click + drag (`button === 2`, with `contextmenu` prevented) or middle-click + drag (`button === 1`), using pointer capture + `map.panBy([dx, dy], { animate: false })`. |
| **Laptop Touchpad** | **Move (pan) map** | Two-finger swipe in any direction (`wheel` with `ctrlKey === false`, detected via horizontal `deltaX` or continuous pixel `deltaY` plus a 300 ms gesture-lock window so fast vertical momentum never snaps into zoom), two-finger/right-click drag, or **Space + left-drag**. |
| **Touchscreen** | **Move (pan) map** | One-finger drag (`pointerType === "touch"`) exceeding 6 px transitions smoothly into panning and suppresses the trailing synthetic `click`. |
| **All Devices** | **Zoom** | Touchpad pinch (`wheel` with `ctrlKey === true`), `Ctrl + scroll`, discrete physical mouse wheel (`deltaMode !== 0` or notched `±40/±50/±100/±120` pixel steps outside a touchpad gesture), or Leaflet `+`/`−` controls — zooming cleanly around the cursor (`map.setZoomAround`). |

### 4.8 Smooth `requestAnimationFrame` Clock & State Machine
- **Shared timeline (`tickAnimation()`, [`map_component.py:1518-1561`](../src/app/map_component.py#L1518-L1561)):** `biggest = max(totalD, totalA)` drives both algorithms at the exact same nodes-per-second speed (`Fast: 1.5s`, `Normal: 4.0s`, `Slow: 9.0s`, smoothly scaled for short routes), with `dtSec` clamped to `0.1s` so background tabs never jump.
- **Manual controls:** `Next step` advances `max(1, ceil(biggest * 0.06))` (~6%); `Finish` jumps cleanly to `biggest` and fires one `race_completed` trigger; `Restart` resets `shownFloat = 0` without blinking.

```mermaid
stateDiagram-v2
    [*] --> Empty: Initial mount (staticWebCanvas draws full Fayoum web)
    Empty --> PickingDest: Left-click 1 on map (0 reruns)
    PickingDest --> ReadyDraft: Left-click 2 on map (0 reruns)
    ReadyDraft --> PickingDest: Left-click 3 on map (new Start, 0 reruns)
    ReadyDraft --> RouteLoaded: Click "Find route" (1 Python rerun)
    RouteLoaded --> Locked: Predict / Beat mode awaiting input
    Locked --> RouteLoaded: User enters prediction or guess
    RouteLoaded --> Playing: Click "Auto play" (0 reruns during animation)
    Playing --> RouteLoaded: Click "Pause" (0 reruns)
    Playing --> Completed: Reaches 100% (1 race_completed trigger)
    RouteLoaded --> Completed: Click "Finish" or final "Next step" (1 trigger)
    Completed --> RouteLoaded: Click "Restart" / "Play new round" (clears raceCanvas only)
    Completed --> PickingDest: Left-click map (new Start, clears raceCanvas locally, 0 reruns)
    RouteLoaded --> Empty: Click "Clear" / "Clear route"
```

Key sync invariants enforced by `syncFromData()` ([`map_component.py:1643-1744`](../src/app/map_component.py#L1643-L1744)):
1. **Draft protection (`draftDirty`):** Unsent Start/Destination picks survive unrelated sidebar reruns until `route_id` or `clear_nonce` changes.
2. **One-time viewport framing (`fittedRouteId`):** `map.fitBounds([start, destination])` runs once per new `route_id` and never hijacks user pan/zoom during playback or completion.
3. **Explicit reset (`clear_nonce`):** Only an incremented `clear_nonce` from Python clears both draft and committed pins.
4. **Single-shot triggers:** `startedSentRoundId` and `completedSentRoundId` guarantee each lifecycle trigger fires at most once per `round_id`.

---

## 5. How the Native Streamlit Layer (`main.py`) Coordinates Everything

Inside [`src/app/main.py`](../src/app/main.py):

1. **Right-before-Left column ordering** ([`main.py:722-946`](../src/app/main.py#L722-L946)):
   - Python renders `with right:` (Mission Control & Game Mode) **before** `with left:` (Route Map) so Game Mode inputs (`prediction_{rid}`, `guess_{rid}`) determine `can_play`, `lock_reason`, and `needs_lock` on the same run before `route_map()` mounts, and so fast UI paints before the one-time cold graph topology load.
2. **Callback-driven state transitions** ([`main.py:462-515`](../src/app/main.py#L462-L515)):
   - `handle_find_route()` validates coordinates server-side (`parse_coord_pair`), loads the cached graph & `node_to_idx`, snaps both endpoints, executes `run_real()`, and stores compact `visited_idx` & `path_idx` lists on `ss["race_data"]`.
   - `handle_algorithm_change()` detects when the sidebar algorithm changes while a route is active and automatically runs any missing algorithm without blinking the map.
3. **Spoiler-free metric reveal & ECharts comparison** ([`main.py:953-1071`](../src/app/main.py#L953-L1071)):
   - Until `ss["race_finished"]` becomes `True`, `Distance` and `Time` stay hidden (`"—"`) and the comparison chart waits so **Beat the algorithm** isn't spoiled.
   - Once `race_completed` fires, both `algo_card()` panels reveal distance, runtime, and visited count, `st.echarts_chart` renders a theme-aware horizontal bar chart from a pandas DataFrame in `dataset.source` (matching coral `#f4665c` for Dijkstra and sky-blue `#38bdf8` for A\*) with a descriptive `alt=` summary, and verification badges (`Costs match`, `A* visited ≤ Dijkstra`) appear.

---

## 6. Complete Comparison: Old Version vs. New Version

| Dimension | Old Version (`st_folium` + `time.sleep`/`st.rerun`) | New Version (CCv2 Persistent Leaflet + Dual-Canvas Graph) |
| --- | --- | --- |
| **Component technology** | `streamlit-folium` (legacy v1 third-party component inside an `<iframe>`) | Native `st.components.v2.component` mounted directly in DOM (no `<iframe>`) |
| **Map lifecycle** | `build_map()` regenerated full HTML on every click, route, and step → iframe torn down & rebuilt repeatedly | Single `L.map` + dual HiDPI `<canvas>` overlay persisted in a `WeakMap` for the entire session |
| **Click 1 (Start) & Click 2 (Destination)** | Each click sent `last_clicked` to Python → 2 reruns per click + **2 map blinks** | Cached 100% in browser JS; instant SVG markers + dashed preview with **0 reruns and 0 blinks** |
| **Map movement vs. marking** | Left-click shared by drag & click; touchpad two-finger swipe zoomed instead of panning | Dedicated left-click marking; right-click drag, two-finger touchpad swipe, Space+drag, and touch drag pan cleanly; pinch/scroll zooms |
| **Pressing "Find route"** | Full rerun + iframe rebuild (**1 map blink**) | **1 Python rerun, 0 map blinks**; smooth `fitBounds` on live map |
| **Search playback driver** | Blocking `time.sleep(...)` + `st.rerun()` loop (20 full page reruns) | Client-side 60 fps `requestAnimationFrame` loop (**0 Python reruns during playback, 0 blinks**) |
| **Total map blinks per route** | **23+ full map reloads/blinks** | **0 map blinks** |
| **Graph & search visual style** | Disconnected floating dots capped at 600 per algorithm, shifting mid-race as stride changed | **100% of visited nodes and connected street edges** + full 5,568-node / 7,934-edge road constellation web + frontier pulse |
| **Optimal path visualization** | Plain overlapping polylines without visible vertex markers | Glowing emerald optimal path with **crisp highlighted 3-layer vertex dots at every hop** (plus coral diff fallback if paths diverge) |
| **Map background options** | Fixed OpenStreetMap light tiles only | Instant 0-rerun switcher: **Dark map** (CARTO Dark Matter via `st.secrets`), **Pure graph** (offline pitch-black constellation), **Street map** (OSM) + **Graph web** toggle |
| **Rendering performance** | Re-serialized up to 1,200 `folium.CircleMarker` objects per frame (`O(F × N)`) | Pre-computed Web Mercator `Float64Array` + `O(E)` sorted edges + batched Canvas strokes/fills (< 2 ms/frame) |
| **External CDN payload** | 5 libraries (Leaflet, jQuery, Bootstrap, FontAwesome, AwesomeMarkers) reloaded per iframe rebuild | **1 library** (Leaflet 1.9.4) loaded **once per tab** + inline SVG pin icons |
| **Single-algorithm mode (`Dijkstra` / `A*`)** | Jumped directly to final result with no gradual visualization | Full smooth playback (`Auto play`, `Next step`, `Finish`, `Restart`, speed control) |
| **Charting, theming & accessibility** | `st.bar_chart`, horizontal `st.radio`, deprecated `use_container_width=True`, no `alt=` | `st.echarts_chart` (`dataset.source` + `alt=`), `st.segmented_control`, `width="stretch"`, `--st-*` theme tokens, hover inspection, ARIA landmarks |
| **Secrets & launch ergonomics** | No secret handling; sometimes needed `PYTHONPATH=.` | `.streamlit/secrets.toml` (gitignored) + `CARTO_API_KEY` fallback; auto-adds repo root to `sys.path` |

### Concrete Timeline Comparison (1 Complete Race)

- **Old version:**
  1. Click Start → Python rerun #1 → `st.rerun()` #2 → **iframe rebuild / blink #1**
  2. Click Destination → Python rerun #3 → `st.rerun()` #4 → **iframe rebuild / blink #2**
  3. Click Find Route → Python rerun #5 → **iframe rebuild / blink #3**
  4. Auto Play steps 1–20 → `time.sleep` + `st.rerun()` × 20 (reruns #6–#25) → **iframe rebuild / blinks #4–#23**
  - **Total: 25 server reruns, 23 full map blinks.**

- **New version:**
  1. Switch style / toggle Graph web → local JS → **0 reruns, 0 blinks**
  2. Left-click Start → local JS → **0 reruns, 0 blinks**
  3. Left-click Destination → local JS → **0 reruns, 0 blinks**
  4. Click Find Route → 1 callback + render pass (rerun #1) → **0 blinks**
  5. Auto Play (smooth 60 fps dual-canvas connected web) → local JS → **0 reruns, 0 blinks** *(+1 non-blinking lock rerun only if in Predict/Beat mode)*
  6. Race finishes → 1 `race_completed` callback + render pass (rerun #2) → **0 blinks**
  - **Total: 2 server reruns (3 in Predict/Beat mode), 0 map blinks.**
