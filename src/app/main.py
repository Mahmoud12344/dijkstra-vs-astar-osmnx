"""Avengers Path — Dijkstra vs A* (pure Streamlit, no custom CSS / HTML).

Run from the repo root:
    streamlit run src/app/main.py
"""
import math
import random
import time

import folium
import pandas as pd
import streamlit as st
from streamlit_folium import st_folium

from src.data.graph import load_graph, snap


# ==========================================
# 1. Page configuration
# ==========================================

st.set_page_config(page_title="Avengers Path", page_icon="🗺️", layout="wide")


# ==========================================
# 2. Constants
# ==========================================

RACE_MODE = "🏁 Algorithm Race"
PREDICT_MODE = "🔮 Predict the Winner"
BEAT_MODE = "🎯 Beat the Algorithm"

SPEED_DELAY = {"Fast": 0.05, "Normal": 0.3, "Slow": 1.0}
FRAMES = 40          # max animation steps for the race
MAX_DOTS = 1500      # max visited dots drawn per algorithm

DIJ_COLOR = "#e0605a"   # red  (Dijkstra)
AST_COLOR = "#4a86e8"   # blue (A*)
DIJ_DARK = "#9c2f2a"
AST_DARK = "#2a57a6"
FAYOUM_CENTER = [29.3084, 30.8428]


# ==========================================
# 3. Graph + session state
# ==========================================

@st.cache_resource(show_spinner="Loading road network…")
def get_graph():
    return load_graph()


DEFAULTS = {
    "start": None,
    "destination": None,
    "last_processed_click": None,
    "source_node": None,
    "target_node": None,
    "race_data": None,          # {"dijkstra": view, "astar": view, "is_demo": bool}
    "race_step": 0,
    "race_started": False,
    "race_finished": False,
    "autoplay": False,
    "round_id": 0,
    "round_scored": False,
    "score": 0,
    "rounds_played": 0,
    "best_accuracy": 0,
    "active_game": RACE_MODE,
    "map_version": 0,
    "welcomed": False,
}
for key, value in DEFAULTS.items():
    st.session_state.setdefault(key, value)

ss = st.session_state


# ==========================================
# 4. Result views (same shape for demo and real)
# ==========================================

def view_from_result(res):
    """RunResult -> UI view. REAL data."""
    return {
        "name": res.name,
        "visited_coords": list(res.visited_coords),
        "path_coords": list(res.path_coords),
        "cost_m": res.cost_m,
        "elapsed_ms": res.elapsed_ms,
        "found": res.found,
        "visited_count": res.visited_count,
        "real": True,
        "selected": True,
    }


def view_from_demo(name, visited, path):
    """Synthetic view. NOT real algorithm output."""
    return {
        "name": name,
        "visited_coords": list(visited),
        "path_coords": list(path),
        "cost_m": None,
        "elapsed_ms": None,
        "found": True,
        "visited_count": len(visited),
        "real": False,
        "selected": True,
    }


def empty_real_view(name):
    return {
        "name": name, "visited_coords": [], "path_coords": [], "cost_m": None,
        "elapsed_ms": None, "found": False, "visited_count": 0, "real": True,
        "selected": False,
    }


