"""Rebuilds drone positions and movements from simulation history."""

from collections.abc import Sequence
from dataclasses import dataclass

from graph import Connection, Graph, Zone, ZoneRole


class ReplayError(Exception):
    """Raised when an output line cannot be replayed on the graph."""


@dataclass(frozen=True)
class DroneState:
    """Stores a drone's position and destination.

    Attributes:
        zone: The current or departure zone.
        destination: The target zone if the drone is flying.
    """

    zone: Zone
    destination: Zone | None = None

    @property
    def in_flight(self) -> bool:
        """Check whether the drone is flying."""
        return self.destination is not None


class Replay:
    """Stores the timeline of a simulation.

    Attributes:
        graph: The simulated map.
        total_turns: The total number of turns.
        nb_drones: The number of drones.
    """

    def __init__(self, graph: Graph, history: Sequence[str]) -> None:
        """Build the simulation timeline.

        Args:
            graph: The simulated map.
            history: The output lines for each turn.

        Raises:
            ReplayError: If the history does not match the map.
        """
        if graph.start is None or graph.end is None:
            raise ReplayError("Graph needs a start and an end zone")

        self.graph = graph
        self.nb_drones = graph.nb_drones
        self.total_turns = len(history)
        self._moves_per_turn: list[int] = [0]
        self._states: list[list[DroneState]] = [
            [DroneState(graph.start)] * self.nb_drones
        ]

        for number, line in enumerate(history, start=1):
            self._states.append(self._apply(line, number))

        self._usage: list[dict[Connection, int]] = [{}]
        for turn in range(1, self.total_turns + 1):
            self._usage.append(self._compute_usage(turn))

    def state(self, turn: int, drone_id: int) -> DroneState:
        """Get a drone's state at a given turn.

        Args:
            turn: The turn number.
            drone_id: The drone identifier.

        Returns:
            The drone's state.
        """
        return self._states[turn][drone_id - 1]

    def occupants(self, turn: int) -> dict[Zone, list[int]]:
        """Get the drones inside each zone.

        Args:
            turn: The turn number.

        Returns:
            Zones mapped to their drone IDs.
        """
        result: dict[Zone, list[int]] = {}

        for index, state in enumerate(self._states[turn], start=1):
            if not state.in_flight:
                result.setdefault(state.zone, []).append(index)

        return result

    def delivered(self, turn: int) -> int:
        """Count the drones that reached the end zone.

        Args:
            turn: The turn number.

        Returns:
            The number of delivered drones.
        """
        return sum(
            1 for s in self._states[turn]
            if not s.in_flight and s.zone.role == ZoneRole.END
        )

    def moves(self, turn: int) -> int:
        """Get the number of moves in a turn."""
        return self._moves_per_turn[turn]

    def link_usage(self, turn: int) -> dict[Connection, int]:
        """Get the usage count of each connection."""
        return self._usage[turn]

    def average_turns(self) -> float:
        """Calculate the average arrival turn of all drones."""
        arrivals: list[int] = []

        for drone_id in range(1, self.nb_drones + 1):
            for turn in range(self.total_turns + 1):
                state = self.state(turn, drone_id)
                if not state.in_flight and state.zone.role == ZoneRole.END:
                    arrivals.append(turn)
                    break

        return sum(arrivals) / len(arrivals) if arrivals else 0.0

    def main_directions(self) -> dict[Connection, Zone]:
        """Find the most used direction for each connection."""
        flow: dict[tuple[Connection, Zone], int] = {}

        for turn in range(1, self.total_turns + 1):
            for drone_id in range(1, self.nb_drones + 1):
                leg = self._leg(turn, drone_id)
                if leg is not None:
                    key = leg
                    flow[key] = flow.get(key, 0) + 1

        best: dict[Connection, Zone] = {}
        best_count: dict[Connection, int] = {}

        for (connection, zone), count in flow.items():
            if count > best_count.get(connection, 0):
                best[connection] = zone
                best_count[connection] = count

        return best

    def _apply(self, line: str, number: int) -> list[DroneState]:
        states = list(self._states[number - 1])
        tokens = line.split()
        self._moves_per_turn.append(len(tokens))

        for token in tokens:
            parts = token.split("-")

            if len(parts) not in (2, 3) or not parts[0].startswith("D"):
                raise ReplayError(f"Turn {number}: bad token '{token}'")

            try:
                drone_id = int(parts[0][1:])
                zones = [self.graph.get_zone(name) for name in parts[1:]]
            except ValueError as exc:
                raise ReplayError(
                    f"Turn {number}: bad token '{token}'") from exc

            if not 1 <= drone_id <= self.nb_drones:
                raise ReplayError(f"Turn {number}: unknown drone D{drone_id}")

            if len(zones) == 1:
                states[drone_id - 1] = DroneState(zones[0])
            else:
                states[drone_id - 1] = DroneState(zones[0], zones[1])

        return states

    def _leg(
        self, turn: int, drone_id: int
    ) -> tuple[Connection, Zone] | None:
        before = self.state(turn - 1, drone_id)
        after = self.state(turn, drone_id)

        if after.destination is not None:
            source, target = after.zone, after.destination
        elif before.destination is not None:
            source, target = before.zone, before.destination
        elif before.zone is not after.zone:
            source, target = before.zone, after.zone
        else:
            return None

        try:
            connection = self.graph.get_connection(source, target)
        except ValueError as exc:
            raise ReplayError(
                f"Turn {turn}: D{drone_id} uses a missing connection "
                f"{source.name}-{target.name}") from exc

        return connection, target

    def _compute_usage(self, turn: int) -> dict[Connection, int]:
        usage: dict[Connection, int] = {}

        for drone_id in range(1, self.nb_drones + 1):
            leg = self._leg(turn, drone_id)
            if leg is not None:
                usage[leg[0]] = usage.get(leg[0], 0) + 1

        return usage
