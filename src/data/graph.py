from __future__ import annotations

from pathlib import Path

import networkx as nx
import osmnx as ox

from src.data.config import CACHE_DIR, DEFAULT_PRESET, PRESETS
from src.algorithms.heuristic import haversine_m


def _cache_path(preset: str) -> Path:
    """Return the local .graphml path for a given preset."""
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    return CACHE_DIR / f"{preset}.graphml"


def _download_graph(preset: str) -> nx.MultiDiGraph:
    cfg = PRESETS[preset]
    return ox.graph_from_point(
        cfg["center"],
        dist=cfg["dist_m"],
        network_type=cfg["network_type"],
        simplify=True,
    )


def load_graph(preset: str = DEFAULT_PRESET) -> nx.MultiDiGraph:
    """Load a cached road graph, or download and cache it once."""
    if preset not in PRESETS:
        raise ValueError(f"Unknown preset '{preset}'. Available: {list(PRESETS)}")

    cache_file = _cache_path(preset)
    if cache_file.exists():
        return ox.load_graphml(cache_file)

    G = _download_graph(preset)
    ox.save_graphml(G, cache_file)
    return G


def neighbors(G: nx.MultiDiGraph, u: int) -> list[tuple[int, float]]:
    """Return [(v, cost_in_meters), ...] for all outgoing edges from node u."""
    best: dict[int, float] = {}
    for v, edge_dict in G[u].items():
        min_len = min(float(data.get("length", 0.0)) for data in edge_dict.values())
        if v not in best or min_len < best[v]:
            best[v] = min_len
    return list(best.items())


def coords(G: nx.MultiDiGraph, u: int) -> tuple[float, float]:
    """Return (lat, lon) for node u."""
    node = G.nodes[u]
    return float(node["y"]), float(node["x"])


def snap(G: nx.MultiDiGraph, lat: float, lon: float) -> int:
    """Return the node ID closest to (lat, lon)."""
    return min(
        G.nodes,
        key=lambda u: haversine_m(
            lat, lon, float(G.nodes[u]["y"]), float(G.nodes[u]["x"])
        ),
    )


if __name__ == "__main__":
    graph = load_graph()
    center_lat, center_lon = PRESETS[DEFAULT_PRESET]["center"]
    start_node = snap(graph, center_lat, center_lon)

    print(f"Preset: {DEFAULT_PRESET}")
    print(f"Nodes:  {graph.number_of_nodes()}")
    print(f"Edges:  {graph.number_of_edges()}")
    print(f"Center snapped to node {start_node} at {coords(graph, start_node)}")
    print(f"Neighbors of {start_node}: {neighbors(graph, start_node)[:3]}")
