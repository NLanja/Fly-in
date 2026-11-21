from collections.abc import Mapping
from dataclasses import dataclass

from graph import Connection, Drone, Graph, Zone, ZoneRole


class MoveError(Exception):
    """Raised when a requested move breaks a movement or capacity rule."""


@dataclass(frozen=True)
class _Move:
    drone: Drone
    source: Zone
    target: Zone
    connection: Connection
    cost: int


class Simulation:
    def __init__(self, graph: Graph) -> None:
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
        return all(drone.arrived for drone in self.drones)

    @property
    def delivered(self) -> int:
        return sum(1 for drone in self.drones if drone.arrived)

    def occupancy(self, zone: Zone) -> int:
        return self._occupancy[zone]
    
    def free_drones(self) -> list[Drone]:
        return [
            d for d in self.drones
            if not d.arrived and not d.is_in_transit()
        ]

    def in_flight(self) -> list[Drone]:
        return [d for d in self.drones if d.is_in_transit()]
    
    def forced_landings(self) -> dict[Zone, int]:
        result: dict[Zone, int] = {}

        for drone in self.in_flight():
            if drone.turns_remaining <= 1:
                zone = self._destination[drone.id]
                result[zone] = result.get(zone, 0) + 1
        
        return result

    def validate(self, moves: Mapping[int, Zone]) -> None:
        self._check(self._resolve(moves))

    def step(self, moves: Mapping[int, Zone]) -> str:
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
        label = f"{drone.position.name}-{target.name}"

        if drone.advance_transit():
            del self._destination[drone.id]
            drone.land(target)
            self._occupancy[target] += 1
            return drone.id, target.name
        
        return drone.id, label

    def _resolve(self, moves: Mapping[int, Zone]) -> list[_Move]:
        resolved: list[_Move] = []

        for drone_id, target in sorted(
            moves.items(), key=lambda item: item[0]
        ):
            drone = self._by_id.get(drone_id)

            if drone is None:
                raise MoveError(f"UNknown drone D{drone_id}")

            if drone.arrived:
                raise MoveError(f"D{drone_id} is in flight and cannot take an order")
            
            source = drone.position

            if target is source:
                raise MoveError(
                    f"D{done_id} is already in {source.name}: "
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

    @staticmethod
    def _fits(zone: Zone, count: int) -> bool:
        if zone.role in (ZoneRole.START, ZoneRole.END):
            return True
        
        return count <= zone.max_drones
