"""Heuristic for A*: great-circle (haversine) distance in meters.

h(n) = haversine_m(n, target)

Admissibility and consistency proof
-----------------------------------
Notation
    d(a, b)  great-circle (haversine) distance in meters between nodes a and b
    w(u, v)  length of road edge u -> v in meters (the "length" attribute)
    h*(n)    true shortest road distance from n to the target
    h(n)     d(n, target)

Facts used
    (F1) d is a metric on the sphere, so it obeys the triangle inequality:
         d(a, c) <= d(a, b) + d(b, c).
    (F2) A road edge is never shorter than the straight line between its
         endpoints: w(u, v) >= d(u, v).
    (F3) h and the edge weights are both in meters, so f = g + h adds
         like units.

1) Admissible: h(n) <= h*(n) for every node n
    Take the shortest road path n = p0, p1, ..., pk = target, so
    h*(n) = w(p0,p1) + ... + w(p{k-1},pk).
    By (F2) each edge satisfies w(pi, p{i+1}) >= d(pi, p{i+1}), hence
        h*(n) >= d(p0,p1) + ... + d(p{k-1},pk).
    By (F1), applied repeatedly, that sum is at least d(p0, pk):
        d(p0,p1) + ... + d(p{k-1},pk) >= d(n, target) = h(n).
    Therefore h(n) <= h*(n).  Also h(target) = 0.

2) Consistent: h(u) <= w(u, v) + h(v) for every edge u -> v
    By (F1):  d(u, target) <= d(u, v) + d(v, target).
    By (F2):  d(u, v) <= w(u, v).
    Combining: h(u) <= w(u, v) + h(v).

Consequences for A*
    - The first time a node is popped, its g value is optimal, so each node
      is finalized once.
    - The returned cost equals the Dijkstra cost.
    - With h = 0, A* is exactly Dijkstra; a consistent h only prunes work,
      so A* visits <= nodes than Dijkstra.

Units note
    EARTH_RADIUS_M = 6_371_000.0 is slightly smaller than the radius OSMnx
    uses for its own edge lengths (6_371_009 m). A smaller radius makes h
    smaller, which keeps h <= h*, so admissibility is preserved.

Practical caveat
    Floating-point rounding can make equal costs differ in the last bits.
    Compare costs with math.isclose, never with ==.
"""

import math

EARTH_RADIUS_M = 6_371_000.0


def haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Return great-circle distance in meters between two (lat, lon) points."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)

    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * EARTH_RADIUS_M * math.atan2(math.sqrt(a), math.sqrt(1 - a))
