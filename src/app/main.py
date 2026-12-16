"""Avengers Path — Dijkstra vs A* shortest-path visualizer.

Run from the repo root:
    streamlit run src/app/main.py
"""

from __future__ import annotations

import math
import os
import random
import sys
from pathlib import Path
from typing import Any
from urllib.parse import quote

import pandas as pd
import streamlit as st

_REPO_ROOT = str(Path(__file__).resolve().parents[2])
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from src.app.map_component import (
    build_graph_topology,
    map_nodes_to_indices,
    route_map,
)
from src.data.graph import load_graph, snap

# ==========================================
# 1. Page configuration
# ==========================================

st.set_page_config(
    page_title="Avengers Path — Dijkstra vs A*",
    page_icon=":material/map:",
    layout="wide",
)


# ==========================================
# 2. Constants
# ==========================================

RACE_MODE = "Algorithm race"
PREDICT_MODE = "Predict the winner"
BEAT_MODE = "Beat the algorithm"

DIJ_COLOR = "#f4665c"  # coral-red (Dijkstra)
AST_COLOR = "#38bdf8"  # electric sky-blue (A*)
FAYOUM_CENTER = (29.3084, 30.8428)
ROUTE_MAP_KEY = "route_map"


# ==========================================
# 3. Graph + session state
# ==========================================


@st.cache_resource(show_spinner="Loading road network…")
def get_graph():
    return load_graph()


@st.cache_resource(show_spinner="Preparing road network graph…")
def get_graph_topology() -> tuple[dict[str, Any], dict[int, int]]:
    return build_graph_topology(get_graph())


def get_dark_tile_url() -> str | None:
    """Build the CARTO Dark Matter tile URL when CARTO_API_KEY or st.secrets is set."""
    base = "https://{s}.basemaps.cartocdn.com/dark_all/{z}/{x}/{y}{r}.png"
    api_key = os.environ.get("CARTO_API_KEY", "").strip()
    if not api_key:
        try:
            api_key = str(st.secrets.get("carto_api_key", "")).strip()
        except Exception:
            api_key = ""
    if api_key:
        return f"{base}?key={quote(api_key, safe='')}"
    return None


DEFAULTS: dict[str, Any] = {
    "algorithm": "Compare Both",
    "start": None,
    "destination": None,
    "source_node": None,
    "target_node": None,
    "race_data": None,  # {"dijkstra": view, "astar": view, "is_demo": bool}
    "route_id": 0,
    "round_id": 0,
    "clear_nonce": 0,
    "race_started": False,
    "race_locked": False,
    "race_finished": False,
    "round_scored": False,
    "route_error": None,
    "route_notice": None,
    "score": 0,
    "rounds_played": 0,
    "best_accuracy": 0,
    "active_game": RACE_MODE,
    "welcomed": False,
}
for key, value in DEFAULTS.items():
    st.session_state.setdefault(key, value)

ss = st.session_state


# ==========================================
# 4. Result views (same shape for demo and real)
# ==========================================


def view_from_result(res, node_to_idx: dict[int, int]) -> dict[str, Any]:
    """RunResult -> UI view. REAL data."""
    return {
        "name": res.name,
        "visited_coords": list(res.visited_coords),
        "path_coords": list(res.path_coords),
        "visited_idx": map_nodes_to_indices(res.visited, node_to_idx),
        "path_idx": map_nodes_to_indices(res.path, node_to_idx),
        "cost_m": res.cost_m,
        "elapsed_ms": res.elapsed_ms,
        "found": res.found,
        "visited_count": res.visited_count,
        "real": True,
        "selected": True,
    }


def view_from_demo(name: str, visited, path) -> dict[str, Any]:
    """Synthetic view. NOT real algorithm output."""
    visited_list = list(visited)
    path_list = list(path)
    return {
        "name": name,
        "visited_coords": visited_list,
        "path_coords": path_list,
        "visited_idx": [],
        "path_idx": [],
        "cost_m": None,
        "elapsed_ms": None,
        "found": True,
        "visited_count": len(visited_list),
        "real": False,
        "selected": True,
    }


