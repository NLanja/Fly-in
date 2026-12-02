"""Finds the fastest route of a drone through space and time.

The map is explored with a Dijkstra search over states (zone, turn).
Because the turn is part of the state, the search handles waiting,
the 2-turn cost of restricted zones, and the zone and connection
capacities already reserved by previously planned drones.
"""

import heapq
import random
from dataclasses import dataclass
from itertools import count

from graph import Connection, Graph, Zone, ZoneRole, ZoneType


@dataclass(frozen=True)
class Option:
    """A static way of leaving a zone.

    Attributes:
        target: The zone reached.
        connection: The connection used.
        duration: The number of turns of the trip.
        is_priority: Whether the target is a priority zone.
    """

    target: Zone
    connection: Connection
    duration: int
    is_priority: bool


@dataclass(frozen=True)
class Hop:
    """One step of a drone plan.

    Attributes:
        time: The turn at the end of which the drone is on the source.
        source: The zone left.
        target: The zone reached.
        duration: The number of turns taken by the step.
        connection: The connection used, None when waiting.
    """

    time: int
    source: Zone
    target: Zone
    duration: int
    connection: Connection | None


@dataclass(frozen=True)
class Weights:
    """Tie-break preferences between routes arriving at the same turn.

    Attributes:
        priority: Bonus for each priority zone entered.
        wait: Penalty for each turn spent waiting outside the start.
        jitter: Amplitude of the random noise added to each step.
        move: Travel penalty, kept above other weights to prefer waiting
            over unnecessary detours.
    """

    priority: float
    wait: float
    jitter: float
    move: float = 2.0


class Reservations:
    """Remember which zones and connections are used at each turn."""

    def __init__(self) -> None:
        """Create empty reservations."""
        self._zones: dict[tuple[Zone, int], int] = {}
        self._links: dict[tuple[Connection, int], int] = {}

    def zone_free(self, zone: Zone, turn: int) -> bool:
        """Check whether one more drone fits in a zone at a turn.

        Args:
            zone: The zone to check.
            turn: The turn at the end of which the drone would be there.

        returns:
            True if there is room. Start and end have no limit.
        """
        if zone.role in (ZoneRole.START, ZoneRole.END):
            return True

        return self._zones.get((zone, turn), 0) < zone.max_drones

    def link_free(self, connection: Connection, turn: int) -> bool:
        """Check whether one more drone can use a connection at a turn.

        Args:
            connection: The connection to check.
            turn: The turn during which the drone would be on it.

        Returns:
            True if the connection has room.
        """
        used = self._links.get((connection, turn), 0)
        return used < connection.max_link_capacity

    def commit(self, hops: list[Hop]) -> None:
        """Reserve everything used by a planned drone.

        Args:
            hops: The steps of the drone plan.
        """
        for hop in hops:
            key = (hop.target, hop.time + hop.duration)
            self._zones[key] = self._zones.get(key, 0) + 1

            if hop.connection is not None:
                for delta in range(1, hop.duration + 1):
                    link = (hop.connection, hop.time + delta)
                    self._links[link] = self._links.get(link, 0) + 1


