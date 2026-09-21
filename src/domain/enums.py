from enum import Enum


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