def empty_real_view(name: str) -> dict[str, Any]:
    return {
        "name": name,
        "visited_coords": [],
        "path_coords": [],
        "visited_idx": [],
        "path_idx": [],
        "cost_m": None,
        "elapsed_ms": None,
        "found": False,
        "visited_count": 0,
        "real": True,
        "selected": False,
    }


def generate_demo_data(
    start: tuple[float, float], destination: tuple[float, float]
) -> dict[str, Any]:
    """Illustrative points for the race. NOT real road-network search results."""
    rng = random.Random(f"{start}-{destination}")
    s_lat, s_lon = start
    e_lat, e_lon = destination
    cos_lat = math.cos(math.radians(s_lat))
    d_lat, d_lon = e_lat - s_lat, e_lon - s_lon
    length = math.hypot(d_lat, d_lon * cos_lat) or 1e-6
    ux, uy = d_lat / length, (d_lon * cos_lat) / length
    px, py = -uy, ux

    def offset(
        base: tuple[float, float], north: float, east: float
    ) -> tuple[float, float]:
        return (base[0] + north, base[1] + east / cos_lat)

    dijkstra_pts = []
    for i in range(30):
        t = (i + 1) / 30
        radius = length * 0.9 * math.sqrt(t)
        angle = i * 2.399963 + rng.uniform(-0.2, 0.2)
        dijkstra_pts.append(
            offset(start, radius * math.cos(angle), radius * math.sin(angle))
        )

    astar_pts = []
    for i in range(12):
        t = (i + 1) / 13
        lateral = rng.uniform(-0.06, 0.06) * length
        astar_pts.append(
            offset(
                start,
                t * length * ux + lateral * px,
                t * length * uy + lateral * py,
            )
        )

    def make_path(amplitude: float, sign: float) -> list[tuple[float, float]]:
        pts = [start]
        for i in range(1, 6):
            t = i / 6
            bend = amplitude * length * (sign if i % 2 == 0 else -sign)
            pts.append(
                offset(
                    start,
                    t * length * ux + bend * px,
                    t * length * uy + bend * py,
                )
            )
        pts.append(destination)
        return pts

    return {
        "dijkstra": view_from_demo("Dijkstra", dijkstra_pts, make_path(0.05, 1)),
        "astar": view_from_demo("A*", astar_pts, make_path(0.035, -1)),
        "is_demo": True,
    }


# ==========================================
# 5. Real algorithms (teammates' code)
# ==========================================


def load_algorithms():
    found, errors = {}, {}
    try:
        from src.algorithms.Dijkstra import dijkstra

        found["Dijkstra"] = dijkstra
    except ImportError as exc:
        errors["Dijkstra"] = str(exc)
    try:
        from src.algorithms.Astar import astar

        found["A*"] = astar
    except ImportError as exc:
        errors["A*"] = str(exc)
    return found, errors


def run_real(
    graph,
    source: int,
    target: int,
    selected_algorithm: str,
    node_to_idx: dict[int, int],
):
    algos, import_errors = load_algorithms()
    required = (
        ("Dijkstra", "A*")
        if selected_algorithm == "Compare Both"
        else (selected_algorithm,)
    )
    missing = [n for n in required if n not in algos]

    if missing:
        details = "; ".join(
            f"{n}: {import_errors[n]}" for n in missing if n in import_errors
        )
        message = f"{' and '.join(missing)} not available yet."
        if details:
            message += f" Import details: {details}"
        return None, message

    data = {
        "dijkstra": empty_real_view("Dijkstra"),
        "astar": empty_real_view("A*"),
        "is_demo": False,
    }
    try:
        from src.algorithms.interface import run_algorithm

        if "Dijkstra" in required:
            data["dijkstra"] = view_from_result(
                run_algorithm("Dijkstra", algos["Dijkstra"], graph, source, target),
                node_to_idx,
            )
        if "A*" in required:
            data["astar"] = view_from_result(
                run_algorithm("A*", algos["A*"], graph, source, target),
                node_to_idx,
            )
    except Exception as exc:
        return None, f"Algorithm error: {type(exc).__name__}: {exc}"
    return data, None


