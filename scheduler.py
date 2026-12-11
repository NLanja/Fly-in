"""Schedules drones from the start zone to the end zone.

Orchestrates the planning: drones are planned one after the other with
a SpaceTimePathfinder, then randomized strategies are compared and the
plan with the fewest turns is kept. The chosen plan is replayed in the
Simulation, which re-checks every rule.
"""

import random
import time

from graph import Graph, Zone
from pathfinder import Hop, Reservations, SpaceTimePathfinder, Weights
from simulation import MoveError, Simulation


class SchedulingError(Exception):
    """Raised when no valid schedule can be built."""


class Scheduler:
    """Build a turn-by-turn schedule that delivers every drone quickly.

    Attributes:
        graph: The map to solve.
        attempts: The maximum number of randomized plans to try.
        time_limit: The maximum search time in seconds.
        seed: The seed of the random generator.
        patience: The number of consecutive attempts without improvement
            after which the search stops.
    """

    def __init__(
        self,
        graph: Graph,
        attempts: int = 200,
        time_limit: float = 5.0,
        seed: int = 42,
        patience: int = 50,
    ) -> None:
        """Prepare the scheduler.

        Args:
            graph: The map to solve.
            attempts: The maximum number of randomized plans to try.
            time_limit: The maximum search time in seconds.
            seed: The seed of the random generator.
            patience: The number of consecutive attempts without
                improvement after which the search stops.

        Raises:
            SchedulingError: If the map has no start or end zone.
        """
        if graph.start is None or graph.end is None:
            raise SchedulingError("The map needs a start and an end zone")

        self.graph = graph
        self.pathfinder = SpaceTimePathfinder(graph)
        self.attempts = attempts
        self.time_limit = time_limit
        self.seed = seed
        self.patience = patience
        self._start: Zone = graph.start
        self._end: Zone = graph.end

    def solve(self) -> Simulation:
        """Compute the schedule and play it.

        The search stops as soon as one of these is true: the lower
        bound is reached (the plan is optimal), too many attempts in a
        row brought no improvement, the attempts are exhausted or the
        time limit is over.

        Returns:
            The finished Simulation, whose history is the output.

        Raises:
            SchedulingError: If the end cannot be reached or if the plan
                is refused by the Simulation.
        """
        if not self._start.is_passable():
            raise SchedulingError("The start zone is blocked")

        if not self.pathfinder.is_reachable():
            raise SchedulingError("The end zone cannot be reached")

        shortest = self.pathfinder.shortest_turns()

        if shortest is None:
            raise SchedulingError("The end zone cannot be reached")

        horizon = shortest * self.graph.nb_drones + 2
        best = self._plan_all(horizon, Weights(1.0, 0.1, 0.0), None)

        if best is None:
            raise SchedulingError("No valid schedule was found")

        best_turns = self._makespan(best)
        lower_bound = self._lower_bound(shortest)
        rng = random.Random(self.seed)
        deadline = time.monotonic() + self.time_limit
        stale = 0

        for _ in range(self.attempts):
            if best_turns <= lower_bound:
                break

            if stale >= self.patience:
                break

            if time.monotonic() > deadline:
                break

            weights = Weights(
                priority=rng.choice([0.0, 0.5, 1.0]),
                wait=rng.choice([0.0, 0.1, 0.5]),
                jitter=rng.choice([0.05, 0.3, 1.0]),
            )
            plans = self._plan_all(best_turns, weights, rng)

            if plans is not None:
                best, best_turns = plans, self._makespan(plans)
                stale = 0
            else:
                stale += 1

        return self._replay(best, best_turns)

    def _lower_bound(self, shortest: int) -> int:
        """Return the minimum number of turns any schedule needs.

        A single drone needs `shortest` turns. At most `rate` drones can
        leave the start per turn (limited by the capacity of the links
        and of the zones next to the start), so the last drone leaves at
        turn ceil(nb_drones / rate) at the earliest.

        Args:
            shortest: The turns needed by one drone alone.

        Returns:
            A lower bound of the makespan.
        """
        rate = 0

        for connection in self.graph.connections_of(self._start):
            target = connection.other_end(self._start)

            if not target.is_passable():
                continue

            room = connection.max_link_capacity

            if target is not self._end:
                room = min(room, target.max_drones)

            rate += room

        if rate <= 0:
            return shortest

        waves = -(-self.graph.nb_drones // rate)
        return shortest + waves - 1

    def _plan_all(
        self,
        cutoff: int,
        weights: Weights,
        rng: random.Random | None,
    ) -> list[list[Hop]] | None:
        """Plan every drone, one after the other.

        Args:
            cutoff: Plans must deliver all drones strictly before it.
            weights: The tie-break preferences.
            rng: The random generator, None for a deterministic plan.

        Returns:
            One plan per drone, or None if the cutoff cannot be met.
        """
        reservations = Reservations()
        plans: list[list[Hop]] = []

        for _ in range(self.graph.nb_drones):
            hops = self.pathfinder.find_route(
                reservations, cutoff, weights, rng)

            if hops is None:
                return None

            reservations.commit(hops)
            plans.append(hops)

        return plans

    def _makespan(self, plans: list[list[Hop]]) -> int:
        """Return the number of turns needed by a whole plan.

        Args:
            plans: One plan per drone.

        Returns:
            The turn at which the last drone arrives.
        """
        return max(self.pathfinder.arrival(hops) for hops in plans)

    def _replay(self, plans: list[list[Hop]], turns: int) -> Simulation:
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
