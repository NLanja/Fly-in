from dataclasses import dataclass

from .enums import ZoneRole, ZoneType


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