# ==========================================
# 6. Race & formatting helpers
# ==========================================


def counts(data: dict[str, Any]) -> tuple[int, int]:
    return data["dijkstra"]["visited_count"], data["astar"]["visited_count"]


def get_winner(data: dict[str, Any]) -> str:
    n_d, n_a = counts(data)
    if n_a < n_d:
        return "A*"
    if n_d < n_a:
        return "Dijkstra"
    return "Tie"


def fmt_distance(m: float | None) -> str:
    if m is None or not math.isfinite(m):
        return "—"
    return f"{m / 1000:.2f} km" if m >= 1000 else f"{m:.0f} m"


def fmt_time(ms: float | None) -> str:
    return "—" if ms is None else f"{ms:.1f} ms"


def accuracy_pct(guess: float, optimal: float | None) -> float:
    if not optimal or not math.isfinite(optimal):
        return 0.0
    return max(0.0, 100.0 - abs(guess - optimal) / optimal * 100.0)


def parse_coord_pair(raw: Any) -> tuple[float, float] | None:
    """Validate a [lat, lon] pair sent from the frontend."""
    if not isinstance(raw, (list, tuple)) or len(raw) != 2:
        return None
    try:
        lat, lon = float(raw[0]), float(raw[1])
    except (TypeError, ValueError):
        return None
    if not (math.isfinite(lat) and math.isfinite(lon)):
        return None
    if not (-90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0):
        return None
    return (lat, lon)


# ==========================================
# 7. State transitions & CCv2 callbacks
# ==========================================


def reset_simulation() -> None:
    ss["race_data"] = None
    ss["race_started"] = False
    ss["race_locked"] = False
    ss["race_finished"] = False
    ss["round_scored"] = False
    ss["round_id"] += 1


def reset_points() -> None:
    ss["start"] = None
    ss["destination"] = None
    ss["source_node"] = None
    ss["target_node"] = None
    ss["route_error"] = None
    ss["route_notice"] = None
    ss["clear_nonce"] += 1
    reset_simulation()


def restart_race() -> None:
    ss["race_locked"] = False
    ss["race_finished"] = False
    ss["round_scored"] = False
    ss["round_id"] += 1


def finish_round() -> None:
    ss["race_finished"] = True
    ss["race_locked"] = True
    if ss["round_scored"]:
        return

    rid = ss["round_id"]
    mode = ss.get("active_game")
    data = ss["race_data"]
    compare_active = ss.get("algorithm", "Compare Both") == "Compare Both"

    if compare_active and data:
        if mode == PREDICT_MODE and ss.get(f"prediction_{rid}"):
            ss["rounds_played"] += 1
            if ss[f"prediction_{rid}"] == get_winner(data):
                ss["score"] += 1
        elif mode == BEAT_MODE and not data["is_demo"]:
            acc = accuracy_pct(
                float(ss.get(f"guess_{rid}") or 0), data["dijkstra"]["cost_m"]
            )
            ss["best_accuracy"] = max(ss["best_accuracy"], round(acc))

    ss["round_scored"] = True


