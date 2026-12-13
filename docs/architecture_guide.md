# Avengers Path — Complete Architecture & Technical Deep Dive

This document explains how the new version of the Avengers Path frontend works from the ground up: the rendering protocol between Python and the browser, how the custom component is constructed and persisted, how smooth zero-blink search visualization and mouse/touchpad navigation work, and every architectural difference from the previous `streamlit-folium` version.

---

## 1. High-Level Architecture

The new frontend splits responsibilities cleanly across two layers that live in the same browser DOM (with **no `<iframe>`**):

1. **Python / Streamlit Orchestration Layer** ([`src/app/main.py`](../src/app/main.py))
   - Loads and caches the Fayoum OpenStreetMap road graph once (`@st.cache_resource`).
   - Snaps user coordinates to graph nodes (`snap`) and executes the real hand-written `dijkstra()` and `astar()` algorithms (`run_algorithm`).
   - Owns authoritative game state (`st.session_state`): scores, predictions, distance guesses, algorithm selection, and final metric/chart reveal.
   - Renders all native Streamlit UI: Sidebar, Header, Mission Control, Game Mode, and the Algorithm Comparison cards + `st.echarts_chart`.
2. **Browser / Persistent Leaflet CCv2 Layer** ([`src/app/map_component.py`](../src/app/map_component.py))
   - Built on **Streamlit Custom Components v2** (`st.components.v2.component`).
   - Mounts **one single persistent Leaflet 1.9.4 map instance** that survives every Streamlit rerun via a JavaScript `WeakMap`.
   - Owns high-frequency, zero-latency browser interactions: local click caching (Start & Destination), custom mouse/touchpad/touch navigation, smooth `requestAnimationFrame` progressive Canvas rendering, live progress bars, speed switching, and pause/step/restart controls.

```mermaid
flowchart LR
    subgraph PY["Python Process (Streamlit Server)"]
        G["Cached Road Graph (@st.cache_resource)"]
        A["Dijkstra & A* (src/algorithms)"]
        CB["CCv2 Trigger Callbacks (run before script body)"]
        UI["Native Streamlit UI (Mission Control, Game Mode, ECharts)"]
        WRAP["route_map() wrapper (src/app/map_component.py)"]
    end

    subgraph BR["Browser Tab (Single DOM Tree, No iframe)"]
        HOST["Streamlit React Host"]
        CC["CCv2 Renderer (export default function)"]
        WM["WeakMap State Store (persists across reruns)"]
        LF["Single Leaflet L.map (4 custom panes + 2 L.canvas renderers)"]
        NAV["Navigation Controller (Right-drag, 2-finger swipe, Pinch, Space+drag)"]
        RAF["requestAnimationFrame Playback Engine"]
        BARS["Toolbar + Live Playback HUD (--st-* CSS tokens)"]
    end

    CB -->|"snap + run_algorithm"| A
    G --> A
    A -->|"pre-sampled dots + path"| WRAP
    UI -->|"unlocked / lock_reason"| WRAP
    WRAP -->|"1. data prop (JSON over WebSocket)"| HOST
    HOST --> CC
    CC <--> WM
    WM --> LF
    WM --> NAV
    NAV --> LF
    WM --> RAF
    RAF -->|"append new CircleMarkers only"| LF
    RAF -->|"60fps DOM updates"| BARS
    BARS -->|"2. setTriggerValue (5 discrete events only)"| HOST
    HOST -->|"WebSocket event"| CB
```

---

## 2. The Rendering Protocol (Python ↔ Browser)

### Why Streamlit Apps Normally "Blink"
Streamlit uses a **server-driven rerun model**: whenever a widget emits a value back to Python, Streamlit re-executes `main.py` top to bottom and sends UI deltas over a WebSocket.

- In a **v1 component** like `streamlit-folium`, the component lives inside a sandboxed **`<iframe>`**. Whenever its input HTML changes, the browser tears down and recreates the iframe document, reloading Leaflet, re-fetching or repainting OpenStreetMap tiles, and flashing white.
- In **Streamlit Custom Components v2 (`st.components.v2.component`)**, there is **no `<iframe>`**. Streamlit injects the component's HTML/CSS directly into a mounted container element (`parentElement`) once, and on every Python rerun it simply invokes your JavaScript module's `export default function (component)` with the new `data` payload while keeping `parentElement` — and everything attached to it — alive in memory.