def generate_demo_data(start, destination):
    """Illustrative points for the race. NOT real road-network search results."""
    rng = random.Random(f"{start}-{destination}")
    s_lat, s_lon = start
    e_lat, e_lon = destination
    cos_lat = math.cos(math.radians(s_lat))
    d_lat, d_lon = e_lat - s_lat, e_lon - s_lon
    length = math.hypot(d_lat, d_lon * cos_lat) or 1e-6
    ux, uy = d_lat / length, (d_lon * cos_lat) / length
    px, py = -uy, ux

    def offset(base, north, east):
        return (base[0] + north, base[1] + east / cos_lat)

    # Dijkstra: grows like a circle around the start
    dijkstra = []
    for i in range(30):
        t = (i + 1) / 30
        radius = length * 0.9 * math.sqrt(t)
        angle = i * 2.399963 + rng.uniform(-0.2, 0.2)
        dijkstra.append(offset(start, radius * math.cos(angle), radius * math.sin(angle)))

    # A*: stays near the corridor toward the destination
    astar = []
    for i in range(12):
        t = (i + 1) / 13
        lateral = rng.uniform(-0.06, 0.06) * length
        astar.append(offset(start, t * length * ux + lateral * px,
                            t * length * uy + lateral * py))

    def make_path(amplitude, sign):
        pts = [start]
        for i in range(1, 6):
            t = i / 6
            bend = amplitude * length * (sign if i % 2 == 0 else -sign)
            pts.append(offset(start, t * length * ux + bend * px,
                              t * length * uy + bend * py))
        pts.append(destination)
        return pts

    return {
        "dijkstra": view_from_demo("Dijkstra", dijkstra, make_path(0.05, 1)),
        "astar": view_from_demo("A*", astar, make_path(0.035, -1)),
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


def run_real(graph, source, target, selected_algorithm):
    algos, import_errors = load_algorithms()
    required = ("Dijkstra", "A*") if selected_algorithm == "Compare Both" else (selected_algorithm,)
    missing = [n for n in required if n not in algos]

    if missing:
        details = "; ".join(f"{n}: {import_errors[n]}" for n in missing if n in import_errors)
        message = f"{' and '.join(missing)} not available yet."
        if details:
            message += f" Import details: {details}"
        return None, message + " Use Demo Mode until the algorithms are ready."

    data = {"dijkstra": empty_real_view("Dijkstra"),
            "astar": empty_real_view("A*"), "is_demo": False}
    try:
        from src.algorithms.interface import run_algorithm
        if "Dijkstra" in required:
            data["dijkstra"] = view_from_result(
                run_algorithm("Dijkstra", algos["Dijkstra"], graph, source, target))
        if "A*" in required:
            data["astar"] = view_from_result(
                run_algorithm("A*", algos["A*"], graph, source, target))
    except Exception as exc:
        return None, f"Algorithm error: {type(exc).__name__}: {exc}"
    return data, None


# ==========================================
# 6. Race helpers
# ==========================================

def counts(data):
    return len(data["dijkstra"]["visited_coords"]), len(data["astar"]["visited_coords"])


def race_geometry(data):
    biggest = max(*counts(data), 1)
    per_step = max(1, math.ceil(biggest / FRAMES))
    return per_step, math.ceil(biggest / per_step)


def race_total(data):
    return race_geometry(data)[1] if data else 0


def shown_counts(data, step):
    per_step, _ = race_geometry(data)
    n_d, n_a = counts(data)
    return min(step * per_step, n_d), min(step * per_step, n_a)


def get_winner(data):
    n_d, n_a = counts(data)
    if n_a < n_d:
        return "A*"
    if n_d < n_a:
        return "Dijkstra"
    return "Tie"


def fmt_distance(m):
    if m is None or not math.isfinite(m):
        return "—"
    return f"{m / 1000:.2f} km" if m >= 1000 else f"{m:.0f} m"


def fmt_time(ms):
    return "—" if ms is None else f"{ms:.1f} ms"


def accuracy_pct(guess, optimal):
    if not optimal or not math.isfinite(optimal):
        return 0.0
    return max(0.0, 100.0 - abs(guess - optimal) / optimal * 100.0)


# ==========================================
# 7. Map builder (Folium only)
# ==========================================

def add_path(m, locations, color, casing, weight, tooltip):
    folium.PolyLine(locations, color=casing, weight=weight + 4, opacity=1).add_to(m)
    folium.PolyLine(locations, color=color, weight=weight, opacity=1, tooltip=tooltip).add_to(m)


def add_visited(m, coords_list, shown, color, radius, label):
    subset = coords_list[:shown]
    stride = max(1, math.ceil(len(subset) / MAX_DOTS))
    for idx in range(0, len(subset), stride):
        folium.CircleMarker(
            location=subset[idx], radius=radius, color=color, weight=1,
            fill=True, fill_color=color, fill_opacity=0.5,
            tooltip=f"{label} - visited #{idx + 1}",
        ).add_to(m)


def build_map(step=0, show_race=False, show_d=True, show_a=True):
    start, destination, data = ss["start"], ss["destination"], ss["race_data"]

    m = folium.Map(location=start or FAYOUM_CENTER, zoom_start=14,
                   control_scale=True, tiles="OpenStreetMap", prefer_canvas=True)

    if start is not None:
        folium.Marker(start, tooltip="Start Point",
                      icon=folium.Icon(color="green", icon="play")).add_to(m)
    if destination is not None:
        folium.Marker(destination, tooltip="Destination",
                      icon=folium.Icon(color="red", icon="flag")).add_to(m)

    if show_race and data:
        suffix = " (demo)" if data["is_demo"] else ""
        shown_d, shown_a = shown_counts(data, step)
        n_d, n_a = counts(data)

        if show_d:
            add_visited(m, data["dijkstra"]["visited_coords"], shown_d, DIJ_COLOR, 5, f"Dijkstra{suffix}")
        if show_a:
            add_visited(m, data["astar"]["visited_coords"], shown_a, AST_COLOR, 4, f"A*{suffix}")

        # Dijkstra is thicker and drawn first, so A* stays visible on top
        if show_d and shown_d >= n_d and data["dijkstra"]["path_coords"]:
            add_path(m, data["dijkstra"]["path_coords"], DIJ_COLOR, DIJ_DARK, 9, f"Dijkstra Path{suffix}")
        if show_a and shown_a >= n_a and data["astar"]["path_coords"]:
            add_path(m, data["astar"]["path_coords"], AST_COLOR, AST_DARK, 4, f"A* Path{suffix}")

    elif start is not None and destination is not None:
        folium.PolyLine([start, destination], color="#8a8a92", weight=3, dash_array="8",
                        tooltip="Direct preview - not a road route").add_to(m)

    if start is not None and destination is not None:
        m.fit_bounds([start, destination], padding=(60, 60))
    return m


# ==========================================
# 8. Reset / game functions
# ==========================================

def reset_simulation():
    ss["race_data"] = None
    ss["race_step"] = 0
    ss["race_started"] = False
    ss["race_finished"] = False
    ss["autoplay"] = False
    ss["round_scored"] = False
    ss["round_id"] += 1


def reset_points():
    ss["start"] = ss["destination"] = ss["last_processed_click"] = None
    ss["source_node"] = ss["target_node"] = None
    ss["map_version"] += 1
    reset_simulation()


def finish_round():
    ss["race_finished"] = True
    ss["autoplay"] = False
    if ss["round_scored"]:
        return

    rid, mode, data = ss["round_id"], ss.get("active_game"), ss["race_data"]

    if mode == PREDICT_MODE and ss.get(f"prediction_{rid}"):
        ss["rounds_played"] += 1
        if ss[f"prediction_{rid}"] == get_winner(data):
            ss["score"] += 1
    elif mode == BEAT_MODE and data and not data["is_demo"]:
        acc = accuracy_pct(ss.get(f"guess_{rid}") or 0, data["dijkstra"]["cost_m"])
        ss["best_accuracy"] = max(ss["best_accuracy"], round(acc))

    ss["round_scored"] = True


def advance_step():
    total = race_total(ss["race_data"])
    if total and ss["race_step"] < total:
        ss["race_step"] += 1
    if total and ss["race_step"] >= total:
        finish_round()


def toggle_autoplay():
    ss["autoplay"] = not ss["autoplay"]


def restart_race():
    ss["race_step"] = 0
    ss["race_finished"] = False
    ss["autoplay"] = False
    ss["round_scored"] = False
    ss["round_id"] += 1


# ==========================================
# 9. Native UI pieces
# ==========================================

def location_box(title, icon, coords, active):
    with st.container(border=True):
        label = f"{icon} **{title}**" + ("  ← next click" if active else "")
        st.markdown(label)
        st.caption(f"{coords[0]:.6f}, {coords[1]:.6f}" if coords else "Click the map to set")


def lane(name, icon, shown, total):
    pct = shown / total if total else 0.0
    done = " ✓" if total and shown >= total else ""
    st.progress(pct, text=f"{icon} {name}: {shown}/{total} nodes{done}")


def algo_card(name, icon, view, shown, is_winner):
    """Comparison card. Distance and time appear only for REAL results."""
    with st.container(border=True):
        st.subheader(f"{icon} {name}" + ("  🏆" if is_winner else ""))

        selected = bool(view) and view.get("selected", True)
        n_total = view["visited_count"] if selected else 0
        finished = selected and shown >= n_total

        if not selected:
            distance = elapsed = "—"
            visited_label = "Not run"
        elif view["real"] and finished:
            distance = fmt_distance(view["cost_m"]) if view["found"] else "No route"
            elapsed = fmt_time(view["elapsed_ms"])
            visited_label = str(shown)
        else:
            distance = elapsed = "—"
            visited_label = str(shown) if selected else "Not run"

        c1, c2, c3 = st.columns(3)
        c1.metric("Distance", distance)
        c2.metric("Time", elapsed)
        c3.metric("Visited", visited_label)

        if selected and not view["real"]:
            st.caption("Distance and time appear in real mode only.")
        elif not selected:
            st.caption("This algorithm was not selected, so it was not executed.")


# ==========================================
# 10. Welcome dialog (once per session)
# ==========================================

@st.dialog("Welcome to Avengers Path 🗺️")
def welcome_dialog():
    st.write("Avengers Path finds routes on a real street network and "
             "**compares pathfinding algorithms**.")
    st.markdown(
        "**How to use**\n"
        "1. Click the map to set the **Start** point.\n"
        "2. Click again to set the **Destination**.\n"
        "3. Press **Find Route**, then play the race in **Game Mode**.\n"
        "4. Click the map again (or **Clear Selection**) to start over."
    )
    st.caption("Demo Mode uses synthetic data. It is not real algorithm output.")
    if st.button("🚀 Start exploring", type="primary", use_container_width=True):
        st.rerun()


if not ss["welcomed"]:
    ss["welcomed"] = True
    welcome_dialog()


# ==========================================
# 11. Sidebar
# ==========================================

with st.sidebar:
    st.title("🗺️ Avengers Path")
    st.caption("Dijkstra vs A* Pathfinding")
    st.divider()

    st.subheader("Route settings")
    algorithm = st.selectbox(
        "Pathfinding algorithm",
        ["Compare Both", "Dijkstra", "A*"],
    )
    if algorithm.startswith("Bidirectional"):
        st.warning("Not implemented yet. Waiting for the team.")

    st.divider()
    st.subheader("Visualization mode")
    demo_mode = st.toggle("Demo Mode", value=True)
    if demo_mode:
        st.info("Using experimental data.")
    else:
        st.success("Real algorithm mode")

    st.divider()
    st.subheader("Instructions")
    st.markdown(
        "1. Click the map: Start.\n"
        "2. Click again: Destination.\n"
        "3. Press Find Route.\n"
        "4. Click again to start a new route."
    )
    st.caption("Theme: use the ⋮ menu → Settings.")

compare = algorithm == "Compare Both"
show_d = algorithm in ("Compare Both", "Dijkstra")
show_a = algorithm in ("Compare Both", "A*")


# ==========================================
# 12. Header
# ==========================================

st.title("Avengers Path")
st.write("Find and compare the shortest routes using **Dijkstra** and **A\\*** "
         "on a real OpenStreetMap road network.")
b1, b2, _ = st.columns([1, 1, 6])
with b1:
    if demo_mode:
        st.badge("Demo data", icon="🧪", color="orange")
    else:
        st.badge("Real algorithms", icon="✅", color="green")
with b2:
    st.badge(algorithm.split(" 🔒")[0], color="gray")


def is_race_visible():
    data = ss["race_data"]
    return bool(ss["race_started"] and data and data["is_demo"] == demo_mode)


race_visible = is_race_visible()


# ==========================================
# 13. Main layout: map (left) + controls (right)
# ==========================================
# The right column runs first so Find Route updates state before the map is built.

left, right = st.columns([2, 1], gap="large")

with right:

    # ---------- Mission Control ----------
    with st.container(border=True):
        st.subheader("🧭 Mission Control")
        st.caption("Click the map: first Start, then Destination.")

        next_is_start = ss["start"] is None or ss["destination"] is not None
        location_box("Start Point", "🟢", ss["start"], next_is_start)
        location_box("Destination", "🔴", ss["destination"], not next_is_start)

        if ss["start"] is None:
            st.info("👉 Click the map to set the **Start Point**.")
        elif ss["destination"] is None:
            st.info("👉 Now click the map to set the **Destination**.")
        else:
            st.success("✅ Ready! Press **Find Route**. Clicking the map again starts a new route.")

        c1, c2 = st.columns(2)
        find_clicked = c1.button("🔍 Find Route", type="primary", use_container_width=True)
        c2.button("✖ Clear Selection", use_container_width=True, on_click=reset_points)

        if find_clicked:
            if ss["start"] is None:
                st.warning("Please select a Start Point.")
            elif ss["destination"] is None:
                st.warning("Please select a Destination.")
            elif ss["start"] == ss["destination"]:
                st.warning("Choose two different locations.")
            elif algorithm.startswith("Bidirectional"):
                st.warning("Bidirectional Dijkstra is not implemented yet.")
            else:
                start, destination = ss["start"], ss["destination"]
                reset_simulation()

                if demo_mode:
                    ss["race_data"] = generate_demo_data(start, destination)
                    ss["race_started"] = True
                    st.success("Demo simulation is ready!")
                else:
                    try:
                        with st.spinner("Loading road network and finding route…"):
                            graph = get_graph()
                            source = snap(graph, *start)
                            target = snap(graph, *destination)
                            ss["source_node"], ss["target_node"] = source, target
                            data, error = run_real(graph, source, target, algorithm)

                        if error:
                            st.error(error)
                        else:
                            ss["race_data"] = data
                            ss["race_started"] = True
                            views = ([data["dijkstra"]] if show_d else []) + \
                                    ([data["astar"]] if show_a else [])
                            if views and not any(v["found"] for v in views):
                                st.warning("No route found by the selected algorithm(s).")
                            else:
                                st.success("Route computed with the selected real algorithm(s)!")
                            st.caption(f"Snapped nodes: {source} → {target}")
                    except Exception as exc:
                        st.error(f"Could not load or process the road network: "
                                 f"{type(exc).__name__}: {exc}")

                race_visible = is_race_visible()

    # ---------- Game Mode ----------
    with st.container(border=True):
        st.subheader("🎮 Game Mode")
        st.caption("Race Dijkstra against A* step by step.")

        active = ss.get("active_game", RACE_MODE)
        if active == PREDICT_MODE:
            st.badge(f"Score {ss['score']} / {ss['rounds_played']}", icon="🏆", color="violet")
        elif active == BEAT_MODE and ss["best_accuracy"]:
            st.badge(f"Best {ss['best_accuracy']}%", icon="🎯", color="violet")

        if not race_visible:
            st.info("Select two locations, then click **Find Route** to start.")

        elif not compare:
            st.info("Select **Compare Both** in the sidebar to play the race.")

        else:
            data = ss["race_data"]
            is_demo = data["is_demo"]
            n_d, n_a = counts(data)
            total_steps = race_total(data)
            current_step = ss["race_step"]
            shown_d, shown_a = shown_counts(data, current_step)

            modes = [RACE_MODE, PREDICT_MODE] + ([] if is_demo else [BEAT_MODE])
            game_mode = st.radio("Game type", modes,
                                 key=f"game_mode_{'demo' if is_demo else 'real'}",
                                 label_visibility="collapsed")
            ss["active_game"] = game_mode

            if is_demo:
                st.caption("🎯 Beat the Algorithm needs real algorithm results.")

            rid = ss["round_id"]
            prediction, guess = None, 0

            if game_mode == PREDICT_MODE:
                prediction = st.radio("🔮 Who will visit fewer nodes?",
                                      ["Dijkstra", "A*", "Tie"], index=None,
                                      horizontal=True, key=f"prediction_{rid}",
                                      disabled=current_step > 0)
                if prediction is None:
                    st.info("Make your prediction to unlock the race." if current_step == 0
                            else "Press Restart to play a new prediction round.")

            elif game_mode == BEAT_MODE:
                guess = st.number_input("🎯 Guess the shortest distance (meters)",
                                        min_value=0, step=100, key=f"guess_{rid}",
                                        disabled=current_step > 0)
                if not guess:
                    st.info("Enter your guess to unlock the race." if current_step == 0
                            else "Press Restart to play a new round.")

            can_play = (game_mode == RACE_MODE
                        or (game_mode == PREDICT_MODE and prediction is not None)
                        or (game_mode == BEAT_MODE and bool(guess)))

            h1, h2, h3 = st.columns(3)
            h1.metric("Step", f"{current_step}/{total_steps}")
            h2.metric("Visited", shown_d + shown_a)
            h3.metric("Progress", f"{int(current_step / total_steps * 100) if total_steps else 0}%")

            lane("Dijkstra", "🔴", shown_d, n_d)
            lane("A*", "🔵", shown_a, n_a)

            if shown_a >= n_a and shown_d < n_d:
                st.info("🔵 **A\\*** reached the destination first! Dijkstra is still searching…")

            st.select_slider("Playback speed", options=["Fast", "Normal", "Slow"],
                             value="Normal", key="playback_speed")

            p1, p2 = st.columns(2)
            race_done = current_step >= total_steps
            p1.button("▶ Next Step", use_container_width=True,
                      disabled=race_done or not can_play, on_click=advance_step)
            p2.button("⏸ Pause" if ss["autoplay"] else "⏩ Auto Play", use_container_width=True,
                      disabled=race_done or not can_play, on_click=toggle_autoplay)
            st.button("↻ Restart", use_container_width=True, on_click=restart_race)

            if ss["race_finished"]:
                winner = get_winner(data)
                title = "It's a tie!" if winner == "Tie" else f"{winner} wins the race!"
                st.success(f"🏆 **{title}**  \nDijkstra visited {n_d} nodes, A* visited {n_a} nodes.")

                if game_mode == PREDICT_MODE and prediction:
                    if prediction == winner:
                        st.success(f"✅ Correct! You predicted {prediction}. +1 point")
                    else:
                        st.error(f"❌ You predicted {prediction}. Better luck next round!")

                if game_mode == BEAT_MODE and guess and not is_demo:
                    optimal = data["dijkstra"]["cost_m"]
                    acc = accuracy_pct(guess, optimal)
                    msg = (f"🎯 Optimal: {fmt_distance(optimal)}, your guess: "
                           f"{fmt_distance(float(guess))} → {acc:.0f}% accurate")
                    (st.success if acc >= 80 else st.error)(msg)

            if is_demo:
                st.caption("⚠️ Experimental demo data: not real algorithm output, "
                           "and the red / blue lines are not road routes.")

with left:
    with st.container(border=True):
        st.subheader("📍 Route Map")
        st.caption("Click once for Start, again for Destination. A third click starts a new route.")
        st.caption("🟢 Start   🔴 Destination   🟥 Dijkstra (nodes + path)   🟦 A* (nodes + path)")

        if race_visible:
            map_step = ss["race_step"] if compare else race_total(ss["race_data"])
        else:
            map_step = 0

        m = build_map(step=map_step, show_race=race_visible, show_d=show_d, show_a=show_a)
        map_data = st_folium(m, width=None, height=600,
                             key=f"main_route_map_{ss['map_version']}",
                             returned_objects=["last_clicked"])


# ==========================================
# 14. Handle map click (Start -> Destination -> new route)
# ==========================================

if map_data and map_data.get("last_clicked"):
    clicked = map_data["last_clicked"]
    current_click = (float(clicked["lat"]), float(clicked["lng"]))

    if current_click != ss["last_processed_click"]:
        if ss["start"] is None:
            ss["start"] = current_click
        elif ss["destination"] is None:
            ss["destination"] = current_click
        else:
            ss["start"], ss["destination"] = current_click, None

        ss["last_processed_click"] = current_click
        reset_simulation()
        ss["source_node"] = ss["target_node"] = None
        st.rerun()


# ==========================================
# 15. Algorithm comparison
# ==========================================

st.header("📊 Algorithm Comparison")
st.caption("Side-by-side results for both algorithms.")

cmp_data = ss["race_data"] if race_visible else None
view_d = view_a = None
cmp_d = cmp_a = 0
cmp_winner = None

if cmp_data:
    cmp_step = ss["race_step"] if compare else race_total(cmp_data)
    cmp_d, cmp_a = shown_counts(cmp_data, cmp_step)
    view_d, view_a = cmp_data["dijkstra"], cmp_data["astar"]
    if ss["race_finished"] and compare:
        cmp_winner = get_winner(cmp_data)

k1, k2, k3 = st.columns([1, 1, 1.4], gap="large")

with k1:
    algo_card("Dijkstra", "🔴", view_d, cmp_d, cmp_winner == "Dijkstra")
with k2:
    algo_card("A*", "🔵", view_a, cmp_a, cmp_winner == "A*")

with k3:
    with st.container(border=True):
        if not cmp_data:
            st.info("Run a route to see the performance chart.")
        else:
            st.subheader("Visited nodes" + (" (demo)" if cmp_data["is_demo"] else ""))
            chart_rows = []
            if view_d and view_d.get("selected", True):
                chart_rows.append({"Algorithm": "Dijkstra", "Visited": cmp_d})
            if view_a and view_a.get("selected", True):
                chart_rows.append({"Algorithm": "A*", "Visited": cmp_a})

            if chart_rows:
                chart = pd.DataFrame(chart_rows)
                st.bar_chart(chart, x="Algorithm", y="Visited", horizontal=True,
                             height=180, color="#4a86e8")
            else:
                st.info("No algorithm results are available to chart.")

            if cmp_data["is_demo"]:
                st.caption("Experimental demo values. Distance and time appear only "
                           "for real algorithm results.")

            elif (ss["race_finished"] or not compare) and compare and view_d["found"] and view_a["found"]:
                # Definition-of-done checks from the README
                costs_match = math.isclose(view_d["cost_m"], view_a["cost_m"],
                                           rel_tol=1e-6, abs_tol=1e-6)
                astar_ok = view_a["visited_count"] <= view_d["visited_count"]
                c1, c2 = st.columns(2)
                with c1:
                    st.badge("Costs match", icon="✅" if costs_match else "⚠️",
                             color="green" if costs_match else "orange")
                with c2:
                    st.badge("A* visited ≤ Dijkstra", icon="✅" if astar_ok else "⚠️",
                             color="green" if astar_ok else "orange")


# ==========================================
# 16. Footer
# ==========================================

st.divider()
st.caption("Avengers Path | GPS Pathfinding Project | Dijkstra vs A*")


# ==========================================
# 17. Auto-play driver (must stay LAST)
# ==========================================

if ss["autoplay"]:
    if race_visible and compare and ss["race_step"] < race_total(ss["race_data"]):
        time.sleep(SPEED_DELAY.get(ss.get("playback_speed", "Normal"), 0.3))
        advance_step()
        st.rerun()
    else:
        ss["autoplay"] = False