def compute_route(
    start: tuple[float, float],
    destination: tuple[float, float],
    selected_algorithm: str,
) -> None:
    """Snap coordinates, run selected algorithm(s), and stage race payload."""
    ss["route_error"] = None
    ss["route_notice"] = None

    if start == destination:
        ss["route_error"] = "Choose two different locations for start and destination."
        return

    try:
        graph = get_graph()
        _, node_to_idx = get_graph_topology()
        source = snap(graph, *start)
        target = snap(graph, *destination)
        data, error = run_real(graph, source, target, selected_algorithm, node_to_idx)
    except Exception as exc:
        ss["route_error"] = (
            f"Could not load or process the road network: {type(exc).__name__}: {exc}"
        )
        return

    if error or data is None:
        ss["route_error"] = error or "Could not compute route."
        return

    ss["start"] = start
    ss["destination"] = destination
    ss["source_node"] = source
    ss["target_node"] = target
    ss["race_data"] = data
    ss["route_id"] += 1
    ss["round_id"] += 1
    ss["race_started"] = True
    ss["race_locked"] = False
    ss["race_finished"] = False
    ss["round_scored"] = False

    show_d = selected_algorithm in ("Compare Both", "Dijkstra")
    show_a = selected_algorithm in ("Compare Both", "A*")
    views = ([data["dijkstra"]] if show_d else []) + ([data["astar"]] if show_a else [])
    if views and not any(v["found"] for v in views):
        ss["route_notice"] = (
            "warning",
            "No road route found between the snapped nodes.",
        )
    else:
        ss["route_notice"] = (
            "success",
            "Route computed successfully , \n Press Auto play or Next step under the map.",
        )


def handle_find_route() -> None:
    comp = ss.get(ROUTE_MAP_KEY)
    payload = comp.get("find_route") if comp else None
    if not isinstance(payload, dict):
        return
    start = parse_coord_pair(payload.get("start"))
    destination = parse_coord_pair(payload.get("destination"))
    if start is None or destination is None:
        ss["route_error"] = (
            "Select both a valid start point and destination on the map."
        )
        return
    compute_route(start, destination, ss.get("algorithm", "Compare Both"))


def handle_clear_route() -> None:
    comp = ss.get(ROUTE_MAP_KEY)
    if comp and comp.get("clear_route") is not None:
        reset_points()


def handle_race_started() -> None:
    comp = ss.get(ROUTE_MAP_KEY)
    payload = comp.get("race_started") if comp else None
    if isinstance(payload, dict) and payload.get("round_id") == ss["round_id"]:
        ss["race_locked"] = True


def handle_race_completed() -> None:
    comp = ss.get(ROUTE_MAP_KEY)
    payload = comp.get("race_completed") if comp else None
    if isinstance(payload, dict) and payload.get("round_id") == ss["round_id"]:
        finish_round()


def handle_race_restarted() -> None:
    comp = ss.get(ROUTE_MAP_KEY)
    payload = comp.get("race_restarted") if comp else None
    if isinstance(payload, dict) and payload.get("round_id") == ss["round_id"]:
        restart_race()


def handle_algorithm_change() -> None:
    """Recompute automatically if the user switches to an algorithm not yet run."""
    data = ss.get("race_data")
    if not (data and ss.get("start") and ss.get("destination")):
        return
    selected_algorithm = ss.get("algorithm", "Compare Both")
    needs_d = selected_algorithm in ("Compare Both", "Dijkstra")
    needs_a = selected_algorithm in ("Compare Both", "A*")
    missing_d = needs_d and not data["dijkstra"].get("selected", False)
    missing_a = needs_a and not data["astar"].get("selected", False)
    if missing_d or missing_a:
        compute_route(ss["start"], ss["destination"], selected_algorithm)


def build_race_payload(
    data: dict[str, Any],
    *,
    algorithm: str,
    compare: bool,
    show_d: bool,
    show_a: bool,
    unlocked: bool,
    lock_reason: str,
    needs_lock: bool,
) -> dict[str, Any]:
    """Build JSON payload consumed by the persistent CCv2 Leaflet component."""
    view_d = data["dijkstra"]
    view_a = data["astar"]
    return {
        "route_id": ss["route_id"],
        "round_id": ss["round_id"],
        "algorithm": algorithm,
        "compare": compare,
        "show_d": show_d,
        "show_a": show_a,
        "unlocked": unlocked,
        "lock_reason": lock_reason,
        "needs_lock": needs_lock,
        "completed": ss["race_finished"],
        "dijkstra": {
            "total": view_d["visited_count"],
            "visited_idx": view_d.get("visited_idx", []),
            "path_idx": view_d.get("path_idx", []),
            "found": view_d["found"],
        },
        "astar": {
            "total": view_a["visited_count"],
            "visited_idx": view_a.get("visited_idx", []),
            "path_idx": view_a.get("path_idx", []),
            "found": view_a["found"],
        },
    }


