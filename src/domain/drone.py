from dataclasses import dataclass, field

from .zone import Zone
from .enums import DroneStatus
from .connection import Connection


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
