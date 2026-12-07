from __future__ import annotations

import math
import time
from dataclasses import dataclass
from typing import Callable

import networkx as nx

from src.data.graph import coords

# The exact contract every algorithm function must follow:
# algo(G, source, target) -> (path, cost_in_meters, visited_in_pop_order)
AlgoOutput = tuple[list[int], float, list[int]]
PathfindingAlgo = Callable[[nx.MultiDiGraph, int, int], AlgoOutput]


@dataclass(frozen=True)
class RunResult:
    """Everything the Streamlit/Folium UI needs from a single algorithm run."""

    name: str
    path: list[int]
    path_coords: list[tuple[float, float]]
    visited: list[int]
    visited_coords: list[tuple[float, float]]
    cost_m: float
    elapsed_ms: float

    @property
    def found(self) -> bool:
        return bool(self.path) and math.isfinite(self.cost_m)

    @property
    def visited_count(self) -> int:
        return len(self.visited)


def run_algorithm(
    name: str, algo: PathfindingAlgo, G: nx.MultiDiGraph, source: int, target: int
) -> RunResult:
    """Execute a pathfinding algorithm, time it, and package data for the UI."""
    start = time.perf_counter()
    path, cost_m, visited = algo(G, source, target)
    elapsed_ms = (time.perf_counter() - start) * 1000.0

    return RunResult(
        name=name,
        path=path,
        path_coords=[coords(G, u) for u in path],
        visited=visited,
        visited_coords=[coords(G, u) for u in visited],
        cost_m=cost_m,
        elapsed_ms=elapsed_ms,
    )


# ---------------------------------------------------------------------------
# Example usage
# ---------------------------------------------------------------------------
#
# 1) Algorithm side (src/algorithms/Dijkstra.py or Astar.py):
#
#     from src.data.graph import neighbors
#
#     def dijkstra(G, source, target):
#         if source == target:
#             return [source], 0.0, [source]
#         ...
#         # If target is unreachable:
#         return [], float("inf"), visited
#
#
# 2) Frontend / caller side (src/app/):
#
#     from src.data.graph import load_graph, snap
#     from src.algorithms.Dijkstra import dijkstra
#     from src.algorithms.Astar import astar
#     from src.algorithms.interface import run_algorithm
#
#     G = load_graph()
#     source = snap(G, 29.3084, 30.8428)
#     target = snap(G, 29.3150, 30.8500)
#
#     res_d = run_algorithm("Dijkstra", dijkstra, G, source, target)
#     res_a = run_algorithm("A*", astar, G, source, target)
#
#     if res_a.found:
#         print(res_a.name, res_a.cost_m, res_a.visited_count, res_a.elapsed_ms)
#         # Draw on Folium map:
#         # folium.PolyLine(res_a.path_coords, color="blue").add_to(m)
