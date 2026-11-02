from enum import Enum
from dataclasses import dataclass, field


class ZoneRole(Enum):
    REGULAR = "regular"
    START = "start"
    END = "end"


class ZoneType(Enum):
    NORMAL = "normal"
    BLOCKED = "blocked"
    RESTRICTED = "restricted"
    PRIORITY = "priority"


class DroneStatus(Enum):
    WAITING = "waiting"
    MOVING = "moving"
    ARRIVED = "arrived"


@dataclass
class Zone:
    name: str
    x: int
    y: int
    zone_type: ZoneType = ZoneType.NORMAL
    role: ZoneRole = ZoneRole.REGULAR
    color: str | None = None
    max_drones: int = 1

    def is_passable(self) -> bool:
        return self.zone_type != ZoneType.BLOCKED

    def movement_cost(self) -> int:
        if self.zone_type == ZoneType.RESTRICTED:
            return 2

        return 1

    def has_capacity(self, current_occupants: int) -> bool:
        if self.role in (ZoneRole.START, ZoneRole.END):
            return True

        return current_occupants < self.max_drones


@dataclass
class Drone:
    id: int
    position: Zone
    path: list[Zone] = field(default_factory=list)
    status: DroneStatus = DroneStatus.WAITING
    current_connection: Connection | None = None
    turns_remaining: int = 0

    def is_in_transit(self) -> bool:
        return self.current_connection is not None

    def start_transit(self, connection: Connection, turns: int) -> None:
        self.current_connection = connection
        self.turns_remaining = turns
        self.status = DroneStatus.MOVING

    def advance_transit(self) -> bool:
        if not self.is_in_transit():
            raise ValueError(f"Drone {self.id} is not in transit.")

        self.turns_remaining -= 1
        return self.turns_remaining <= 0

    def land(self, zone: Zone) -> None:
        self.position = zone
        self.current_connection = None
        self.turns_remaining = 0
        self.status = (
            DroneStatus.ARRIVED
            if zone.role.value == "end"
            else DroneStatus.WAITING
        )

    @property
    def arrived(self) -> bool:
        return self.status == DroneStatus.ARRIVED


@dataclass
class Connection:
    zone_a: Zone
    zone_b: Zone
    max_link_capacity: int = 1

    def involves(self, zone: Zone) -> bool:
        return zone == self.zone_a or zone == self.zone_b

    def other_end(self, zone: Zone) -> Zone:
        if zone == self.zone_a:
            return self.zone_b

        if zone == self.zone_b:
            return self.zone_a

        raise ValueError("Zone is not part of this connection.")


class Graph:
    def __init__(self) -> None:
        self.zones: dict[str, Zone] = {}
        self.connections: list[Connection] = []
        self.start: Zone | None = None
        self.end: Zone | None = None
        self.nb_drones: int = 0

    def add_zone(self, zone: Zone) -> None:
        if zone.name in self.zones:
            raise ValueError(f"Duplicate zone name: {zone.name}")

        self.zones[zone.name] = zone

    def get_zone(self, name: str) -> Zone:
        try:
            return self.zones[name]
        except KeyError:
            raise ValueError(f"Unknown zone: {name}")

    def add_connection(self, connection: Connection) -> None:
        for existing in self.connections:
            if {existing.zone_a.name, existing.zone_b.name} == {
                connection.zone_a.name,
                connection.zone_b.name,
            }:
                raise ValueError(
                    "Duplicate connection between "
                    f"{connection.zone_a.name} and {connection.zone_b.name}"
                )
        self.connections.append(connection)

    def neighbors(self, zone: Zone) -> list[Zone]:
        result = []

        for connection in self.connections:
            if connection.involves(zone):
                result.append(connection.other_end(zone))

        return result
