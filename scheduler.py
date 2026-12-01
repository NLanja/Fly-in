"""Schedules drones from the start zone to the end zone.

Plans routes in space and time using Dijkstra's algorithm, reserving
zones and connections to prevent conflicts between drones. Evaluates
different planning strategies and keeps the plan with the fewest turns.
"""

import heapq
import random
import time
from dataclasses import dataclass
from itertools import count

from graph import Connection, Graph, Zone, ZoneRole, ZoneType
from simulation import MoveError, Simulation


class SchedulingError(Exception):
    """Raised when no valid schedule can be built."""


@dataclass(frozen=True)
class _Option:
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
class _Hop:
    """One step of a drone plan.

    Attributes:
        time: The turn at the end of which the drone is on the source.
        source: The zone left.
        target: THe zone reached.
        duration: The number of turns taken by the step.
        connection: The connection used, None when waiting.
    """

    time: int
    source: Zone
    target: Zone
    duration: int
    connection: Connection | None


@dataclass(frozen=True)
class _Weights:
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


class _Reservations:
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

    def commit(self, hops: list[_Hop]) -> None:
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


class Scheduler:
    """Build a turn-by-turn schedule that delivers every drone quickly.

    Attributes:
        graph: The map to solve.
        attempts: The maximum number of randomized plans to try.
        time_limit: The maximum search time in seconds.
        seed: The seed of the random generator.
    """

    def __init__(
        self,
        graph: Graph,
        attempts: int = 200,
        time_limit: float = 5.0,
        seed: int = 42,
    ) -> None:
        """Prepare the scheduler.

        Args:
            graph: The map to solve.
            attempts: The maximum number of randomized plans to try.
            time_limit: The maximum search time in seconds.
            seed: The seed of the random generator.

        Raises:
            SchedulingError: If the map has no start or end zone.
        """
        if graph.start is None or graph.end is None:
            raise SchedulingError("The map needs a start and an end zone")

        self.graph = graph
        self.attempts = attempts
        self.time_limit = time_limit
        self.seed = seed
        self._start: Zone = graph.start
        self._end: Zone = graph.end
        self._options: dict[Zone, list[_Option]] = {
            zone: self._build_options(zone) for zone in graph.zones.values()
        }

    def solve(self) -> Simulation:
        """Compute the schedule and play it.

        Returns:
            The finished Simulation, whose history is the output.

        Raises:
            SchedulingError: If the end cannot be reached or if the plan
                is refused by the Simulation.
        """
        if not self._start.is_passable():
            raise SchedulingError("The start zone is blocked")

        if not self._is_reachable():
            raise SchedulingError("The end zone cannot be reached")

        shortest = self._shortest_turns()

        if shortest is None:
            raise SchedulingError("The end zone cannot be reached")

        horizon = shortest * self.graph.nb_drones + 2
        best = self._plan_all(horizon, _Weights(1.0, 0.1, 0.0), None)

        if best is None:
            raise SchedulingError("No valid schedule was found")

        best_turns = self._makespan(best)
        rng = random.Random(self.seed)
        deadline = time.monotonic() + self.time_limit

        for _ in range(self.attempts):
            if time.monotonic() > deadline:
                break

            weights = _Weights(
                priority=rng.choice([0.0, 0.5, 1.0]),
                wait=rng.choice([0.0, 0.1, 0.5]),
                jitter=rng.choice([0.05, 0.3, 1.0]),
            )
            plans = self._plan_all(best_turns, weights, rng)

            if plans is not None:
                best, best_turns = plans, self._makespan(plans)

        return self._replay(best, best_turns)

    def _build_options(self, zone: Zone) -> list[_Option]:
        """List the static moves available from a zone.

        Args:
            zone: The zone to leave.

        Returns:
            The moves toward every non blocked neighbour.
        """
        options: list[_Option] = []

        for connection in self.graph.connections_of(zone):
            target = connection.other_end(zone)

            if target.is_passable():
                options.append(_Option(
                    target, connection, target.movement_cost(),
                    target.zone_type == ZoneType.PRIORITY))

        return options

    def _is_reachable(self) -> bool:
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

    def _shortest_turns(self) -> int | None:
        """Compute the turns needed by one drone alone.

        Returns:
            The number of turns, or None if the end is unreachable.
        """
        plan = self._search(_Reservations(), 10 ** 9,
                            _Weights(0.0, 0.0, 0.0), None)
        return None if plan is None else self._arrival(plan)

    def _plan_all(
        self,
        cutoff: int,
        weights: _Weights,
        rng: random.Random | None,
    ) -> list[list[_Hop]] | None:
        """Plan every drone, one after the other.

        Args:
            Cutoff: Plans must deliver all drones strictly before it.
            weights: The tie-break preferences.
            rng: The random generator, None for a deterministic plan.

        Returns:
            One plan per drone, or None if the cutoff cannot be met.
        """
        reservations = _Reservations()
        plans: list[list[_Hop]] = []

        for _ in range(self.graph.nb_drones):
            hops = self._search(reservations, cutoff, weights, rng)

            if hops is None:
                return None

            reservations.commit(hops)
            plans.append(hops)

        return plans

    def _search(
        self,
        reservations: _Reservations,
        cutoff: int,
        weights: _Weights,
        rng: random.Random | None,
    ) -> list[_Hop] | None:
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
    ) -> list[_Hop]:
        """Rebuild the steps of a plan from the parent links.

        Args:
            parent: Maps each state to the state it was reached from.
            last: The final state (end zone).

        Returns:
            The steps of the plan, in order.
        """
        hops: list[_Hop] = []
        state = last

        while state in parent:
            origin = parent[state]
            source, begin = origin
            target, finish = state
            connection = (
                None if source is target
                else self.graph.get_connection(source, target))
            hops.append(
                _Hop(begin, source, target, finish - begin, connection))
            state = origin

        hops.reverse()
        return hops

    @staticmethod
    def _arrival(hops: list[_Hop]) -> int:
        """Return the turn at which a planned drone reaches the end.

        Args:
            hops: The steps of the drone plan.

        Returns:
            The arrival turn.
        """
        last = hops[-1]
        return last.time + last.duration

    def _makespan(self, plans: list[list[_Hop]]) -> int:
        """Return the number of turns needed by a whole plan.

        Args:
            plans: One plan per drone.

        Returns:
            The turn at which the last drone arrives.
        """
        return max(self._arrival(hops) for hops in plans)

    def _replay(self, plans: list[list[_Hop]], turns: int) -> Simulation:
        """Play a plan in the Simulation, which re-checks every rule.

        Args:
            plans: One plan per drone.
            turns: The expected number of turns.

        Returns:
            The finished Simulation.

        Raises:
            SchedulingError: If the simulation refuses the plan.
        """
        orders: dict[int, dict[int, Zone]] = {}

        for index, hops in enumerate(plans):
            for hop in hops:
                if hop.source is not hop.target:
                    turn_orders = orders.setdefault(hop.time + 1, {})
                    turn_orders[index + 1] = hop.target

        simulation = Simulation(self.graph)

        try:
            while not simulation.is_finished():
                if simulation.turn >= turns:
                    raise SchedulingError("The plan did not finish in time")

                simulation.step(orders.get(simulation.turn + 1, {}))

        except MoveError as exc:
            raise SchedulingError(f"Invalid plan: {exc}") from exc

        return simulation
