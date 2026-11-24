"""
Simulates drone movements turn by turn.

Checks movement requests against zone and connection capacities,
then applies valid moves while enforcing the movement rules.
Restricted zones require two turns to reach.
"""


from collections.abc import Mapping
from dataclasses import dataclass

from graph import Connection, Drone, Graph, Zone, ZoneRole


class MoveError(Exception):
    """Raised when a requested move breaks a movement or capacity rule."""


@dataclass(frozen=True)
class _Move:
    """A validated order for a stationary drone.

    Attributes:
        drone: The drone that moves.
        source: The zone the drone leaves.
        target: The zone the drone wants to reach.
        connection: The connection used between the two zones.
        cost: The number of turns needed to reach the target.
    """

    drone: Drone
    source: Zone
    target: Zone
    connection: Connection
    cost: int


class Simulation:
    """Manage drone states and simulate their movements turn by turn.

    Drones flying toward restricted zones must land on the next turn.
    They cannot receive new movement orders until they land.

    Attributes:
        graph: The map being simulated.
        drones: All drones, identified from 1 to nb_drones.
        turn: The number of turns already played.
        history: The recorded output lines of each turn.
    """

    def __init__(self, graph: Graph) -> None:
        """Place every drone on the start zone.

        Args:
            graph: The map to simulate.

        Raises:
            ValueError: If the graph has no start or end zone.
        """
        if graph.start is None or graph.end is None:
            raise ValueError("Graph needs a start and an end zone")

        self.graph = graph
        self.turn = 0
        self.history: list[str] = []
        self.drones: list[Drone] = [
            Drone(id=i, position=graph.start)
            for i in range(1, graph.nb_drones + 1)
        ]
        self._by_id: dict[int, Drone] = {d.id: d for d in self.drones}
        self._occupancy: dict[Zone, int] = {
            zone: 0 for zone in graph.zones.values()
        }
        self._occupancy[graph.start] = graph.nb_drones
        self._destination: dict[int, Zone] = {}

    def is_finished(self) -> bool:
        """Check whether every drone has reached the end zone.

        Returns:
            True if all drones are delivered, False otherwise.
        """
        return all(drone.arrived for drone in self.drones)

    @property
    def delivered(self) -> int:
        """Return the number of drones that reached the end zone.

        Returns:
            The number of delivered drones.
        """
        return sum(1 for drone in self.drones if drone.arrived)

    def occupancy(self, zone: Zone) -> int:
        """Return how many drones currently sit in a zone.

        Drones in flight are not counted: they are on a connection.

        Args:
            zone: The zone to inspect.

        Returns:
            The number of drones in the zone.
        """
        return self._occupancy[zone]

    def free_drones(self) -> list[Drone]:
        """Return the drones that can receive an order this turn.

        Returns:
            Drones that are neither in flight nor delivered, by id.
        """
        return [
            d for d in self.drones
            if not d.arrived and not d.is_in_transit()
        ]

    def in_flight(self) -> list[Drone]:
        """Return the drones currently on a connection.

        Returns:
            Drones in transit, by id.
        """
        return [d for d in self.drones if d.is_in_transit()]

    def forced_landings(self) -> dict[Zone, int]:
        """Count the drones that will land on each zone next turn.

        A scheduler must keep enough room in these zones, because a
        drone in flight cannot wait on the connection.

        Returns:
            A mapping of destination zones to incoming drone counts.
        """
        result: dict[Zone, int] = {}

        for drone in self.in_flight():
            if drone.turns_remaining <= 1:
                zone = self._destination[drone.id]
                result[zone] = result.get(zone, 0) + 1

        return result

    def validate(self, moves: Mapping[int, Zone]) -> None:
        """Check a set of moves without applying them.

        Args:
            moves: Maps a drone id to the zone it must move to. Drones
                that stay in place or are in flight must be omitted.

        Raises:
            MoveError: If a rule is broken.
        """
        self._check(self._resolve(moves))

    def step(self, moves: Mapping[int, Zone]) -> str:
        """Execute one simulation turn.

        All moves are validated before the simulation state is updated.
        If a move is invalid, the simulation remains unchanged.

        Args:
            moves: Maps each drone ID to its target zone. Drones that
                stay in place or are in transit must be omitted.

        Returns:
            The output line describing the movements of the turn.

        Raises:
            MoveError: If any movement rule is violated.
        """
        resolved = self._resolve(moves)
        self._check(resolved)

        tokens: list[tuple[int, str]] = []

        for drone in self.in_flight():
            tokens.append(self._advance(drone, self._destination[drone.id]))

        for move in resolved:
            self._occupancy[move.source] -= 1
            move.drone.start_transit(move.connection, move.cost)
            self._destination[move.drone.id] = move.target
            tokens.append(self._advance(move.drone, move.target))

        self.turn += 1
        tokens.sort()
        line = " ".join(f"D{drone_id}-{name}" for drone_id, name in tokens)
        self.history.append(line)
        return line

    def _advance(self, drone: Drone, target: Zone) -> tuple[int, str]:
        """Advance a drone in transit by one turn.

        Args:
            drone: The drone in transit.
            target: The zone it is flying to.

        Returns:
            The drone id and the name to print for this turn: the zone
            name if it lands, the connection name if still flying.
        """
        label = f"{drone.position.name}-{target.name}"

        if drone.advance_transit():
            del self._destination[drone.id]
            drone.land(target)
            self._occupancy[target] += 1
            return drone.id, target.name

        return drone.id, label

    def _resolve(self, moves: Mapping[int, Zone]) -> list[_Move]:
        """Turn requested moves into checked, ordered moves.

        Args:
            moves: Maps a drone id to its wanted destination.

        Returns:
            The moves, sorted by drone id.

        Raises:
            MoveError: If a drone cannot take the order or the target is
                not reachable in one hop.
        """
        resolved: list[_Move] = []

        for drone_id, target in sorted(
            moves.items(), key=lambda item: item[0]
        ):
            drone = self._by_id.get(drone_id)

            if drone is None:
                raise MoveError(f"UNknown drone D{drone_id}")

            if drone.arrived:
                raise MoveError(f"D{drone_id} is already delivered")

            source = drone.position

            if target is source:
                raise MoveError(
                    f"D{drone_id} is already in {source.name}: "
                    "omit it to make it wait")

            try:
                connection = self.graph.get_connection(source, target)
            except ValueError as exc:
                raise MoveError(
                    f"D{drone_id}: {source.name} and {target.name} "
                    "are not connected") from exc

            if not target.is_passable():
                raise MoveError(
                    f"D{drone_id}: {target.name} is blocked")

            resolved.append(
                _Move(drone, source, target, connection,
                      target.movement_cost()))

        return resolved

    def _check(self, moves: list[_Move]) -> None:
        """Verify zone and connection capacities for the coming turn.

        Args:
            moves: The resolved moves of the turn.

        Raises:
            MoveError: If a capacity would be exceeded.
        """
        when = self.turn + 1
        flying = self.in_flight()
        occupancy: dict[Zone, int] = {}

        def bump(zone: Zone, delta: int) -> None:
            occupancy[zone] = occupancy.get(zone, self._occupancy[zone])
            occupancy[zone] += delta

        for move in moves:
            bump(move.source, -1)

        for drone in flying:
            if drone.turns_remaining <= 1:
                bump(self._destination[drone.id], 1)

        for move in moves:
            if move.cost <= 1:
                bump(move.target, 1)

        for zone, count in occupancy.items():
            if not self._fits(zone, count):
                raise MoveError(
                    f"Turn {when}: zone {zone.name} would hold {count} "
                    f"drones (max {zone.max_drones})")

        heading: dict[Zone, int] = {}

        for move in moves:
            if move.cost > 1:
                heading[move.target] = heading.get(move.target, 0) + 1

        for zone, count in heading.items():
            if not self._fits(zone, count):
                raise MoveError(
                    f"Turn {when}: {count} drones fly toward {zone.name} "
                    f"(max {zone.max_drones})")

        usage: dict[Connection, int] = {}

        for drone in flying:
            if drone.current_connection is not None:
                conn = drone.current_connection
                usage[conn] = usage.get(conn, 0) + 1

        for move in moves:
            usage[move.connection] = usage.get(move.connection, 0) + 1

        for conn, count in usage.items():
            if count > conn.max_link_capacity:
                raise MoveError(
                    f"Turn {when}: link {conn.zone_a.name}-"
                    f"{conn.zone_b.name} would carry {count} drones "
                    f"(max {conn.max_link_capacity})")

    @staticmethod
    def _fits(zone: Zone, count: int) -> bool:
        """Check whether a zone can hold a given number of drones.

        Args:
            zone: The zone to check.
            count: The number of drones it would hold.

        Returns:
            True if allowed. Start and end zones have no limit.
        """
        if zone.role in (ZoneRole.START, ZoneRole.END):
            return True

        return count <= zone.max_drones
