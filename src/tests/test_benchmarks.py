"""Empirical Dijkstra vs. A* benchmark and sample-run tests on fayoum_center.

Run as part of pytest:
    pytest -v -s src/tests/test_benchmarks.py

Or execute directly to print the formatted comparison table and sample runs:
    python -m src.tests.test_benchmarks
"""

from __future__ import annotations

import math
import statistics

import networkx as nx
import pytest

from src.algorithms.Astar import astar
from src.algorithms.Dijkstra import dijkstra
from src.algorithms.heuristic import haversine_m
from src.algorithms.interface import run_algorithm
from src.data.config import DEFAULT_PRESET
from src.data.graph import coords, load_graph, snap

# Representative routes on the cached Fayoum Center road network.
# Each entry: (label, start_latlon, target_latlon)
BENCHMARK_ROUTES: list[tuple[str, tuple[float, float], tuple[float, float]]] = [
    ("Short (Central Fayoum)", (29.3084, 30.8428), (29.3065, 30.8450)),
    ("Short-Medium (Center -> NE)", (29.3084, 30.8428), (29.3115, 30.8460)),
    ("Medium (Center -> Outer NE)", (29.3084, 30.8428), (29.3164, 30.8508)),
    ("Long (East -> West, UI sample)", (29.317664, 30.850979), (29.320433, 30.825495)),
    ("Cross-city (SW -> NE)", (29.2950, 30.8280), (29.3220, 30.8580)),
]

# Unreachable pair on fayoum_center caused by one-way road directionality
# (center node -> peripheral node in a separate strongly connected component).
UNREACHABLE_PAIR: tuple[tuple[float, float], tuple[float, float]] = (
    (29.3084, 30.8428),
    (29.291282, 30.8482537),
)


@pytest.fixture(scope="module")
def fayoum_graph() -> nx.MultiDiGraph:
    return load_graph(DEFAULT_PRESET)


@pytest.mark.slow
def test_haversine_edge_admissibility_on_fayoum(fayoum_graph: nx.MultiDiGraph) -> None:
    """Every directed edge length in fayoum_center must satisfy w(u, v) >= haversine_m(u, v)."""
    for u, v, data in fayoum_graph.edges(data=True):
        w = float(data["length"])
        d = haversine_m(*coords(fayoum_graph, u), *coords(fayoum_graph, v))
        assert w >= d, f"Edge ({u} -> {v}) violates w >= haversine: {w} < {d}"


@pytest.mark.slow
@pytest.mark.parametrize(("label", "start_ll", "end_ll"), BENCHMARK_ROUTES)
def test_benchmark_route_correctness_and_efficiency(
    fayoum_graph: nx.MultiDiGraph,
    label: str,
    start_ll: tuple[float, float],
    end_ll: tuple[float, float],
) -> None:
    """Verify Dijkstra and A* against NetworkX and check A* visits <= Dijkstra."""
    src = snap(fayoum_graph, *start_ll)
    dst = snap(fayoum_graph, *end_ll)

    d_res = run_algorithm("Dijkstra", dijkstra, fayoum_graph, src, dst)
    a_res = run_algorithm("A*", astar, fayoum_graph, src, dst)
    expected_cost = nx.shortest_path_length(fayoum_graph, src, dst, weight="length")
    straight_m = haversine_m(*coords(fayoum_graph, src), *coords(fayoum_graph, dst))

    assert d_res.found and a_res.found, f"Route '{label}' should be reachable"
    assert d_res.path[0] == src and d_res.path[-1] == dst
    assert a_res.path[0] == src and a_res.path[-1] == dst
    assert math.isclose(d_res.cost_m, expected_cost, rel_tol=1e-6)
    assert math.isclose(a_res.cost_m, expected_cost, rel_tol=1e-6)
    assert straight_m <= d_res.cost_m
    assert a_res.visited_count <= d_res.visited_count


@pytest.mark.slow
def test_benchmark_real_graph_edge_cases(fayoum_graph: nx.MultiDiGraph) -> None:
    """Verify same-node and real one-way unreachable cases on fayoum_center."""
    src_same = snap(fayoum_graph, 29.3084, 30.8428)
    for name, fn in (("Dijkstra", dijkstra), ("A*", astar)):
        res = run_algorithm(name, fn, fayoum_graph, src_same, src_same)
        assert res.found is True
        assert res.path == [src_same]
        assert math.isclose(res.cost_m, 0.0, abs_tol=1e-9)
        assert res.visited == [src_same]

    src_u = snap(fayoum_graph, *UNREACHABLE_PAIR[0])
    dst_u = snap(fayoum_graph, *UNREACHABLE_PAIR[1])
    assert not nx.has_path(fayoum_graph, src_u, dst_u)

    d_unreach = run_algorithm("Dijkstra", dijkstra, fayoum_graph, src_u, dst_u)
    a_unreach = run_algorithm("A*", astar, fayoum_graph, src_u, dst_u)
    assert d_unreach.found is False and a_unreach.found is False
    assert d_unreach.path == [] and a_unreach.path == []
    assert math.isinf(d_unreach.cost_m) and math.isinf(a_unreach.cost_m)
    assert d_unreach.visited_count == a_unreach.visited_count