class SpaceTimePathfinder:
    """Search the fastest route of one drone in space and time.

    No external graph library is used. Routes of several drones are
    obtained by calling find_route repeatedly while committing each
    plan in the same Reservations object.

    Attributes:
        graph: The map to explore.
    """

    def __init__(self, graph: Graph) -> None:
        """Prepare the pathfinder.

        Args:
            graph: The map to explore.

        Raises:
            ValueError: If the map has no start or end zone.
        """
        if graph.start is None or graph.end is None:
            raise ValueError("The map needs a start and an end zone")

        self.graph = graph
        self._start: Zone = graph.start
        self._end: Zone = graph.end
        self._options: dict[Zone, list[Option]] = {
            zone: self._build_options(zone) for zone in graph.zones.values()
        }

    def _build_options(self, zone: Zone) -> list[Option]:
        """List the static moves available from a zone.

        Args:
            zone: The zone to leave.

        Returns:
            The moves toward every non blocked neighbour.
        """
        options: list[Option] = []

        for connection in self.graph.connections_of(zone):
            target = connection.other_end(zone)

            if target.is_passable():
                options.append(Option(
                    target, connection, target.movement_cost(),
                    target.zone_type == ZoneType.PRIORITY))

        return options

    def is_reachable(self) -> bool:
        """Check whether a path leads from the start to the end.

        Returns:
            True if the end zone can be reached.
        """
        seen = {self._start}
        stack = [self._start]

        while stack:
            for option in self._options[stack.pop()]:
                if option.target not in seen:
                    seen.add(option.target)
                    stack.append(option.target)

        return self._end in seen

    def shortest_turns(self) -> int | None:
        """Compute the turns needed by one drone alone.

        Returns:
            The number of turns, or None if the end is unreachable.
        """
        plan = self.find_route(Reservations(), 10 ** 9,
                               Weights(0.0, 0.0, 0.0), None)
        return None if plan is None else self.arrival(plan)

    def find_route(
        self,
        reservations: Reservations,
        cutoff: int,
        weights: Weights,
        rng: random.Random | None,
    ) -> list[Hop] | None:
        """Find the plan of one drone arriving as early as possible.

        This is a Dijkstra over states. The turn is the main cost,
        and the weights only break ties between equal arrivals.

        Args:
            reservations: What earlier drones already use.
            cutoff: The drone must arrive strictly before this turn.
            weights: The tie-break preferences.
            rng: The random generator, None for no noise.

        Returns:
            The steps of the plan, or None if it cannot arrive in time.
        """
        tie = count()
        heap: list[tuple[int, float, int, Zone]] = [
            (0, 0.0, next(tie), self._start)]
        best: dict[tuple[Zone, int], float] = {(self._start, 0): 0.0}
        parent: dict[tuple[Zone, int], tuple[Zone, int]] = {}
        done: set[tuple[Zone, int]] = set()

        def noise() -> float:
            if rng is None or weights.jitter == 0.0:
                return 0.0
            return rng.random() * weights.jitter

        def relax(
            origin: tuple[Zone, int], target: Zone, arrival: int,
            score: float,
        ) -> None:
            state = (target, arrival)

            if score < best.get(state, float("inf")):
                best[state] = score
                parent[state] = origin
                heapq.heappush(heap, (arrival, score, next(tie), target))

        while heap:
            now, score, _, zone = heapq.heappop(heap)
            state = (zone, now)

            if state in done:
                continue

            done.add(state)

            if zone is self._end:
                return self._rebuild(parent, state)

            if now + 1 >= cutoff:
                continue

            if reservations.zone_free(zone, now + 1):
                penalty = 0.0 if zone is self._start else weights.wait
                relax(state, zone, now + 1, score + penalty + noise())

            for option in self._options[zone]:
                arrival = now + option.duration

                if arrival >= cutoff:
                    continue

                if not reservations.zone_free(option.target, arrival):
                    continue

                if not all(
                    reservations.link_free(option.connection, now + delta)
                    for delta in range(1, option.duration + 1)
                ):
                    continue

                bonus = weights.priority if option.is_priority else 0.0
                travel = weights.move * option.duration
                relax(state, option.target, arrival,
                      score + travel - bonus + noise())

        return None

    def _rebuild(
        self,
        parent: dict[tuple[Zone, int], tuple[Zone, int]],
        last: tuple[Zone, int],
    ) -> list[Hop]:
        """Rebuild the steps of a plan from the parent links.

        Args:
            parent: Maps each state to the state it was reached from.
            last: The final state (end zone).

        Returns:
            The steps of the plan, in order.
        """
        hops: list[Hop] = []
        state = last

        while state in parent:
            origin = parent[state]
            source, begin = origin
            target, finish = state
            connection = (
                None if source is target
                else self.graph.get_connection(source, target))
            hops.append(
                Hop(begin, source, target, finish - begin, connection))
            state = origin

        hops.reverse()
        return hops

    @staticmethod
    def arrival(hops: list[Hop]) -> int:
        """Return the turn at which a planned drone reaches the end.

        Args:
            hops: The steps of the drone plan.

        Returns:
            The arrival turn.
        """
        last = hops[-1]
        return last.time + last.duration