# ==========================================
# 8. Native UI pieces
# ==========================================


def location_box(
    title: str, icon: str, coords: tuple[float, float] | None, node_id: int | None
) -> None:
    with st.container(border=True):
        st.markdown(f"{icon} **{title}**")
        if coords is not None:
            st.caption(f"{coords[0]:.6f}, {coords[1]:.6f}")
            if node_id is not None:
                st.caption(f"Snapped node: `{node_id}`")
        else:
            st.caption("Pick on the map, then press Find route")


def algo_card(
    name: str,
    color_label: str,
    view: dict[str, Any] | None,
    *,
    revealed: bool,
    is_winner: bool,
) -> None:
    """Comparison card. Distance and time reveal once playback finishes."""
    with st.container(border=True, height="stretch"):
        header = f"{color_label} {name}"
        if is_winner:
            header += " :material/emoji_events:"
        st.subheader(header)

        selected = bool(view) and view.get("selected", True)

        if not selected:
            distance = elapsed = "—"
            visited_label = "Not run"
        elif view and view["real"] and revealed:
            distance = fmt_distance(view["cost_m"]) if view["found"] else "No route"
            elapsed = fmt_time(view["elapsed_ms"])
            visited_label = f"{view['visited_count']:,} nodes"
        elif view and not view["real"] and revealed:
            distance = elapsed = "—"
            visited_label = f"{view['visited_count']:,} nodes"
        else:
            distance = elapsed = "—"
            visited_label = "Pending playback"

        c1, c2, c3 = st.columns(3)
        with c1:
            st.caption("Distance")
            st.markdown(f"**{distance}**")
        with c2:
            st.caption("Time")
            st.markdown(f"**{elapsed}**")
        with c3:
            st.caption("Visited")
            st.markdown(f"**{visited_label}**")

        if selected and not revealed:
            st.caption(
                "Press Auto play or Finish under the map to reveal final metrics."
            )
        elif selected and view and not view["real"]:
            st.caption("Distance and time appear in real mode only.")
        elif not selected:
            st.caption("This algorithm was not selected, so it was not executed.")


# ==========================================
# 9. Welcome dialog (once per session)
# ==========================================


@st.dialog("Welcome to Avengers Path")
def welcome_dialog() -> None:
    st.write(
        "Avengers Path finds shortest routes on a real OpenStreetMap street network "
        "and **compares Dijkstra and A\\*** side by side."
    )
    st.markdown(
        "**How to use**\n"
        "1. **Left-click** the map to set the **Start point** (cached locally without reloading).\n"
        "2. **Left-click** again to set the **Destination**.\n"
        "3. **Right-click drag**, **two-finger touchpad swipe**, or **Space + drag** to move the map (pinch or scroll to zoom).\n"
        "4. Press **Find route** above the map, then use **Auto play**, **Next step**, or **Finish** below."
    )
    if st.button(
        "Start exploring", type="primary", icon=":material/explore:", width="stretch"
    ):
        st.rerun()


if not ss["welcomed"]:
    ss["welcomed"] = True
    welcome_dialog()


# ==========================================
# 10. Sidebar
# ==========================================

with st.sidebar:
    st.title("Avengers Path")
    st.caption("Dijkstra vs A* pathfinding")
    st.divider()

    st.subheader("Route settings")
    algorithm = st.selectbox(
        "Pathfinding algorithm",
        ["Compare Both", "Dijkstra", "A*"],
        key="algorithm",
        on_change=handle_algorithm_change,
    )

    # st.divider()
    # st.subheader("Visualization mode")
    demo_mode = False
    # st.success("Real algorithm mode", icon=":material/check_circle:")

    st.divider()
    st.subheader("Instructions")
    st.markdown(
        "1. **Left-click** the map: Start point.\n"
        "2. **Left-click** again: Destination.\n"
        "3. **Move map:** right-click drag, two-finger touchpad swipe, or Space + drag.\n"
        "4. Press **Find route**, then play or step through the search."
    )
    st.caption("Theme: use the menu → Settings.")

