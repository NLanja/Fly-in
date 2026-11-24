"""Finds routes between zones of the drone map.

This module provides a Dijkstra search that takes movement costs and
priority zones into account, and Yen's algorithm to obtain several
distinct routes so that drones can be spread over multiple paths.
"""


import heapq
from dataclasses import dataclass
from itertools import count

from graph import Graph, Zone, ZoneType


@dataclass(frozen=True)
class Path:
    """Represent a route through the map.

    Paths are ordered by cost: fewer turns first, then more priority
    zones crossed.

    Attributes:
        zones: The ordered zones of the route, start and end included.
        turns: The number of turns needed to follow the route alone.
        priority_count: The number of priority zones entered.
    """

    zones: tuple[Zone, ...]
    turns: int
    priority_count: int

    @property
    def cost(self) -> tuple[int, int]:
        """Return the comparable cost of the path.

        Returns:
            A tuple (turns, -priority_count).
        """
        return (self.turns, -self.priority_count)

    def __len__(self) -> int:
        """Return the number of zones in the path.

        Returns:
            The number of zones, start and end included.
        """
        return len(self.zones)

    @staticmethod
    def from_zones(zones: tuple[Zone, ...]) -> "Path":
        """Build a path and compute its cost from a sequence of zones.

        Args:
            zones: The ordered zones of the route.

        Returns:
            The corresponding Path.
        """
        turns = 0
        priority = 0

        for zone in zones[1:]:
            turns += zone.movement_cost()
            if zone.zone_type == ZoneType.PRIORITY:
                priority += 1

        return Path(zones=zones, turns=turns, priority_count=priority)


class Pathfinder:
    """Search routes in a graph without any external graph library.

    Attributes:
        graph: The graph to explore.
    """

    def __init__(self, graph: Graph) -> None:
        """Initialize the pathfinder.

        Attributes:
            graph: The graph to explore.
        """
        self.graph = graph

    def shortest_path(
        self,
        source: Zone,
        target: Zone,
        banned_zones: frozenset[Zone] = frozenset(),
        banned_edges: frozenset[tuple[Zone, Zone]] = frozenset(),
    ) -> Path | None:
        """Find the cheapest path between two zones using Dijkstra.

        The cost is the number of turns. On equal turns, the path that
        crosses the most priority zones wins. Blocked zones are never
        entered.

        Args:
            source: The zone to leave.
            target: The zone to reach.
            banned_zones: Zones that must not be entered.
            banned_edges: Directed moves (from, to) that are forbidden.

        Returns:
            The best path, or None if the target is unreachable.
        """
        best: dict[Zone, tuple[int, int]] = {source: (0, 0)}
        parent: dict[Zone, Zone] = {}
        tie = count()
        heap: list[tuple[int, int, int, Zone]] = [(0, 0, next(tie), source)]
        done: set[Zone] = set()

        while heap:
            turns, bonus, _, zone = heapq.heappop(heap)

            if zone in done:
                continue
            done.add(zone)

            if zone is target:
                return Path.from_zones(self._rebuild(parent, source, target))

            for connection in self.graph.connections_of(zone):
                nxt = connection.other_end(zone)

                if (
                    nxt in done
                    or not nxt.is_passable()
                    or nxt in banned_zones
                    or (zone, nxt) in banned_edges
                ):
                    continue

                new_turns = turns + nxt.movement_cost()
                new_bonus = bonus - (
                    1 if nxt.zone_type == ZoneType.PRIORITY else 0
                )

                if (new_turns, new_bonus) < best.get(nxt, (new_turns + 1, 0)):
                    best[nxt] = (new_turns, new_bonus)
                    parent[nxt] = zone
                    heapq.heappush(
                        heap, (new_turns, new_bonus, next(tie), nxt))

        return None

    def find_paths(self, k: int) -> list[Path]:
        """Find up to k distinct loopless paths from start to end.

        Uses Yen's algorithm. Paths are returned from best to worst.

        Returns:
            A list of at most k paths (empty if the end is unreachable).
        """
        start, end = self.graph.start, self.graph.end

        if start is None or end is None or k < 1:
            return []

        first = self.shortest_path(start, end)

        if first is None:
            return []

        accepted: list[Path] = [first]
        candidates: list[Path] = []

        while len(accepted) < k:
            self._add_candidates(accepted[-1], accepted, candidates, end)

            if not candidates:
                break

            best = min(candidates, key=lambda p: p.cost)
            candidates.remove(best)
            accepted.append(best)

        return accepted

    def _add_candidates(
        self,
        previous: Path,
        accepted: list[Path],
        candidates: list[Path],
        end: Zone,
    ) -> None:
        """Generate Yen's spur paths deviating from the last accepted path.

        Args:
            previous: The last accepted path.
            accepted: All the paths accepted so far.
            candidates: The pool of candidate paths, updated in place.
            end: The destination zone.
        """
        for i in range(len(previous.zones) - 1):
            spur = previous.zones[i]
            root = previous.zones[:i + 1]

            banned_edges = frozenset(
                (p.zones[i], p.zones[i + 1])
                for p in accepted
                if len(p.zones) > i + 1 and p.zones[:i + 1] == root
            )
            spur_path = self.shortest_path(
                spur, end,
                banned_zones=frozenset(root[:-1]),
                banned_edges=banned_edges,
            )

            if spur_path is None:
                continue

            candidate = Path.from_zones(root[:-1] + spur_path.zones)

            if all(
                candidate.zones != p.zones for p in accepted + candidates
            ):
                candidates.append(candidate)

    @staticmethod
    def _rebuild(
        parent: dict[Zone, Zone], source: Zone, target: Zone
    ) -> tuple[Zone, ...]:
        """Rebuild the route from the parent links.

        Args:
            parent: Maps each zone to the zone it was reached from.
            source: The first zone of the route.
            target: The last zone of the route.

        Returns:
            The ordered zones from source to target.
        """
        zones = [target]

        while zones[-1] is not source:
            zones.append(parent[zones[-1]])

        zones.reverse()
        return tuple(zones)