### Unidirectional Protocol Design
Communication follows a strict two-channel contract defined in [`map_component.py`](../src/app/map_component.py#L1681-L1723) and [`main.py`](../src/app/main.py#L434-L527):

#### Channel 1: Python → JS (`data` prop, pushed on reruns)
Every time `main.py` runs, `route_map()` passes a compact JSON object to the already-mounted JS component:

```json
{
  "center": [29.3084, 30.8428],
  "zoom": 14,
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
      "dots": [[29.308523, 30.842766, 1], [29.308610, 30.842901, 5]],
      "path": [[29.308523, 30.842766], [29.315910, 30.850940]],
      "found": true
    },
    "astar": {
      "total": 230,
      "dots": [[29.308523, 30.842766, 1], [29.308940, 30.843412, 2]],
      "path": [[29.308523, 30.842766], [29.315910, 30.850940]],
      "found": true
    }
  }
}
```

| Field | Role in Sync Protocol |
| --- | --- |
| `clear_nonce` | Monotonic integer incremented only when Python explicitly clears the route; tells JS to wipe markers, drafts, and overlays. |
| `committed_start` / `committed_destination` | Last server-accepted coordinates; only hydrate local draft markers when `route_id` or `clear_nonce` changes. |
| `race.route_id` | Increments once per **Find route** computation. Triggers a one-time `map.fitBounds(...)` and resets playback cursors. |
| `race.round_id` | Increments per route **or** round restart. Scopes triggers so stale events from an earlier round are safely ignored by Python. |
| `race.unlocked` / `lock_reason` | Controlled by Python's Game Mode (`Predict the winner` / `Beat the algorithm`). Disables playback controls until the user commits a prediction or guess. |
| `race.needs_lock` | `true` in Predict/Beat modes so JS knows to emit `race_started` once playback begins, locking the input widgets against mid-race edits. |
| `race.completed` | Authoritative server completion flag so a reload or later sidebar rerun keeps the completed state visible. |
| `dots` (`[lat, lon, orig_1based_idx]`) | Pre-sampled coordinates with original pop-order indices (up to 1,000 per algorithm) computed **once** in Python when the route is solved. |

#### Channel 2: JS → Python (`setTriggerValue`, 5 discrete events)
Instead of syncing every mouse click or animation frame back to Python, JS emits **transient trigger events** (`setTriggerValue`) only at meaningful lifecycle boundaries:

| Trigger Name | When JS Emits It | Python Callback (`main.py`) | Map Rebuild? |
| --- | --- | --- | --- |
| `find_route` | User clicks **Find route** after picking both Start and Destination | `handle_find_route()` → validates coords, snaps nodes, runs Dijkstra/A\*, increments `route_id` & `round_id` | **No (0 blinks)** |
| `clear_route` | User clicks **Clear** while Python holds an active route *(local-only drafts emit 0 triggers!)* | `handle_clear_route()` → clears session state, increments `clear_nonce` | **No (0 blinks)** |
| `race_started` | First play/step in Predict or Beat mode (`needs_lock: true`) | `handle_race_started()` → sets `ss["race_locked"] = True` to disable prediction/guess inputs | **No (0 blinks)** |
| `race_completed` | Exactly once when playback reaches 100% (or user clicks **Finish**) | `handle_race_completed()` → calls `finish_round()` (scores game, reveals metrics & ECharts) | **No (0 blinks)** |
| `race_restarted` | User clicks **Restart** on a locked or finished round *(restarting mid-race in free mode emits 0 triggers!)* | `handle_race_restarted()` → calls `restart_race()`, increments `round_id` | **No (0 blinks)** |

> [!TIP]
> **Why zero `st.rerun()` calls are needed in `main.py`:**
> In Streamlit, `on_<trigger>_change` callbacks execute **before** the script body runs. When JS fires `find_route`, `handle_find_route()` computes the route and updates `st.session_state` *before* line 1 of the layout renders. Mission Control, Game Mode, Route Map, and Algorithm Comparison all render the fresh state in **one single pass**.

### End-to-End Session Protocol Timeline

```mermaid
sequenceDiagram
    participant U as User
    participant JS as "CCv2 Map Component (Browser)"
    participant PY as "Streamlit Server (main.py)"

    U->>JS: Left-click 1 on map (Start)
    JS-->>JS: Save draftStart, drop green SVG pin, update Start chip (0 network traffic)
    U->>JS: Left-click 2 on map (Destination)
    JS-->>JS: Save draftDest, drop red SVG pin + dashed line, enable Find route (0 network traffic)

    U->>JS: Click "Find route"
    JS->>PY: setTriggerValue("find_route", {start, destination, seq})
    PY-->>PY: handle_find_route() -> snap() + dijkstra() + astar() + pre-sample dots
    PY->>JS: Re-invoke default export with new data (route_id=1, race payload)
    JS-->>JS: Keep existing L.map, call fitBounds() once, show playback bar (0 blinks)

    U->>JS: Click "Auto play"
    loop 60fps requestAnimationFrame (0 Python reruns)
        JS-->>JS: Advance shownFloat by dt * rate
        JS-->>JS: Append ONLY newly reached dots to dCanvas / aCanvas
        JS-->>JS: Update Progress %, Explored count, Dijkstra & A* bars
        Note over JS: When A* reaches totalA -> draw blue path + show "A* finished first" banner
        Note over JS: When Dijkstra reaches totalD -> draw red path underneath A*
    end

    JS->>PY: setTriggerValue("race_completed", {round_id: 1, seq})
    PY-->>PY: handle_race_completed() -> finish_round() (score + reveal metrics)
    PY->>JS: Re-invoke default export (completed=true) -> no-op on layers (0 blinks)
```

---

## 3. How the Frontend Is Built from the Ground Up

Everything for the custom map lives cleanly in one self-contained module: [`src/app/map_component.py`](../src/app/map_component.py).

### Layer 1: Module-Level Component Registration
At [`map_component.py:1633-1639`](../src/app/map_component.py#L1633-L1639), the component is registered **once** at Python module import time:

```python
_ROUTE_MAP_COMPONENT = st.components.v2.component(
    "avengers_route_map",
    html=_MAP_HTML,
    css=_MAP_CSS,
    js=_MAP_JS,
    isolate_styles=False,
)
```

- **Why multi-line inline strings?** Streamlit CCv2 treats single-line path-like strings as file paths to an installed package's `asset_dir`. Triple-quoted multi-line strings guarantee inline rendering with **zero build step** (no Vite/npm bundler required for teammates).
- **Why `isolate_styles=False`?** Leaflet 1.9.4 attaches drag/pointer listeners on `document` and runs hit-testing for Canvas hover tooltips that rely on standard light-DOM event targets (Shadow DOM event retargeting can break Leaflet gestures/hovering). Setting `isolate_styles=False` puts the component in light DOM while protecting the rest of Streamlit through strict CSS scoping.

### Layer 2: Semantic HTML Shell (`_MAP_HTML`)
Defined at [`map_component.py:24-145`](../src/app/map_component.py#L24-L145), the DOM tree is structured as five stacked sibling blocks inside `.avengers-map-shell`:

1. **`.avengers-route-bar`** (`role="toolbar"`) — Start & Destination coordinate chips (with live `"Next click"` indicator pill) + **Find route** and **Clear** `<button type="button">` controls.
2. **`.avengers-status-row`** (`aria-live="polite"`) — Contextual prompt guiding the next action.
3. **`.avengers-map-stage`** — Contains the `540px`-tall `.avengers-map-canvas` (`role="region"`), the floating `"A* reached the destination first"` banner (`pointer-events: none`), and an offline/CDN fallback error alert (`role="alert"`).
4. **`.avengers-legend-row`** — Accessible color + text legend (`Start`, `Destination`, `Dijkstra (explored + path)`, `A* (explored + path)`) plus the right-aligned controls hint.
5. **`.avengers-playback-bar`** — Hidden until a route is computed; holds the lock notice (Predict/Beat modes), live `Progress %` & `Explored` stats, client-side `Fast / Normal / Slow` speed selector, Dijkstra & A\* `role="progressbar"` lanes, and the 4 playback buttons (`Auto play`, `Next step`, `Finish`, `Restart`).

> [!NOTE]
> Keeping the route bar and playback bar **outside** `.avengers-map-canvas` guarantees that clicking **Find route**, **Auto play**, **Speed**, or **Clear** can never bubble into Leaflet's `map.on("click")` handler.

### Layer 3: Scoped Theme-Aware CSS (`_MAP_CSS`)
Defined at [`map_component.py:147-564`](../src/app/map_component.py#L147-L564):

- **Strict scoping:** Every single CSS rule is prefixed with `.avengers-map-shell ...`, so nothing can leak into Streamlit's sidebar, buttons, or charts even with `isolate_styles=False`.
- **Stacking-context containment (`isolation: isolate; z-index: 0;`):** Leaflet internally uses high `z-index` values (`400`–`1000`) for panes and controls. Wrapping the shell in `isolation: isolate` traps all of Leaflet's internal z-indices inside the map card so they can **never** overlap Streamlit's welcome `@st.dialog`, sidebar, or dropdown menus.
- **Tile protection:** `.avengers-map-shell .leaflet-tile-pane img { max-width: none !important; max-height: none !important; }` prevents host-page responsive image resets from clipping OpenStreetMap tiles.
- **Gesture cursor states:** `cursor: crosshair` + `touch-action: none` + `user-select: none` on `.avengers-map-canvas`, switching to `.is-grab` (`cursor: grab`) while holding `Space` and `.is-panning` (`cursor: grabbing !important`) during active panning.
- **Native Streamlit theme inheritance (`--st-*` tokens):** All surfaces, borders, text, fonts, corner radii, and primary accents read Streamlit's injected theme custom properties (`--st-background-color`, `--st-secondary-background-color`, `--st-text-color`, `--st-border-color`, `--st-primary-color`, `--st-base-radius`, `--st-button-radius`, `--st-font`, `--st-code-font`, `--st-blue-*`, `--st-red-*`). Switching between Light and Dark themes in Streamlit's Settings menu automatically restyles the entire component.
- **Accessibility & responsiveness:** Explicit `:focus-visible` focus rings, `font-variant-numeric: tabular-nums` so fast-changing counters never jitter horizontally, and a `@media (max-width: 640px)` layout collapse for smaller viewports.

### Layer 4: Singleton Leaflet Asset Loader (`ensureLeaflet()`)
At [`map_component.py:584-620`](../src/app/map_component.py#L584-L620):
- Injects Leaflet 1.9.4's stylesheet (`leaflet.css`) into `document.head` once (guarded by `id="avengers-leaflet-css"`).
- Loads Leaflet 1.9.4's script (`leaflet.js`) once per browser tab via a shared `window.__avengersLeafletPromise` singleton.
- Replaces Folium's 5 external CDN libraries (Leaflet + jQuery + Bootstrap + FontAwesome + Leaflet.awesome-markers) with **only Leaflet 1.9.4** and lightweight inline SVG pin markers (`makePinIcon`).
- If `data` arrives from Python while Leaflet is still downloading on the first page load, `state.latestData` stores it and `initMap()` immediately runs `syncFromData(state, state.latestData)` as soon as the promise resolves.

### Layer 5: Instance Persistence via `WeakMap` & Clean Lifecycle
At [`map_component.py:582`](../src/app/map_component.py#L582) and [`map_component.py:1518-1630`](../src/app/map_component.py#L1518-L1630):

```js
const INSTANCES = new WeakMap();

export default function (component) {
  const { data, parentElement, setStateValue, setTriggerValue } = component;

  let state = INSTANCES.get(parentElement);
  if (!state) {
    // Runs ONCE on first mount:
    // 1. Cache every DOM element reference (no repeated querySelector during 60fps animation)
    // 2. Bind click handlers once using direct .onclick assignments (idempotent)
    // 3. Create state.cleanup() for unmount teardown
    // 4. Call initMap(state) to create the single Leaflet map + Navigation + ResizeObserver
    INSTANCES.set(parentElement, state);
    return state.cleanup;
  }

  // Runs on EVERY subsequent Streamlit rerun:
  // Refresh latest Streamlit bridge callbacks & reconcile ONLY changed fields
  state.setStateValue = setStateValue;
  state.setTriggerValue = setTriggerValue;
  syncFromData(state, data);
  return state.cleanup;
}
```

- **Why `WeakMap` keyed by `parentElement`?** Every mounted instance keeps its own isolated state (map, layers, draft clicks, animation loop, navigation listeners) across reruns. When Streamlit unmounts the component, `state.cleanup()` cancels any running `requestAnimationFrame`, detaches all canvas and `window` input listeners (`detachNavigation()`), disconnects the `ResizeObserver`, calls `state.map.remove()`, and frees the `WeakMap` entry — zero memory leaks.
- **Why refresh `state.setTriggerValue` on every render?** Event handlers bound once at mount (`findBtn.onclick`, etc.) read `state.setTriggerValue(...)` indirectly so they always invoke the latest bridge function handed down by Streamlit.

---

## 4. Deep Dive: Map Rendering Engine, Navigation & Smooth Playback

### Multi-Pane Dual-Canvas Architecture
Inside `initMap()` ([`map_component.py:1399-1411`](../src/app/map_component.py#L1399-L1411)), the map establishes an explicit **z-index pane stack**:

```text
z-index 600  │ markerPane        → Crisp inline SVG pins (Start = green, Destination = red)
z-index 440  │ astarPathPane     → A* shortest path (dark-blue casing 8px + blue core 4px)
z-index 430  │ dijkstraPathPane  → Dijkstra shortest path (dark-red casing 12px + red core 8px)
z-index 420  │ astarDotsPane     → Dedicated L.canvas() for A* explored circles (r=4, blue)
z-index 410  │ dijkstraDotsPane  → Dedicated L.canvas() for Dijkstra explored circles (r=5, red)
z-index 200  │ tilePane          → OpenStreetMap raster tiles (mounted once, never reloaded)
```

**Why this matters:**
1. **Guaranteed visual hierarchy:** In an algorithm race, A\* finishes early and draws its blue dots and blue shortest path while Dijkstra keeps expanding for hundreds or thousands more nodes. Because `dijkstraDotsPane` (`410`) is strictly below `astarDotsPane` (`420`) and `astarPathPane` (`440`), newly appended Dijkstra red dots can **never** paint over A\*'s blue trail or final route.
2. **HTML5 `<canvas>` performance:** Rendering up to 2,000 individual DOM `<svg>` circle elements causes sluggish layout/paint cycles, whereas two dedicated `L.canvas()` panes draw circles straight onto 2D canvas buffers in sub-millisecond time while still supporting Leaflet hover tooltips (`"Dijkstra — visited #342"`).

### Custom Input & Navigation System (`attachNavigationInput`)
Defined at [`map_component.py:1148-1368`](../src/app/map_component.py#L1148-L1368) with Leaflet configured as `{ dragging: false, scrollWheelZoom: false, doubleClickZoom: false, zoomSnap: 0.25, zoomDelta: 1 }`:

| Device | Action | Mechanism |
| --- | --- | --- |
| **Mouse / Touchpad / Touch** | **Place Start & Destination** | Left-click / tap (`button === 0`), guarded against `spaceHeld` and a 250 ms post-pan cooldown (`suppressNextClickUntil`) so panning never drops an accidental pin. |
| **Mouse** | **Move (pan) map** | Right-click + drag (`button === 2`, with `contextmenu` prevented) or middle-click + drag (`button === 1`), using pointer capture + `map.panBy([dx, dy], { animate: false })`. |
| **Laptop Touchpad** | **Move (pan) map** | Two-finger swipe in any direction (`wheel` with `ctrlKey === false`, detected via horizontal `deltaX` or continuous pixel `deltaY` plus a 300 ms gesture-lock window so fast vertical momentum never snaps into zoom), two-finger/right-click drag, or **Space + left-drag**. |
| **Touchscreen** | **Move (pan) map** | One-finger drag (`pointerType === "touch"`) exceeding 6 px transitions smoothly into panning and suppresses the trailing synthetic `click`. |
| **All Devices** | **Zoom** | Touchpad pinch (`wheel` with `ctrlKey === true`), `Ctrl + scroll`, discrete physical mouse wheel (`deltaMode !== 0` or notched `±40/±50/±100/±120` pixel steps outside a touchpad gesture), or Leaflet `+`/`−` controls — all zooming cleanly around the cursor (`map.setZoomAround`). |

### Pre-Sampling Without Dot Shifting (`sample_visited_coords`)
In [`map_component.py:1642-1671`](../src/app/map_component.py#L1642-L1671):
- For a long route on Fayoum's 5,568-node road network, Dijkstra may finalize 3,000+ nodes.
- Immediately after `run_algorithm()`, Python pre-samples `visited_coords` **once** with `stride = ceil(total / 1000)` into `[lat, lon, orig_1based_idx]` triples and explicitly appends the final node (`idx = total`) if the stride skipped it.
- Keeping `orig_1based_idx` preserves **exact synchronization** with the real algorithm pop count: both algorithms still race using their true visited counts (`totalD`, `totalA`), tooltips display the real visit number, and sampled dots never jump around mid-animation.

### Monotonic Incremental Drawing (`renderIncrementalRace`)
In [`map_component.py:713-808`](../src/app/map_component.py#L713-L808):
- Two integer cursors (`state.drawnDIndex`, `state.drawnAIndex`) track how many sampled dots have already been added to `visitedDLayer` and `visitedALayer`.
- On each frame, a tight `while` loop appends **only** the delta of dots whose `origIdx <= shownD` (or `shownA`):
  ```js
  while (state.drawnDIndex < dots.length && dots[state.drawnDIndex][2] <= shownD) {
    const [lat, lon, origIdx] = dots[state.drawnDIndex];
    L.circleMarker([lat, lon], { renderer: state.dCanvas, pane: "dijkstraDotsPane", ... })
      .bindTooltip(`Dijkstra — visited #${origIdx}`)
      .addTo(state.visitedDLayer);
    state.drawnDIndex += 1;
  }
  ```
- **Complexity:** Every dot is created **at most once** over the entire playback — `O(Δ)` per frame and `O(N)` total across the full race (compared to the old version's `O(F × N)` complete rebuild on every single step!).
- As soon as `shownA >= totalA`, A\*'s cased polyline is added once (`state.pathADrawn = true`). As soon as `shownD >= totalD`, Dijkstra's cased polyline is added once (`state.pathDDrawn = true`).

### Smooth `requestAnimationFrame` Clock (`tickAnimation`)
In [`map_component.py:940-980`](../src/app/map_component.py#L940-L980):
- `biggest = max(totalD, totalA)` defines the shared node-count timeline so both algorithms advance at the **exact same nodes-per-second speed**.
- Duration adapts smoothly to both the selected speed (`Fast: 1.4s`, `Normal: 3.8s`, `Slow: 8.5s`) and route size (`min(baseDuration, max(0.55, biggest * 0.045))`) so tiny adjacent-street routes finish briskly while city-wide searches stream cleanly.
- Each `requestAnimationFrame` tick computes `dtSec` (clamped to `0.1s` so switching browser tabs never causes a massive jump), advances `state.shownFloat`, calls `renderIncrementalRace()`, and updates the cached DOM progress bars directly.
- **Next step** (`stepForward`) advances `shownFloat` by `max(1, ceil(biggest * 0.06))` (~6% of the search) using the exact same incremental renderer.
- **Finish** (`jumpToFinish`) renders all remaining dots & paths immediately and emits a single `race_completed` trigger.

### Client-Side State Machine & Reconciliation Invariants (`syncFromData`)

```mermaid
stateDiagram-v2
    [*] --> Empty: Initial mount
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
    Completed --> RouteLoaded: Click "Restart" / "Play new round" (clears overlays only)
    Completed --> PickingDest: Left-click map (new Start, clears overlays locally, 0 reruns)
    RouteLoaded --> Empty: Click "Clear" / "Clear route"
```

Key invariants enforced by `syncFromData()` ([`map_component.py:1060-1146`](../src/app/map_component.py#L1060-L1146)):
1. **Draft protection (`draftDirty`):** If the user starts clicking new pins on the map (`draftDirty = true`) and then changes an unrelated Streamlit widget (like the sidebar dropdown) *before* clicking **Find route**, `syncFromData` preserves their unsent draft pins instead of clobbering them with `committed_start`.
2. **One-time viewport framing (`fittedRouteId`):** `map.fitBounds([start, destination])` runs **once** when `route_id` changes — never during playback, prediction selection, or race completion — so the user's manual zoom and pan are respected.
3. **Explicit reset (`clear_nonce`):** Only an incremented `clear_nonce` from Python wipes both draft and committed state in JS.
4. **No duplicate triggers:** `startedSentRoundId` and `completedSentRoundId` guarantee that `race_started` and `race_completed` each fire at most once per `round_id`, and `jumpToFinish()` emits only `race_completed` (since Python's `finish_round()` already locks the round).

---

## 5. How the Native Streamlit Layer (`main.py`) Coordinates Everything

Inside [`src/app/main.py`](../src/app/main.py):

1. **Right-before-Left column ordering** ([`main.py:694-914`](../src/app/main.py#L694-L914)):
   - Even though `left` renders on the left side of the screen and `right` on the right, Python populates `with right:` **first** so Game Mode inputs (`prediction_{rid}`, `guess_{rid}`) determine `can_play`, `lock_reason`, and `needs_lock` *before* `with left:` builds `race_payload` and passes it to `route_map()`.
2. **Callback-driven state transitions** ([`main.py:434-487`](../src/app/main.py#L434-L487)):
   - `handle_find_route()` validates incoming coordinates server-side (`parse_coord_pair`), loads the cached graph, snaps both endpoints, executes `run_real()`, and stores pre-sampled dots + serialized paths directly on `ss["race_data"]`.
   - `handle_algorithm_change()` detects when the user switches the sidebar dropdown (e.g., from `Dijkstra` to `Compare Both` or `A*`) while a route is already active and automatically runs any missing algorithm without blinking the map.
3. **Spoiler-free metric reveal & ECharts comparison** ([`main.py:921-1039`](../src/app/main.py#L921-L1039)):
   - Until `ss["race_finished"]` becomes `True`, `Distance` and `Time` display `"—"` and the chart stays hidden so **Beat the algorithm** isn't spoiled.
   - Once `race_completed` fires, both `algo_card()` panels reveal distance, runtime, and visited count, `st.echarts_chart` renders a theme-aware horizontal bar chart from a pandas DataFrame in `dataset.source` with a descriptive `alt=` summary, and the verification badges (`Costs match`, `A* visited ≤ Dijkstra`) appear.

---

## 6. Complete Comparison: Old Version vs. New Version

| Dimension | Old Version (`st_folium` + `time.sleep`/`st.rerun`) | New Version (CCv2 Persistent Leaflet + `rAF` Canvas) |
| --- | --- | --- |
| **Component technology** | `streamlit-folium` (legacy v1 third-party component inside an `<iframe>`) | Native `st.components.v2.component` mounted directly in DOM (no `<iframe>`) |
| **Map lifecycle** | `build_map()` regenerated full HTML on every click, route, and step → iframe torn down & rebuilt repeatedly | Single `L.map` persisted in a `WeakMap` for the entire session; never destroyed on reruns |
| **Click 1 (Start) & Click 2 (Destination)** | Each click sent `last_clicked` to Python, triggering 2 reruns (`st_folium` + `st.rerun()`) + **2 map blinks** | Cached 100% in browser JS; instant SVG markers + dashed preview with **0 reruns and 0 blinks** |
| **Map movement vs. marking** | Left-click shared by dragging and clicking; touchpad two-finger swipe triggered zoom | Dedicated left-click marking; right-click drag, two-finger touchpad swipe, Space + drag, and touchscreen drag for panning |
| **Pressing "Find route"** | Full rerun + iframe rebuild (**1 map blink**) | **1 Python rerun, 0 map blinks**; smooth `fitBounds` on existing tiles |
| **Search playback driver** | Server-side blocking `time.sleep(...)` + `st.rerun()` loop (20 full page reruns, explicitly discouraged by Streamlit) | Client-side `requestAnimationFrame` continuous loop (**0 Python reruns during playback, 0 blinks**) |
| **Total map blinks per route** | **23+ full map reloads/blinks** | **0 map blinks** |
| **Dot rendering complexity** | Re-serialized & recreated up to 1,200 `folium.CircleMarker` objects from scratch on every frame (`O(F × N)`) | Pre-sampled once; monotonically appends **only new delta dots** onto dedicated `L.canvas()` panes (`O(N)` total) |
| **Dot stability bug** | Stride depended on `len(coords[:shown])`, causing dots to shift positions between frames | Fixed stride pre-computed once with original 1-based indices (`[lat, lon, orig_idx]`); dots never shift |
| **Layer z-ordering** | Dependent on insertion order; dynamic updates could obscure A\* | Explicit Leaflet panes (`410` Dijkstra dots < `420` A\* dots < `430` Dijkstra path < `440` A\* path) |
| **External frontend CDN payload** | 5 libraries (Leaflet, jQuery, Bootstrap, FontAwesome, AwesomeMarkers) reloaded per iframe rebuild | **1 library** (Leaflet 1.9.4) loaded **once per tab** + inline SVG pin icons |
| **Single-algorithm mode (`Dijkstra` / `A*`)** | Jumped directly to final result with no gradual visualization | Full gradual playback (`Auto play`, `Next step`, `Finish`, `Restart`, speed control) |
| **Playback speed & pause** | Server-throttled (`Fast: 0.01s` bottlenecked by rerun latency) | True 60fps browser playback (`Fast`, `Normal`, `Slow`) + instant pause/resume/speed switching |
| **Charting & widgets** | `st.bar_chart`, `st.radio(..., horizontal=True)`, deprecated `use_container_width=True`, emojis | `st.echarts_chart` (`dataset.source` + `alt=`), `st.segmented_control`, `width="stretch"`, Material Symbols |
| **Theming & accessibility** | Hard-coded Folium iframe styling; no `alt=` on chart | Inherits `--st-*` Light/Dark theme tokens automatically; `aria-live`, `role="progressbar"`, `:focus-visible`, descriptive `alt=` |
| **Launch ergonomics** | Required `PYTHONPATH=.` when run from certain invocations | Self-initializes repo root on `sys.path` so `streamlit run src/app/main.py` always works directly |

### Concrete Timeline Comparison (1 Complete Race)

- **Old version:**
  1. Click Start → Python rerun #1 → `st.rerun()` #2 → **iframe rebuild / blink #1**
  2. Click Destination → Python rerun #3 → `st.rerun()` #4 → **iframe rebuild / blink #2**
  3. Click Find Route → Python rerun #5 → **iframe rebuild / blink #3**
  4. Auto Play steps 1–20 → `time.sleep` + `st.rerun()` × 20 (reruns #6–#25) → **iframe rebuild / blinks #4–#23**
  - **Total: 25 server reruns, 23 full map blinks.**

- **New version:**
  1. Left-click Start → local JS → **0 reruns, 0 blinks**
  2. Left-click Destination → local JS → **0 reruns, 0 blinks**
  3. Click Find Route → 1 callback + render pass (rerun #1) → **0 blinks**
  4. Auto Play (smooth 60fps Canvas stream) → local JS → **0 reruns, 0 blinks** *(+1 tiny non-blinking lock rerun only if in Predict/Beat mode)*
  5. Race finishes → 1 `race_completed` callback + render pass (rerun #2) → **0 blinks**
  - **Total: 2 server reruns (3 in Predict/Beat mode), 0 map blinks.**