compare = algorithm == "Compare Both"
show_d = algorithm in ("Compare Both", "Dijkstra")
show_a = algorithm in ("Compare Both", "A*")


# ==========================================
# 11. Header
# ==========================================

st.title("Avengers Path")
st.write(
    "Find and compare the shortest routes using **Dijkstra** and **A\\*** "
    "on a real OpenStreetMap road network."
)
with st.container(horizontal=True):
    # st.badge("Real algorithms", icon=":material/check_circle:", color="green")
    st.badge(algorithm, icon=":material/route:", color="gray")


def is_race_visible() -> bool:
    data = ss["race_data"]
    return bool(ss["race_started"] and data and data["is_demo"] == demo_mode)


race_visible = is_race_visible()


# ==========================================
# 12. Main layout: map (left) + controls (right)
# ==========================================
# Render the right column first so Game Mode inputs determine whether playback is
# unlocked before the persistent map component receives its updated data prop.

left, right = st.columns([2, 1], gap="large")

can_play = True
lock_reason = ""
needs_lock = False

with right:

    # ---------- Mission Control ----------
    with st.container(border=True):
        st.subheader(":material/explore: Mission control")
        st.caption("Pick two points on the map, then press Find route to compute.")

        location_box(
            "Start point", ":material/play_circle:", ss["start"], ss["source_node"]
        )
        location_box(
            "Destination", ":material/flag:", ss["destination"], ss["target_node"]
        )

        if ss["route_error"]:
            st.error(ss["route_error"], icon=":material/error:")
        elif ss["route_notice"]:
            level, msg = ss["route_notice"]
            if level == "warning":
                st.warning(msg, icon=":material/warning:")
            else:
                st.success(msg, icon=":material/check_circle:")
        else:
            st.info(
                "Click Start and Destination on the map, then press **Find route**.",
                icon=":material/touch_app:",
            )

        st.button(
            "Clear route",
            icon=":material/close:",
            width="stretch",
            disabled=ss["start"] is None and ss["race_data"] is None,
            on_click=reset_points,
        )

    # ---------- Game Mode ----------
    with st.container(border=True):
        st.subheader(":material/sports_esports: Game mode")
        st.caption("Race Dijkstra against A* smoothly without reloading the map.")

        active = ss.get("active_game", RACE_MODE)
        if active == PREDICT_MODE:
            st.badge(
                f"Score {ss['score']} / {ss['rounds_played']}",
                icon=":material/emoji_events:",
                color="violet",
            )
        elif active == BEAT_MODE and ss["best_accuracy"]:
            st.badge(
                f"Best {ss['best_accuracy']}%",
                icon=":material/target:",
                color="violet",
            )

        if not race_visible:
            st.info(
                "Select two locations on the map, then click **Find route** to start.",
                icon=":material/info:",
            )

        elif not compare:
            st.info(
                "Select **Compare Both** in the sidebar to play race games. "
                "You can still play, step, or finish the selected algorithm under the map.",
                icon=":material/info:",
            )

        else:
            data = ss["race_data"]
            is_demo = data["is_demo"]
            n_d, n_a = counts(data)

            modes = [RACE_MODE, PREDICT_MODE] + ([] if is_demo else [BEAT_MODE])
            game_mode = st.segmented_control(
                "Game mode",
                modes,
                default=modes[0],
                required=True,
                key=f"game_mode_{'demo' if is_demo else 'real'}",
                label_visibility="collapsed",
                disabled=ss["race_locked"] and not ss["race_finished"],
            )
            ss["active_game"] = game_mode or RACE_MODE

            rid = ss["round_id"]
            prediction: str | None = None
            guess: float = 0.0
            inputs_locked = ss["race_locked"] or ss["race_finished"]

            if ss["active_game"] == PREDICT_MODE:
                needs_lock = True
                prediction = st.segmented_control(
                    "Who will visit fewer nodes?",
                    ["Dijkstra", "A*", "Tie"],
                    key=f"prediction_{rid}",
                    disabled=inputs_locked,
                )
                if prediction is None:
                    can_play = False
                    lock_reason = (
                        "Make your prediction in Game mode to unlock playback."
                    )
                    st.info(
                        (
                            lock_reason
                            if not inputs_locked
                            else "Press Restart to play a new prediction round."
                        ),
                        icon=":material/psychology:",
                    )

            elif ss["active_game"] == BEAT_MODE:
                needs_lock = True
                guess = float(
                    st.number_input(
                        "Guess the shortest distance (meters)",
                        min_value=0,
                        step=100,
                        key=f"guess_{rid}",
                        disabled=inputs_locked,
                    )
                )
                if not guess:
                    can_play = False
                    lock_reason = (
                        "Enter your distance guess in Game mode to unlock playback."
                    )
                    st.info(
                        (
                            lock_reason
                            if not inputs_locked
                            else "Press Restart to play a new round."
                        ),
                        icon=":material/straighten:",
                    )

            if ss["race_finished"]:
                winner = get_winner(data)
                winner_title = (
                    "It's a tie!" if winner == "Tie" else f"{winner} wins the race!"
                )
                st.success(
                    f"**{winner_title}**  \nDijkstra visited {n_d:,} nodes, A\\* visited {n_a:,} nodes.",
                    icon=":material/emoji_events:",
                )

                if ss["active_game"] == PREDICT_MODE and prediction:
                    if prediction == winner:
                        st.success(
                            f"Correct! You predicted {prediction}. +1 point",
                            icon=":material/check_circle:",
                        )
                    else:
                        st.error(
                            f"You predicted {prediction}. Better luck next round!",
                            icon=":material/cancel:",
                        )

                if ss["active_game"] == BEAT_MODE and guess and not is_demo:
                    optimal = data["dijkstra"]["cost_m"]
                    acc = accuracy_pct(guess, optimal)
                    msg = (
                        f"Optimal: {fmt_distance(optimal)}, your guess: "
                        f"{fmt_distance(guess)} → {acc:.0f}% accurate"
                    )
                    if acc >= 80:
                        st.success(msg, icon=":material/target:")
                    else:
                        st.error(msg, icon=":material/target:")

                st.button(
                    "Play new round",
                    icon=":material/replay:",
                    width="stretch",
                    on_click=restart_race,
                )
            elif can_play:
                st.caption(
                    "Use Auto play, Next step, or Finish beneath the map to run the race."
                )

