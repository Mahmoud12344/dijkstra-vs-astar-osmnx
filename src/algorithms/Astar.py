import heapq
import itertools

from src.algorithms.heuristic import haversine_m
from src.data.graph import coords, neighbors


def astar(G, source, target):
    # Edge case: same node
    if source == target:
        return [source], 0.0, [source]

    t_lat, t_lon = coords(G, target)
    h_cache = {}

    def h(n):
        """Straight-line (great-circle) distance in meters from n to target."""
        if n not in h_cache:
            lat, lon = coords(G, n)
            h_cache[n] = haversine_m(lat, lon, t_lat, t_lon)
        return h_cache[n]

    g = {source: 0.0}          # best known road distance from source (meters)
    parent = {}                # node -> previous node on the best known path
    finalized = set()          # nodes already popped (their g is final)
    visited = []               # finalized nodes, in pop order
    tie = itertools.count()    # tie-breaker so heapq never compares node IDs
    pq = [(h(source), next(tie), source)]   # (f, tie, node)

    while pq:
        _, _, u = heapq.heappop(pq)

        if u in finalized:     # stale heap entry (lazy deletion)
            continue
        finalized.add(u)
        visited.append(u)

        if u == target:
            path = [u]
            while u in parent:
                u = parent[u]
                path.append(u)
            path.reverse()
            return path, g[target], visited

        for v, w in neighbors(G, u):        # w = edge length in meters
            if v in finalized:
                continue
            new_g = g[u] + w
            if new_g < g.get(v, float("inf")):
                g[v] = new_g
                parent[v] = u
                heapq.heappush(pq, (new_g + h(v), next(tie), v))

    # Queue exhausted without reaching the target
    return [], float("inf"), visited