def run_benchmark_report(trials: int = 5) -> None:
    """Execute all benchmark routes and edge cases and print formatted results."""
    G = load_graph(DEFAULT_PRESET)
    print(f"Graph: {DEFAULT_PRESET} ({G.number_of_nodes():,} nodes, {G.number_of_edges():,} directed edges)")
    print(f"Timing protocol: median of {trials} runs via run_algorithm() (time.perf_counter)\n")

    header = (
        f"{'Route':<32} | {'Src -> Dst':<23} | {'Haversine':>9} | {'Road Cost':>9} | "
        f"{'Hops':>4} | {'Dij Vis':>7} | {'A* Vis':>6} | {'Node Red.':>9} | "
        f"{'Dij ms':>7} | {'A* ms':>6} | {'Speedup':>7}"
    )
    print(header)
    print("-" * len(header))

    for label, start_ll, end_ll in BENCHMARK_ROUTES:
        src = snap(G, *start_ll)
        dst = snap(G, *end_ll)
        straight_m = haversine_m(*coords(G, src), *coords(G, dst))

        d_runs = [run_algorithm("Dijkstra", dijkstra, G, src, dst) for _ in range(trials)]
        a_runs = [run_algorithm("A*", astar, G, src, dst) for _ in range(trials)]
        d_res, a_res = d_runs[0], a_runs[0]

        d_med_ms = statistics.median(r.elapsed_ms for r in d_runs)
        a_med_ms = statistics.median(r.elapsed_ms for r in a_runs)
        node_red = (1.0 - a_res.visited_count / d_res.visited_count) * 100.0
        speedup = d_med_ms / a_med_ms if a_med_ms > 0 else float("inf")

        print(
            f"{label:<32} | {f'{src}->{dst}':<23} | {straight_m:>7.1f} m | "
            f"{d_res.cost_m:>7.1f} m | {len(d_res.path):>4} | {d_res.visited_count:>7,} | "
            f"{a_res.visited_count:>6,} | {node_red:>8.1f}% | "
            f"{d_med_ms:>6.2f}  | {a_med_ms:>5.2f}  | {speedup:>6.2f}x"
        )

    # Edge cases
    print("\nEdge Cases on fayoum_center:")
    src_same = snap(G, 29.3084, 30.8428)
    d_same = run_algorithm("Dijkstra", dijkstra, G, src_same, src_same)
    a_same = run_algorithm("A*", astar, G, src_same, src_same)
    print(
        f"  Same node ({src_same} -> {src_same}): "
        f"Dijkstra path={d_same.path}, cost={d_same.cost_m} m, visited={d_same.visited_count} | "
        f"A* path={a_same.path}, cost={a_same.cost_m} m, visited={a_same.visited_count}"
    )

    src_u = snap(G, *UNREACHABLE_PAIR[0])
    dst_u = snap(G, *UNREACHABLE_PAIR[1])
    d_u_runs = [run_algorithm("Dijkstra", dijkstra, G, src_u, dst_u) for _ in range(trials)]
    a_u_runs = [run_algorithm("A*", astar, G, src_u, dst_u) for _ in range(trials)]
    d_u_ms = statistics.median(r.elapsed_ms for r in d_u_runs)
    a_u_ms = statistics.median(r.elapsed_ms for r in a_u_runs)
    print(
        f"  Unreachable ({src_u} -> {dst_u}): "
        f"Dijkstra found={d_u_runs[0].found}, cost={d_u_runs[0].cost_m}, visited={d_u_runs[0].visited_count:,}, median={d_u_ms:.2f} ms | "
        f"A* found={a_u_runs[0].found}, cost={a_u_runs[0].cost_m}, visited={a_u_runs[0].visited_count:,}, median={a_u_ms:.2f} ms"
    )

    # Detailed sample trace for the UI screenshot route
    print("\nDetailed Sample Trace (UI Screenshot Route):")
    ui_label, ui_start, ui_end = BENCHMARK_ROUTES[3]
    src = snap(G, *ui_start)
    dst = snap(G, *ui_end)
    d_ui = run_algorithm("Dijkstra", dijkstra, G, src, dst)
    a_ui = run_algorithm("A*", astar, G, src, dst)
    nx_cost = nx.shortest_path_length(G, src, dst, weight="length")
    print(f"  Label:            {ui_label}")
    print(f"  Input start:      {ui_start} -> snapped node {src} at {coords(G, src)}")
    print(f"  Input target:     {ui_end} -> snapped node {dst} at {coords(G, dst)}")
    print(f"  Haversine h(s):   {haversine_m(*coords(G, src), *coords(G, dst)):.2f} m")
    print(f"  NetworkX oracle:  {nx_cost:.2f} m")
    print(f"  Dijkstra result:  cost={d_ui.cost_m:.2f} m, path_nodes={len(d_ui.path)}, visited={d_ui.visited_count:,}, elapsed={d_ui.elapsed_ms:.2f} ms")
    print(f"  A* result:        cost={a_ui.cost_m:.2f} m, path_nodes={len(a_ui.path)}, visited={a_ui.visited_count:,}, elapsed={a_ui.elapsed_ms:.2f} ms")
    print(f"  Paths identical:  {d_ui.path == a_ui.path}")
    print(f"  First 5 nodes:    {a_ui.path[:5]}")
    print(f"  Last 5 nodes:     {a_ui.path[-5:]}")


if __name__ == "__main__":
    run_benchmark_report()