with left:
    with st.container(border=True):
        st.subheader(":material/map: Route map")

        race_payload = (
            build_race_payload(
                ss["race_data"],
                algorithm=algorithm,
                compare=compare,
                show_d=show_d,
                show_a=show_a,
                unlocked=can_play,
                lock_reason=lock_reason,
                needs_lock=needs_lock,
            )
            if race_visible
            else None
        )

        topology_payload, _ = get_graph_topology()

        route_map(
            center=FAYOUM_CENTER,
            zoom=14,
            topology=topology_payload,
            dark_tile_url=get_dark_tile_url(),
            committed_start=ss["start"],
            committed_destination=ss["destination"],
            clear_nonce=ss["clear_nonce"],
            race_payload=race_payload,
            key=ROUTE_MAP_KEY,
            on_find_route_change=handle_find_route,
            on_clear_route_change=handle_clear_route,
            on_race_started_change=handle_race_started,
            on_race_completed_change=handle_race_completed,
            on_race_restarted_change=handle_race_restarted,
        )


# ==========================================
# 13. Algorithm comparison
# ==========================================

st.header("Algorithm comparison")
st.caption("Side-by-side results for Dijkstra and A*.")

cmp_data = ss["race_data"] if race_visible else None
view_d = cmp_data["dijkstra"] if cmp_data else None
view_a = cmp_data["astar"] if cmp_data else None
revealed = bool(cmp_data and ss["race_finished"])
cmp_winner = get_winner(cmp_data) if (revealed and compare and cmp_data) else None

