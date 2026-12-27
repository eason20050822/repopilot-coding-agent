from itertools import permutations
from random import Random

from transit_planner import Ride, TransitPlanner


def test_matches_bounded_relaxation_on_cyclic_graphs_with_free_rides():
    rng = Random(347)
    vertices = "pqrst"
    for _ in range(18):
        edges = [
            Ride(u, v, rng.randrange(6))
            for u, v in permutations(vertices, 2)
            if rng.random() < 0.58
        ]
        planner = TransitPlanner(edges)
        for start in vertices:
            distance = {start: 0}
            for transfers in range(4):
                after = dict(distance)
                for e in edges:
                    if e.origin in distance:
                        after[e.destination] = min(
                            after.get(e.destination, 1000), distance[e.origin] + e.cents
                        )
                for goal in vertices:
                    assert planner.quote(start, goal, transfers) == after.get(goal)
                distance = after
