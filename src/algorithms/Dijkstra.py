import heapq


def dijkstra(G, source, target):
    if source == target:
        return [source], 0.0, [source]

    dist = {source: 0.0}
    parent = {}
    visited = []
    heap = [(0.0, source)]

    while heap:
        d, u = heapq.heappop(heap)
        if d > dist[u]:
            continue
        visited.append(u)

        if u == target:
            path = [target]
            while path[-1] != source:
                path.append(parent[path[-1]])
            path.reverse()
            return path, d, visited

        for v, edges in G[u].items():
            w = min(data["length"] for data in edges.values())
            nd = d + w
            if nd < dist.get(v, float("inf")):
                dist[v] = nd
                parent[v] = u
                heapq.heappush(heap, (nd, v))

    return [], float("inf"), visited