"""Temporary stand-ins until the team's algorithms are ready (NetworkX based)."""
import math

import networkx as nx


def _meters(G, u, v):
    a, b = G.nodes[u], G.nodes[v]
    p1, p2 = math.radians(a["y"]), math.radians(b["y"])
    h = (math.sin((p2 - p1) / 2) ** 2
         + math.cos(p1) * math.cos(p2) * math.sin(math.radians(b["x"] - a["x"]) / 2) ** 2)
    return 2 * 6_371_000 * math.asin(math.sqrt(h))


def dijkstra(G, source, target):
    path = nx.shortest_path(G, source, target, weight="length")
    cost = nx.path_weight(G, path, "length")
    dist = nx.single_source_dijkstra_path_length(G, source, cutoff=cost, weight="length")
    return path, cost, list(dist)


def astar(G, source, target):
    seen = {source: None, target: None}

    def h(u, v):
        seen[u] = None
        return _meters(G, u, v)

    path = nx.astar_path(G, source, target, heuristic=h, weight="length")
    return path, nx.path_weight(G, path, "length"), list(seen)


def grid_graph(center=(29.3084, 30.8428), n=25, step=0.0016):
    """Fake street grid, used only if the real graph cannot be loaded."""
    G = nx.MultiDiGraph()
    for i in range(n):
        for j in range(n):
            G.add_node(i * n + j, y=center[0] + (i - n // 2) * step,
                       x=center[1] + (j - n // 2) * step)
    for i in range(n):
        for j in range(n):
            u = i * n + j
            for v in ([u + 1] if j < n - 1 else []) + ([u + n] if i < n - 1 else []):
                d = _meters(G, u, v)
                G.add_edge(u, v, length=d)
                G.add_edge(v, u, length=d)
    return G