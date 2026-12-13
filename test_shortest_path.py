import math

import networkx as nx
import pytest

from src.algorithms.Astar import astar
from src.algorithms.Dijkstra import dijkstra
from src.algorithms.heuristic import haversine_m
from src.algorithms.interface import run_algorithm
from src.data.config import DEFAULT_PRESET, PRESETS
from src.data.graph import coords, load_graph, neighbors, snap


def _path_cost_m(G: nx.MultiDiGraph, path: list[int]) -> float:
    total = 0.0
    for u, v in zip(path, path[1:]):
        adj = dict(neighbors(G, u))
        assert v in adj, f"Missing edge {u} -> {v}"
        total += adj[v]
    return total


@pytest.fixture
def sample_graph() -> nx.MultiDiGraph:
    G = nx.MultiDiGraph()
    G.add_node(1, y=29.3080, x=30.8420)
    G.add_node(2, y=29.3100, x=30.8440)
    G.add_node(3, y=29.3120, x=30.8460)
    G.add_node(4, y=29.3150, x=30.8500)
    G.add_node(5, y=29.3200, x=30.8600)

    G.add_edge(1, 2, key=0, length=250.0)
    G.add_edge(1, 2, key=1, length=100.0)
    G.add_edge(2, 3, key=0, length=120.0)
    G.add_edge(3, 4, key=0, length=80.0)
    G.add_edge(2, 4, key=0, length=50.0)
    return G


@pytest.fixture(scope="module")
def fayoum_graph() -> nx.MultiDiGraph:
    return load_graph(DEFAULT_PRESET)


def test_helpers_and_haversine(sample_graph):
    assert math.isclose(haversine_m(29.3080, 30.8420, 29.3080, 30.8420), 0.0, abs_tol=1e-9)
    assert haversine_m(29.3080, 30.8420, 29.3150, 30.8500) > 0.0
    assert coords(sample_graph, 1) == (29.3080, 30.8420)
    assert math.isclose(dict(neighbors(sample_graph, 1))[2], 100.0, rel_tol=1e-9)


@pytest.mark.parametrize(("algo_name", "algo_fn"), [("Dijkstra", dijkstra), ("A*", astar)])
def test_contract_and_networkx_sample(sample_graph, algo_name, algo_fn):
    source, target = 1, 4
    res = run_algorithm(algo_name, algo_fn, sample_graph, source, target)
    expected_cost = nx.shortest_path_length(sample_graph, source, target, weight="length")

    assert res.found is True
    assert res.path[0] == source and res.path[-1] == target
    assert math.isclose(res.cost_m, expected_cost, rel_tol=1e-9)
    assert math.isclose(_path_cost_m(sample_graph, res.path), res.cost_m, rel_tol=1e-9)


@pytest.mark.parametrize(("algo_name", "algo_fn"), [("Dijkstra", dijkstra), ("A*", astar)])
def test_edge_cases(sample_graph, algo_name, algo_fn):
    same = run_algorithm(algo_name, algo_fn, sample_graph, 2, 2)
    assert same.found is True and same.path == [2]
    assert math.isclose(same.cost_m, 0.0, abs_tol=1e-9) and same.visited == [2]

    unreach = run_algorithm(algo_name, algo_fn, sample_graph, 1, 5)
    assert unreach.found is False and unreach.path == []
    assert math.isclose(unreach.cost_m, float("inf"))


def test_astar_visits_no_more_than_dijkstra(sample_graph):
    d_res = run_algorithm("Dijkstra", dijkstra, sample_graph, 1, 4)
    a_res = run_algorithm("A*", astar, sample_graph, 1, 4)
    assert math.isclose(a_res.cost_m, d_res.cost_m, rel_tol=1e-9)
    assert a_res.visited_count <= d_res.visited_count


@pytest.mark.slow
def test_fayoum_center_against_networkx(fayoum_graph):
    lat0, lon0 = PRESETS[DEFAULT_PRESET]["center"]
    src = snap(fayoum_graph, lat0, lon0)
    dst = snap(fayoum_graph, lat0 + 0.008, lon0 + 0.008)

    d_res = run_algorithm("Dijkstra", dijkstra, fayoum_graph, src, dst)
    a_res = run_algorithm("A*", astar, fayoum_graph, src, dst)
    expected_cost = nx.shortest_path_length(fayoum_graph, src, dst, weight="length")

    assert d_res.found and a_res.found
    assert math.isclose(d_res.cost_m, expected_cost, rel_tol=1e-6)
    assert math.isclose(a_res.cost_m, expected_cost, rel_tol=1e-6)
    assert a_res.visited_count <= d_res.visited_count