k1, k2, k3 = st.columns([1, 1, 1.4], gap="large")

with k1:
    algo_card(
        "Dijkstra",
        ":red[:material/radio_button_checked:]",
        view_d,
        revealed=revealed,
        is_winner=cmp_winner == "Dijkstra",
    )
with k2:
    algo_card(
        "A*",
        ":blue[:material/radio_button_checked:]",
        view_a,
        revealed=revealed,
        is_winner=cmp_winner == "A*",
    )

with k3:
    with st.container(border=True, height="stretch"):
        if not cmp_data:
            st.info(
                "Run a route to see the performance chart.", icon=":material/bar_chart:"
            )
        elif not revealed:
            st.info(
                "Play the search or click **Finish** under the map to reveal the visited-nodes chart.",
                icon=":material/bar_chart:",
            )
        else:
            st.subheader("Visited nodes")
            chart_rows: list[dict[str, Any]] = []
            bar_colors: list[str] = []
            if view_d and view_d.get("selected", True):
                chart_rows.append(
                    {"Algorithm": "Dijkstra", "Visited": view_d["visited_count"]}
                )
                bar_colors.append(DIJ_COLOR)
            if view_a and view_a.get("selected", True):
                chart_rows.append(
                    {"Algorithm": "A*", "Visited": view_a["visited_count"]}
                )
                bar_colors.append(AST_COLOR)

            if chart_rows:
                chart_df = pd.DataFrame(chart_rows)
                summary_parts = [
                    f"{r['Algorithm']} visited {r['Visited']:,} nodes"
                    for r in chart_rows
                ]
                alt_text = "Visited nodes comparison: " + "; ".join(summary_parts)

                st.echarts_chart(
                    {
                        "color": bar_colors,
                        "tooltip": {
                            "trigger": "axis",
                            "axisPointer": {"type": "shadow"},
                            "valueFormatter": "%,d nodes",
                        },
                        "dataset": {"source": chart_df},
                        "grid": {"left": 78, "right": 48, "top": 14, "bottom": 28},
                        "xAxis": {"type": "value"},
                        "yAxis": {"type": "category", "inverse": True},
                        "series": [
                            {
                                "type": "bar",
                                "colorBy": "data",
                                "encode": {"x": "Visited", "y": "Algorithm"},
                                "label": {"show": True, "position": "right"},
                                "barMaxWidth": 30,
                            }
                        ],
                    },
                    height=165,
                    key="visited_nodes_chart",
                    alt=alt_text,
                )
            else:
                st.info("No algorithm results are available to chart.")

            if compare and view_d and view_a and view_d["found"] and view_a["found"]:
                costs_match = math.isclose(
                    view_d["cost_m"],
                    view_a["cost_m"],
                    rel_tol=1e-6,
                    abs_tol=1e-6,
                )
                astar_ok = view_a["visited_count"] <= view_d["visited_count"]
                with st.container(horizontal=True):
                    st.badge(
                        "Costs match",
                        icon=(
                            ":material/check_circle:"
                            if costs_match
                            else ":material/warning:"
                        ),
                        color="green" if costs_match else "orange",
                    )
                    st.badge(
                        "A* visited ≤ Dijkstra",
                        icon=(
                            ":material/check_circle:"
                            if astar_ok
                            else ":material/warning:"
                        ),
                        color="green" if astar_ok else "orange",
                    )


# ==========================================
# 14. Footer
# ==========================================

st.divider()
st.caption("Avengers Path | GPS Pathfinding Project | Dijkstra vs A*")
